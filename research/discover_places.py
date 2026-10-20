"""Поиск офтальмологических организаций в населённых пунктах, где 2GIS-API/OSM ничего не дали (без лимитов 2GIS).

    python -X utf8 research/discover_places.py --missing     # пункты без единой записи в таблице (outputs/missing_places.json)
    python -X utf8 research/discover_places.py --run         # Tavily (карточки 2GIS, справочники, сайты) + LLM → outputs/discover/*.json
    python -X utf8 research/discover_places.py --merge       # собрать outputs/discovered_orgs.json (цели для enrich_new.py --build)

Правила (AGENTS.md): организация должна явно находиться в этом пункте (город в адресе/заголовке источника);
Astana Vision / vision.kz исключаются; ничего не додумывается.
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research"))
from enrich_new import EXCLUDED, GROQ_MODEL, GROQ_URL, HttpError, norm, tavily_search, translit  # noqa: E402
from scraper.api_keys import KeyPool, KeysUnavailable  # noqa: E402

OUT = ROOT / "outputs"
CACHE = OUT / "discover"

PROMPT = """Из результатов поиска выпиши организации, которые ЯВНО находятся в населённом пункте «{place}» ({region}, Казахстан) и
связаны с офтальмологией: оптики и салоны оптики, офтальмологические/глазные клиники и центры, медицинские центры с офтальмологом,
районные/городские больницы и поликлиники с офтальмологом или глазным кабинетом, диагностические центры со зрением.

Правила:
- Только то, что есть в тексте. Ничего не придумывай. Если пункт организации не указан или другой — не включай.
- Адреса и телефоны только если названы в тексте. Одна организация — один элемент (филиалы одной сети в этом пункте объединяй).
- Названия пунктов могут совпадать с районами или улицами крупных городов (например, «Есиль» — район Астаны): включай только организации в пункте «{place}» именно в области «{region}», а не в Астане/Алматы/Шымкенте и т.п.
- Игнорируй Astana Vision / vision.kz и организации других городов.
- type: «Оптика», «Клиника», «Медцентр», «Больница» или «Поликлиника».
- gis_url: ссылка 2gis.kz/.../firm/<id>, если она относится к этой организации, иначе пусто.

Верни ТОЛЬКО JSON: {{"organizations":[{{"name":"","type":"","address":"","phones":[""],"website":"","instagram":"","gis_url":"","evidence_url":""}}]}}

