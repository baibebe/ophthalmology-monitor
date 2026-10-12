import requests

from config.config import DGIS_API_KEY


url = "https://catalog.api.2gis.com/3.0/items/byid"

params = {
    "id": "70000001018106739",
    "key": DGIS_API_KEY,
    "fields": "items.contact_groups"
}

response = requests.get(url, params=params)

print(response.status_code)
print(response.json())