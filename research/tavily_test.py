import os
from dotenv import load_dotenv
from tavily import TavilyClient

load_dotenv()

client = TavilyClient(
    api_key=os.getenv("TAVILY_API_KEY")
)

query = '"Optima" клиника микрохирургии глаза Астана врачи'

response = client.search(
    query=query,
    max_results=10,
    search_depth="advanced"
)

for result in response["results"]:
    print("=" * 80)
    print("TITLE:", result.get("title"))
    print("URL:", result.get("url"))
    print("CONTENT:", result.get("content"))