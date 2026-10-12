import json

from cities import CITIES
from scraper.dgis import search_clinics


all_clinics = []


for city in CITIES:

    print(f"Ищу в городе: {city}")

    clinics = search_clinics(city)

    for clinic in clinics:
        all_clinics.append(clinic)


print("\nВсего найдено:", len(all_clinics))


with open("data/raw_clinics.json", "w", encoding="utf-8") as file:
    json.dump(
        all_clinics,
        file,
        ensure_ascii=False,
        indent=4
    )

print("Данные сохранены!")


for clinic in all_clinics[:10]:
    print(
        clinic.get("name"),
        "-",
        clinic.get("address_name")
    )