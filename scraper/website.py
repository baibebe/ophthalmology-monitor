import json
import time
from urllib.parse import urljoin, urlparse

from playwright.sync_api import sync_playwright


INPUT_FILE = "data/eye_clinics.json"
OUTPUT_FILE = "data/clinics_doctors.json"


# Слова, по которым ищем страницы врачей
DOCTOR_WORDS = [
    "врач",
    "врачи",
    "специалист",
    "специалисты",
    "doctor",
    "doctors",
    "команда",
    "наши специалисты",
    "наши врачи",
]


def normalize_url(url):
    if not url:
        return None

    url = url.strip()

    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    return url.rstrip("/")


def get_site_links(page, base_url):
    """
    Получаем ссылки с сайта и ищем среди них страницу врачей.
    """

    links = page.locator("a[href]")

    doctor_pages = []

    base_domain = urlparse(base_url).netloc.replace("www.", "")

    for i in range(links.count()):

        try:
            href = links.nth(i).get_attribute("href")
            text = links.nth(i).inner_text().strip().lower()

            if not href:
                continue

            full_url = urljoin(base_url, href)

            parsed = urlparse(full_url)

            # Не уходим на чужие сайты
            domain = parsed.netloc.replace("www.", "")

            if domain != base_domain:
                continue

            full_lower = full_url.lower()

            # Проверяем текст ссылки и URL
            if any(word in text for word in DOCTOR_WORDS) or any(
                word in full_lower for word in DOCTOR_WORDS
            ):
                if full_url not in doctor_pages:
                    doctor_pages.append(full_url)

        except Exception:
            continue

    return doctor_pages


def extract_doctors(page):
    """
    Пытаемся найти карточки врачей.
    """

    doctors = []

    # Наиболее распространённые варианты карточек
    selectors = [
        "[class*='doctor']",
        "[class*='Doctor']",
        "[class*='doctor-card']",
        "[class*='doctor_card']",
        "[class*='specialist']",
        "[class*='Specialist']",
        "[class*='employee']",
        "[class*='team']",
    ]

    cards = []

    for selector in selectors:

        try:
            count = page.locator(selector).count()

            if count > 0:
                cards = page.locator(selector)
                break

        except Exception:
            continue

    if not cards:
        return doctors

    for i in range(cards.count()):

        try:
            card = cards.nth(i)

            text = card.inner_text().strip()

            if not text:
                continue

            lines = [
                line.strip()
                for line in text.split("\n")
                if line.strip()
            ]

            if not lines:
                continue

            name = lines[0]

            # Отбрасываем очевидно не врачебные блоки
            if len(name) < 3:
                continue

            doctor = {
                "Имя": name,
                "Должность": "",
                "Специализация": "",
                "Стаж": "",
            }

            # Пытаемся найти отдельные элементы
            full_text = " ".join(lines)

            lower_text = full_text.lower()

            # Должность
            position_words = [
                "врач",
                "офтальмолог",
                "хирург",
                "окулист",
                "специалист",
                "медицинский директор",
                "заведующий",
            ]

            for line in lines[1:]:
                line_lower = line.lower()

                if any(word in line_lower for word in position_words):

                    doctor["Должность"] = line
                    break

            # Стаж
            for line in lines[1:]:

                line_lower = line.lower()

                if (
                    "стаж" in line_lower
                    or "лет" in line_lower
                ):
                    doctor["Стаж"] = line
                    break

            # Специализация
            specialization_words = [
                "специализация",
                "направление",
                "занимается",
                "профиль",
            ]

            for line in lines[1:]:

                line_lower = line.lower()

                if any(
                    word in line_lower
                    for word in specialization_words
                ):
                    doctor["Специализация"] = line
                    break

            doctors.append(doctor)

        except Exception:
            continue

    return doctors


def process_clinic(page, clinic):

    name = clinic.get("Название", "")
    websites = clinic.get("Сайт", [])

    if isinstance(websites, str):
        websites = [websites]

    if not websites:
        print("Сайт отсутствует")
        return clinic

    website = normalize_url(websites[0])

    if not website:
        return clinic

    print(f"Сайт: {website}")

    try:

        page.goto(
            website,
            wait_until="domcontentloaded",
            timeout=30000
        )

        page.wait_for_timeout(3000)

        print("Главная открыта")

        # Ищем страницы врачей
        doctor_pages = get_site_links(
            page,
            website
        )

        print(
            f"Найдено страниц врачей: "
            f"{len(doctor_pages)}"
        )

        doctors = []

        # Сначала пробуем саму главную
        doctors.extend(
            extract_doctors(page)
        )

        # Затем найденные страницы
        for doctor_url in doctor_pages[:5]:

            try:

                print(
                    f"  → Страница врачей: "
                    f"{doctor_url}"
                )

                page.goto(
                    doctor_url,
                    wait_until="domcontentloaded",
                    timeout=20000
                )

                page.wait_for_timeout(2000)

                found = extract_doctors(page)

                doctors.extend(found)

            except Exception as error:

                print(
                    f"  Ошибка страницы: {error}"
                )

        # Убираем дубли врачей
        unique_doctors = []
        seen = set()

        for doctor in doctors:

            key = (
                doctor.get("Имя", "").strip().lower(),
                doctor.get("Должность", "").strip().lower()
            )

            if not key[0]:
                continue

            if key in seen:
                continue

            seen.add(key)
            unique_doctors.append(doctor)

        clinic["Врачи"] = unique_doctors
        clinic["Количество_врачей"] = len(
            unique_doctors
        )

        print(
            f"Найдено врачей: "
            f"{len(unique_doctors)}"
        )

    except Exception as error:

        print(f"Ошибка сайта: {error}")

        clinic["Врачи"] = []
        clinic["Количество_врачей"] = 0

    return clinic


def main():

    with open(
        INPUT_FILE,
        "r",
        encoding="utf-8"
    ) as f:
        clinics = json.load(f)

    print("=" * 60)
    print("СБОР ВРАЧЕЙ С САЙТОВ")
    print("=" * 60)

    print(
        f"Всего клиник: {len(clinics)}"
    )

    with sync_playwright() as p:

        browser = p.chromium.launch(
            headless=False
        )

        page = browser.new_page()

        try:

            for index, clinic in enumerate(
                clinics,
                start=1
            ):

                print()
                print("=" * 60)

                print(
                    f"[{index}/{len(clinics)}] "
                    f"{clinic.get('Название')}"
                )

                process_clinic(
                    page,
                    clinic
                )

                # Сохраняем после каждой клиники
                with open(
                    OUTPUT_FILE,
                    "w",
                    encoding="utf-8"
                ) as f:

                    json.dump(
                        clinics,
                        f,
                        ensure_ascii=False,
                        indent=2
                    )

                time.sleep(1)

        finally:

            browser.close()

    print()
    print("=" * 60)
    print("ГОТОВО")
    print(
        f"Результат: {OUTPUT_FILE}"
    )


if __name__ == "__main__":
    main()