
import requests

from config.config import DGIS_API_KEY


# ==========================================
# НАСТРОЙКИ ЛИМИТА
# ==========================================

# Сколько запросов осталось на данный момент
REQUESTS_REMAINING = 268

# Оставляем запас, чтобы не потратить всё
REQUESTS_RESERVE = 30

# Максимум страниц для одного поискового запроса
MAX_PAGES = 5

# Количество результатов на странице
PAGE_SIZE = 10


# ==========================================
# ПОИСКОВЫЕ ЗАПРОСЫ
# ==========================================

SEARCH_QUERIES = [
    "офтальмолог",
    "офтальмологическая клиника",
    "офтальмологический центр",
    "глазная клиника",
    "центр зрения"
]


# ==========================================
# ПОИСК
# ==========================================

def search_clinics(city):

    global REQUESTS_REMAINING

    url = "https://catalog.api.2gis.com/3.0/items"

    all_clinics = []
    seen_ids = set()

    print()
    print(f"Ищу в городе: {city}")

    for query in SEARCH_QUERIES:

        # --------------------------------------
        # Проверяем лимит
        # --------------------------------------

        if REQUESTS_REMAINING <= REQUESTS_RESERVE:

            print()
            print("⚠️ Достигнут резерв API.")
            print("Останавливаем сбор.")

            return all_clinics

        print()
        print(f"  Запрос: {query}")

        query_reached_limit = False

        # --------------------------------------
        # Страницы 1–5
        # --------------------------------------

        for page in range(1, MAX_PAGES + 1):

            if REQUESTS_REMAINING <= REQUESTS_RESERVE:

                print()
                print("⚠️ Остался только резерв API.")
                return all_clinics

            print(
                f"    Страница: {page} "
                f"(осталось запросов: "
                f"{REQUESTS_REMAINING})"
            )

            params = {
                "q": f"{query} {city}",
                "key": DGIS_API_KEY,
                "page_size": PAGE_SIZE,
                "page": page
            }

            try:

                response = requests.get(
                    url,
                    params=params,
                    timeout=20
                )

                REQUESTS_REMAINING -= 1

                data = response.json()

            except Exception as error:

                print(
                    f"    Ошибка запроса: {error}"
                )

                break

            # --------------------------------------
            # Проверяем API
            # --------------------------------------

            if data.get("meta", {}).get("code") != 200:

                print(
                    "    Ошибка API:",
                    data.get("meta", {}).get(
                        "error",
                        {}
                    )
                )

                break

            clinics = (
                data
                .get("result", {})
                .get("items", [])
            )

            # --------------------------------------
            # Нет результатов
            # --------------------------------------

            if not clinics:

                break

            # --------------------------------------
            # Добавляем клиники
            # --------------------------------------

            for clinic in clinics:

                clinic_id = clinic.get("id")

                if clinic_id:

                    if clinic_id in seen_ids:
                        continue

                    seen_ids.add(clinic_id)

                # Запоминаем город
                clinic["Город"] = city

                # Запоминаем поисковый запрос
                clinic["Источник_поиска"] = query

                all_clinics.append(clinic)

            print(
                f"    Получено: {len(clinics)}"
            )

            # --------------------------------------
            # Если получили меньше 10,
            # дальше страниц нет
            # --------------------------------------

            if len(clinics) < PAGE_SIZE:

                break

            # Если получили ровно 10,
            # значит потенциально есть ещё
            # результаты.
            #
            # Если дошли до страницы 5,
            # запрос упёрся в лимит 50.

            if page == MAX_PAGES:

                query_reached_limit = True

        # --------------------------------------
        # Если запрос не упёрся в 50,
        # дополнительные запросы не нужны.
        #
        # Если упёрся — пробуем следующий
        # поисковый запрос.
        # --------------------------------------

        if not query_reached_limit:

            break

    print()
    print(
        f"Итого уникальных в {city}: "
        f"{len(all_clinics)}"
    )

    print(
        f"Осталось API-запросов: "
        f"{REQUESTS_REMAINING}"
    )

    return all_clinics