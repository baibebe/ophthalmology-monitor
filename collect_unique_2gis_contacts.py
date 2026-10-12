"""Collect contact data from 2GIS for deduplicated V2 organisations.

2GIS is used here only as a contact directory.  The output is intentionally
separate from medical evidence: it must never make a clinic "ready" for
ophthalmology research or confirm a service/operation/doctor.
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import time
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from playwright.sync_api import sync_playwright


BASE = Path(__file__).resolve().parent
DEFAULT_INPUT = BASE / "data" / "ophthalmology_v2_candidates.json"
DEFAULT_OUTPUT = BASE / "data" / "v2" / "verified_contacts_2gis.json"
CITIES = {
    "Астана": "astana", "Алматы": "almaty", "Кокшетау": "kokshetau", "Степногорск": "stepnogorsk",
    "Актобе": "aktobe", "Алга": "alga", "Кандыагаш": "kandyagash", "Конаев": "konaev", "Каскелен": "kaskelen",
    "Есик": "esik", "Талгар": "talgar", "Атырау": "atyrau", "Уральск": "uralsk", "Жамбыл": "zhambyl",
    "Тараз": "taraz", "Караганда": "karaganda", "Темиртау": "temirtau", "Балхаш": "balhash", "Жезказган": "zhezkazgan",
    "Сатпаев": "satpaev", "Каражал": "karazhal", "Костанай": "kostanay", "Рудный": "rudny", "Лисаковск": "lisakovsk",
    "Кызылорда": "kyzylorda", "Актау": "aktau", "Жанаозен": "zhanaozen", "Туркестан": "turkestan", "Кентау": "kentau",
    "Шымкент": "shymkent", "Павлодар": "pavlodar", "Экибастуз": "ekibastuz", "Аксу": "aksu", "Петропавловск": "petropavlovsk",
    "Усть-Каменогорск": "ust-kamenogorsk", "Риддер": "ridder", "Семей": "semey", "Курчатов": "kurchatov",
    "Талдыкорган": "taldykorgan", "Текели": "tekeli",
}
GARBAGE_HOSTS = ("2gis.", "redirect.2gis.com", "account.2gis.com", "law.2gis.", "facebook.com", "youtube.com", "tiktok.com")


def parse_indices(value: str | None, total: int) -> list[int]:
    if not value:
        return list(range(total))
    result: list[int] = []
    for part in value.split(","):
        if "-" in part:
            left, right = (int(item.strip()) for item in part.split("-", 1))
            result.extend(range(left, right + 1))
        elif part.strip():
            result.append(int(part.strip()))
    result = list(dict.fromkeys(result))
    invalid = [item for item in result if item < 0 or item >= total]
    if invalid:
        raise ValueError(f"Индексы вне диапазона 0–{total - 1}: {invalid}")
    return result


def unique(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        marker = str(value).strip().casefold()
        if marker and marker not in seen:
            seen.add(marker)
            result.append(str(value).strip())
    return result


def decode_2gis_link(href: str) -> str | None:
    try:
        match = re.search(r"link\.2gis\.com/[^/]+/[^/]+/(.+)$", href)
        if not match:
            return None
        encoded = unquote(match.group(1))
        decoded = base64.b64decode(encoded + "=" * (-len(encoded) % 4)).decode("utf-8", errors="ignore")
        return decoded.split("\n", 1)[0].strip()
    except Exception:
        return None


def add_link(contact: dict, href: str | None) -> None:
    if not href:
        return
    if href.startswith("mailto:"):
        contact["Email"].append(href.removeprefix("mailto:").strip())
        return
    if href.startswith("tel:"):
        contact["Телефоны"].append(href.removeprefix("tel:").strip())
        return
    if "link.2gis.com" in href:
        href = decode_2gis_link(href)
        if not href:
            return
    if not href.startswith("http"):
        return
    lowered = href.casefold()
    if any(marker in lowered for marker in GARBAGE_HOSTS):
        return
    if "wa.me/" in lowered or "api.whatsapp.com" in lowered:
        parsed = urlparse(href)
        phone = parse_qs(parsed.query).get("phone", [None])[0]
        contact["WhatsApp"].append(f"https://wa.me/{phone}" if phone else f"{parsed.scheme}://{parsed.netloc}{parsed.path}")
    elif "instagram.com" in lowered:
        contact["Instagram"].append(href)
    else:
        contact["Сайт"].append(href)


def collect_branch(page, branch: dict) -> dict:
    city_slug = CITIES.get(branch.get("Город", ""))
    gis_id = str(branch.get("2GIS_ID", "")).strip()
    contact = {
        "Адрес": branch.get("Адрес", ""), "2GIS_ID": gis_id, "2GIS_URL": None,
        "Телефоны": [], "Email": [], "Сайт": [], "Instagram": [], "WhatsApp": [], "Статус": "not_found",
    }
    if not city_slug or not gis_id:
        contact["Статус"] = "missing_city_or_2gis_id"
        return contact
    url = f"https://2gis.kz/{city_slug}/firm/{gis_id}"
    contact["2GIS_URL"] = url
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        page.wait_for_timeout(1_500)
        phones_button = page.get_by_text("Показать телефон", exact=True)
        if phones_button.count():
            phones_button.first.click(timeout=3_000)
            page.wait_for_timeout(500)
        for position in range(page.locator("a[href]").count()):
            add_link(contact, page.locator("a[href]").nth(position).get_attribute("href"))
        for field in ("Телефоны", "Email", "Сайт", "Instagram", "WhatsApp"):
            contact[field] = unique(contact[field])
        contact["Статус"] = "ok"
    except Exception as error:
        contact["Статус"] = "error"
        contact["Ошибка"] = str(error)[:300]
    return contact


def main() -> None:
    parser = argparse.ArgumentParser(description="Собрать только контакты 2GIS для уникальных организаций V2.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--indices", help="Например: 0-9,55. По умолчанию — все.")
    parser.add_argument("--resume", action="store_true", help="Не открывать уже сохранённые организации.")
    parser.add_argument("--pause", type=float, default=1.0)
    args = parser.parse_args()
    candidates = json.loads(args.input.read_text(encoding="utf-8"))
    selected = parse_indices(args.indices, len(candidates))
    old = json.loads(args.output.read_text(encoding="utf-8")) if args.resume and args.output.exists() else []
    results = {item["candidate_index"]: item for item in old if "candidate_index" in item}
    args.output.parent.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as engine:
        browser = engine.chromium.launch(headless=True)
        page = browser.new_page()
        try:
            for position, index in enumerate(selected, 1):
                if args.resume and index in results:
                    print(f"[{position}/{len(selected)}] {index}: уже сохранено — пропуск.")
                    continue
                clinic = candidates[index]
                branches = clinic.get("Филиалы") or [clinic]
                print(f"[{position}/{len(selected)}] {clinic['Название']} | филиалов: {len(branches)}")
                per_branch = [collect_branch(page, branch) for branch in branches]
                merged = {field: unique([value for item in per_branch for value in item[field]]) for field in ("Телефоны", "Email", "Сайт", "Instagram", "WhatsApp")}
                results[index] = {
                    "candidate_index": index, "Название": clinic["Название"], "Город": clinic["Город"],
                    "Контакты_по_филиалам": per_branch, **merged,
                    "Источник": "2GIS — только контакты; не доказательство офтальмологических услуг",
                }
                args.output.write_text(json.dumps([results[key] for key in sorted(results)], ensure_ascii=False, indent=2), encoding="utf-8")
                time.sleep(args.pause)
        finally:
            browser.close()
    print(f"Готово: {len(results)} организаций. Файл: {args.output}")


if __name__ == "__main__":
    main()
