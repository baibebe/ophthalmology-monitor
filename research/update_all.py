"""Периодическое обновление базы одной командой (без платных API, кроме опционального скана 2GIS).

    python -X utf8 research/update_all.py                 # OSM + ресерч + отчёт (таблица НЕ меняется)
    python -X utf8 research/update_all.py --apply         # то же + запись в таблицу
    python -X utf8 research/update_all.py --scan-2gis     # дополнительно скан каталога 2GIS (тратит лимит API: ~6 запросов на пункт)

Шаги: [1] OSM → [2] (опц.) 2GIS-скан → [3] сбор целей → [4] ресерч (Tavily + страницы 2GIS/сайты + Gemini, при
исчерпании квоты — Groq; продолжается с места остановки, кэш outputs/enrich) → [5] отчёт → [6] запись в таблицу.
Если квота Gemini/Groq кончилась — просто запустите команду завтра: готовые организации не пересчитываются.
Требуется .env с TAVILY_API_KEY_n, GEMINI_API_KEY_n, GROQ_API_KEY (+ DGIS_API_KEY для --scan-2gis) и webapp/.env.local с доступом к Google Sheets.
"""
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = [sys.executable, "-X", "utf8"]


def run(cmd, cwd=ROOT):
    print("\n$", " ".join(map(str, cmd)), flush=True)
    r = subprocess.run(cmd, cwd=cwd)
    if r.returncode:
        sys.exit(f"Шаг завершился с кодом {r.returncode}")


ap = argparse.ArgumentParser()
ap.add_argument("--apply", action="store_true", help="записать результат в Google Таблицу")
ap.add_argument("--scan-2gis", action="store_true", help="повторно просканировать 2GIS API (расходует месячный лимит)")
a = ap.parse_args()

run(PY + ["research/osm_collect.py"])
if a.scan_2gis:
    sys.path.insert(0, str(ROOT / "research"))
    from kz_places import PLACES

    run(PY + ["research/gap_scan.py", "--existing", "outputs/existing_clinics.json", "--max-requests", "900",
              "--out", "outputs/gap_scan.csv", "--cities", *[f"{c}|{r}" for c, r in PLACES]])
run(["node", "scripts/sheet-dump.mjs", "../outputs/sheet_dump.json"], cwd=ROOT / "webapp")
run(PY + ["research/enrich_new.py", "--build"])
run(PY + ["research/enrich_new.py", "--run"])
run(PY + ["research/enrich_new.py", "--report"])
web = ROOT / "webapp"
run(["node", "scripts/sheet-upsert.mjs", "../outputs/osm_clinics.json"] + (["--apply"] if a.apply else []), cwd=web)
run(["node", "scripts/sheet-enrich.mjs", "../outputs/enriched.json"] + (["--apply"] if a.apply else []), cwd=web)
print("\nГотово." if a.apply else "\nГотово (dry-run). Для записи добавьте --apply.")
