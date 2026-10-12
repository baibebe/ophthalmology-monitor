import argparse
import json
import os
import re
import time
from urllib.parse import urljoin, urlparse

from dotenv import load_dotenv
from firecrawl import Firecrawl


# ============================================================
# НАСТРОЙКИ ПРОЕКТА
# ============================================================

BASE_DIR = os.path.dirname(
    os.path.dirname(
        os.path.abspath(__file__)
    )
)

# ------------------------------------------------------------
# Входной файл с клиниками
# ------------------------------------------------------------

INPUT_FILE = os.path.join(
    BASE_DIR,
    "data",
    "clinics_doctors.json"
)

# ------------------------------------------------------------
# Индекс клиники
#
# 0 = первая клиника
# 1 = вторая клиника
# 2 = третья клиника
# и т.д.
# ------------------------------------------------------------

CLINIC_INDEX = 1

# ------------------------------------------------------------
# Результат Firecrawl
#
# Этот файл специально отдельный,
# чтобы не перезаписывать старые результаты.
# ------------------------------------------------------------

OUTPUT_FILE = os.path.join(
    BASE_DIR,
    "data",
    "firecrawl_test.json"
)

# ------------------------------------------------------------
# Максимальное количество результатов поиска
# ------------------------------------------------------------

# На бесплатном лимите Firecrawl 10 запросов в минуту. Поиск тоже учитывается,
# поэтому сохраняем запас: 1 Search + 5 первичных Scrape + 2 внутренних Scrape.
SEARCH_LIMIT = 7

# Главная страница прайса часто содержит лишь ссылки на подразделы.
# Дополнительно скачиваем несколько релевантных внутренних страниц вероятного
# официального сайта, не выполняя второй поисковый запрос.
DEEP_SCRAPE_LIMIT = 4

# Не отправляем запросы пачкой: это защищает от лимита requests/minute.
FIRECRAWL_MIN_INTERVAL_SECONDS = 8
_last_firecrawl_call_at = 0.0

DEEP_LINK_KEYWORDS = (
    "микрохирург", "операц", "хирург", "лазер", "катаракт", "глауком",
    "прайс", "prejskurant", "price", "услуг", "specialist", "специалист",
    "врач", "doctor", "nasha_klinika", "оборудован", "equipment",
)

NON_OFFICIAL_HOST_MARKERS = (
    "2gis.", "103.", "idoctor.", "medelement.", "uchet.", "instagram.",
    "facebook.", "youtube.", "tiktok.", "google.", "yandex.",
)

# В рабочем списке doctors адреса могли не сохраниться. Подтягиваем их из
# очищенной исходной базы по стабильному 2GIS_ID, чтобы разные филиалы сети
# не превращались в одну и ту же клинику при поиске.
CLINIC_ENRICHMENT_FILE = os.path.join(
    BASE_DIR,
    "data",
    "clean_clinics.json"
)

NON_HTML_PATH_SUFFIXES = (
    ".avif", ".bmp", ".gif", ".ico", ".jpeg", ".jpg", ".png", ".svg",
    ".webp", ".mp3", ".mp4", ".webm", ".mov", ".avi", ".zip", ".rar",
    ".7z", ".exe",
)

# Эти домены не относятся к исследуемой клинике в текущей задаче. Их не
# скачиваем вовсе, чтобы не расходовать лимит Firecrawl на заведомо чужой сайт.
EXCLUDED_SOURCE_HOSTS = (
    "vision.kz",
)


# ============================================================
# ENV
# ============================================================

load_dotenv(
    os.path.join(
        BASE_DIR,
        ".env"
    )
)

FIRECRAWL_API_KEY = os.getenv(
    "FIRECRAWL_API_KEY"
)

if not FIRECRAWL_API_KEY:
    raise ValueError(
        "\n"
        "Не найден FIRECRAWL_API_KEY.\n"
        "\n"
        "Проверь файл:\n"
        f"{os.path.join(BASE_DIR, '.env')}\n"
        "\n"
        "В нём должна быть строка:\n"
        "FIRECRAWL_API_KEY=твой_ключ\n"
    )


