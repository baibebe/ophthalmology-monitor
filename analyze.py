import json


with open("data/raw_clinics.json", "r", encoding="utf-8") as file:
    clinics = json.load(file)


print("Всего записей:", len(clinics))

print("\nПоля первой клиники:")

for key in clinics[0]:
    print("-", key)