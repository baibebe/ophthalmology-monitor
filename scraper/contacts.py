import json
import re
import time
import base64
from urllib.parse import urlparse, unquote, parse_qs

from playwright.sync_api import sync_playwright


INPUT_FILE = "data/final_clinics.json"
OUTPUT_FILE = "data/clinics_full_contacts.json"

# None = обрабатываем всех, число = только первые N (для теста)
LIMIT = None

# Мусорные служебные домены 2GIS, которые никогда не сохраняем как контакт
GARBAGE_DOMAINS = [
    "redirect.2gis.com",
    "account.2gis.com",
    "2gis.onelink.me",
    "law.2gis.kz",
    "dev.2gis.ru",
    "info.2gis.kz",
    "content.2gis.ru",
    "help.2gis.ru",
]


def decode_2gis_link(href):
    """
    Достаёт настоящий URL из служебной ссылки link.2gis.com.
    Формат: https://link.2gis.com/4.2/<hash>/<base64>
    В base64 первой строкой (до \n) лежит реальный адрес,
    дальше идёт трекинговый JSON — его игнорируем.
    """
    try:
        # Берём всё, что идёт после /4.2/<hash>/ — целиком, без split('/'),
        # т.к. сам base64 может содержать символ '/' и обрезал бы строку.
        match = re.search(r"link\.2gis\.com/[^/]+/[^/]+/(.+)$", href)
        if not match:
            return None

        b64_raw = unquote(match.group(1))
        padding = "=" * (-len(b64_raw) % 4)
        decoded = base64.b64decode(b64_raw + padding).decode("utf-8", errors="ignore")
        real_url = decoded.split("\n")[0].strip()
        return real_url
    except Exception:
        return None


def is_garbage(url):
    url_lower = url.lower()
    return any(domain in url_lower for domain in GARBAGE_DOMAINS)


def classify_contact(real_url):
    """
    По реальному (раскодированному) URL определяет тип контакта.
    Возвращает (тип, значение) или None, если контакт не нужен.
    """
    if not real_url:
        return None

    url_lower = real_url.lower()

    if is_garbage(url_lower):
        return None

    if "wa.me" in url_lower or "api.whatsapp.com" in url_lower:
        parsed = urlparse(real_url)

        if "api.whatsapp.com" in url_lower:
            # номер лежит в query (?phone=...), а не в path
            query = parse_qs(parsed.query)
            phone = query.get("phone", [None])[0]
            if not phone:
                return None
            return ("WhatsApp", f"https://wa.me/{phone}")

        # wa.me/<номер>?text=... — номер уже в path, просто убираем query
        clean = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
        return ("WhatsApp", clean)

    if "instagram.com" in url_lower:
        return ("Instagram", real_url)

    if "facebook.com" in url_lower or "youtube.com" in url_lower:
        return None

    # всё остальное реальное — считаем сайтом клиники
    return ("Сайт", real_url)


def extract_href_contact(href):
    """
    Обрабатывает один href со страницы карточки клиники.
    Возвращает (тип, значение) или None.
    """
    if not href:
        return None

    if href.startswith("mailto:"):
        email = href.replace("mailto:", "").strip()
        return ("Email", email)

    if "link.2gis.com" in href:
        real_url = decode_2gis_link(href)
        return classify_contact(real_url)

    # прямые ссылки (на случай, если 2GIS отдаст их без обёртки)
    if href.startswith("http"):
        return classify_contact(href)

    return None


def collect_contacts():

    print("==========================================")
    print("ЗАПУСК CONTACTS")
    print("==========================================")

    with open(INPUT_FILE, "r", encoding="utf-8") as f:
        clinics = json.load(f)

    print(f"Всего клиник: {len(clinics)}")

    # --------------------------------------
    # Resume: если файл с результатами уже есть —
    # продолжаем с того места, где остановились
    # --------------------------------------

    results = []
    done_ids = set()

    try:
        with open(OUTPUT_FILE, "r", encoding="utf-8") as f:
            results = json.load(f)
            done_ids = {r.get("2GIS_ID") for r in results}
        print(f"Найден прогресс: уже обработано {len(done_ids)} клиник")
    except FileNotFoundError:
        pass

    city_urls = {
        "Астана": "astana", "Алматы": "almaty", "Кокшетау": "kokshetau",
        "Степногорск": "stepnogorsk", "Актобе": "aktobe", "Алга": "alga",
        "Кандыагаш": "kandyagash", "Конаев": "konaev", "Каскелен": "kaskelen",
        "Есик": "esik", "Талгар": "talgar", "Атырау": "atyrau",
        "Уральск": "uralsk", "Жамбыл": "zhambyl", "Тараз": "taraz",
        "Караганда": "karaganda", "Темиртау": "temirtau", "Балхаш": "balhash",
        "Жезказган": "zhezkazgan", "Сатпаев": "satpaev", "Каражал": "karazhal",
        "Костанай": "kostanay", "Рудный": "rudny", "Лисаковск": "lisakovsk",
        "Кызылорда": "kyzylorda", "Актау": "aktau", "Жанаозен": "zhanaozen",
        "Туркестан": "turkestan", "Кентау": "kentau", "Шымкент": "shymkent",
        "Павлодар": "pavlodar", "Экибастуз": "ekibastuz", "Аксу": "aksu",
        "Петропавловск": "petropavlovsk", "Усть-Каменогорск": "ust-kamenogorsk",
        "Риддер": "ridder", "Семей": "semey", "Курчатов": "kurchatov",
        "Талдыкорган": "taldykorgan", "Текели": "tekeli",
    }

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        try:
            clinics_to_process = clinics if LIMIT is None else clinics[:LIMIT]

            for index, clinic in enumerate(clinics_to_process, start=1):

                name = clinic.get("Название", "")
                city = clinic.get("Город", "")
                gis_id = clinic.get("2GIS_ID", "")

                if gis_id in done_ids:
                    continue

                print()
                print("=" * 60)
                print(f"[{index}/{len(clinics_to_process)}] {name}")

                city_slug = city_urls.get(city)
                if not city_slug:
                    print(f"Неизвестный город: {city}")
                    continue

                url = f"https://2gis.kz/{city_slug}/firm/{gis_id}"
                print(f"URL: {url}")

                contact_result = {
                    "Название": name,
                    "Город": city,
                    "2GIS_ID": gis_id,
                    "Email": None,
                    "Сайт": None,
                    "Instagram": None,
                    "WhatsApp": None,
                }

                try:
                    page.goto(url, wait_until="domcontentloaded", timeout=30000)
                    page.wait_for_timeout(3000)

                    links = page.locator("a")
                    count = links.count()

                    for i in range(count):
                        href = links.nth(i).get_attribute("href")
                        parsed_contact = extract_href_contact(href)

                        if parsed_contact:
                            field, value = parsed_contact
                            # не перезаписываем, если уже нашли значение
                            if not contact_result.get(field):
                                contact_result[field] = value

                    print(json.dumps(contact_result, ensure_ascii=False, indent=2))

                except Exception as e:
                    print(f"ОШИБКА: {e}")

                results.append(contact_result)
                done_ids.add(gis_id)

                # сохраняем прогресс после каждой клиники —
                # чтобы не потерять всё при обрыве/ошибке
                with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
                    json.dump(results, f, ensure_ascii=False, indent=2)

                time.sleep(1)

        finally:
            browser.close()

    print()
    print("ГОТОВО. Всего в файле:", len(results))
    print("Файл:", OUTPUT_FILE)


if __name__ == "__main__":
    collect_contacts()