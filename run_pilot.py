"""Последовательный пилотный прогон пяти клиник без перезаписи результатов."""

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent
RESULTS_DIR = BASE_DIR / "data" / "pilot"

load_dotenv(BASE_DIR / ".env")

# Пять разных клиник Астаны после уже протестированной Optima (индекс 0).
PILOT_INDICES = list(range(112))

def run_step(command):
    print()
    print("$", " ".join(str(part) for part in command))
    completed = subprocess.run(
        [str(part) for part in command],
        cwd=BASE_DIR,
        check=False,
    )
    return completed.returncode


def parse_args():
    parser = argparse.ArgumentParser(
        description="Последовательный пилотный прогон клиник."
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help=(
            "Не скачивать сохранённые источники повторно; пропустить клиники "
            "со статусом ok и повторить только незавершённые Gemini/проверку."
        ),
    )
    parser.add_argument(
        "--indices",
        help="Индексы для запуска через запятую, например: 0,12,13.",
    )
    parser.add_argument(
        "--force-indices",
        help=(
            "Индексы для полной пересборки, включая Firecrawl; "
            "игнорирует сохранённый статус ok."
        ),
    )
    parser.add_argument(
        "--provider",
        choices=("auto", "gemini", "groq"),
        default="auto",
        help="Провайдер извлечения: auto (по умолчанию), gemini или groq.",
    )
    parser.add_argument(
        "--redo-groq",
        action="store_true",
        help=(
            "Повторить только успешно сохранённые исследования Groq через "
            "выбранный провайдер, не вызывая Firecrawl повторно."
        ),
    )
    parser.add_argument(
        "--retry-quota",
        action="store_true",
        help=(
            "Повторить записи, остановленные дневной квотой Gemini. "
            "Используй после сброса квоты."
        ),
    )
    return parser.parse_args()


def parse_index_list(value):
    if not value:
        return None

    return [
        int(item.strip())
        for item in value.split(",")
        if item.strip()
    ]


def choose_llm_extractor(provider):
    if provider == "gemini":
        return "scraper/llm_extract.py"
    if provider == "groq":
        return "scraper/llm_extract_groq.py"
    return (
        "scraper/llm_extract_groq.py"
        if os.getenv("GROQ_API_KEY")
        else "scraper/llm_extract.py"
    )


def is_groq_research(research_file):
    """Проверяет провайдера по уже сохранённому JSON, а не по имени файла."""

    if not research_file.exists():
        return False
    try:
        with research_file.open(encoding="utf-8") as file:
            return json.load(file).get("_meta", {}).get("Провайдер") == "Groq"
    except (OSError, json.JSONDecodeError):
        return False


def main():
    args = parse_args()
    llm_extractor = choose_llm_extractor(args.provider)
    provider_name = "Groq" if "groq" in llm_extractor else "Gemini"
    print(f"LLM-провайдер: {provider_name}")
    selected_indices = parse_index_list(args.indices) or PILOT_INDICES
    forced_indices = set(parse_index_list(args.force_indices) or [])
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    manifest_file = RESULTS_DIR / "manifest.json"
    manifest = []

    if args.resume and manifest_file.exists():
        with manifest_file.open(encoding="utf-8") as file:
            manifest = json.load(file)

    previous_by_index = {
        item["clinic_index"]: item
        for item in manifest
    }

    for position, clinic_index in enumerate(selected_indices, 1):
        prefix = f"{clinic_index:03d}"
        sources_file = RESULTS_DIR / f"{prefix}_sources.json"
        research_file = RESULTS_DIR / f"{prefix}_research.json"
        qa_file = RESULTS_DIR / f"{prefix}_qa.json"

        previous = previous_by_index.get(clinic_index)
        was_processed_by_groq = is_groq_research(research_file)

        if args.redo_groq and not was_processed_by_groq:
            print()
            print(f"ПИЛОТ — индекс {clinic_index}: не результат Groq, пропуск.")
            continue

        if (
            args.resume
            and previous
            and previous.get("status") == "paused_gemini_quota"
            and not args.retry_quota
        ):
            print()
            print(
                f"ПИЛОТ — индекс {clinic_index}: остановлен дневной квотой "
                "Gemini, пропуск. Для повтора используй --retry-quota."
            )
            continue

        if (
            args.resume
            and clinic_index not in forced_indices
            and not args.redo_groq
            and previous
            and previous.get("status") == "ok"
        ):
            print()
            print(
                f"ПИЛОТ — индекс {clinic_index}: уже успешно завершён, пропуск."
            )
            continue

        print()
        print("=" * 80)
        print(f"ПИЛОТ {position}/{len(selected_indices)} — индекс клиники {clinic_index}")
        print("=" * 80)

        status = "failed_firecrawl"

        if (
            args.resume
            and clinic_index not in forced_indices
            and sources_file.exists()
        ):
            print("Источники уже сохранены — Firecrawl пропущен.")
            firecrawl_code = 0
        else:
            firecrawl_code = run_step([
                sys.executable,
                "scraper/firecrawl_search.py",
                "--clinic-index",
                clinic_index,
                "--output",
                sources_file,
            ])

        llm_code = None
        quality_code = None

        if firecrawl_code == 0:
            status = "failed_llm"
            llm_code = run_step([
                sys.executable,
                llm_extractor,
                "--input",
                sources_file,
                "--output",
                research_file,
            ])

        if llm_code == 0:
            status = "failed_quality"
            quality_code = run_step([
                sys.executable,
                "quality_checks.py",
                "--input",
                research_file,
                "--report",
                qa_file,
            ])

        if quality_code == 0:
            status = "ok"

        if llm_code == 75:
            status = "paused_gemini_quota"

        new_entry = {
            "clinic_index": clinic_index,
            "status": status,
            "sources_file": str(sources_file.relative_to(BASE_DIR)),
            "research_file": str(research_file.relative_to(BASE_DIR)),
            "qa_file": str(qa_file.relative_to(BASE_DIR)),
            "firecrawl_exit_code": firecrawl_code,
            "gemini_exit_code": llm_code,
            "llm_provider": provider_name,
            "quality_exit_code": quality_code,
            "processed_at": datetime.now().isoformat(timespec="seconds"),
        }

        manifest = [
            item
            for item in manifest
            if item["clinic_index"] != clinic_index
        ]
        manifest.append(new_entry)
        previous_by_index[clinic_index] = new_entry

        with manifest_file.open("w", encoding="utf-8") as file:
            json.dump(manifest, file, ensure_ascii=False, indent=2)

        if llm_code == 75:
            print()
            print(
                "ПИЛОТ ПРИОСТАНОВЛЕН: Gemini сообщил о дневном лимите. "
                "Источники и манифест сохранены; продолжи позже с --resume."
            )
            break

    successful = sum(item["status"] == "ok" for item in manifest)
    print()
    print("=" * 80)
    print(f"ПИЛОТ ЗАВЕРШЁН: успешно {successful}/{len(manifest)}")
    print(f"Манифест: {manifest_file}")
    print("=" * 80)

    run_step([
        sys.executable,
        "build_registry.py",
        "--manifest",
        manifest_file,
    ])


if __name__ == "__main__":
    main()
