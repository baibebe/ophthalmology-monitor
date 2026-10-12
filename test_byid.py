import requests
import os
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("DGIS_API_KEY")

url = "https://catalog.api.2gis.com/3.0/items/byid"

params = {
    "key": API_KEY,
    "id": "70000001018125805",
    "locale": "ru_KZ",
    "fields": "items.contact_groups,items.address,items.links,items.org,items.rubrics,items.schedule"
}

response = requests.get(url, params=params)

print("HTTP:", response.status_code)
print(response.json())