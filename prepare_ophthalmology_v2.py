"""Prepare the second-generation ophthalmology research queue.

The old ``filter_eye_clinics.py`` intentionally kept only businesses whose
*name* contained eye-related words.  That loses general hospitals and
polyclinics which nevertheless have an ophthalmology department.  This script
starts from the full 2GIS ophthalmologist-search export and builds a queue for
research without discarding those institutions.

It never overwrites the first 112-clinic experiment.
"""

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
DEFAULT_INPUT = BASE_DIR / "data" / "raw_clinics.json"
DEFAULT_OUTPUT = BASE_DIR / "data" / "ophthalmology_v2_candidates.json"
DEFAULT_BRANCH_OUTPUT = BASE_DIR / "data" / "ophthalmology_v2_branches.json"

# This project must never research, cite, or retain Astana Vision data.
EXCLUDED_ORGANISATION_MARKERS = ("astana vision",)


def clean(value):
    return re.sub(r"\s+", " ", str(value or "").strip())


def normalise_name(name):
    """Normalise a 2GIS business name while retaining the organisation name.

    2GIS commonly appends a rubric after a comma (for example
    ``Lucem medical clinic, многопрофильная медицинская клиника``).  The
    rubric is not part of the organisation name and made branch matching fail.
    """
    value = clean(name).lower().replace("ё", "е")
    value = re.sub(r"\s*,\s*(?:многопрофильн\w*|медицинск\w*|поликлиник\w*|клиник\w*|оптик\w*|салон\w*).*$", "", value)
    value = re.sub(r"\b(филиал|отделени\w*|кабинет)\b.*$", "", value)
    value = re.sub(r"[^\w\s№]", " ", value, flags=re.UNICODE)
    return clean(value)


def make_branch(item):
    city = clean(item.get("Город") or item.get("city_name")) or "Неизвестно"
    name = clean(item.get("name") or item.get("Название"))
    return {
        "Название": name,
        "Город": city,
        "Адрес": clean(item.get("address_name")),
        "2GIS_ID": clean(item.get("id") or item.get("2GIS_ID")),
        "ORG_ID": clean(item.get("org_id") or item.get("orgId")),
        "Тип_2GIS": clean(item.get("type")),
        "Источник_поиска": clean(item.get("Источник_поиска")),
        "Режим_извлечения": "только офтальмология",
    }


def primary_branch(branches):
    """Pick a deterministic provisional head address.

    Raw 2GIS export has no coordinates, therefore a genuine distance-to-centre
    comparison cannot be made without spending additional 2GIS/geocoding API
    calls.  We do not pretend otherwise: the chosen address is labelled as a
    provisional head address and every original branch remains in the record.
    A later coordinate enrichment can replace this choice safely.
    """
    return sorted(
        branches,
        key=lambda item: (
            not bool(item.get("Адрес")),
            item.get("Адрес", "").lower(),
            item.get("2GIS_ID", ""),
        ),
    )[0]


def unique(items):
    seen = set()
    result = []
    for item in items:
        key = clean(item).lower()
        if key and key not in seen:
            seen.add(key)
            result.append(item)
    return result


def build_queue(raw_items):
    # Same stable 2GIS id can occur in several source-query result sets.
    by_id = {}
    for item in raw_items:
        # Search responses can also contain a city or a street suggestion.
        # They are not healthcare institutions and must never enter the queue.
        if clean(item.get("type")) != "branch":
            continue
        branch = make_branch(item)
        if not branch["Название"]:
            continue
        if any(marker in branch["Название"].casefold() for marker in EXCLUDED_ORGANISATION_MARKERS):
            continue
        stable_id = branch["2GIS_ID"]
        if stable_id:
            existing = by_id.get(stable_id)
            if existing:
                existing["Источник_поиска"] = "; ".join(unique([
                    *existing["Источник_поиска"].split("; "),
                    branch["Источник_поиска"],
                ]))
                continue
            by_id[stable_id] = branch
        else:
            by_id[f"no-id:{branch['Город']}:{branch['Название']}:{branch['Адрес']}"] = branch

    groups = defaultdict(list)
    for branch in by_id.values():
        # City + organisation name: branches in different cities are never merged.
        groups[(branch["Город"].lower(), normalise_name(branch["Название"]))].append(branch)

    candidates = []
    all_branches = []
    for index, (_, branches) in enumerate(sorted(groups.items()), 0):
        branches = sorted(branches, key=lambda item: (item["Адрес"].lower(), item["2GIS_ID"]))
        main = primary_branch(branches)
        candidate = {
            "Индекс": index,
            "Название": main["Название"],
            "Город": main["Город"],
            "Адрес": main["Адрес"],
            "2GIS_ID": main["2GIS_ID"],
            "ORG_ID": main["ORG_ID"],
            "Тип_учреждения": "не классифицировано — требуется подтверждение офтальмологии источниками",
            "Офтальмология_требует_подтверждения": True,
            "Режим_извлечения": "только офтальмология",
            "Основной_адрес_метод": "временный: координаты отсутствуют в исходном 2GIS JSON",
            "Филиалы": branches,
            "2GIS_ID_филиалов": [item["2GIS_ID"] for item in branches if item["2GIS_ID"]],
            "Адреса_филиалов": [item["Адрес"] for item in branches if item["Адрес"]],
            "Источник_поиска": unique([item["Источник_поиска"] for item in branches]),
        }
        candidates.append(candidate)
        for branch in branches:
            all_branches.append({"Индекс_основной_записи": index, **branch})
    return candidates, all_branches


def main():
    parser = argparse.ArgumentParser(description="Собрать очередь V2 для исследования офтальмологии.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--branches-output", type=Path, default=DEFAULT_BRANCH_OUTPUT)
    args = parser.parse_args()

    with args.input.open(encoding="utf-8") as file:
        raw_items = json.load(file)
    if not isinstance(raw_items, list):
        raise ValueError("Исходный JSON должен содержать список записей 2GIS.")

    candidates, branches = build_queue(raw_items)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as file:
        json.dump(candidates, file, ensure_ascii=False, indent=2)
    with args.branches_output.open("w", encoding="utf-8") as file:
        json.dump(branches, file, ensure_ascii=False, indent=2)

    merged = len(branches) - len(candidates)
    print("=" * 72)
    print("ОЧЕРЕДЬ ОФТАЛЬМОЛОГИИ V2 СОЗДАНА")
    print("=" * 72)
    print(f"Исходных уникальных точек 2GIS: {len(branches)}")
    print(f"Основных записей для исследования: {len(candidates)}")
    print(f"Филиалов объединено в записи: {merged}")
    print(f"Очередь: {args.output}")
    print(f"Реестр филиалов: {args.branches_output}")


if __name__ == "__main__":
    main()