# ============================================================
# FIRECRAWL CLIENT
# ============================================================

firecrawl = Firecrawl(
    api_key=FIRECRAWL_API_KEY
)


# ============================================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ============================================================

def clean_text(value):
    """
    Безопасно превращает значение в строку.
    """

    if value is None:
        return ""

    return str(value).strip()


def get_clinic_value(clinic, *keys):
    """
    Пытается найти значение по нескольким возможным
    названиям поля.

    Например:
    get_clinic_value(clinic, "Название", "name")
    """

    for key in keys:

        value = clinic.get(key)

        if value is not None:

            value = clean_text(value)

            if value:
                return value

    return ""


def enrich_clinic_with_address(clinic):
    """Дополняет запись адресом из clean_clinics.json по 2GIS_ID."""

    clinic = dict(clinic)

    if get_clinic_value(clinic, "Адрес", "address"):
        return clinic

    clinic_id = clean_text(clinic.get("2GIS_ID"))

    if not clinic_id or not os.path.exists(CLINIC_ENRICHMENT_FILE):
        return clinic

    with open(CLINIC_ENRICHMENT_FILE, "r", encoding="utf-8") as file:
        clean_clinics = json.load(file)

    for candidate in clean_clinics:
        if clean_text(candidate.get("2GIS_ID")) == clinic_id:
            address = get_clinic_value(candidate, "Адрес", "address")

            if address:
                clinic["Адрес"] = address

            break

    return clinic


def build_search_query(clinic):
    """
    Формирует поисковый запрос для Firecrawl.
    """

    name = get_clinic_value(
        clinic,
        "Название",
        "name",
        "Название клиники"
    )

    city = get_clinic_value(
        clinic,
        "Город",
        "city"
    )

    address = get_clinic_value(
        clinic,
        "Адрес",
        "address"
    )

    parts = []

    if name:
        parts.append(name)

    if city:
        parts.append(city)

    if address:
        parts.append(address)

    return " ".join(parts)


def is_valid_url(url):
    """
    Проверяет, что URL действительно похож на ссылку.
    """

    if not url:
        return False

    url = url.lower().strip()

    return (
        url.startswith("http://")
        or url.startswith("https://")
    )


def is_probably_official_host(url):
    """Отсекает каталоги и соцсети перед обходом внутренних ссылок."""

    host = urlparse(url).netloc.lower()

    return bool(host) and not any(
        marker in host
        for marker in NON_OFFICIAL_HOST_MARKERS
    )


def is_excluded_source(url):
    """Проверяет, исключён ли домен до обращения к Firecrawl Scrape."""

    host = urlparse(url).netloc.lower().split(":")[0]

    return any(
        host == excluded or host.endswith(f".{excluded}")
        for excluded in EXCLUDED_SOURCE_HOSTS
    )


def is_scrapable_page_url(parsed_url):
    """Не отправляет в Firecrawl изображения и другие бинарные файлы."""

    path = parsed_url.path.lower()

    if path.endswith(NON_HTML_PATH_SUFFIXES):
        return False

    # Типовой URL-формат превью изображений на CMS-сайтах.
    if "/thumb/" in path or "/thumbnail/" in path:
        return False

    return True


