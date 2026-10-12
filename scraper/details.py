import requests
import os
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("DGIS_API_KEY")

URL = "https://catalog.api.2gis.com/3.0/items/byid"


def get_clinic_details(clinic_id):
    params = {
        "key": API_KEY,
        "id": clinic_id,
        "locale": "ru_KZ",
        "fields": (
            "items.address,"
            "items.links,"
            "items.org,"
            "items.rubrics,"
            "items.schedule"
        )
    }

    response = requests.get(URL, params=params)

    if response.status_code != 200:
        print(f"Ошибка HTTP: {response.status_code}")
        return None

    data = response.json()

    if data.get("meta", {}).get("code") != 200:
        print("Ошибка API:", data)
        return None

    items = data.get("result", {}).get("items", [])

    if not items:
        return None

    item = items[0]

    return {
        "Название": item.get("name"),
        "Адрес": item.get("full_name") or item.get("address_name"),
        "2GIS_ID": item.get("id"),

        "ORG_ID": item.get("org", {}).get("id"),
        "Организация": item.get("org", {}).get("name"),
        "Филиалов": item.get("org", {}).get("branch_count"),

        "Категории": [
            rubric.get("name")
            for rubric in item.get("rubrics", [])
        ],

        "График": item.get("schedule")
    }