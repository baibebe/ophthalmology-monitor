import json
import time
from playwright.sync_api import sync_playwright


def collect_phones(
    input_file="data/clean_clinics.json",
    output_file="data/clinics_details.json"
):

    print("ФУНКЦИЯ collect_phones ЗАПУЩЕНА")

    # Загружаем список клиник
    with open(input_file, "r", encoding="utf-8") as f:
        clinics = json.load(f)

    # Загружаем существующие результаты
    try:
        with open(output_file, "r", encoding="utf-8") as f:
            results = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        results = []

    # ВАЖНО:
    # обработанной считаем только клинику,
    # у которой уже есть поле "Телефоны"
    processed_ids = {
        clinic.get("2GIS_ID")
        for clinic in results
        if "Телефоны" in clinic
    }

    print(f"Всего клиник: {len(clinics)}")
    print(f"Уже имеют телефоны: {len(processed_ids)}")
    print(f"Осталось обработать: {len(clinics) - len(processed_ids)}")

    with sync_playwright() as p:

        browser = p.chromium.launch(headless=False)
        page = browser.new_page()

        try:

            for index, clinic in enumerate(clinics, start=1):

                gis_id = clinic.get("2GIS_ID")
                name = clinic.get("Название")

                if not gis_id:
                    print(f"[{index}/{len(clinics)}] {name} — нет ID")
                    continue

                # Уже обработана именно телефоном
                if gis_id in processed_ids:
                    continue

                print()
                print("=" * 60)
                print(f"[{index}/{len(clinics)}] {name}")
                print(f"2GIS ID: {gis_id}")

                city = clinic.get("Город", "Астана")

                city_urls = {
                    "Астана": "astana",
                    "Алматы": "almaty",
                    "Кокшетау": "kokshetau",
                    "Степногорск": "stepnogorsk",
                    "Актобе": "aktobe",
                    "Алга": "alga",
                    "Кандыагаш": "kandyagash",
                    "Конаев": "konaev",
                    "Каскелен": "kaskelen",
                    "Есик": "esik",
                    "Талгар": "talgar",
                    "Атырау": "atyrau",
                    "Уральск": "uralsk",
                    "Жамбыл": "zhambyl",
                    "Тараз": "taraz",
                    "Караганда": "karaganda",
                    "Темиртау": "temirtau",
                    "Балхаш": "balhash",
                    "Жезказган": "zhezkazgan",
                    "Сатпаев": "satpaev",
                    "Каражал": "karazhal",
                    "Костанай": "kostanay",
                    "Рудный": "rudny",
                    "Лисаковск": "lisakovsk",
                    "Кызылорда": "kyzylorda",
                    "Актау": "aktau",
                    "Жанаозен": "zhanaozen",
                    "Туркестан": "turkestan",
                    "Кентау": "kentau",
                    "Шымкент": "shymkent",
                    "Павлодар": "pavlodar",
                    "Экибастуз": "ekibastuz",
                    "Аксу": "aksu",
                    "Петропавловск": "petropavlovsk",
                    "Усть-Каменогорск": "ust-kamenogorsk",
                    "Риддер": "ridder",
                    "Семей": "semey",
                    "Курчатов": "kurchatov",
                    "Талдыкорган": "taldykorgan",
                    "Текели": "tekeli"
                }

                city_slug = city_urls.get(city)

                if not city_slug:
                    print(f"Неизвестный город: {city}")
                    continue

                url = f"https://2gis.kz/{city_slug}/firm/{gis_id}"

                try:

                    page.goto(
                        url,
                        wait_until="domcontentloaded",
                        timeout=30000
                    )

                    print("Страница открыта")

                    page.wait_for_timeout(2500)

                    # Кнопка "Показать телефон"
                    phone_button = page.get_by_text(
                        "Показать телефон",
                        exact=True
                    )

                    if phone_button.count() > 0:

                        print("Кнопка найдена")

                        phone_button.first.click()

                        print("Телефон раскрыт")

                        page.wait_for_timeout(1000)

                    else:
                        print("Кнопка «Показать телефон» не найдена")

                    # Ищем tel-ссылки
                    phone_links = page.locator(
                        'a[href^="tel:"]'
                    )

                    phones = []

                    count = phone_links.count()

                    print(f"Найдено телефонных ссылок: {count}")

                    for i in range(count):

                        href = phone_links.nth(i).get_attribute("href")

                        if href:

                            phone = href.replace("tel:", "").strip()

                            if phone and phone not in phones:
                                phones.append(phone)

                    if phones:
                        print("Телефоны:", phones)
                    else:
                        print("Телефон не найден")

                    # ==========================================
                    # ИЩЕМ INSTAGRAM / WHATSAPP / САЙТ
                    # ==========================================

                    instagram = []
                    whatsapp = []
                    websites = []

                    links = page.locator("a[href]")
                    count = links.count()

                    for i in range(count):

                        href = links.nth(i).get_attribute("href")

                        if not href:
                            continue

                        href = href.strip()

                        href_lower = href.lower()

                        # Instagram
                        if "instagram.com" in href_lower:

                            if href not in instagram:
                                instagram.append(href)

                        # WhatsApp
                        elif (
                            "wa.me" in href_lower
                            or "whatsapp.com" in href_lower
                        ):

                            if href not in whatsapp:
                                whatsapp.append(href)

                        # Сайт
                        elif (
                            href.startswith("http")
                            and "2gis." not in href_lower
                            and "instagram.com" not in href_lower
                            and "whatsapp.com" not in href_lower
                            and "wa.me" not in href_lower
                        ):

                            if href not in websites:
                                websites.append(href)


                    print("Instagram:", instagram)
                    print("WhatsApp:", whatsapp)
                    print("Сайты:", websites)


                    # Ищем старую запись с таким ID
                    existing_index = None

                    for i, old_clinic in enumerate(results):

                        if old_clinic.get("2GIS_ID") == gis_id:
                            existing_index = i
                            break

                    # Берём старые данные и добавляем телефон
                    result = clinic.copy()

                    result["Телефоны"] = phones
                    result["Instagram"] = instagram
                    result["WhatsApp"] = whatsapp
                    result["Сайт"] = websites

                    if existing_index is not None:

                        results[existing_index] = result

                    else:

                        results.append(result)

                    processed_ids.add(gis_id)

                    # Сохраняем после каждой клиники
                    with open(
                        output_file,
                        "w",
                        encoding="utf-8"
                    ) as f:

                        json.dump(
                            results,
                            f,
                            ensure_ascii=False,
                            indent=2
                        )

                    print("Сохранено.")

                    time.sleep(1)

                except Exception as e:

                    print(f"ОШИБКА: {e}")

        finally:

            browser.close()

    print()
    print("=" * 60)
    print("ГОТОВО")
    print(f"Всего записей: {len(results)}")
    print(f"Файл: {output_file}")