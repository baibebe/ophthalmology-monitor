from playwright.sync_api import sync_playwright

print("1")

with sync_playwright() as p:
    print("2")

    browser = p.chromium.launch(headless=False)

    print("3")

    page = browser.new_page()
    page.goto("https://2gis.kz")

    print("4")

    page.wait_for_timeout(5000)

    browser.close()

print("5")