def extract_priority_links(page, official_host):
    """Находит полезные внутренние ссылки в уже скачанной странице сайта."""

    base_url = page["url"]

    if not is_probably_official_host(base_url):
        return []

    base_host = urlparse(base_url).netloc.lower()

    if base_host != official_host:
        return []
    content = page.get("content", "")
    candidates = []

    for label, href in re.findall(r"\[([^\]]+)\]\(([^)]+)\)", content):
        url = urljoin(base_url, href.strip())
        parsed = urlparse(url)

        if parsed.scheme not in {"http", "https"}:
            continue

        if parsed.netloc.lower() != base_host:
            continue

        if not is_scrapable_page_url(parsed):
            continue

        base_without_fragment = urlparse(base_url)._replace(
            fragment=""
        ).geturl()
        url_without_fragment = parsed._replace(fragment="").geturl()

        if url_without_fragment == base_without_fragment:
            continue

        searchable = f"{label} {url}".lower()
        score = sum(
            keyword in searchable
            for keyword in DEEP_LINK_KEYWORDS
        )

        if score:
            candidates.append((score, url_without_fragment))

    unique = {}

    for score, url in candidates:
        unique[url] = max(score, unique.get(url, 0))

    return [
        url
        for score, url in sorted(
            ((score, url) for url, score in unique.items()),
            key=lambda item: (-item[0], item[1]),
        )
    ]


def wait_for_firecrawl_slot():
    """Соблюдает безопасную частоту вызовов Firecrawl."""

    elapsed = time.monotonic() - _last_firecrawl_call_at
    delay = FIRECRAWL_MIN_INTERVAL_SECONDS - elapsed

    if delay > 0:
        print(f"Ожидание лимита Firecrawl: {delay:.1f} сек...")
        time.sleep(delay)


def mark_firecrawl_call():
    global _last_firecrawl_call_at
    _last_firecrawl_call_at = time.monotonic()


def scrape_page(url):
    """Скачивает одну HTML-страницу с ограничением частоты запросов."""

    wait_for_firecrawl_slot()

    try:
        return firecrawl.scrape(
            url,
            formats=["markdown"]
        )
    finally:
        mark_firecrawl_call()


def is_rate_limit_error(error):
    error_text = str(error).lower()

    return "rate limit" in error_text or "429" in error_text


def parse_args():
    parser = argparse.ArgumentParser(
        description="Собрать источники Firecrawl для одной клиники."
    )
    parser.add_argument(
        "--clinic-index",
        type=int,
        default=CLINIC_INDEX,
        help="Индекс клиники в clinics_doctors.json (начинается с 0).",
    )
    parser.add_argument(
        "--output",
        help="Путь к JSON с источниками. По умолчанию firecrawl_test.json.",
    )
    parser.add_argument(
        "--input",
        help="Входной JSON очереди. По умолчанию clinics_doctors.json.",
    )
    return parser.parse_args()


# ============================================================
# MAIN
# ============================================================

