"""Бесплатный сбор офтальмологических клиник, оптик и медцентров из OpenStreetMap (Overpass API).

Без ключей, только стандартная библиотека. Запросов к Overpass: 2 (объекты по Казахстану + населённые пункты).

    python -I -X utf8 research/osm_collect.py --existing outputs/existing_clinics.json

Результат: outputs/osm_clinics.json и outputs/osm_clinics.csv (колонки как в задании руководства).
Правила базы (AGENTS.md): Astana Vision / vision.kz исключаются; одна организация в городе = одна запись
(адреса филиалов собираются в первую); неизвестное = «Нет данных»; ничего не додумывается.
"""
import argparse
import csv
import json
import math
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kz_places import PLACES  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
MIRRORS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
UA = "ophthalmology-monitor/1.0 (research; contact via repo owner)"

EYE_NAME = "глаз|офтальм|окул|зрени|оптик|оптомет|линз|очки|eye|optic|vision|oko"
OBJECT_CLAUSES = [
    'nwr["shop"="optician"](area.kz);',
    'nwr["healthcare"="optometrist"](area.kz);',
    'nwr["healthcare:speciality"~"ophthalm|optom",i](area.kz);',
    f'nwr["amenity"~"^(clinic|doctors|hospital)$"]["name"~"{EYE_NAME}",i](area.kz);',
    f'nwr["healthcare"~"^(clinic|doctor|centre)$"]["name"~"{EYE_NAME}",i](area.kz);',
]


def query_objects() -> list:
    """Каждая клауза — отдельный лёгкий запрос; результаты объединяются по (type, id)."""
    merged = {}
    for i, clause in enumerate(OBJECT_CLAUSES, 1):
        print(f"  часть {i}/{len(OBJECT_CLAUSES)}…")
        q = f'[out:json][timeout:240];\narea["ISO3166-1"="KZ"]->.kz;\n(\n  {clause}\n);\nout center tags;'
        for e in overpass(q).get("elements", []):
            merged[(e["type"], e["id"])] = e
        time.sleep(3)
    return list(merged.values())

EXCLUDED = re.compile(r"astana\s*vision|vision\.kz", re.I)
LKZ = re.compile(r"лкз|лазерн\w*\s+коррекц|lasik|ласик|relex|рилекс|femto|смайл", re.I)
CATARACT = re.compile(r"катаракт|факоэмульс", re.I)
NIGHT = re.compile(r"ортокератолог|ночн\w*\s+линз|ortho-?k", re.I)
RADIUS_KM = {"city": 15, "town": 10, "village": 5, "hamlet": 3, "suburb": 5}


def overpass(query: str) -> dict:
    last = None
    for attempt, url in enumerate(MIRRORS * 3):
        if attempt:
            time.sleep(8 * attempt)
        try:
            req = urllib.request.Request(url, data=urllib.parse.urlencode({"data": query}).encode(), headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=300) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            last = f"{url}: HTTP {e.code} {re.sub(r'<[^>]+>|\s+', ' ', body)[:300].strip()}"
            time.sleep(3)
        except Exception as e:  # пробуем зеркало
            last = e
            time.sleep(3)
    raise SystemExit(f"Overpass недоступен: {last}")


def norm(s: str) -> str:
    return re.sub(r"[^\w]+", " ", s.lower().replace("ё", "е")).strip()


