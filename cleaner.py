import json
import re

from cities import CITIES


# ==========================================
# НАСТРОЙКИ
# ==========================================

INPUT_FILE = "data/raw_clinics.json"
OUTPUT_FILE = "data/clean_clinics.json"


# Клиники, которые нужно исключить
EXCLUDED_CLINICS = [
    "astana vision"
]


# ==========================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ==========================================

def normalize_text(text):
    """
    Убирает лишние пробелы и приводит текст
    к нормальному виду.
    """

    if not text:
        return ""

    text = str(text).strip()
    text = re.sub(r"\s+", " ", text)

    return text


def is_excluded_clinic(name):
    """
    Проверяет, является ли клиника исключаемой.
    """

    if not name:
        return False

    name_lower = name.lower()

    for excluded in EXCLUDED_CLINICS:
        if excluded in name_lower:
            return True

    return False


def extract_city(clinic):
    """
    Определяет город клиники.

    Сначала проверяем отдельное поле города.
    Если его нет — ищем город в адресе.
    """

    # --------------------------------------
    # 1. Пробуем получить город напрямую
    # --------------------------------------

    city = (
        clinic.get("Город")
        or clinic.get("city_name")
        or clinic.get("city")
    )

    if city:
        city = normalize_text(city)

        # Проверяем, есть ли такой город
        # в нашем справочнике
        for known_city in CITIES:
            if known_city.lower() == city.lower():
                return known_city

    # --------------------------------------
    # 2. Если города нет — ищем в адресе
    # --------------------------------------

    address = (
        clinic.get("address_name")
        or clinic.get("full_name")
        or ""
    )

    address = normalize_text(address)

    if not address:
        return "Неизвестно"

    # Сначала проверяем более длинные
    # названия, чтобы избежать конфликтов
    sorted_cities = sorted(
        CITIES,
        key=len,
        reverse=True
    )

    for known_city in sorted_cities:

        if known_city.lower() in address.lower():
            return known_city

    return "Неизвестно"


def extract_address(clinic, city):
    """
    Получает адрес клиники.
    """

    address = (
        clinic.get("address_name")
        or clinic.get("full_name")
        or ""
    )

    address = normalize_text(address)

    if not address:
        return ""

    # Если адрес начинается с:
    # "Астана, ..."
    #
    # оставляем:
    # "..."

    if city != "Неизвестно":

        prefix = city + ","

        if address.lower().startswith(prefix.lower()):
            address = address[len(prefix):].strip()

    return address


# ==========================================
# ЗАГРУЗКА RAW ДАННЫХ
# ==========================================

with open(INPUT_FILE, "r", encoding="utf-8") as file:
    clinics = json.load(file)


# ==========================================
# ОБРАБОТКА
# ==========================================

clean_clinics = []

# Используем для поиска дублей
seen_ids = set()

excluded_count = 0
duplicate_count = 0
unknown_city_count = 0


for clinic in clinics:

    # --------------------------------------
    # Название
    # --------------------------------------

    name = normalize_text(
        clinic.get("name")
    )

    # --------------------------------------
    # Исключаем Astana Vision
    # --------------------------------------

    if is_excluded_clinic(name):
        excluded_count += 1
        continue

    # --------------------------------------
    # 2GIS ID
    # --------------------------------------

    clinic_id = clinic.get("id")

    # --------------------------------------
    # Удаляем дубли
    # --------------------------------------

    if clinic_id:

        if clinic_id in seen_ids:
            duplicate_count += 1
            continue

        seen_ids.add(clinic_id)

    # --------------------------------------
    # Город
    # --------------------------------------

    city = extract_city(clinic)

    if city == "Неизвестно":
        unknown_city_count += 1

    # --------------------------------------
    # Адрес
    # --------------------------------------

    address = extract_address(
        clinic,
        city
    )

    # --------------------------------------
    # ORG ID
    # --------------------------------------

    org_id = (
        clinic.get("org_id")
        or clinic.get("orgId")
        or ""
    )

    # --------------------------------------
    # Формируем чистую клинику
    # --------------------------------------

    clean_clinic = {
        "Название": name,
        "Город": city,
        "Адрес": address,
        "2GIS_ID": clinic_id,
        "ORG_ID": org_id
    }

    clean_clinics.append(clean_clinic)


# ==========================================
# РЕЗУЛЬТАТ
# ==========================================

print()
print("====================================")
print("РЕЗУЛЬТАТ ОЧИСТКИ")
print("====================================")

print(f"Было клиник:       {len(clinics)}")
print(f"После очистки:     {len(clean_clinics)}")
print(f"Исключено:         {excluded_count}")
print(f"Дубликатов:        {duplicate_count}")
print(f"Без города:        {unknown_city_count}")


# ==========================================
# ПРИМЕРЫ
# ==========================================

print()
print("Первые 5 клиник:")

for clinic in clean_clinics[:5]:
    print(clinic)


# ==========================================
# СОХРАНЕНИЕ
# ==========================================

with open(
    OUTPUT_FILE,
    "w",
    encoding="utf-8"
) as file:

    json.dump(
        clean_clinics,
        file,
        ensure_ascii=False,
        indent=4
    )


print()
print("Очищенные данные сохранены!")
print(f"Файл: {OUTPUT_FILE}")