def main():

    global CLINIC_INDEX, OUTPUT_FILE, INPUT_FILE

    args = parse_args()
    CLINIC_INDEX = args.clinic_index

    if args.output:
        OUTPUT_FILE = os.path.abspath(args.output)
    if args.input:
        INPUT_FILE = os.path.abspath(args.input)

    # ========================================================
    # ЗАГРУЖАЕМ КЛИНИКИ
    # ========================================================

    if not os.path.exists(INPUT_FILE):

        raise FileNotFoundError(
            "\n"
            "Не найден входной файл:\n"
            f"{INPUT_FILE}\n"
        )

    with open(
        INPUT_FILE,
        "r",
        encoding="utf-8"
    ) as f:

        clinics = json.load(f)


    # ========================================================
    # ПРОВЕРКА ДАННЫХ
    # ========================================================

    if not isinstance(clinics, list):

        raise ValueError(
            "clinics_doctors.json должен содержать список клиник."
        )

    if len(clinics) == 0:

        raise ValueError(
            "Файл clinics_doctors.json пуст."
        )


    print("=" * 70)
    print(
        f"Всего клиник в базе: {len(clinics)}"
    )
    print(
        f"Выбрана клиника №{CLINIC_INDEX + 1}"
    )
    print("=" * 70)


    # ========================================================
    # ПРОВЕРЯЕМ ИНДЕКС
    # ========================================================

    if CLINIC_INDEX < 0:

        raise IndexError(
            f"CLINIC_INDEX={CLINIC_INDEX} не может быть отрицательным."
        )

    if CLINIC_INDEX >= len(clinics):

        raise IndexError(
            f"CLINIC_INDEX={CLINIC_INDEX} выходит "
            f"за пределы списка из {len(clinics)} клиник."
        )


    # ========================================================
    # ВЫБИРАЕМ КЛИНИКУ
    # ========================================================

    clinic = enrich_clinic_with_address(
        clinics[CLINIC_INDEX]
    )


    name = get_clinic_value(
        clinic,
        "Название",
        "name",
        "Название клиники"
    )

    city = get_clinic_value(
        clinic,
        "Город",
        "city"
    )

    address = get_clinic_value(
        clinic,
        "Адрес",
        "address"
    )

    existing_site = get_clinic_value(
        clinic,
        "Сайт",
        "site",
        "website"
    )


    # ========================================================
    # ФОРМИРУЕМ ПОИСКОВЫЙ ЗАПРОС
    # ========================================================

    # The V2 queue intentionally includes multidisciplinary institutions.
    # The explicit specialty prevents search from researching the whole hospital.
    query = f"{build_search_query(clinic)} офтальмология"


    print()
    print(
        f"КЛИНИКА: {name or 'Неизвестная клиника'}"
    )

    print(
        f"ГОРОД: {city}"
    )

    print(
        f"АДРЕС: {address}"
    )

    print(
        f"ТЕКУЩАЯ ССЫЛКА: {existing_site}"
    )

    print()
    print(
        f"ПОИСК: {query}"
    )


    if not query:

        raise ValueError(
            "Не удалось сформировать поисковый запрос."
        )


    # ========================================================
    # FIRECRAWL SEARCH
    # ========================================================

    print()
    print("=" * 70)
    print("ПОИСК ИСТОЧНИКОВ")
    print("=" * 70)


    try:

        wait_for_firecrawl_slot()

        try:
            search = firecrawl.search(
                query,
                limit=SEARCH_LIMIT
            )
        finally:
            mark_firecrawl_call()

    except Exception as error:

        print()
        print("ОШИБКА FIRECRAWL SEARCH:")
        print(error)

        raise


    # ========================================================
    # ПОЛУЧАЕМ РЕЗУЛЬТАТЫ
    # ========================================================

    results = search.web or []


    print(
        f"Найдено результатов: {len(results)}"
    )


    # ========================================================
    # SCRAPE СТРАНИЦ
    # ========================================================

    raw_pages = []

    seen_urls = set()


    for i, result in enumerate(results, 1):

        url = getattr(
            result,
            "url",
            None
        )

        title = getattr(
            result,
            "title",
            ""
        )

        url = clean_text(url)
        title = clean_text(title)


        # ----------------------------------------------------
        # Проверяем URL
        # ----------------------------------------------------

        if not is_valid_url(url):

            print()
            print(
                f"[{i}/{len(results)}] "
                f"Пропуск: некорректный URL"
            )

            continue


        # ----------------------------------------------------
        # Не расходуем Scrape на исключённые сети клиник
        # ----------------------------------------------------

        if is_excluded_source(url):

            print()
            print(
                f"[{i}/{len(results)}] "
                f"Пропуск исключённого источника: {url}"
            )

            continue


        # ----------------------------------------------------
        # Убираем дубликаты
        # ----------------------------------------------------

        if url in seen_urls:

            print()
            print(
                f"[{i}/{len(results)}] "
                f"Пропуск дубликата: {url}"
            )

            continue


        seen_urls.add(url)


        print()
        print(
            f"[{i}/{len(results)}] {url}"
        )


        # ====================================================
        # SCRAPE
        # ====================================================

        try:

            scraped = scrape_page(
                url
            )

            markdown = getattr(
                scraped,
                "markdown",
                ""
            )

            markdown = clean_text(
                markdown
            )


            # ------------------------------------------------
            # Если контент пустой
            # ------------------------------------------------

            if not markdown:

                print(
                    "Получено: 0 символов"
                )

                print(
                    "Страница пропущена — "
                    "Firecrawl не вернул текст."
                )

                continue


            print(
                f"Получено: {len(markdown)} символов"
            )


            # ------------------------------------------------
            # Сохраняем страницу
            # ------------------------------------------------

            raw_pages.append({

                "title": title,

                "url": url,

                "content": markdown

            })


        except Exception as error:

            print(
                f"Ошибка scraping: {error}"
            )

            if is_rate_limit_error(error):
                print(
                    "Достигнут лимит Firecrawl. "
                    "Оставшиеся страницы в этом прогоне не запрашиваются."
                )
                break

            continue


    # ========================================================
    # ВНУТРЕННИЕ СТРАНИЦЫ ОФИЦИАЛЬНОГО САЙТА
    # ========================================================

    # Используем только ссылки из уже скачанных страниц. Это не создаёт новый
    # Firecrawl Search, но добавляет до DEEP_SCRAPE_LIMIT точечных Scrape.
    deep_urls = []

    # В результатах поиска бывает несколько похожих клиник или агрегаторов.
    # Углубляемся только в первый вероятный официальный домен, а не во все.
    primary_official_host = next(
        (
            urlparse(page["url"]).netloc.lower()
            for page in raw_pages
            if is_probably_official_host(page["url"])
        ),
        None,
    )

    for page in raw_pages:
        for url in extract_priority_links(page, primary_official_host):
            if url not in seen_urls and url not in deep_urls:
                deep_urls.append(url)

    deep_urls = deep_urls[:DEEP_SCRAPE_LIMIT]

    if deep_urls:
        print()
        print("=" * 70)
        print("ВНУТРЕННИЕ СТРАНИЦЫ ОФИЦИАЛЬНОГО САЙТА")
        print("=" * 70)

    for i, url in enumerate(deep_urls, 1):
        print()
        print(f"[{i}/{len(deep_urls)}] {url}")

        try:
            scraped = scrape_page(
                url
            )
            markdown = clean_text(
                getattr(scraped, "markdown", "")
            )

            if not markdown:
                print("Получено: 0 символов — страница пропущена")
                continue

            raw_pages.append({
                "title": "Внутренняя страница официального сайта",
                "url": url,
                "content": markdown,
            })
            seen_urls.add(url)
            print(f"Получено: {len(markdown)} символов")

        except Exception as error:
            print(f"Ошибка scraping: {error}")

            if is_rate_limit_error(error):
                print(
                    "Достигнут лимит Firecrawl. "
                    "Оставшиеся внутренние страницы пропущены."
                )
                break

            continue


    # ========================================================
    # ФОРМИРУЕМ JSON
    # ========================================================

    output = {

        "clinic": clinic,

        "pages": raw_pages

    }


    # ========================================================
    # СОЗДАЁМ DATA ЕСЛИ ЕГО НЕТ
    # ========================================================

    data_dir = os.path.dirname(
        OUTPUT_FILE
    )

    os.makedirs(
        data_dir,
        exist_ok=True
    )


    # ========================================================
    # СОХРАНЯЕМ
    # ========================================================

    with open(
        OUTPUT_FILE,
        "w",
        encoding="utf-8"
    ) as f:

        json.dump(
            output,
            f,
            ensure_ascii=False,
            indent=2
        )


    # ========================================================
    # ИТОГ
    # ========================================================

    print()
    print("=" * 70)
    print("ГОТОВО")
    print("=" * 70)

    print(
        f"Клиника: "
        f"{name or 'Неизвестная клиника'}"
    )

    print(
        f"Город: {city}"
    )

    print(
        f"Найдено результатов поиска: "
        f"{len(results)}"
    )

    print(
        f"Источников собрано: "
        f"{len(raw_pages)}"
    )

    print()
    print(
        "Результат сохранён:"
    )

    print(
        OUTPUT_FILE
    )


# ============================================================
# ЗАПУСК
# ============================================================

if __name__ == "__main__":

    main()
