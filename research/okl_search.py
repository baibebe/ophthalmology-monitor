"""Поиск клиник и оптик Казахстана, где продают/подбирают ОКЛ (ортокератологические, «ночные» линзы).

    python -X utf8 research/okl_search.py --search [--limit N]   # Tavily по городам; кэш outputs/okl/search/*.json, продолжается
    python -X utf8 research/okl_search.py --analyze              # сопоставление с таблицей -> outputs/okl/candidates.csv

Вход: outputs/sheet_clinics.json (выгрузка листа «Клиника»; обновляется webapp/scripts/sheet-dump.mjs),
      outputs/Рынок ОКЛ.xlsx не нужен: партнёры уже помечены в таблице («Партнёр ночных линз»).
Правила (AGENTS.md): Astana Vision / vision.kz исключаются; источник должен относиться именно к этой организации
и этому городу; ничего не записывается в таблицу — только отчёт на проверку.
"""
import argparse
import csv
import hashlib
import json
import re
import sys
import time
from pathlib import Path

import requests
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from kz_places import PLACES  # noqa: E402

OUT = ROOT / "outputs" / "okl"
CACHE = OUT / "search"
QUERIES = [
    "ортокератологические линзы {city} купить подбор клиника",
    "ночные линзы ОКЛ {city} оптика",
]
OKL = re.compile(r"ортокератолог|ночн\w*\s+(контактн\w*\s+)?линз|\bокл\b|ortho-?k|orthokeratolog|ночного\s+ношения|линзы\s+для\s+сна|paragon\s*crt|menicon|procornea|emerald|euclid|eyespace|dreamlite", re.I)
EXCLUDED = re.compile(r"astana\s*vision|vision\.kz", re.I)
GENERIC = set("""клиника клиники глазная глазной глазные центр центра салон оптика оптики оптический оптическая медицинский медицинская
медцентр международная больница магазин зрения охраны микрохирургии хирургии глаз глаза офтальмологический офтальмологическая
многопрофильный многопрофильная коррекции современный контроля миопии восстановления доктора профессора тоо ип kz clinic optic optica optics center medical
""".split())
AGGREGATORS = ("idoctor.kz", "103.kz", "ydoc.kz", "doqs.kz", "2gis", "olx.kz", "flamp", "yandex", "google", "instagram.com", "vk.com", "facebook.com", "krisha.kz")


def norm(s: str) -> str:
    return re.sub(r"[^\w]+", " ", (s or "").lower().replace("ё", "е")).strip()


def slug(q: str) -> str:
    return hashlib.sha1(q.encode()).hexdigest()[:16]


def load_rows():
    return json.loads((ROOT / "outputs" / "sheet_clinics.json").read_text(encoding="utf-8"))["rows"]


def cities() -> list[str]:
    seen, out = set(), []
    for c in [r["Город"] for r in load_rows()] + [c for c, _ in PLACES]:
        if c and norm(c) not in seen:
            seen.add(norm(c))
            out.append(c)
    return out


class Keys:
    def __init__(self):
        env = dotenv_values(ROOT / ".env")
        self.keys = [v for k, v in sorted(env.items()) if k.startswith("TAVILY_API_KEY") and v]
        self.dead: set[int] = set()

    def search(self, query: str, **extra) -> dict:
        for i, k in enumerate(self.keys):
            if i in self.dead:
                continue
            body = {"query": query, "max_results": 10, "search_depth": "basic", **extra}
            r = requests.post("https://api.tavily.com/search", headers={"Authorization": f"Bearer {k}"}, json=body, timeout=45)
            if r.status_code == 200:
                return r.json()
            if r.status_code in (429, 432, 433, 401, 403):
                self.dead.add(i)  # квота/доступ: этот ключ до конца запуска не пробуем
                print(f"   ключ №{i + 1} отключён (HTTP {r.status_code})")
                continue
            raise RuntimeError(f"Tavily HTTP {r.status_code}")
        raise SystemExit("Все ключи Tavily исчерпаны. Кэш сохранён — повторите запуск позже.")


