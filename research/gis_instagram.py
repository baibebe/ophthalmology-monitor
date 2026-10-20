"""Instagram из публичных карточек 2GIS (HTTP, не API) для организаций очереди V2, у которых ссылки ещё нет.

    python -X utf8 research/gis_instagram.py   ->  outputs/links_backfill2.json (формат как у link_backfill.py)
Дальше: node webapp/scripts/sheet-links.mjs outputs/links_backfill2.json [--apply]
"""
import json
import re
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
UA = {"User-Agent": "Mozilla/5.0 (compatible; ophthalmology-monitor research)"}
base = json.loads((ROOT / "outputs/links_backfill.json").read_text(encoding="utf-8"))
cands = {c["Индекс"]: c for c in json.loads((ROOT / "data/ophthalmology_v2_candidates.json").read_text(encoding="utf-8"))}
out = []
todo = [r for r in base if not r["Instagram"]]
print(f"без Instagram: {len(todo)} из {len(base)}", flush=True)
for n, r in enumerate(todo, 1):
    ids = cands[r["Индекс"]].get("2GIS_ID_филиалов") or [cands[r["Индекс"]].get("2GIS_ID")]
    found = []
    for gid in [i for i in ids if i][:4]:
        try:
            resp = requests.get(f"https://2gis.kz/firm/{gid}", headers=UA, timeout=30)
        except Exception:
            continue
        if resp.status_code != 200 or resp.url.rstrip("/").endswith("/firm"):
            continue
        for m in re.finditer(r'\{[^{}]*"type":"instagram"[^{}]*\}', resp.text):
            try:
                v = json.loads(m.group(0)).get("value") or ""
            except Exception:
                continue
            h = re.match(r"https?://(?:www\.)?instagram\.com/([A-Za-z0-9_.]+)", v)
            if h and h.group(1).lower() not in ("p", "reel", "explore"):
                u = f"https://www.instagram.com/{h.group(1)}"
                if u not in found:
                    found.append(u)
        time.sleep(0.4)
    if found:
        out.append({**r, "Instagram": found})
    if n % 50 == 0:
        print(n, "найдено", len(out), flush=True)
(ROOT / "outputs/links_backfill2.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print("найдено Instagram:", len(out))