РЕЗУЛЬТАТЫ ПОИСКА:
{blocks}
"""


def groq(prompt: str) -> dict:
    from dotenv import dotenv_values

    key = dotenv_values(ROOT / ".env").get("GROQ_API_KEY")
    if not key:
        raise KeysUnavailable("groq")
    for _ in range(6):
        r = requests.post(GROQ_URL, headers={"Authorization": f"Bearer {key}"}, timeout=120, json={
            "model": GROQ_MODEL, "messages": [{"role": "user", "content": prompt}], "temperature": 0,
            "response_format": {"type": "json_object"}, "max_completion_tokens": 3000})
        if r.status_code == 429:
            time.sleep(min(60, float(r.headers.get("retry-after", 20)) + 2))
            continue
        if r.status_code in (500, 502, 503):
            time.sleep(10)
            continue
        if r.status_code != 200:
            raise HttpError(r.status_code, r.text)
        return json.loads(r.json()["choices"][0]["message"]["content"])
    raise HttpError(429, "Groq: лимит")


def mentions_place(place: str, *texts) -> bool:
    blob, flat = norm(" ".join(texts)), translit(" ".join(texts))
    return norm(place)[:5] in blob or translit(place)[:5] in flat


def discover(place: str, region: str, tpool) -> dict:
    queries = [
        (f"оптика офтальмолог {place} {region}", ["2gis.kz"]),
        (f"глазной врач офтальмолог {place}", ["idoctor.kz", "103.kz", "ydoc.kz", "doqs.kz"]),
        (f"{place} районная больница поликлиника офтальмолог глазной кабинет", None),
        (f"{place} оптика салон оптики очки контактные линзы", None),
        (f"{place} {region} глазная клиника зрение", None),
    ]
    seen, blocks = set(), []
    for q, domains in queries:
        try:
            res = tavily_search(tpool, q, domains, n=6)
        except KeysUnavailable:
            raise
        except Exception as e:
            print(f"   поиск не удался ({e.__class__.__name__})", flush=True)
            continue
        for r in res:
            u, title, content = r.get("url", ""), r.get("title", ""), r.get("content", "")
            if u in seen or EXCLUDED.search(u + title + content) or not mentions_place(place, u, title, content):
                continue
            seen.add(u)
            blocks.append(f"### {u}\n{title}\n{content[:700]}")
    text = "\n\n".join(blocks)[:9000]
    if not blocks:
        return {"place": place, "region": region, "sources": 0, "organizations": []}
    data = groq(PROMPT.format(place=place, region=region, blocks=text))
    orgs = []
    for o in data.get("organizations", []):
        name = str(o.get("name", "")).strip()
        other = re.search(r"астан|алматы|шымкент|нур-султан|караганд[аы]", norm(str(o.get("address", ""))) + " " + norm(name))
        if other and norm(place) not in ("астана", "алматы", "шымкент"):
            continue
        if name and not EXCLUDED.search(json.dumps(o, ensure_ascii=False)):
            orgs.append(o)
    return {"place": place, "region": region, "sources": len(blocks), "organizations": orgs}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--merge", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    CACHE.mkdir(parents=True, exist_ok=True)
    if a.run:
        places = json.loads((OUT / "missing_places.json").read_text(encoding="utf-8"))
        tpool, done = KeyPool("tavily"), 0
        for i, (place, region) in enumerate(places, 1):
            f = CACHE / f"{norm(place).replace(' ', '_')}.json"
            if f.exists():
                continue
            if a.limit and done >= a.limit:
                break
            print(f"[{i}/{len(places)}] {place} ({region})", flush=True)
            try:
                res = discover(place, region, tpool)
            except KeysUnavailable as e:
                print("СТОП:", e)
                break
            except Exception as e:
                print(f"   ошибка: {e.__class__.__name__}: {str(e)[:200]}", flush=True)
                continue
            f.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
            done += 1
            print(f"   источников: {res['sources']}; организаций: {len(res['organizations'])}", flush=True)
            time.sleep(2)
    if a.merge or a.run:
        orgs, seen = [], set()
        for p in sorted(CACHE.glob("*.json")):
            d = json.loads(p.read_text(encoding="utf-8"))
            for o in d["organizations"]:
                k = (norm(o["name"]), norm(d["place"]))
                if k in seen:
                    continue
                seen.add(k)
                typ = {"Оптика": "Оптика", "Клиника": "Клиника", "Медцентр": "Медцентр", "Больница": "Больница", "Поликлиника": "Поликлиника"}.get(o.get("type", ""), "Медцентр")
                orgs.append({"name": o["name"].strip(), "city": d["place"], "region": d["region"], "type": typ,
                             "address": (o.get("address") or "").strip() or "Нет данных", "phones": "; ".join(o.get("phones") or []),
                             "gis": o.get("gis_url") or "", "in_sheet": False, "sheet_index": "", "rubrics": "",
                             "hint_website": o.get("website") or "", "hint_instagram": o.get("instagram") or "", "hint_url": o.get("evidence_url") or ""})
        (OUT / "discovered_orgs.json").write_text(json.dumps(orgs, ensure_ascii=False, indent=1), encoding="utf-8")
        covered = {o["city"] for o in orgs}
        print(f"найдено организаций: {len(orgs)} в {len(covered)} пунктах; обработано пунктов: {len(list(CACHE.glob('*.json')))}")


if __name__ == "__main__":
    main()
