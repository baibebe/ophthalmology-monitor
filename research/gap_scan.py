"""Пилотный добор клиник в малых городах через 2GIS Catalog API.

Только стандартная библиотека. Ключ DGIS_API_KEY берётся из .env или окружения и не печатается.
Жёсткий лимит запросов (--max-requests), страница 1 по каждому запросу.

    python -X utf8 research/gap_scan.py --existing outputs/existing_clinics.json \
        --cities "Экибастуз|Павлодарская область" "Аксу|Павлодарская область" --max-requests 20

Правила (AGENTS.md): одна организация в одном городе = одна запись (филиалы собираются в первую,
адреса сохраняются); Astana Vision / vision.kz исключаются; существующие записи не дублируются
(сопоставление по 2GIS ID и по имени+городу). Неизвестное = «Нет данных», ничего не додумывается.
"""
import argparse
import csv
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = "https://catalog.api.2gis.com/3.0/items"
QUERIES = ["офтальмолог", "глазная клиника", "оптика", "лазерная коррекция зрения", "медицинский центр", "больница"]
FIELDS = "items.contact_groups,items.rubrics,items.full_address_name,items.address_name,items.adm_div,items.org,items.name_ex"
EXCLUDED = re.compile(r"astana\s*vision|vision\.kz", re.I)
EYE = re.compile(r"офтальм|окулист|глаз|зрени|оптик|оптометр|линз|очк", re.I)
LKZ = re.compile(r"лкз|лазерн\w*\s+коррекц|lasik|ласик|relex|рилекс|femto|смайл", re.I)
CATARACT = re.compile(r"катаракт|факоэмульс", re.I)
NIGHT = re.compile(r"ортокератолог|ночн\w*\s+линз|ortho-?k", re.I)


def load_key() -> str:
    key = os.environ.get("DGIS_API_KEY", "")
    env = ROOT / ".env"
    if not key and env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith("DGIS_API_KEY="):
                key = line.split("=", 1)[1].strip().strip("'\"")
    if not key:
        sys.exit("DGIS_API_KEY не найден в .env / окружении")
    return key


def norm(s: str) -> str:
    return re.sub(r"[^\w]+", " ", s.lower().replace("ё", "е")).strip()


def fetch(key: str, q: str, page: int = 1) -> dict:
    params = {"q": q, "key": key, "page_size": 10, "page": page, "fields": FIELDS, "locale": "ru_KZ"}
    with urllib.request.urlopen(f"{API}?{urllib.parse.urlencode(params)}", timeout=25) as r:
        return json.loads(r.read().decode("utf-8"))


def contacts(item: dict):
    phones, instagram, extra = [], "", {"website": "", "email": "", "whatsapp": "", "telegram": ""}
    for g in item.get("contact_groups", []):
        for c in g.get("contacts", []):
            t, v = c.get("type"), (c.get("value") or c.get("text") or "").strip()
            if t == "phone" and v:
                phones.append(v)
            elif t == "instagram" and v and not instagram:
                instagram = v if v.startswith("http") else f"https://instagram.com/{v.strip('@/')}"
            elif t in extra and v and not extra[t]:
                extra[t] = v
    return sorted(set(phones)), instagram, extra


def kind(rubrics: str, name: str) -> str:
    text = f"{rubrics} {name}".lower()
    if "оптик" in text and not re.search(r"офтальм|клиник|центр зрения", text):
        return "Оптика"
    if re.search(r"офтальм|глазн\w+ клиник|центр зрения", text):
        return "Клиника"
    return "Медцентр"


