import json
from collections import Counter


INPUT_FILE = "data/final_clinics.json"


# ==========================================
# ЗАГРУЗКА
# ==========================================

with open(INPUT_FILE, "r", encoding="utf-8") as f:
    clinics = json.load(f)


# ==========================================
# АНАЛИЗ ПОЛЕЙ
# ==========================================

field_count = Counter()

for clinic in clinics:
    for field in clinic:
        field_count[field] += 1


print()
print("=" * 60)
print("АНАЛИЗ ДАННЫХ")
print("=" * 60)

print(f"Всего клиник: {len(clinics)}")
print()


# ==========================================
# КАЖДОЕ ПОЛЕ
# ==========================================

print("ПОЛЯ:")
print("-" * 60)

for field, count in field_count.most_common():

    percentage = count / len(clinics) * 100

    print(
        f"{field:25} "
        f"{count:4} / {len(clinics)} "
        f"({percentage:.1f}%)"
    )


# ==========================================
# ТЕЛЕФОНЫ
# ==========================================

with_phone = 0
without_phone = 0
phone_total = 0

for clinic in clinics:

    phones = clinic.get("Телефоны", [])

    if phones:
        with_phone += 1
        phone_total += len(phones)
    else:
        without_phone += 1


print()
print("=" * 60)
print("ТЕЛЕФОНЫ")
print("=" * 60)

print(f"Клиник с телефонами:    {with_phone}")
print(f"Клиник без телефонов:   {without_phone}")
print(f"Всего номеров:          {phone_total}")


# ==========================================
# ПРИМЕРЫ
# ==========================================

print()
print("=" * 60)
print("ПРИМЕРЫ")
print("=" * 60)

for clinic in clinics[:10]:

    print()
    print(f"Название: {clinic.get('Название')}")
    print(f"Город:    {clinic.get('Город')}")
    print(f"Адрес:    {clinic.get('Адрес')}")
    print(f"Телефоны: {clinic.get('Телефоны')}")
    print(f"2GIS ID:  {clinic.get('2GIS_ID')}")