def run_search(limit: int):
    CACHE.mkdir(parents=True, exist_ok=True)
    keys, done, calls = Keys(), 0, 0
    for city in cities():
        for tpl in QUERIES:
            q = tpl.format(city=city)
            f = CACHE / f"{slug(q)}.json"
            if f.exists():
                continue
            if limit and calls >= limit:
                print(f"Лимит {limit} запросов достигнут")
                return
            data = keys.search(q)
            calls += 1
            f.write_text(json.dumps({"city": city, "query": q, "results": data.get("results", [])}, ensure_ascii=False), encoding="utf-8")
            time.sleep(0.4)
        done += 1
        if done % 10 == 0:
            print(f"  городов обработано: {done}, запросов в этом запуске: {calls}")
    print(f"Готово. Запросов в этом запуске: {calls}")


def tokens(name: str) -> set[str]:
    base = re.sub(r"\(.*?\)", "", name)
    base = base.split(",")[0]  # «Название, тип» -> «Название»
    return {t for t in norm(base).split() if t not in GENERIC and len(t) > 1}


def analyze():
    rows = load_rows()
    by_city: dict[str, list[dict]] = {}
    for r in rows:
        by_city.setdefault(norm(r["Город"]), []).append(r)
    found: dict[str, dict] = {}   # индекс клиники -> лучшее свидетельство
    unmatched: list[dict] = []
    for f in sorted(CACHE.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        city, ncity = d["city"], norm(d["city"])
        for res in d["results"]:
            text = f'{res.get("title", "")}. {res.get("content", "")}'
            url = res.get("url", "")
            if EXCLUDED.search(text) or EXCLUDED.search(url) or not OKL.search(text):
                continue
            ntext = norm(text)
            if ncity not in ntext and ncity not in norm(url):
                continue  # страница не про этот город
            hit = False
            for r in by_city.get(ncity, []):
                tk = tokens(r["Клиника"])
                # целые слова; одно общее слово («зрение», «мир», «eye») без подтверждения не считается названием
                if not tk or not all(re.search(rf"(?<!\w){re.escape(t)}(?!\w)", ntext) for t in tk):
                    continue
                if len(tk) == 1 and len(next(iter(tk))) < 6:
                    continue
                m = next(re.finditer(re.escape(sorted(tk, key=len)[-1]), ntext))
                window = ntext[max(0, m.start() - 300): m.end() + 300]
                near = bool(OKL.search(window))
                rec = {"idx": r["Индекс"], "clinic": r["Клиника"], "city": r["Город"], "now": r["Ночные линзы"],
                       "partner": r.get("Партнёр ночных линз", ""), "conf": "высокая" if near else "средняя",
                       "url": url, "title": res.get("title", "")[:90],
                       "quote": (OKL.search(text) and text[max(0, OKL.search(text).start() - 100): OKL.search(text).end() + 140].replace("\n", " ")) or ""}
                old = found.get(r["Индекс"])
                if not old or (rec["conf"] == "высокая" and old["conf"] != "высокая"):
                    found[r["Индекс"]] = rec
                hit = True
            if not hit:
                unmatched.append({"city": city, "url": url, "title": res.get("title", "")[:100], "aggregator": any(a in url for a in AGGREGATORS)})
    cand = [x for x in found.values() if x["partner"] != "Да"]
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "candidates.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["idx", "clinic", "city", "now", "conf", "title", "url", "quote"], extrasaction="ignore")
        w.writeheader()
        w.writerows(sorted(cand, key=lambda x: (x["conf"] != "высокая", x["city"], x["clinic"])))
    (OUT / "unmatched.json").write_text(json.dumps(unmatched, ensure_ascii=False, indent=1), encoding="utf-8")
    new = [x for x in cand if not x["now"].strip().lower().startswith("да")]
    print(f"Файлов поиска: {len(list(CACHE.glob('*.json')))}")
    print(f"Клиник таблицы с упоминанием ОКЛ (кроме ваших партнёров): {len(cand)}, из них новых для статуса «Да»: {len(new)}")
    print(f"  высокая уверенность: {sum(1 for x in new if x['conf'] == 'высокая')}, средняя: {sum(1 for x in new if x['conf'] == 'средняя')}")
    print(f"Страниц про ОКЛ без привязки к клинике таблицы (возможные новые организации): {len(unmatched)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--search", action="store_true")
    ap.add_argument("--analyze", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    if a.search:
        run_search(a.limit)
    if a.analyze:
        analyze()
    if not (a.search or a.analyze):
        ap.print_help()
