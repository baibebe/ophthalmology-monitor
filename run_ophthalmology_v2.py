"""Run source collection and ophthalmology-only extraction for the V2 branch queue.

Each physical branch is researched independently.  ``merge_ophthalmology_v2.py``
then combines it back into one organisation per city, preserving all different
eye services and doctors without duplicate people.
"""

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_INPUT = BASE_DIR / "data" / "ophthalmology_v2_branches.json"
DEFAULT_OUTPUT = BASE_DIR / "data" / "v2" / "branches"


def parse_indices(value, total):
    if not value:
        return list(range(total))
    result = []
    for part in value.split(","):
        part = part.strip()
        if "-" in part:
            start, end = (int(value) for value in part.split("-", 1))
            result.extend(range(start, end + 1))
        elif part:
            result.append(int(part))
    invalid = [item for item in result if item < 0 or item >= total]
    if invalid:
        raise ValueError(f"Индексы вне диапазона 0–{total - 1}: {invalid}")
    return result


def run(command):
    print("$", " ".join(map(str, command)))
    return subprocess.run(list(map(str, command)), cwd=BASE_DIR, check=False).returncode


def main():
    parser = argparse.ArgumentParser(description="Обработать филиалы очереди офтальмологии V2.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--indices", help="Индексы филиалов: 0-4,8.")
    parser.add_argument("--resume", action="store_true", help="Пропускать успешно обработанные филиалы.")
    parser.add_argument("--provider", choices=("gemini",), default="gemini")
    args = parser.parse_args()

    with args.input.open(encoding="utf-8") as file:
        branches = json.load(file)
    if not isinstance(branches, list):
        raise ValueError("Входной JSON должен быть списком филиалов.")

    selected = parse_indices(args.indices, len(branches))
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_file = output_dir / "manifest.json"
    manifest = json.loads(manifest_file.read_text(encoding="utf-8")) if args.resume and manifest_file.exists() else []
    previous = {item["branch_index"]: item for item in manifest}

    for position, branch_index in enumerate(selected, 1):
        branch = branches[branch_index]
        old = previous.get(branch_index)
        if args.resume and old and old.get("status") == "ok":
            print(f"[{position}/{len(selected)}] филиал {branch_index}: уже готов, пропуск.")
            continue

        prefix = f"{branch_index:04d}"
        sources = output_dir / f"{prefix}_sources.json"
        research = output_dir / f"{prefix}_research.json"
        qa = output_dir / f"{prefix}_qa.json"
        print("=" * 80)
        print(f"V2 {position}/{len(selected)} — {branch['Название']} | {branch['Город']} | {branch['Адрес']}")
        print("=" * 80)

        firecrawl_code = 0 if args.resume and sources.exists() else run([
            sys.executable, "scraper/firecrawl_search.py", "--input", args.input,
            "--clinic-index", branch_index, "--output", sources,
        ])
        llm_code = quality_code = None
        status = "failed_firecrawl"
        if firecrawl_code == 0:
            status = "failed_llm"
            llm_code = run([sys.executable, "scraper/llm_extract.py", "--input", sources, "--output", research])
        if llm_code == 0:
            status = "failed_quality"
            quality_code = run([sys.executable, "quality_checks.py", "--input", research, "--report", qa])
        if quality_code == 0:
            status = "ok"
        if llm_code == 75:
            status = "paused_gemini_quota"

        entry = {
            "branch_index": branch_index,
            "parent_index": branch.get("Индекс_основной_записи"),
            "status": status,
            "sources_file": str(sources.relative_to(BASE_DIR)),
            "research_file": str(research.relative_to(BASE_DIR)),
            "qa_file": str(qa.relative_to(BASE_DIR)),
            "processed_at": datetime.now().isoformat(timespec="seconds"),
        }
        manifest = [item for item in manifest if item["branch_index"] != branch_index] + [entry]
        previous[branch_index] = entry
        manifest_file.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        if llm_code == 75:
            print("Gemini исчерпал дневную квоту. Источники сохранены; продолжи позже с --resume.")
            break

    ok = sum(item["status"] == "ok" for item in manifest)
    print(f"Завершено филиалов: {ok}/{len(branches)}. Манифест: {manifest_file}")


if __name__ == "__main__":
    main()
