import requests
import os
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("DGIS_API_KEY")

url = "https://catalog.api.2gis.com/3.0/items/byid"

params = {
    "key": API_KEY,
    "id": "70000001018106739",
    "locale": "ru_KZ",
    "fields": "items.contact_groups"
}

response = requests.get(url, params=params)

print("HTTP:", response.status_code)

data = response.json()

print(data)