def km(a, b) -> float:
    (la1, lo1), (la2, lo2) = a, b
    p = math.pi / 180
    h = math.sin((la2 - la1) * p / 2) ** 2 + math.cos(la1 * p) * math.cos(la2 * p) * math.sin((lo2 - lo1) * p / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def place_names(tags):
    return {norm(tags.get(k, "")) for k in ("name:ru", "name", "alt_name", "old_name") if tags.get(k)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--existing")
    ap.add_argument("--out-dir", default=str(ROOT / "outputs"))
    args = ap.parse_args()

    wanted = {norm(c): (c, region) for c, region in PLACES}
    regex = "^(" + "|".join(sorted({re.escape(c) for c, _ in PLACES} | {re.escape(c.replace("ё", "е")) for c, _ in PLACES})) + ")$"
    places_q = f"""[out:json][timeout:120];
area["ISO3166-1"="KZ"]->.kz;
(
  node["place"~"^(city|town|village|hamlet|suburb)$"]["name"~"{regex}"](area.kz);
  node["place"~"^(city|town|village|hamlet|suburb)$"]["name:ru"~"{regex}"](area.kz);
);
out tags center;"""
    print("Overpass: населённые пункты…")
    pl_data = overpass(places_q)
    time.sleep(2)
    print("Overpass: клиники/оптики по Казахстану…")
    obj_elements = query_objects()

    candidates = []  # (lat, lon, place_type, canonical_city, region)
    for e in pl_data.get("elements", []):
        t = e.get("tags", {})
        hit = next((n for n in place_names(t) if n in wanted), None)
        if hit and "lat" in e:
            city, region = wanted[hit]
            candidates.append((e["lat"], e["lon"], t.get("place", "village"), city, region))
    found = {c[3] for c in candidates}
    missing = sorted({c for c, _ in PLACES} - found)

    existing = json.loads(Path(args.existing).read_text(encoding="utf-8")) if args.existing else []
    known = {(norm(c["name"]), norm(c["city"])) for c in existing}

    rows: dict[tuple, dict] = {}
    skipped = {"без названия": 0, "вне целевых НП": 0, "Astana Vision": 0}
    for e in obj_elements:
        t = e.get("tags", {})
        name = (t.get("name:ru") or t.get("name") or "").strip()
        if not name:
            skipped["без названия"] += 1
            continue
        if EXCLUDED.search(name) or EXCLUDED.search(t.get("website", "")):
            skipped["Astana Vision"] += 1
            continue
        lat = e.get("lat") or e.get("center", {}).get("lat")
        lon = e.get("lon") or e.get("center", {}).get("lon")
        if lat is None:
            continue
        # Город: явный addr:city из целевого списка, иначе ближайший целевой НП в пределах радиуса
        city = region = None
        addr_city = norm(t.get("addr:city", ""))
        if addr_city in wanted:
            city, region = wanted[addr_city]
        else:
            best = min(
                ((km((lat, lon), (c[0], c[1])), c) for c in candidates if km((lat, lon), (c[0], c[1])) <= RADIUS_KM.get(c[2], 5)),
                default=None, key=lambda x: x[0],
            )
            if best:
                city, region = best[1][3], best[1][4]
        if not city:
            skipped["вне целевых НП"] += 1
            continue

        street = " ".join(x for x in (t.get("addr:street", ""), t.get("addr:housenumber", "")) if x).strip()
        address = ", ".join(x for x in (street, t.get("addr:city", "")) if x) or "Нет данных"
        phones = sorted({p.strip() for k in ("phone", "contact:phone", "mobile", "contact:mobile") for p in re.split(r"[;,]", t.get(k, "")) if p.strip()})
        ig = t.get("contact:instagram") or t.get("instagram") or ""
        if ig and not ig.startswith("http"):
            ig = f"https://instagram.com/{ig.strip('@/ ')}"
        text = " ".join([name, t.get("description", ""), t.get("healthcare:speciality", ""), t.get("service", "")])
        if t.get("shop") == "optician" or t.get("healthcare") == "optometrist":
            kind = "Оптика"
        elif re.search(r"офтальм|глазн|центр зрения|eye", name, re.I) or "ophthalm" in t.get("healthcare:speciality", ""):
            kind = "Клиника"
        else:
            kind = "Медцентр"
        osm = f"https://www.openstreetmap.org/{e['type']}/{e['id']}"
        row = rows.get((norm(name), norm(city)))
        if row:  # филиал: сохраняем адрес и происхождение
            if address != "Нет данных" and address not in row["Адрес"]:
                row["Адрес"] = address if row["Адрес"] == "Нет данных" else f"{row['Адрес']}; {address}"
            row["Контакты / Телефон"] = "; ".join(sorted({p for p in row["Контакты / Телефон"].split("; ") if p != "Нет данных"} | set(phones))) or "Нет данных"
            row["Источник (OSM)"] += f" {osm}"
            continue
        rows[(norm(name), norm(city))] = {
            "Регион / Область": region,
            "Город / Населенный пункт": city,
            "Название клиники / оптики": name,
            "Тип учреждения": kind,
            "Адрес": address,
            "Контакты / Телефон": "; ".join(phones) or "Нет данных",
            "Ночные линзы": "Да" if NIGHT.search(text) else "Нет данных",
            "ЛКЗ": "Да" if LKZ.search(text) else "Нет данных",
            "Катаракта": "Да" if CATARACT.search(text) else "Нет данных",
            "Ссылка Instagram": ig,
            "Ссылка 2GIS": "",
            "Источник (OSM)": osm,
            "Сайт": t.get("website") or t.get("contact:website") or "",
            "Статус": "в базе" if (norm(name), norm(city)) in known else "новая",
        }

    out = sorted(rows.values(), key=lambda r: (r["Регион / Область"], r["Город / Населенный пункт"], r["Название клиники / оптики"]))
    d = Path(args.out_dir)
    d.mkdir(parents=True, exist_ok=True)
    (d / "osm_clinics.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    with open(d / "osm_clinics.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()) if out else [])
        w.writeheader()
        w.writerows(out)

    new = [r for r in out if r["Статус"] == "новая"]
    print(f"Объектов OSM: {len(obj_elements)}; целевых НП найдено в OSM: {len(found)} из {len({c for c, _ in PLACES})}")
    print(f"Пропущено: {skipped}")
    print(f"Итого записей в целевых НП: {len(out)}, из них новых (нет в базе): {len(new)}")
    by = {}
    for r in new:
        by.setdefault(r["Регион / Область"], set()).add(r["Город / Населенный пункт"])
    for region, cities in by.items():
        print(f"  {region}: {', '.join(sorted(cities))}")
    print(f"НП без точки в OSM (не искались): {', '.join(missing) or '—'}")


if __name__ == "__main__":
    main()
