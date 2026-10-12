"""Аудит всех сохранённых результатов пилота без вызовов API."""

import json
from datetime import datetime
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
PILOT_DIR = BASE_DIR / "data" / "pilot"
IMPORTANT_FIELDS = ("Телефоны", "Сайт", "Врачи", "Услуги", "Операции", "Диагностика", "Лечение")
BOOLEAN_FEATURES = ("Лазерная_коррекция", "Катаракта", "Глаукома", "Детская_офтальмология", "Хирургия", "ОКТ")


def add(issues, level, message):
    issues.append({"level": level, "message": message})


def validate_boolean(name, item, sources, issues):
    if not isinstance(item, dict):
        add(issues, "ERROR", f"{name}: нет объекта доказательства.")
        return
    confidence, value, source = item.get("Уверенность"), item.get("Значение"), item.get("Источник")
    if confidence == "подтверждено" and (value is None or source not in sources):
        add(issues, "ERROR", f"{name}: подтверждение без корректного источника.")
    elif confidence == "не найдено" and value is not None:
        add(issues, "ERROR", f"{name}: «не найдено» должно иметь null.")
    elif confidence == "неоднозначно" and source not in sources:
        add(issues, "ERROR", f"{name}: неоднозначный факт без источника.")
    elif confidence not in {"подтверждено", "не найдено", "неоднозначно"}:
        add(issues, "ERROR", f"{name}: неизвестная уверенность.")


def audit_result(index):
    result_file = PILOT_DIR / f"{index:03d}_research.json"
    if not result_file.exists():
        return {"index": index, "status": "missing_result", "empty_important_fields": list(IMPORTANT_FIELDS), "issues": []}
    try:
        data = json.loads(result_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        return {"index": index, "status": "invalid_json", "empty_important_fields": list(IMPORTANT_FIELDS), "issues": [{"level": "ERROR", "message": str(error)}]}

    issues = []
    sources = data.get("Источники")
    if not isinstance(sources, list) or not sources:
        sources = []
        add(issues, "ERROR", "Источники должны содержать хотя бы один URL.")
    validate_boolean("Ночные_линзы", data.get("Ночные_линзы"), sources, issues)
    features = data.get("Ключевые_признаки", {})
    for field in BOOLEAN_FEATURES:
        validate_boolean(field, features.get(field), sources, issues)

    doctors = data.get("Врачи", [])
    if not isinstance(doctors, list):
        add(issues, "ERROR", "Врачи должны быть списком.")
        doctors = []
    if data.get("Количество_врачей") != len(doctors):
        add(issues, "ERROR", "Количество_врачей не совпадает со списком Врачи.")
    for doctor in doctors:
        if doctor.get("Источник") not in sources:
            add(issues, "ERROR", f"Врач {doctor.get('Имя', '')}: источник отсутствует в Источники.")
        elif doctor.get("Статус_подтверждения") == "вторичный_источник":
            add(issues, "WARNING", f"Врач {doctor.get('Имя', '')} подтверждён вторичным источником.")

    count_evidence = features.get("Количество_врачей", {})
    if count_evidence.get("Значение") != len(doctors):
        add(issues, "ERROR", "Доказательство количества врачей не совпадает со списком.")
    for url in count_evidence.get("Источники", []):
        if url not in sources:
            add(issues, "ERROR", "Доказательство количества врачей ссылается на неизвестный URL.")

    errors = sum(item["level"] == "ERROR" for item in issues)
    warnings = sum(item["level"] == "WARNING" for item in issues)
    status = "error" if errors else "warning" if warnings else "ok"
    report = {
        "index": index,
        "clinic": data.get("Название", ""),
        "status": status,
        "errors_count": errors,
        "warnings_count": warnings,
        "empty_important_fields": [field for field in IMPORTANT_FIELDS if not data.get(field)],
        "issues": issues,
    }
    (PILOT_DIR / f"{index:03d}_qa.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main():
    reports = [audit_result(index) for index in range(112)]
    manifest_file = PILOT_DIR / "manifest.json"
    if manifest_file.exists():
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        by_index = {item["index"]: item for item in reports}
        for entry in manifest:
            index = entry.get("clinic_index")
            result_file = PILOT_DIR / f"{index:03d}_research.json"
            if not result_file.exists() or index not in by_index:
                continue
            data = json.loads(result_file.read_text(encoding="utf-8"))
            if data.get("_meta", {}).get("Провайдер") != "Codex local extraction":
                continue
            report = by_index[index]
            entry["status"] = "ok" if report["errors_count"] == 0 else "failed_quality"
            entry["gemini_exit_code"] = 0
            entry["llm_provider"] = "Codex local extraction"
            entry["quality_exit_code"] = 0 if report["errors_count"] == 0 else 1
            entry["processed_at"] = datetime.now().isoformat(timespec="seconds")
        manifest_file.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "total": len(reports),
        "ok": sum(item["status"] == "ok" for item in reports),
        "warning": sum(item["status"] == "warning" for item in reports),
        "error": sum(item["status"] in {"error", "invalid_json", "missing_result"} for item in reports),
        "incomplete": [item for item in reports if item["empty_important_fields"]],
        "errors": [item for item in reports if item["status"] in {"error", "invalid_json", "missing_result"}],
    }
    (PILOT_DIR / "audit_report.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Аудит: OK {summary['ok']}; предупреждения {summary['warning']}; ошибки {summary['error']}; неполные {len(summary['incomplete'])}.")


if __name__ == "__main__":
    main()
