import json

INPUT_CLINICS = "data/clean_clinics.json"
INPUT_DETAILS = "data/clinics_details.json"
OUTPUT_FILE = "data/final_clinics.json"


# ==========================================
# ЗАГРУЗКА
# ==========================================

with open(INPUT_CLINICS, "r", encoding="utf-8") as f:
    clinics = json.load(f)

with open(INPUT_DETAILS, "r", encoding="utf-8") as f:
    details = json.load(f)


# ==========================================
# СОЗДАЁМ СПРАВОЧНИК ТЕЛЕФОНОВ
# ==========================================

phones_by_id = {}

for clinic in details:

    gis_id = clinic.get("2GIS_ID")

    if not gis_id:
        continue

    if "Телефоны" in clinic:
        phones_by_id[gis_id] = clinic.get("Телефоны", [])


# ==========================================
# СОБИРАЕМ ФИНАЛЬНЫЙ СПИСОК
# ==========================================

final_clinics = []

found_phones = 0
without_phones = 0


for clinic in clinics:

    gis_id = clinic.get("2GIS_ID")

    result = clinic.copy()

    phones = phones_by_id.get(gis_id, [])

    result["Телефоны"] = phones

    if phones:
        found_phones += 1
    else:
        without_phones += 1

    final_clinics.append(result)


# ==========================================
# СОХРАНЕНИЕ
# ==========================================

with open(
    OUTPUT_FILE,
    "w",
    encoding="utf-8"
) as f:

    json.dump(
        final_clinics,
        f,
        ensure_ascii=False,
        indent=2
    )


# ==========================================
# РЕЗУЛЬТАТ
# ==========================================

print()
print("=" * 50)
print("ФИНАЛЬНАЯ ОЧИСТКА")
print("=" * 50)

print(f"Исходных клиник:       {len(clinics)}")
print(f"Записей с телефонами:  {found_phones}")
print(f"Без телефонов:         {without_phones}")
print(f"Финальных клиник:      {len(final_clinics)}")

print()
print(f"Файл сохранён: {OUTPUT_FILE}")