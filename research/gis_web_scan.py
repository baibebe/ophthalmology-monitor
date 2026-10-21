"""Поиск организаций в 2GIS через публичные страницы (БЕЗ API и его лимита) для пунктов, где в таблице ещё нет записей.

    python -X utf8 research/gis_web_scan.py --max-places 0     # все пункты без записей
    python -X utf8 research/gis_web_scan.py --all              # все 144 пункта (добор)

Для пункта подбирается alias города 2GIS (по транслиту + сверка заголовка страницы), затем читаются страницы
https://2gis.kz/<alias>/search/<запрос> (данные в SSR). Результат дописывается в outputs/discovered_orgs_clean.json
(цели для enrich_new.py --build). Правила (AGENTS.md): Astana Vision/vision.kz исключаются; организация должна быть
именно в этом пункте (adm_div); дубли с таблицей отбрасываются по ID 2GIS и по названию+городу.
"""
import argparse
import difflib
import json
import re
import sys
import time
import urllib.parse
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "research"))
sys.path.insert(0, str(ROOT))
from enrich_new import EXCLUDED, norm, translit  # noqa: E402
from kz_places import PLACES  # noqa: E402

OUT = ROOT / "outputs"
UA = {"User-Agent": "Mozilla/5.0 (compatible; ophthalmology-monitor research)"}
QUERIES = ["офтальмолог", "оптика", "глазная клиника", "лазерная коррекция зрения", "медицинский центр", "диагностический центр"]
# Учреждения, где офтальмолог предусмотрен по профилю (по нескольку страниц выдачи)
HOSPITAL_QUERIES = ["поликлиника", "городская поликлиника", "районная поликлиника", "больница", "центральная районная больница",
                    "областная больница", "городская больница", "детская поликлиника", "консультативно-диагностический центр"]
EYE = re.compile(r"офтальм|окулист|глаз|зрени|оптик|оптометр|линз|очк|окул", re.I)
RUBRIC_EYE = re.compile(r"офтальм|окулист|оптик|линз|очк|зрени", re.I)
HOSPITAL = re.compile(r"больниц|поликлиник|медицинск|медцентр|диагностическ", re.I)
dec = json.JSONDecoder()
REGION_SLUG = {
    "Акмолинская область": "kokshetau", "Актюбинская область": "aktobe", "Алматинская область": "almaty", "Атырауская область": "atyrau",
    "Восточно-Казахстанская область": "ustkam", "Жамбылская область": "taraz", "Западно-Казахстанская область": "uralsk",
    "Карагандинская область": "karaganda", "Костанайская область": "kostanay", "Кызылординская область": "kyzylorda",
    "Мангистауская область": "aktau", "Павлодарская область": "pavlodar", "Северо-Казахстанская область": "petropavlovsk",
    "Туркестанская область": "turkestan",
}
SYNONYMS = {"Капчагай": ["Конаев", "Қонаев"], "Темирлан": ["Темірлан"], "Жибек": ["Жибек жолы"]}


def get(url):
    for _ in range(3):
        try:
            r = requests.get(url, headers=UA, timeout=40)
            return r
        except Exception:
            time.sleep(3)
    return None


def aliases():
    t = get("https://2gis.kz/").text
    return sorted(set(re.findall(r'"(?:alias|city_alias|slug|code)":"([a-z][a-z0-9\-_]{2,30})"', t)))


_VAR = [("zh", "j"), ("y", "i"), ("kh", "h"), ("ts", "c"), ("shch", "sch")]


def variants(place):
    """Варианты латинского alias города в 2GIS (транслит неоднозначен: zh/j, окончание ay/ai, kh/h ...)."""
    base = translit(place)
    outs = [base]
    for old, new in _VAR:
        outs += [v.replace(old, new) for v in outs if old in v]
    base2 = [v for v in outs]
    outs += [re.sub(r"ay$", "ai", v) for v in base2] + [re.sub(r"y$", "i", v) for v in base2] + [re.sub(r"iy$", "i", v) for v in base2]
    res = []
    for v in outs:
        for w in (v, v.replace("yu", "u"), v.replace("ya", "a")):
            if w not in res:
                res.append(w)
    return res[:14]


def title_of(html):
    m = re.findall(r"<title>([^<]+)", html)
    return m[0] if m else ""


def find_alias(place, pool):
    stem = norm(place)[: max(4, len(norm(place)) - 1)]
    tries = [al for al in variants(place) if al in pool] + [al for al in variants(place) if al not in pool]
    for al in tries:
        r = get(f"https://2gis.kz/{al}/search/{urllib.parse.quote('оптика')}")
        if r is not None and r.status_code == 200 and re.search(r"" + re.escape(stem), norm(title_of(r.text))):
            return al
    return None


