"""Второй проход по ОКЛ: поиск Instagram-аккаунтов и постов каждой клиники таблицы (Tavily, домен instagram.com).

    python -X utf8 research/okl_instagram.py --search [--limit N]   # по одному запросу на клинику; кэш outputs/okl/ig/*.json
    python -X utf8 research/okl_instagram.py --analyze              # отчёт outputs/okl/ig_candidates.csv

Берутся клиники, у которых «Ночные линзы» пусто. В таблицу ничего не пишется — только отчёт на проверку.
Принадлежность: в тексте результата должны быть все отличительные слова названия клиники (целыми словами)
и упоминание ОКЛ; город в тексте повышает уверенность. Astana Vision / vision.kz исключаются (AGENTS.md).
"""
import argparse
import csv
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from okl_search import EXCLUDED, GENERIC, OKL, Keys, load_rows, norm, slug  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "outputs" / "okl" / "ig"
OUT = ROOT / "outputs" / "okl"
HANDLE = re.compile(r"instagram\.com/(?!p/|reel/|reels/|explore/|stories/)([\w.]+)", re.I)


def targets():
    out = []
    for r in load_rows():
        if r["Ночные линзы"].strip() or EXCLUDED.search(r["Клиника"]):
            continue
        out.append(r)
    return out


def short_name(name: str) -> str:
    return re.sub(r"\s+", " ", name.split(",")[0]).strip()


def query(r: dict) -> str:
    return f'{short_name(r["Клиника"])} {r["Город"]} ночные линзы ортокератология'


def run_search(limit: int):
    CACHE.mkdir(parents=True, exist_ok=True)
    keys, calls, total = Keys(), 0, 0
    for r in targets():
        f = CACHE / f'{r["Индекс"]}.json'
        total += 1
        if f.exists():
            continue
        if limit and calls >= limit:
            print(f"Лимит {limit} запросов достигнут")
            return
        data = keys.search(query(r), include_domains=["instagram.com"], max_results=6)
        calls += 1
        f.write_text(json.dumps({"idx": r["Индекс"], "clinic": r["Клиника"], "city": r["Город"], "query": query(r),
                                 "results": data.get("results", [])}, ensure_ascii=False), encoding="utf-8")
        time.sleep(0.3)
        if calls % 50 == 0:
            print(f"  запросов в этом запуске: {calls} (клиник в очереди: {total})")
    print(f"Готово. Запросов в этом запуске: {calls}")


def tokens(name: str) -> set[str]:
    base = re.sub(r"\(.*?\)", "", name).split(",")[0]
    return {t for t in norm(base).split() if t not in GENERIC and len(t) > 1}


def analyze():
    rows = {r["Индекс"]: r for r in load_rows()}
    cands = []
    for f in sorted(CACHE.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        r = rows.get(d["idx"])
        if not r:
            continue
        tk, ncity = tokens(r["Клиника"]), norm(r["Город"])
        if not tk:
            continue
        best = None
        for res in d["results"]:
            text = f'{res.get("title", "")}. {res.get("content", "")}'
            url = res.get("url", "")
            if EXCLUDED.search(text) or not OKL.search(text):
                continue
            nt = norm(text) + " " + norm(url)
            if not all(re.search(rf"(?<!\w){re.escape(t)}(?!\w)", nt) for t in tk):
                continue
            city_in = ncity in nt
            if len(tk) == 1 and len(next(iter(tk))) < 6 and not city_in:
                continue  # одно короткое общее слово без города — слишком расплывчато
            m = OKL.search(text)
            conf = "высокая" if city_in else "средняя"
            rec = {"idx": d["idx"], "clinic": r["Клиника"], "city": r["Город"], "conf": conf, "url": url,
                   "handle": (HANDLE.search(url).group(1) if HANDLE.search(url) else ""),
                   "title": res.get("title", "")[:90],
                   "quote": text[max(0, m.start() - 120): m.end() + 160].replace("\n", " ")}
            if not best or (conf == "высокая" and best["conf"] != "высокая"):
                best = rec
        if best:
            cands.append(best)
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "ig_candidates.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["idx", "clinic", "city", "conf", "handle", "url", "title", "quote"])
        w.writeheader()
        w.writerows(sorted(cands, key=lambda x: (x["conf"] != "высокая", x["city"], x["clinic"])))
    print(f"Обработано клиник: {len(list(CACHE.glob('*.json')))} из {len(targets())}")
    print(f"Кандидатов с упоминанием ОКЛ: {len(cands)} (высокая: {sum(1 for c in cands if c['conf'] == 'высокая')}, средняя: {sum(1 for c in cands if c['conf'] != 'высокая')})")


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
