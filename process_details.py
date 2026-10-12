import json
import time

from scraper.details import get_clinic_details


# Файл с нашими очищенными 318 клиниками
INPUT_FILE = "data/clean_clinics.json"

# Куда сохраняем расширенные данные
OUTPUT_FILE = "data/clinics_details.json"


with open(INPUT_FILE, "r", encoding="utf-8") as f:
    clinics = json.load(f)


results = []

print(f"Всего клиник: {len(clinics)}")

for i, clinic in enumerate(clinics, start=1):

    clinic_id = clinic.get("2GIS_ID")

    if not clinic_id:
        print(f"[{i}/{len(clinics)}] Нет 2GIS_ID — пропускаю")
        continue

    print(
        f"[{i}/{len(clinics)}] "
        f"{clinic.get('Название')} "
        f"({clinic_id})"
    )

    details = get_clinic_details(clinic_id)

    if details:
        results.append(details)
    else:
        print("   ⚠ Не удалось получить данные")

    # Небольшая пауза между запросами
    time.sleep(0.2)


with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
    json.dump(results, f, ensure_ascii=False, indent=2)


print()
print(f"Готово!")
print(f"Получено: {len(results)}")
print(f"Сохранено: {OUTPUT_FILE}")