"""Собирает результаты отдельных прогонов в единую базу для анализа."""

import argparse
import json
from datetime import datetime
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_MANIFEST = BASE_DIR / "data" / "pilot" / "manifest.json"
DEFAULT_JSONL = BASE_DIR / "data" / "clinics_research.jsonl"
DEFAULT_REGISTRY = BASE_DIR / "data" / "clinics_registry.json"


def load_json(path):
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def parse_args():
    parser = argparse.ArgumentParser(
        description="Собрать единый реестр результатов клиник."
    )
    parser.add_argument(
        "--manifest",
        default=str(DEFAULT_MANIFEST),
        help="Путь к manifest.json пакетного прогона.",
    )
    parser.add_argument(
        "--jsonl-output",
        default=str(DEFAULT_JSONL),
        help="Путь к единой JSONL-базе.",
    )
    parser.add_argument(
        "--registry-output",
        default=str(DEFAULT_REGISTRY),
        help="Путь к сводному реестру JSON.",
    )
    return parser.parse_args()


def relative_path(path):
    try:
        return str(path.relative_to(BASE_DIR))
    except ValueError:
        return str(path)


def main():
    args = parse_args()
    manifest_path = Path(args.manifest)
    jsonl_path = Path(args.jsonl_output)
    registry_path = Path(args.registry_output)

    if not manifest_path.exists():
        raise FileNotFoundError(f"Не найден манифест: {manifest_path}")

    manifest = load_json(manifest_path)
    records = []

    for entry in sorted(manifest, key=lambda item: item["clinic_index"]):
        sources_path = BASE_DIR / entry["sources_file"]
        research_path = BASE_DIR / entry["research_file"]
        qa_file = entry.get("qa_file")
        qa_path = BASE_DIR / qa_file if qa_file else None

        source_clinic = {}
        if sources_path.exists():
            source_clinic = load_json(sources_path).get("clinic", {})

        research = load_json(research_path) if research_path.exists() else None
        qa = load_json(qa_path) if qa_path and qa_path.is_file() else {
            "status": "not_checked",
            "errors_count": None,
            "warnings_count": None,
            "issues": [],
        }

        records.append({
            "clinic_index": entry["clinic_index"],
            "2GIS_ID": source_clinic.get("2GIS_ID"),
            "Название_исходное": source_clinic.get("Название"),
            "Город_исходный": source_clinic.get("Город"),
            "pipeline_status": entry["status"],
            "qa": qa,
            "processed_at": entry.get("processed_at"),
            "files": {
                "sources": relative_path(sources_path),
                "research": relative_path(research_path),
                "qa": relative_path(qa_path) if qa_path else None,
            },
            "research": research,
        })

    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    registry_path.parent.mkdir(parents=True, exist_ok=True)

    with jsonl_path.open("w", encoding="utf-8") as file:
        for record in records:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")

    registry = {
        "schema_version": "1.0",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "records_count": len(records),
        "successful_count": sum(
            record["pipeline_status"] == "ok"
            for record in records
        ),
        "warning_count": sum(
            record["qa"].get("status") == "warning"
            for record in records
        ),
        "records": records,
    }

    with registry_path.open("w", encoding="utf-8") as file:
        json.dump(registry, file, ensure_ascii=False, indent=2)

    print("=" * 80)
    print("ЕДИНЫЙ РЕЕСТР ОБНОВЛЁН")
    print("=" * 80)
    print(f"Записей: {len(records)}")
    print(f"JSONL: {jsonl_path}")
    print(f"Реестр: {registry_path}")


if __name__ == "__main__":
    main()
