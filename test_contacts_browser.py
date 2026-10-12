from playwright.sync_api import sync_playwright

GIS_ID = "70000001018106739"
CITY = "astana"

url = f"https://2gis.kz/{CITY}/firm/{GIS_ID}"

with sync_playwright() as p:

    browser = p.chromium.launch(headless=False)
    page = browser.new_page()

    print("Открываю:", url)

    page.goto(
        url,
        wait_until="domcontentloaded",
        timeout=30000
    )

    page.wait_for_timeout(3000)

    print("\n" + "=" * 60)
    print("ССЫЛКИ НА СТРАНИЦЕ")
    print("=" * 60)

    links = page.locator("a")

    for i in range(links.count()):

        link = links.nth(i)

        href = link.get_attribute("href")
        text = link.inner_text().strip()

        if href:
            print(f"TEXT: {text}")
            print(f"HREF: {href}")
            print("-" * 40)

    browser.close()