"""Find and rank evidence sources for the deduplicated V2 ophthalmology queue.

This is deliberately a *source-discovery* stage.  It does not use Gemini or
Groq and does not invent medical facts.  The output can safely be given to a
research/extraction step only after it has enough independent sources.

Priority: official website -> iDoctor -> 103.kz -> government/medical sources
-> other relevant pages.  2GIS and Instagram are retained only as auxiliary
locators and never count toward the five-source quality threshold.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


BASE = Path(__file__).resolve().parent
DEFAULT_INPUT = BASE / "data" / "ophthalmology_v2_candidates.json"
DEFAULT_OUTPUT = BASE / "data" / "v2" / "verified_source_discovery"
DEFAULT_CONTACTS = BASE / "data" / "v2" / "verified_contacts_2gis.json"
CITY_2GIS_SLUGS = {
    "Астана": "astana", "Алматы": "almaty", "Актобе": "aktobe", "Атырау": "atyrau", "Актау": "aktau",
    "Аксу": "aksu", "Караганда": "karaganda", "Костанай": "kostanay", "Кызылорда": "kyzylorda",
    "Павлодар": "pavlodar", "Петропавловск": "petropavlovsk", "Семей": "semey", "Тараз": "taraz",
    "Талдыкорган": "taldykorgan", "Туркестан": "turkestan", "Уральск": "uralsk", "Усть-Каменогорск": "ust-kamenogorsk",
    "Шымкент": "shymkent", "Экибастуз": "ekibastuz", "Кокшетау": "kokshetau", "Конаев": "konaev",
    "Каскелен": "kaskelen", "Есик": "esik", "Талгар": "talgar", "Рудный": "rudny", "Риддер": "ridder",
    "Жанаозен": "zhanaozen", "Кентау": "kentau", "Курчатов": "kurchatov", "Текели": "tekeli",
    "Степногорск": "stepnogorsk", "Балхаш": "balhash", "Жезказган": "zhezkazgan", "Сатпаев": "satpaev",
    "Каражал": "karazhal", "Лисаковск": "lisakovsk", "Алга": "alga", "Кандыагаш": "kandyagash", "Жамбыл": "zhambyl",
}
EXCLUDED_HOSTS = ("vision.kz",)
EXCLUDED_ORGANISATION = "astana vision"
LOCATOR_HOSTS = ("2gis.", "instagram.", "facebook.", "tiktok.", "youtube.")
SECONDARY_HOSTS = ("idoctor.kz", "103.kz", "medelement.", "ydoc.kz")
LOW_VALUE_HOSTS = ("yandex.", "google.", "wikipedia.", "2gis.", "instagram.")
GENERIC_WORDS = {
    "клиника", "центр", "медицинский", "международная", "салон", "оптики",
    "optic", "optics", "hospital", "многопрофильный", "глаз", "зрения",
    "офтальмология", "офтальмолог", "clinic", "medical", "group",
}
EYE_WORDS = ("офтальм", "глаз", "зрен", "optical", "optic", "миоп", "катаракт", "линз")
OFFICIAL_LINK_WORDS = ("врач", "doctor", "специал", "услуг", "service", "диагност", "операц", "хирург", "лазер", "катаракт", "глауком", "прайс", "price", "цен")
LISTING_PATH_MARKERS = ("/search", "/list/", "/rubric/", "/type/", "/category/", "/doctors/", "/doctor/", "/lechenie/")


class LinkCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links: list[tuple[str, str]] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._text = []

    def handle_data(self, data):
        if self._href:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href:
            self.links.append((self._href, " ".join(self._text).strip()))
            self._href = None
            self._text = []


class TavilyAPIError(RuntimeError):
    def __init__(self, status_code, retry_after=None):
        super().__init__(f'Tavily API {status_code}')
        self.status_code = status_code
        self.retry_after = retry_after


class TavilyHttpClient:
    """Small HTTP client so this stage has no SDK-version dependency."""

    endpoint = "https://api.tavily.com/search"

    def __init__(self, api_key: str):
        self.api_key = api_key

    def search(self, *, query: str, max_results: int, search_depth: str) -> dict:
        body = json.dumps({
            "api_key": self.api_key,
            "query": query,
            "max_results": max_results,
            "search_depth": search_depth,
        }).encode("utf-8")
        request = Request(self.endpoint, data=body, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urlopen(request, timeout=45) as response:
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            # Preserve status for rotation, without exposing request credentials or response text.
            status, retry_after = error.code, error.headers.get('retry-after')
            error.close()
            raise TavilyAPIError(status, retry_after) from None
        except URLError as error:
            raise RuntimeError(f"Нет соединения с Tavily: {error.reason}") from error


def read_env_value(key: str) -> str | None:
    """Read only one value from .env; never print or persist API secrets."""
    value = os.getenv(key)
    if value:
        return value.strip().strip('"').strip("'")
    env_file = BASE / ".env"
    if not env_file.exists():
        return None
    pattern = re.compile(rf"^\s*(?:export\s+)?{re.escape(key)}\s*=\s*(.*?)\s*$")
    for line in env_file.read_text(encoding="utf-8").splitlines():
        match = pattern.match(line)
        if match:
            return match.group(1).strip().strip('"').strip("'")
    return None


def norm(value: str) -> str:
    return re.sub(r"[^a-zа-яё0-9]+", " ", (value or "").casefold()).strip()


def tokens(value: str) -> set[str]:
    return {word for word in norm(value).split() if len(word) > 2 and word not in GENERIC_WORDS}


def canonical_url(value: str) -> str:
    """Strip fragments and tracking parameters so identical pages deduplicate."""
    parsed = urlparse(value.strip())
    retained = [(key, item) for key, item in parse_qsl(parsed.query, keep_blank_values=True)
                if not key.lower().startswith(("utm_", "yclid", "gclid", "fbclid"))]
    return urlunparse((parsed.scheme, parsed.netloc.lower(), parsed.path.rstrip("/"), "", urlencode(retained), ""))


def host(url: str) -> str:
    return urlparse(url).netloc.casefold().removeprefix("www.").split(":")[0]


def host_matches(value: str, markers: tuple[str, ...]) -> bool:
    current = host(value)
    return any(current == marker.rstrip(".") or current.endswith(marker) for marker in markers)


def is_excluded(url: str, title: str = "", content: str = "") -> bool:
    current = host(url)
    if any(current == excluded or current.endswith("." + excluded) for excluded in EXCLUDED_HOSTS):
        return True
    return EXCLUDED_ORGANISATION in norm(" ".join((title, content)))


def parse_indices(value: str | None, total: int, start_index: int) -> list[int]:
    if not value:
        return list(range(start_index, total))
    result: list[int] = []
    for part in value.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            left, right = (int(item.strip()) for item in part.split("-", 1))
            result.extend(range(left, right + 1))
        else:
            result.append(int(part))
    result = list(dict.fromkeys(result))
    invalid = [item for item in result if item < 0 or item >= total]
    if invalid:
        raise ValueError(f"Индексы вне диапазона 0–{total - 1}: {invalid}")
    return result


def queries(clinic: dict) -> list[str]:
    name, city, address = clinic["Название"], clinic["Город"], clinic["Адрес"]
    # Separate queries prevent one catalogue from dominating every result page.
    return [
        f'"{name}" {city} "{address}" официальный сайт',
        f'"{name}" {city} офтальмолог врачи услуги диагностика',
        f'site:idoctor.kz "{name}" {city}',
        f'site:103.kz "{name}" {city}',
        f'"{name}" {city} офтальмология операции лечение зрения',
    ]


def two_gis_sources(clinic: dict) -> list[dict]:
    """Keep 2GIS cards visible, but explicitly outside the evidence score."""
    result = []
    for branch in clinic.get("Филиалы") or [clinic]:
        city = branch.get("Город", clinic.get("Город", ""))
        gis_id = str(branch.get("2GIS_ID", "")).strip()
        slug = CITY_2GIS_SLUGS.get(city)
        if not gis_id:
            continue
        result.append({
            "url": f"https://2gis.kz/{slug}/firm/{gis_id}" if slug else None,
            "2GIS_ID": gis_id, "Адрес": branch.get("Адрес", ""),
            "Назначение": "контакты и вспомогательная проверка услуг; не входит в медицинский рейтинг источников",
        })
    return result


def kind_for(url: str) -> str:
    current = host(url)
    if host_matches(url, ("idoctor.kz",)):
        return "idoctor"
    if host_matches(url, ("103.kz",)):
        return "103"
    if host_matches(url, ("gov.kz",)):
        return "government"
    if host_matches(url, LOCATOR_HOSTS):
        return "auxiliary_locator"
    if host_matches(url, SECONDARY_HOSTS):
        return "medical_directory"
    if host_matches(url, LOW_VALUE_HOSTS):
        return "low_value_directory"
    return "official_or_independent"


def address_tokens(address: str) -> set[str]:
    """Useful address signals: house numbers and meaningful street/microdistrict words."""
    ignored = {"улица", "ул", "проспект", "пр", "микрорайон", "мкр", "дом"}
    return {word for word in norm(address).split() if (len(word) >= 3 or word.isdigit()) and word not in ignored}


def is_listing_page(url: str) -> bool:
    path = urlparse(url).path.casefold()
    # Individual clinic cards have explicit paths on iDoctor/103. Generic
    # category pages never prove anything about one clinic.
    if host_matches(url, ("idoctor.kz",)):
        return "/medcenter/" not in path
    if host_matches(url, ("103.kz",)):
        return "/clinic/" not in path and "/medcenter/" not in path
    return any(marker in path for marker in LISTING_PATH_MARKERS)


def rank(result: dict, clinic: dict) -> tuple[int, str, dict]:
    url, title, content = result["url"], result.get("title", ""), result.get("content", "")
    text = norm(" ".join((title, content, url)))
    name_normalized = norm(clinic["Название"])
    name_tokens = tokens(clinic["Название"])
    city_tokens = tokens(clinic["Город"])
    brand_tokens = name_tokens - city_tokens
    overlap = sum(token in text for token in name_tokens)
    brand_overlap = sum(token in text for token in brand_tokens)
    city_match = bool(norm(clinic["Город"])) and norm(clinic["Город"]) in text
    current_address_tokens = address_tokens(clinic["Адрес"])
    address_overlap = sum(token in text for token in current_address_tokens)
    address_match = address_overlap >= 2 or (any(token.isdigit() for token in current_address_tokens) and address_overlap >= 1)
    eye_match = any(word in text for word in EYE_WORDS)
    source_kind = kind_for(url)
    exact_name = len(name_normalized) >= 5 and name_normalized in text
    # A URL is accepted only after two independent identity signals: the
    # organisation name (exact or enough distinctive tokens) and its city or
    # address. This intentionally prefers false negatives to wrong clinics.
    name_match = exact_name or (brand_overlap >= min(2, len(brand_tokens)) and bool(brand_tokens))
    location_match = city_match or address_match
    verification = {
        "exact_name": exact_name, "brand_token_matches": brand_overlap,
        "city_match": city_match, "address_token_matches": address_overlap,
    }

    score = overlap * 17 + (12 if city_match else 0) + (12 if address_match else 0) + (8 if eye_match else 0)
    if source_kind == "official_or_independent":
        score += 35
    elif source_kind in {"idoctor", "103"}:
        score += 30
    elif source_kind in {"government", "medical_directory"}:
        score += 18
    elif source_kind == "auxiliary_locator":
        score -= 45
    else:
        score -= 20

    relevance = "high" if score >= 55 and name_match and location_match and not is_listing_page(url) else "rejected"
    if source_kind == "auxiliary_locator":
        relevance = "auxiliary" if name_match and location_match else "rejected"
    return score, relevance, verification


def is_independent(source: dict) -> bool:
    return source["relevance"] == "high" and source["kind"] != "auxiliary_locator" and not host_matches(source["url"], LOW_VALUE_HOSTS)


def official_internal_links(source: dict, limit: int = 10) -> list[dict]:
    """Discover useful pages directly linked by a likely official homepage."""
    if source["kind"] != "official_or_independent" or source["relevance"] != "high":
        return []
    try:
        request = Request(source["url"], headers={"User-Agent": "Mozilla/5.0 (research bot; contact local project owner)"})
        with urlopen(request, timeout=25) as response:
            content_type = response.headers.get_content_type()
            if content_type != "text/html":
                return []
            html = response.read(1_500_000).decode(response.headers.get_content_charset() or "utf-8", errors="replace")
    except (HTTPError, URLError, TimeoutError, ValueError):
        return []

    parser = LinkCollector()
    parser.feed(html)
    base_host = host(source["url"])
    collected: list[dict] = []
    seen: set[str] = set()
    for href, label in parser.links:
        url = canonical_url(urljoin(source["url"], href))
        if host(url) != base_host or url in seen or is_excluded(url, label):
            continue
        if not any(word in norm(label + " " + url) for word in OFFICIAL_LINK_WORDS):
            continue
        seen.add(url)
        collected.append({
            "url": url, "title": label or "Внутренняя страница официального сайта", "snippet": "Найдена во внутренней навигации официального сайта.",
            "kind": "official_internal", "score": source["score"] + 10, "relevance": "high",
            "found_by": [f"internal links from {source['url']}"],
        })
        if len(collected) >= limit:
            break
    return collected


def search_cached(client, query: str, cache_file: Path, max_results: int) -> list[dict]:
    if cache_file.exists():
        return json.loads(cache_file.read_text(encoding="utf-8"))
    response = client.search(query=query, max_results=max_results, search_depth="advanced")
    results = response.get("results", [])
    cache_file.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return results


def discover_one(client, clinic: dict, index: int, output: Path, max_results: int, pause: float, include_official_links: bool, max_sources: int) -> dict:
    cache_dir = output / "raw"
    cache_dir.mkdir(parents=True, exist_ok=True)
    found: dict[str, dict] = {}
    for query_number, query in enumerate(queries(clinic), 1):
        cache_file = cache_dir / f"{index:04d}_{query_number}.json"
        used_cache = cache_file.exists()
        for result in search_cached(client, query, cache_file, max_results):
            url = canonical_url(str(result.get("url", "")))
            if not url.startswith(("http://", "https://")) or is_excluded(url, result.get("title", ""), result.get("content", "")):
                continue
            score, relevance, verification = rank({**result, "url": url}, clinic)
            # 2GIS is already represented by the stable 2GIS_ID in the input;
            # keeping maps in the evidence list only adds noise and never
            # counts toward research readiness.
            if relevance in {"rejected", "auxiliary"}:
                continue
            entry = {
                "url": url, "title": str(result.get("title", "")).strip(),
                "snippet": str(result.get("content", "")).strip(), "kind": kind_for(url),
                "score": score, "relevance": relevance, "verification": verification, "found_by": [query],
            }
            current = found.get(url)
            if current:
                current["found_by"].append(query)
                current["score"] = max(current["score"], score)
                if len(entry["snippet"]) > len(current["snippet"]):
                    current["snippet"] = entry["snippet"]
            else:
                found[url] = entry
        # Only throttle real API calls. Cached queries are local reads.
        if not used_cache and query_number < len(queries(clinic)):
            time.sleep(pause)

    if include_official_links:
        official = sorted(
            (item for item in found.values() if item["kind"] == "official_or_independent" and item["relevance"] == "high"),
            key=lambda item: -item["score"],
        )
        if official:
            for item in official_internal_links(official[0]):
                found.setdefault(item["url"], item)

    sources = sorted(found.values(), key=lambda item: (-item["score"], item["url"]))[:max_sources]
    independent = [item for item in sources if is_independent(item)]
    return {
        "candidate_index": index,
        "Название": clinic["Название"], "Город": clinic["Город"], "Адрес": clinic["Адрес"],
        "2GIS_ID": clinic.get("2GIS_ID", ""),
        "Адреса_филиалов": clinic.get("Адреса_филиалов", [clinic["Адрес"]]),
        "Филиалов_объединено": len(clinic.get("Филиалы", [])) or 1,
        "Источники_2GIS": two_gis_sources(clinic),
        "required_independent_sources": 5,
        "maximum_saved_sources": max_sources,
        "independent_sources": len(independent),
        "status": "ready_for_research" if len(independent) >= 5 else "insufficient_sources",
        "sources": sources,
        "researched_at": datetime.now().isoformat(timespec="seconds"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Найти качественные источники для уникальных организаций офтальмологии V2.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--contacts", type=Path, default=DEFAULT_CONTACTS, help="JSON контактов из collect_unique_2gis_contacts.py.")
    parser.add_argument("--indices", help="Индексы уникальных организаций, например: 0-9,55. По умолчанию — все.")
    parser.add_argument("--start-index", type=int, default=0)
    parser.add_argument("--max-results", type=int, default=8)
    parser.add_argument("--max-sources", type=int, default=8, help="Максимум строго проверенных URL в одной карточке.")
    parser.add_argument("--pause", type=float, default=1.2, help="Пауза между поисковыми запросами Tavily.")
    parser.add_argument("--no-official-links", action="store_true", help="Не скачивать навигацию первого вероятного официального сайта.")
    parser.add_argument("--resume", action="store_true", help="Не искать заново клиники, уже записанные в coverage.json.")
    args = parser.parse_args()

    api_key = read_env_value("TAVILY_API_KEY")
    if not api_key:
        raise SystemExit("Не найден TAVILY_API_KEY в .env. Добавь TAVILY_API_KEY=... и запусти снова.")

    candidates = json.loads(args.input.read_text(encoding="utf-8"))
    selected = parse_indices(args.indices, len(candidates), args.start_index)
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    coverage_file = output / "coverage.json"
    old = json.loads(coverage_file.read_text(encoding="utf-8")) if args.resume and coverage_file.exists() else []
    records = {item["candidate_index"]: item for item in old if "candidate_index" in item}
    contacts = {}
    if args.contacts.exists():
        contacts = {item["candidate_index"]: item for item in json.loads(args.contacts.read_text(encoding="utf-8")) if "candidate_index" in item}
    client = TavilyHttpClient(api_key)

    for position, index in enumerate(selected, 1):
        if args.resume and index in records:
            if index in contacts:
                records[index]["Контакты_2GIS"] = contacts[index]
                coverage_file.write_text(json.dumps([records[key] for key in sorted(records)], ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"[{position}/{len(selected)}] {index}: уже есть в coverage.json — пропуск.")
            continue
        clinic = candidates[index]
        print(f"[{position}/{len(selected)}] {index}: {clinic['Название']} | {clinic['Город']} | филиалов: {len(clinic.get('Филиалы', [])) or 1}")
        record = discover_one(client, clinic, index, output, args.max_results, args.pause, not args.no_official_links, args.max_sources)
        if index in contacts:
            record["Контакты_2GIS"] = contacts[index]
        records[index] = record
        coverage_file.write_text(json.dumps([records[key] for key in sorted(records)], ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"  независимых источников: {record['independent_sources']}/5 — {record['status']}")

    ready = sum(item["status"] == "ready_for_research" for item in records.values())
    print(f"Готово: {len(records)} уникальных организаций, готово к ресерчу: {ready}. Файл: {coverage_file}")


if __name__ == "__main__":
    main()
