"""Ручная проверка результатов okl_discover (10.11.2026) -> outputs/okl_discover/final.json для webapp/scripts/sheet-okl-enrich.mjs.

    python -X utf8 research/okl_curate.py

Каждое решение ниже принято по цитате и источнику из outputs/okl_discover/review.csv / new_orgs.csv.
"""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs" / "okl_discover"

TO_CHECK = {"659": "сайт Uniserv, связь только по телефону", "111": "страница eyeinst.kz — другая организация",
            "312": "цитата об обучении поставщика, не об услуге", "483": "общая статья, не пост организации",
            "798": "только рубрика Zoon «Ночные линзы»", "805": "только рубрика Zoon «Ночные линзы»"}
TO_YES = {"221", "254", "240", "636", "74", "620", "102", "419", "73"}
DROP = {"381"}  # пост с упоминанием Astana Vision
BAD_DETAILS = {"517", "557"}  # очковые линзы вместо брендов ОКЛ; «15–20 минут» — срок изготовления очков
EXTRA_SET = {"74": {"Цена ночных линз": "Ортокератология (ночные линзы) от 180 000 ₸/год"}}

# Новые организации: (имя в new_orgs.csv, город) -> строка таблицы. sure=True -> «Да», иначе «ПРОВЕРИТЬ».
NEW = [
    ("Центр контроля миопии «Ozat clinic»", "Алматы", dict(name="Ozat Clinic, центр контроля миопии", type="Глазная клиника", sure=True)),
    ("Клиника \"OKulist\"", "Алматы", dict(name="OKulist Clinic, офтальмологическая клиника", type="Глазная клиника", sure=True)),
    ("new_eye_kz", "Алматы", dict(name="New Eye, офтальмология и производство ночных линз", type="Глазная клиника", sure=True)),
    ("dr.askarovna.a", "Алматы", dict(name="Врач-офтальмолог @dr.askarovna.a", type="Частный врач", sure=True)),
    ("ok_lens.kz", "Алматы", dict(name="ok_lens.kz", type="Оптика", sure=False)),
    ("Клиника Института Миопии", "Алматы", dict(name="Клиника Института Миопии", type="Глазная клиника", sure=False)),
    ("Мекенбаева Мария Бахитжановна", "Алматы", dict(name="Врач-офтальмолог Мекенбаева М.Б.", type="Частный врач", sure=False)),
    ("Центр охраны зрения #1", "Алматы", dict(name="Центр охраны зрения #1 (optica_city)", type="Оптика", address="ул. Тимирязева, 61, угол Манаса", sure=False)),
    ("Dega Optical", "Алматы", dict(name="Dega Optical, салон оптики", type="Оптика", address="ул. Абылайхана, 60", sure=False)),
    ("Dega Optical", "Астана", dict(name="Dega Optical, салон оптики", type="Оптика", address="ул. Иманова, 9; ул. Бейбитшилик, 23", sure=False)),
    ("Ai Medicus", "Астана", dict(name="Ай-медикус, филиал", type="Медицинский центр", sure=False)),
    ("ortolinza", "Астана", dict(name="Ortolinza, ночные линзы", type="Оптика", sure=True)),
    ("Точная оптика", "Астана", dict(name="Точная оптика", type="Оптика", address="пр. Тұран, 34А", sure=True)),
    ("Диана Шурбаева", "Астана", dict(name="Врач-офтальмолог Шурбаева Диана", type="Частный врач", sure=True)),
    ("Омарова Сара Туспековна", "Астана", dict(name="Врач-офтальмолог Омарова С.Т.", type="Частный врач", sure=False)),
    ("Центр Зрения Астана", "Астана", dict(name="Центр Зрения Астана", type="Глазная клиника", address="ул. Акмешит, 11 (ЖК АСИ 23/33)", sure=True)),
    ("VISUSA", "Атырау", dict(name="VISUSA, глазная клиника", type="Глазная клиника", sure=True)),
    ("INTERTEACH", "Есик", dict(name="Interteach, клиника", type="Медицинский центр", sure=False)),
    ("Сеть салонов оптики \"El Optica\"", "Костанай", dict(name="El Optica, салон оптики", type="Оптика", sure=True)),
    ("Зрение", "Павлодар", dict(name="Зрение, оптика", type="Оптика", sure=False)),
    ("vrvisionclinic", "Уральск", dict(name="VR Vision Clinic", type="Глазная клиника", sure=True)),
    ("Медтехника", "Усть-Каменогорск", dict(name="Медтехника, оптика", type="Оптика", sure=False)),
    ("Махаррамов Азиз Адилович", "Шымкент", dict(name="Врач-офтальмолог Махаррамов А.А.", type="Частный врач", sure=True)),
    ("medilens.optic", "Аксу", dict(name="Medilens, оптика", type="Оптика", region="Туркестанская область", address="с. Аксу, Сайрамский район", sure=False)),
    ("Көз клиника “CRYSTAL VISION”", "Туркестан", dict(name="Crystal Vision, глазная клиника", type="Глазная клиника", sure=False)),
    ("Дом оптики", "Актау", dict(name="Дом оптики", type="Оптика", sure=False)),
]


def main():
    decisions = json.loads((OUT / "decisions.json").read_text(encoding="utf-8"))
    final = []
    for d in decisions:
        if d["idx"] in DROP:
            continue
        d = {k: v for k, v in d.items() if k != "evidence"}
        if d["idx"] in TO_CHECK:
            d["action"], d["set"] = "check", {}
        if d["idx"] in TO_YES:
            d["action"] = "yes"
        d["set"] = {} if d["idx"] in BAD_DETAILS else {**d["set"], **EXTRA_SET.get(d["idx"], {})}
        final.append(d)
    rows = {(r["org"], r["city"]): r for r in csv.DictReader(open(OUT / "new_orgs.csv", encoding="utf-8-sig"))}
    for org, city, spec in NEW:
        r = rows.get((org, city))
        if not r:
            raise SystemExit(f"Нет в new_orgs.csv: {org} / {city}")
        final.append({"action": "new", "city": city, "name": spec["name"], "type": spec["type"], "sure": spec["sure"], "region": spec.get("region", ""),
                      "address": spec.get("address") or r["address"], "phones": r["phones"], "instagram": r["instagram"],
                      "sources": r["sources"].split()[:3], "quote": r["quote"]})
    (OUT / "final.json").write_text(json.dumps(final, ensure_ascii=False, indent=1), encoding="utf-8")
    c = lambda a: sum(1 for x in final if x["action"] == a)
    print(f"Существующие: «Да» {c('yes')}, «ПРОВЕРИТЬ» {c('check')}; новые строки: {c('new')} "
          f"(из них «Да» {sum(1 for x in final if x['action'] == 'new' and x['sure'])})")


if __name__ == "__main__":
    main()
