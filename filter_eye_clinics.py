import json

INPUT_FILE = "data/clinics_full_contacts.json"
OUTPUT_FILE = "data/eye_clinics.json"


# Ключевые слова для определения офтальмологических клиник
EYE_KEYWORDS = [
    "офтальм",
    "глаз",
    "зрени",
    "визус",
    "окулист",
    "eye",
    "vision",
    "koz",
    "коз",
    "көз",
]


# Исключаем собственную сеть
EXCLUDED_SUBSTRINGS = [
    "astana vision",
]


# Убираем магазины/салоны оптики
OPTICS_KEYWORDS = [
    "оптика",
    "оптик",
    "оптический салон",
    "салон оптики",
]


def is_eye_clinic(clinic):
    name = clinic.get("Название", "")
    name_lower = name.lower()

    # Исключаем Astana Vision
    for excluded in EXCLUDED_SUBSTRINGS:
        if excluded in name_lower:
            return False

    # Исключаем оптику
    for keyword in OPTICS_KEYWORDS:
        if keyword in name_lower:
            return False

    # Оставляем только офтальмологические клиники
    return any(
        keyword in name_lower
        for keyword in EYE_KEYWORDS
    )


def remove_duplicates(clinics):
    """
    Дубликатом считается только полностью одинаковая
    клиника в одном городе.

    Одинаковое название в разных городах НЕ является дубликатом.

    Если у клиник есть разные 2GIS_ID — они сохраняются,
    потому что это могут быть разные филиалы.
    """

    unique = []
    seen_ids = set()
    seen_without_id = set()

    for clinic in clinics:

        clinic_id = clinic.get("2GIS_ID")

        # Если есть 2GIS_ID:
        # одинаковый ID = настоящий дубликат
        if clinic_id:
            if clinic_id in seen_ids:
                continue

            seen_ids.add(clinic_id)
            unique.append(clinic)
            continue

        # Если 2GIS_ID нет:
        # проверяем Название + Город
        name = clinic.get("Название", "").strip().lower()
        city = clinic.get("Город", "").strip().lower()

        key = (name, city)

        if key in seen_without_id:
            continue

        seen_without_id.add(key)
        unique.append(clinic)

    return unique


def main():

    # Загружаем исходные данные
    with open(INPUT_FILE, "r", encoding="utf-8") as f:
        clinics = json.load(f)

    # Фильтруем офтальмологические клиники
    eye_clinics = [
        clinic
        for clinic in clinics
        if is_eye_clinic(clinic)
    ]

    # Убираем реальные дубликаты
    unique_clinics = remove_duplicates(eye_clinics)

    removed_duplicates = (
        len(eye_clinics) - len(unique_clinics)
    )

    # Сохраняем результат
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(
            unique_clinics,
            f,
            ensure_ascii=False,
            indent=2
        )

    # Результат
    print("=" * 60)
    print("ФИЛЬТРАЦИЯ ГЛАЗНЫХ КЛИНИК")
    print("=" * 60)

    print(f"Было клиник:             {len(clinics)}")
    print(f"Глазных найдено:         {len(eye_clinics)}")
    print(f"Удалено дубликатов:      {removed_duplicates}")
    print(f"Итого уникальных:        {len(unique_clinics)}")

    print()
    print(f"Файл сохранён: {OUTPUT_FILE}")

    print()
    print("Первые 15 клиник:")

    for clinic in unique_clinics[:15]:
        print(
            f"- {clinic.get('Название')} | "
            f"{clinic.get('Город')} | "
            f"{clinic.get('Адрес')}"
        )


if __name__ == "__main__":
    main()