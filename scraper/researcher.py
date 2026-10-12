import json
import time
from urllib.parse import urljoin, urlparse

from playwright.sync_api import sync_playwright


INPUT_FILE = "data/eye_clinics.json"
OUTPUT_FILE = "data/clinic_research.json"

MAX_PAGES = 30


KEYWORDS = {
    "doctors": [
        "врач",
        "врачи",
        "специалист",
        "специалисты",
        "доктор",
        "команда",
        "офтальмолог",
        "doctor",
        "doctors",
        "team",
        "specialist",
    ],

    "services": [
        "услуги",
        "направления",
        "лечение",
        "диагностика",
        "services",
        "treatment",
    ],

    "operations": [
        "операци",
        "хирург",
        "хирургия",
        "катаракт",
        "лазерн",
        "коррекци",
        "витрэктом",
        "operation",
        "surgery",
    ],

    "prices": [
        "цены",
        "прайс",
        "стоимость",
        "price",
        "prices",
    ],
}


def normalize_url(url):
    if not url:
        return None

    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    return url.rstrip("/")


def same_domain(url, base_url):
    return (
        urlparse(url).netloc.replace("www.", "")
        == urlparse(base_url).netloc.replace("www.", "")
    )


def classify_link(text, url):
    value = f"{text} {url}".lower()

    categories = []

    for category, words in KEYWORDS.items():

        if any(word in value for word in words):
            categories.append(category)

    return categories


def extract_page(page, url):
    try:
        title = page.title()

        text = page.locator("body").inner_text()

        links = []

        for i in range(page.locator("a[href]").count()):

            try:
                link = page.locator("a[href]").nth(i)

                href = link.get_attribute("href")
                text_link = link.inner_text().strip()

                if not href:
                    continue

                full_url = urljoin(url, href)

                if not same_domain(full_url, url):
                    continue

                links.append({
                    "url": full_url,
                    "text": text_link,
                    "categories": classify_link(
                        text_link,
                        full_url
                    )
                })

            except Exception:
                continue

        return {
            "url": url,
            "title": title,
            "text": text,
            "links": links
        }

    except Exception as error:

        print("Ошибка страницы:", error)

        return None


def research_clinic(page, clinic):

    name = clinic.get("Название", "")

    websites = clinic.get("Сайт", [])

    if isinstance(websites, str):
        websites = [websites]

    if not websites:
        print("❌ Нет сайта")
        return None

    website = normalize_url(websites[0])

    print()
    print("=" * 70)
    print("КЛИНИКА:", name)
    print("САЙТ:", website)
    print("=" * 70)

    visited = set()
    queue = [website]

    pages = []

    while queue and len(visited) < MAX_PAGES:

        url = queue.pop(0)

        url = url.split("#")[0].rstrip("/")

        if url in visited:
            continue

        visited.add(url)

        print(
            f"[{len(visited)}/{MAX_PAGES}] "
            f"{url}"
        )

        try:

            page.goto(
                url,
                wait_until="domcontentloaded",
                timeout=25000
            )

            page.wait_for_timeout(1500)

            data = extract_page(page, url)

            if not data:
                continue

            pages.append(data)

            # Добавляем интересные страницы
            for link in data["links"]:

                if link["url"] in visited:
                    continue

                if link["categories"]:
                    queue.append(link["url"])

        except Exception as error:

            print("  ⚠️ Ошибка:", error)

    # Собираем страницы по категориям

    doctors = []
    services = []
    operations = []
    prices = []

    for page_data in pages:

        categories = set()

        for link in page_data["links"]:
            categories.update(link["categories"])

        # Также анализируем сам URL и title
        categories.update(
            classify_link(
                page_data["title"],
                page_data["url"]
            )
        )

        if "doctors" in categories:
            doctors.append(page_data)

        if "services" in categories:
            services.append(page_data)

        if "operations" in categories:
            operations.append(page_data)

        if "prices" in categories:
            prices.append(page_data)

    return {
        "Название": name,
        "Город": clinic.get("Город"),
        "Сайт": website,

        "Страниц_просмотрено": len(pages),

        "Страницы_врачей": doctors,
        "Страницы_услуг": services,
        "Страницы_операций": operations,
        "Страницы_цен": prices,

        "Все_страницы": pages
    }


def main():

    with open(
        INPUT_FILE,
        "r",
        encoding="utf-8"
    ) as f:

        clinics = json.load(f)

    # Для первого теста берём одну клинику
    clinic = clinics[0]

    with sync_playwright() as p:

        browser = p.chromium.launch(
            headless=False
        )

        page = browser.new_page()

        try:

            result = research_clinic(
                page,
                clinic
            )

        finally:

            browser.close()

    if result:

        with open(
            OUTPUT_FILE,
            "w",
            encoding="utf-8"
        ) as f:

            json.dump(
                result,
                f,
                ensure_ascii=False,
                indent=2
            )

        print()
        print("=" * 70)
        print("ГОТОВО")
        print(
            "Просмотрено страниц:",
            result["Страниц_просмотрено"]
        )
        print(
            "Страниц врачей:",
            len(result["Страницы_врачей"])
        )
        print(
            "Страниц услуг:",
            len(result["Страницы_услуг"])
        )
        print(
            "Страниц операций:",
            len(result["Страницы_операций"])
        )
        print(
            "Страниц цен:",
            len(result["Страницы_цен"])
        )
        print()
        print(
            "Результат:",
            OUTPUT_FILE
        )


if __name__ == "__main__":
    main()