def parse(html):
    out = {}
    for m in re.finditer(r'"(70000001\d{8,9})":\{"data":', html):
        try:
            obj, _ = dec.raw_decode(html[m.end(): m.end() + 200000])
        except Exception:
            continue
        if isinstance(obj, dict) and obj.get("name"):
            out[m.group(1)] = obj
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--max-places", type=int, default=0)
    a = ap.parse_args()

    sheet = json.loads((OUT / "sheet_dump.json").read_text(encoding="utf-8"))
    have_city = {norm(r["Город"]) for r in sheet}
    places = [(c, r) for c, r in PLACES if a.all or norm(c) not in have_city]
    if a.max_places:
        places = places[: a.max_places]
    known_names = {(norm(r["Клиника"]), norm(r["Город"])) for r in sheet}
    known_ids = {i for r in sheet for i in re.findall(r"/firm/(\d+)", r.get("2GIS", ""))}
    dst = OUT / "discovered_orgs_clean.json"
    result = json.loads(dst.read_text(encoding="utf-8")) if dst.exists() else []
    for o in result:
        known_names.add((norm(o["name"]), norm(o["city"])))
        known_ids |= set(re.findall(r"/firm/(\d+)", o.get("gis", "")))

    print(f"пунктов: {len(places)}", flush=True)
    added = empty = 0
    for n, (place, region) in enumerate(places, 1):
        al = REGION_SLUG.get(region)
        stems = [norm(x)[: max(4, len(norm(x)) - 1)] for x in [place, *SYNONYMS.get(place, [])]]
        found = {}
        jobs = [(q, 1) for q in QUERIES] + [(q, pg) for q in HOSPITAL_QUERIES for pg in (1, 2)]
        for q, pg in jobs:
            url = f"https://2gis.kz/{al}/search/{urllib.parse.quote(q + ' ' + place)}" + (f"/page/{pg}" if pg > 1 else "")
            r = get(url)
            if r is None:
                continue
            found.update(parse(r.text))
            time.sleep(0.4)
        keep = 0
        for fid, d in found.items():
            name = d["name"].strip()
            rub = ", ".join(x.get("name", "") for x in d.get("rubrics", []))
            cities = [norm(x.get("name", "")) for x in d.get("adm_div", []) if x.get("type") in ("city", "settlement", "district_area")]
            if not any(c.startswith(st) for c in cities for st in stems):
                continue
            if EXCLUDED.search(name + d.get("address_name", "")):
                continue
            # В малых пунктах офтальмолог обычно работает в районной больнице/поликлинике: берём и такие учреждения
            # (офтальмология подтверждается/опровергается на этапе enrich_new.py, в комментарий пишется статус)
            eye = RUBRIC_EYE.search(rub) or EYE.search(name) or re.search(r"больниц|поликлиник|врачебн|амбулатор|медицинск|медцентр|диагностическ", name + " " + rub, re.I)
            if not eye or re.search(r"лаборатор|кдл|пункт|амбулатор|терапевтическ|стоматолог|скорая|аптек|реабилитац|отделени|морг|санитар", name, re.I):
                continue
            k = (norm(name), norm(place))
            if fid in known_ids or k in known_names:
                continue
            known_ids.add(fid)
            known_names.add(k)
            typ = "Оптика" if re.search(r"оптик|очк|линз", name + rub, re.I) and not re.search(r"офтальм|клиник", name, re.I) else                   "Клиника" if re.search(r"глаз|офтальм|окул", name, re.I) else "Больница" if re.search(r"больниц", name, re.I) else                   "Поликлиника" if re.search(r"поликлиник", name, re.I) else "Медцентр"
            result.append({"name": name, "city": place, "region": region, "type": typ, "address": d.get("address_name") or "Нет данных",
                           "presumed": not (RUBRIC_EYE.search(rub) or EYE.search(name)), "phones": "", "gis": f"https://2gis.kz/{d.get('city_alias') or al}/firm/{fid}", "in_sheet": False, "sheet_index": "", "rubrics": rub})
            keep += 1
        added += keep
        empty += not keep
        print(f"[{n}/{len(places)}] {place}: результатов {len(found)}, новых профильных {keep}", flush=True)
        dst.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"ИТОГО новых организаций: {added}; пунктов без находок: {empty}")


if __name__ == "__main__":
    main()
