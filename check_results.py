import json


# Загружаем готовые данные
with open("data/clinics_details.json", "r", encoding="utf-8") as f:
    clinics = json.load(f)


total = len(clinics)

has_phone_field = 0
with_phone = 0
without_phone = 0


for clinic in clinics:

    if "Телефоны" in clinic:
        has_phone_field += 1

        phones = clinic["Телефоны"]

        if phones:
            with_phone += 1
        else:
            without_phone += 1


print("Всего клиник:", total)
print("Поле 'Телефоны' есть:", has_phone_field)
print("Телефон найден:", with_phone)
print("Телефон не найден:", without_phone)
print("Поле 'Телефоны' отсутствует:", total - has_phone_field)