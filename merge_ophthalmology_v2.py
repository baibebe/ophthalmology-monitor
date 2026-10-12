"""Merge independently researched V2 branches into one city-level organisation."""

import argparse
import json
import re
from copy import deepcopy
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_CANDIDATES = BASE_DIR / "data" / "ophthalmology_v2_candidates.json"
DEFAULT_MANIFEST = BASE_DIR / "data" / "v2" / "branches" / "manifest.json"
DEFAULT_OUTPUT = BASE_DIR / "data" / "ophthalmology_v2_research.json"

LIST_FIELDS = ("Телефоны", "Email", "Сайт", "Instagram", "WhatsApp", "Операции", "Услуги", "Диагностика", "Лечение", "Хирургия", "Лазерные_процедуры", "Оборудование", "Источники")


def key(value):
    return re.sub(r"[^\w]", "", str(value or "").lower().replace("ё", "е"), flags=re.UNICODE)


def unique(values):
    seen, result = set(), []
    for value in values:
        marker = key(value)
        if marker and marker not in seen:
            seen.add(marker)
            result.append(value)
    return result


def merge_doctors(records, field):
    selected = {}
    for record in records:
        for doctor in record.get(field, []):
            name_key = key(doctor.get("Имя"))
            if not name_key:
                continue
            old = selected.get(name_key)
            official = doctor.get("Статус_подтверждения") == "официальный_сайт"
            old_official = old and old.get("Статус_подтверждения") == "официальный_сайт"
            score = int(bool(doctor.get("Специальность"))) + int(bool(doctor.get("Стаж")))
            old_score = int(bool(old.get("Специальность"))) + int(bool(old.get("Стаж"))) if old else -1
            if old is None or (official, score) > (old_official, old_score):
                selected[name_key] = doctor
    return list(selected.values())


def merge_boolean(records, field):
    values = [record.get("Ключевые_признаки", {}).get(field, {}) for record in records]
    for evidence in values:
        if evidence.get("Значение") is True and evidence.get("Источник"):
            return deepcopy(evidence)
    for evidence in values:
        if evidence.get("Значение") is False and evidence.get("Источник"):
            return deepcopy(evidence)
    return {"Значение": None, "Уверенность": "не найдено", "Источник": None}


def main():
    parser = argparse.ArgumentParser(description="Объединить результаты филиалов V2.")
    parser.add_argument("--candidates", type=Path, default=DEFAULT_CANDIDATES)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    candidates = json.loads(args.candidates.read_text(encoding="utf-8"))
    manifest = json.loads(args.manifest.read_text(encoding="utf-8")) if args.manifest.exists() else []
    completed = {}
    for entry in manifest:
        if entry.get("status") == "ok" and Path(BASE_DIR / entry["research_file"]).exists():
            completed.setdefault(entry["parent_index"], []).append(json.loads((BASE_DIR / entry["research_file"]).read_text(encoding="utf-8")))

    output = []
    for candidate in candidates:
        records = completed.get(candidate["Индекс"], [])
        if not records:
            continue
        result = deepcopy(records[0])
        result["Название"] = candidate["Название"]
        result["Город"] = candidate["Город"]
        result["Адрес"] = candidate["Адрес"]
        result["2GIS_ID"] = candidate["2GIS_ID"]
        result["Филиалы"] = candidate["Филиалы"]
        result["Адреса_филиалов"] = candidate["Адреса_филиалов"]
        result["Основной_адрес_метод"] = candidate["Основной_адрес_метод"]
        for field in LIST_FIELDS:
            result[field] = unique([value for record in records for value in record.get(field, [])])
        result["Врачи"] = merge_doctors(records, "Врачи")
        known = {key(item.get("Имя")) for item in result["Врачи"]}
        result["Врачи_требуют_проверки"] = [item for item in merge_doctors(records, "Врачи_требуют_проверки") if key(item.get("Имя")) not in known]
        result["Количество_врачей"] = len(result["Врачи"])
        result["Количество_врачей_требуют_проверки"] = len(result["Врачи_требуют_проверки"])
        result["Детская_офтальмология"] = any(record.get("Детская_офтальмология") for record in records)
        features = result.setdefault("Ключевые_признаки", {})
        for field in ("Лазерная_коррекция", "Катаракта", "Глаукома", "Детская_офтальмология", "Хирургия", "ОКТ"):
            features[field] = merge_boolean(records, field)
        features["Количество_врачей"] = {"Значение": len(result["Врачи"]), "Уверенность": "подтверждено" if result["Врачи"] else "не найдено", "Источники": unique([doctor.get("Источник") for doctor in result["Врачи"] if doctor.get("Источник")])}
        result.setdefault("_meta", {})["Филиалов_объединено"] = len(records)
        result["_meta"]["Режим"] = "V2: только офтальмология, данные филиалов объединены"
        output.append(result)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Собрано организаций: {len(output)}. Файл: {args.output}")


if __name__ == "__main__":
    main()
