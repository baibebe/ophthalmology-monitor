"""Собирает ссылки 2GIS и Instagram, уже лежащие в проекте, по организациям очереди V2.

    python -I -X utf8 research/link_backfill.py     ->  outputs/links_backfill.json

Источники (без проверок, по решению владельца базы): манифесты fulltext_refresh (канонические URL 2GIS и
профили Instagram с identity=matched_*), data/clinics_full_contacts.json (по 2GIS ID), поля «Instagram» в
data/v2/**. Ссылки на reels/посты приводятся к профилю. Astana Vision исключается.
"""
import glob
import json
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCL = re.compile(r"astana\s*vision|vision\.kz", re.I)
IG = re.compile(r"https?://(?:www\.)?instagram\.com/([A-Za-z0-9_.]+)", re.I)
NOT_PROFILE = {"reel", "reels", "p", "tv", "explore", "stories", "accounts", "share", "direct"}


def profile(url: str) -> str:
    m = IG.match(url.strip())
    if not m or m.group(1).lower() in NOT_PROFILE:
        return ""
    return f"https://www.instagram.com/{m.group(1).rstrip('.')}"


def norm(s) -> str:
    return re.sub(r"[^\w]+", " ", str(s).lower().replace("ё", "е")).strip()


def load(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return None


cands = load(ROOT / "data/ophthalmology_v2_candidates.json")
by_gis = {}
for c in cands:
    for i in c.get("2GIS_ID_филиалов") or [c.get("2GIS_ID")]:
        by_gis[str(i)] = c["Индекс"]
by_name = {(norm(c["Название"]), norm(c["Город"])): c["Индекс"] for c in cands}

ig = defaultdict(set)
gis = defaultdict(set)

for p in glob.glob(str(ROOT / "data/v2/fulltext_refresh/manifests/*.json")):
    o = load(p)
    if not o:
        continue
    ci = o["candidate_index"]
    for s in o.get("sources", []):
        u = s.get("url", "")
        if re.match(r"https://2gis\.kz/[^/]+/firm/\d+/?$", u):
            gis[ci].add(u.rstrip("/"))
        if "instagram.com" in u and str(s.get("identity", "")).startswith("matched"):
            if profile(u):
                ig[ci].add(profile(u))

for r in load(ROOT / "data/clinics_full_contacts.json") or []:
    ci = by_gis.get(str(r.get("2GIS_ID")))
    if ci is not None and r.get("Instagram") and profile(r["Instagram"]):
        ig[ci].add(profile(r["Instagram"]))


def walk(x, owner=None):
    if isinstance(x, dict):
        key = by_gis.get(str(x.get("2GIS_ID"))) if x.get("2GIS_ID") else None
        if key is None and x.get("Название") and x.get("Город"):
            key = by_name.get((norm(x["Название"]), norm(x["Город"])))
        owner = key if key is not None else owner
        v = x.get("Instagram")
        if owner is not None and v:
            for u in v if isinstance(v, list) else [v]:
                if isinstance(u, str) and profile(u):
                    ig[owner].add(profile(u))
        for y in x.values():
            walk(y, owner)
    elif isinstance(x, list):
        for y in x:
            walk(y, owner)


for p in glob.glob(str(ROOT / "data/v2/**/*.json"), recursive=True):
    if "backup" in p or "manifests" in p:
        continue
    o = load(p)
    if o is not None:
        walk(o)

out = []
for c in cands:
    i = c["Индекс"]
    if EXCL.search(c["Название"]):
        continue
    ids = c.get("2GIS_ID_филиалов") or [c.get("2GIS_ID")]
    link = sorted(gis.get(i, [])) or [f"https://2gis.kz/firm/{x}" for x in ids if x]
    out.append({"Индекс": i, "Название": c["Название"], "Город": c["Город"],
                "2GIS": link[0] if link else "", "2GIS_все": link, "Instagram": sorted(ig.get(i, []))})
(ROOT / "outputs").mkdir(exist_ok=True)
(ROOT / "outputs/links_backfill.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(f"организаций: {len(out)}; с 2GIS: {sum(bool(r['2GIS']) for r in out)}; с Instagram: {sum(bool(r['Instagram']) for r in out)}")