def status(rx: re.Pattern, text: str) -> str:
    return "Да" if rx.search(text) else "Нет данных"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cities", nargs="+", required=True, help='"Город|Область"')
    ap.add_argument("--existing", help="JSON со списком клиник текущей базы")
    ap.add_argument("--max-requests", type=int, default=20)
    ap.add_argument("--out", default=str(ROOT / "outputs" / "gap_scan.csv"))
    ap.add_argument("--probe", action="store_true", help="1 запрос, показать структуру ответа без ключа")
    args = ap.parse_args()

    key = load_key()
    existing = json.loads(Path(args.existing).read_text(encoding="utf-8")) if args.existing else []
    known_names = {(norm(c["name"]), norm(c["city"])) for c in existing}
    known_ids = {i for c in existing for i in re.findall(r"/firm/(\d+)", c.get("gis", ""))}

    requests_left = 1 if args.probe else args.max_requests
    used = 0
    rows: dict[tuple, dict] = {}
    log = []

    for spec in args.cities:
        city, region = (spec.split("|") + [""])[:2]
        for q in QUERIES:
            if used >= requests_left:
                log.append(f"ЛИМИТ {requests_left} запросов достигнут на «{q} {city}»")
                break
            used += 1
            time.sleep(0.15)
            try:
                data = fetch(key, f"{q} {city}")
            except Exception as e:  # сетевые/HTTP ошибки не прерывают сбор
                log.append(f"ОШИБКА «{q} {city}»: {e}")
                continue
            meta = data.get("meta", {})
            if meta.get("code") != 200:
                log.append(f"API «{q} {city}»: {meta.get('error', meta)}")
                continue
            items = data.get("result", {}).get("items", [])
            if args.probe:
                print(json.dumps(items[:2], ensure_ascii=False, indent=1)[:3500])
            log.append(f"«{q} {city}»: {len(items)} шт." + (" (возможно, есть ещё)" if len(items) >= 10 else ""))
            for it in items:
                name = (it.get("name") or "").strip()
                rubrics = ", ".join(r.get("name", "") for r in it.get("rubrics", []))
                addr_city = " ".join(a.get("name", "") for a in it.get("adm_div", []) if a.get("type") in ("city", "settlement", "district_area"))
                full = it.get("full_address_name") or it.get("address_name") or ""
                if EXCLUDED.search(f"{name} {full}") or not EYE.search(f"{name} {rubrics}"):
                    continue
                # Принадлежность городу: название города должно быть в адресе или adm_div
                if norm(city) not in norm(f"{full} {addr_city}"):
                    continue
                fid = re.sub(r"_.*", "", str(it.get("id", "")))
                if fid in known_ids:
                    continue
                phones, instagram, extra = contacts(it)
                text = f"{name} {rubrics}"
                key_ = (norm(name), norm(city))
                row = rows.get(key_)
                if row:  # филиал той же организации в городе: добавляем адрес и телефоны в первую запись
                    if full and full not in row["Адрес"]:
                        row["Адрес"] += f"; {full}"
                    merged = {p for p in row["Контакты / Телефон"].split("; ") if p and p != "Нет данных"} | set(phones)
                    row["Контакты / Телефон"] = "; ".join(sorted(merged)) or "Нет данных"
                    continue
                rows[key_] = {
                    "Регион / Область": region,
                    "Город / Населенный пункт": city,
                    "Название клиники / оптики": name,
                    "Тип учреждения": kind(rubrics, name),
                    "Адрес": full,
                    "Контакты / Телефон": "; ".join(phones) or "Нет данных",
                    "Ночные линзы": status(NIGHT, text),
                    "ЛКЗ": status(LKZ, text),
                    "Катаракта": status(CATARACT, text),
                    "Ссылка Instagram": instagram,
                    "Ссылка 2GIS": f"https://2gis.kz/firm/{fid}" if fid else "",
                    "Сайт": extra["website"],
                    "Email": extra["email"],
                    "WhatsApp": extra["whatsapp"],
                    "Рубрики 2GIS": rubrics,
                    "Дубль базы": "да" if key_ in known_names else "",
                }
        else:
            continue
        break

    # Контакты как строка для CSV
    out = list(rows.values())
    for r in out:
        r["Контакты / Телефон"] = r["Контакты / Телефон"] or "Нет данных"
    new = [r for r in out if not r["Дубль базы"]]
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    if out and not args.probe:
        with open(args.out, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
            w.writeheader()
            w.writerows(new)
    print(f"Запросов потрачено: {used} из {requests_left}")
    print("\n".join(log))
    print(f"Найдено организаций: {len(out)}, новых (нет в базе): {len(new)}")
    if out and not args.probe:
        print(f"CSV: {args.out}")


if __name__ == "__main__":
    main()
