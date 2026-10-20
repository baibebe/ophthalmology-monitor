"""Добор 2GIS: вторая страница выдачи по запросам, где первая страница была полной (10 из 10).

    python -X utf8 research/gap_page2.py --max-requests 120   ->  дописывает новые организации в outputs/gap_scan.csv

Жёсткий лимит запросов (месячный лимит API ограничен). Приоритет — крупные пункты и профильные запросы.
"""
import argparse
import csv
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "research"))
import gap_scan as g  # noqa: E402
from kz_places import PLACES  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--max-requests", type=int, default=120)
args = ap.parse_args()

region_of = {c: r for c, r in PLACES}
log = (ROOT / "outputs/gap_scan.log").read_text(encoding="utf-8")
full = re.findall(r"«(.+?) ([^ »]+(?: [^ »]+)?)»: 10 шт\.", log)  # (запрос, город) — город может быть из двух слов
pairs = []
for line in re.findall(r"«([^»]+)»: 10 шт\.", log):
    for city in region_of:
        if line.endswith(" " + city):
            pairs.append((line[: -len(city) - 1], city))
            break
rows0 = list(csv.DictReader(open(ROOT / "outputs/gap_scan.csv", encoding="utf-8-sig")))
found_by_city = Counter(r["Город / Населенный пункт"] for r in rows0)
PRIORITY = {"офтальмолог": 0, "оптика": 1, "глазная клиника": 2, "лазерная коррекция зрения": 3, "медицинский центр": 4, "больница": 5}
pairs = [p for p in pairs if found_by_city[p[1]] > 0]  # только пункты, где реально что-то нашлось
pairs.sort(key=lambda p: (-found_by_city[p[1]], PRIORITY.get(p[0], 9)))
pairs = pairs[: args.max_requests]
print(f"запросов к 2-й странице: {len(pairs)}", flush=True)

sheet = json.loads((ROOT / "outputs/sheet_dump.json").read_text(encoding="utf-8"))
known_names = {(g.norm(r["Клиника"]), g.norm(r["Город"])) for r in sheet} | {(g.norm(r["Название клиники / оптики"]), g.norm(r["Город / Населенный пункт"])) for r in rows0}
known_ids = {i for r in sheet for i in re.findall(r"/firm/(\d+)", r.get("2GIS", ""))} | {i for r in rows0 for i in re.findall(r"/firm/(\d+)", r["Ссылка 2GIS"])}
cands = json.loads((ROOT / "data/ophthalmology_v2_candidates.json").read_text(encoding="utf-8"))
known_ids |= {str(i) for c in cands for i in (c.get("2GIS_ID_филиалов") or [])}

key = g.load_key()
new = {}
used = 0
for q, city in pairs:
    used += 1
    time.sleep(0.15)
    try:
        data = g.fetch(key, f"{q} {city}", page=2)
    except Exception as e:
        print("ошибка", q, city, e)
        continue
    if data.get("meta", {}).get("code") != 200:
        continue
    for it in data.get("result", {}).get("items", []):
        name = (it.get("name") or "").strip()
        rubrics = ", ".join(r.get("name", "") for r in it.get("rubrics", []))
        full_addr = it.get("full_address_name") or it.get("address_name") or ""
        adm = " ".join(a.get("name", "") for a in it.get("adm_div", []) if a.get("type") in ("city", "settlement", "district_area"))
        if g.EXCLUDED.search(f"{name} {full_addr}") or not g.EYE.search(f"{name} {rubrics}"):
            continue
        if g.norm(city) not in g.norm(f"{full_addr} {adm}"):
            continue
        fid = re.sub(r"_.*", "", str(it.get("id", "")))
        k = (g.norm(name), g.norm(city))
        if fid in known_ids or k in known_names or k in new:
            continue
        new[k] = {
            "Регион / Область": region_of[city], "Город / Населенный пункт": city, "Название клиники / оптики": name,
            "Тип учреждения": g.kind(rubrics, name), "Адрес": full_addr, "Контакты / Телефон": "Нет данных",
            "Ночные линзы": "Нет данных", "ЛКЗ": g.status(g.LKZ, f"{name} {rubrics}"), "Катаракта": g.status(g.CATARACT, f"{name} {rubrics}"),
            "Ссылка Instagram": "", "Ссылка 2GIS": f"https://2gis.kz/firm/{fid}", "Сайт": "", "Email": "", "WhatsApp": "",
            "Рубрики 2GIS": rubrics, "Дубль базы": "",
        }
print(f"потрачено запросов: {used}; новых организаций: {len(new)}")
if new:
    with open(ROOT / "outputs/gap_scan.csv", "a", encoding="utf-8-sig", newline="") as f:
        csv.DictWriter(f, fieldnames=list(rows0[0].keys())).writerows(new.values())
