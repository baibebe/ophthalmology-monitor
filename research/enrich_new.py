"""Ресерч организаций из новых населённых пунктов: сайт, Instagram, врачи, услуги, ЛКЗ, катаракта, ночные линзы.

    python -I -X utf8 research/enrich_new.py --build            # собрать outputs/new_orgs.json (2GIS-скан + строки OSM из таблицы)
    python -I -X utf8 research/enrich_new.py --run [--limit N]  # поиск (Tavily) + сайты + извлечение (Gemini); продолжается с места остановки
    python -I -X utf8 research/enrich_new.py --report

Результат по каждой организации: outputs/enrich/<ключ>.json (кэш и контрольная точка). Запись в таблицу — webapp/scripts/sheet-enrich.mjs.

Правила базы (AGENTS.md): Astana Vision / vision.kz исключаются; источник должен принадлежать именно этой организации
(совпадение отличительных слов названия и города), данные соседних компаний и рекламы не переносятся; неизвестное остаётся пустым.
"""
import argparse
import csv
import hashlib
import html
import json
import re
import sys
import time
import urllib.parse
from html.parser import HTMLParser
from pathlib import Path

import requests
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scraper.api_keys import KeyPool, KeysUnavailable  # noqa: E402

OUT = ROOT / "outputs"
CACHE = OUT / "enrich"
MODEL = "gemini-3.6-flash"
EXCLUDED = re.compile(r"astana\s*vision|vision\.kz", re.I)
GENERIC = set("""оптика оптики оптический оптических оптическая салон магазин товаров клиника клиники центр центра медицинский медицинская
медцентр глазная глазной глазные офтальмологический офтальмологическая отдел больница поликлиника городская районная центральная
филиал кабинет аптека товары очки optic optica optical optics clinic center medical kz тоо ип
""".split())
DIRECTORIES = ("idoctor.kz", "103.kz", "ydoc.kz", "doqs.kz", "2gis.kz", "2gis.ru", "olx.kz", "zoon", "yandex", "google", "gis.", "flamp", "tripadvisor", "wikipedia", "hh.kz")
SOCIAL = ("instagram.com", "facebook.com", "vk.com", "tiktok.com", "t.me", "youtube.com", "wa.me", "linktr.ee")
PAGE_HINT = re.compile(r"врач|специалист|доктор|команда|услуг|цен|прайс|диагност|операц|хирург|лазер|катаракт|линз|контакт|о-нас|about|doctor|price|service|contact|team", re.I)
UA = {"User-Agent": "Mozilla/5.0 (compatible; ophthalmology-monitor research)"}


def norm(s) -> str:
    return re.sub(r"[^\w]+", " ", str(s).lower().replace("ё", "е")).strip()


def slug(org) -> str:
    return hashlib.md5(f"{norm(org['name'])}|{norm(org['city'])}".encode()).hexdigest()[:12]


def distinctive(name: str) -> list[str]:
    return [t for t in norm(name).split() if len(t) >= 3 and t not in GENERIC and not t.isdigit()]


# ---------------------------------------------------------------- цели
def build():
    new = list(csv.DictReader(open(OUT / "gap_scan.csv", encoding="utf-8-sig")))
    sheet = json.loads((OUT / "sheet_dump.json").read_text(encoding="utf-8"))
    osm = [r for r in sheet if str(r.get("Индекс", "")).isdigit() and int(r["Индекс"]) >= 576]
    orgs = []
    for r in osm:  # уже в таблице (из OSM)
        orgs.append({"name": r["Клиника"], "city": r["Город"], "region": r["Область"], "type": r["Тип учреждения"], "address": r["Адрес"],
                     "phones": r["Контакты"], "gis": r.get("2GIS", ""), "in_sheet": True, "sheet_index": r["Индекс"], "rubrics": ""})
    for r in new:
        city = r["Город / Населенный пункт"]
        dt = distinctive(r["Название клиники / оптики"])
        same = next((o for o in orgs if norm(o["city"]) == norm(city) and dt and set(dt) & set(distinctive(o["name"]))), None)
        if same:  # та же организация, что пришла из OSM: добавляем ссылку 2GIS
            same["gis"] = same["gis"] or r["Ссылка 2GIS"]
            same["address"] = same["address"] if same["address"] not in ("", "Нет данных") else r["Адрес"]
            continue
        orgs.append({"name": r["Название клиники / оптики"], "city": city, "region": r["Регион / Область"], "type": r["Тип учреждения"],
                     "address": r["Адрес"], "phones": "", "gis": r["Ссылка 2GIS"], "in_sheet": False, "sheet_index": "", "rubrics": r["Рубрики 2GIS"]})
    extra = OUT / "discovered_orgs_clean.json"  # пункты, найденные research/discover_places.py (после ручной чистки)
    if extra.exists():
        have = {(norm(o["name"]), norm(o["city"])) for o in orgs}
        orgs += [o for o in json.loads(extra.read_text(encoding="utf-8")) if (norm(o["name"]), norm(o["city"])) not in have]
    orgs = [o for o in orgs if not EXCLUDED.search(o["name"])]
    (OUT / "new_orgs.json").write_text(json.dumps(orgs, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"целей: {len(orgs)} (из них уже в таблице из OSM: {sum(o['in_sheet'] for o in orgs)})")


# ---------------------------------------------------------------- веб
class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.out, self.links, self.skip = [], [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "svg"):
            self.skip += 1
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)
        if tag in ("br", "p", "div", "li", "tr", "h1", "h2", "h3", "h4"):
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.out.append(data.strip() + " ")


def fetch(url: str, limit=14000):
    try:
        r = requests.get(url, headers=UA, timeout=20)
        if r.status_code != 200 or "text/html" not in r.headers.get("content-type", ""):
            return "", []
        r.encoding = r.apparent_encoding if r.encoding in (None, "ISO-8859-1") else r.encoding
        p = _Text()
        p.feed(r.text)
        text = re.sub(r"[ \t]+", " ", "".join(p.out))
        text = re.sub(r"\n\s*\n+", "\n", text).strip()
        links = [urllib.parse.urljoin(url, h) for h in p.links]
        return text[:limit], links
    except Exception:
        return "", []


def host(url: str) -> str:
    return urllib.parse.urlparse(url).netloc.lower().removeprefix("www.")


_TR = dict(zip("абвгдезийклмнопрстуфхыэ", "abvgdezijklmnoprstufhye"))
_TR.update({"ё": "e", "ж": "zh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "", "ь": "", "ю": "yu", "я": "ya", "ә": "a", "і": "i", "ң": "n", "ғ": "g", "ү": "u", "ұ": "u", "қ": "k", "ө": "o", "һ": "h"})


def translit(s: str) -> str:
    return "".join(_TR.get(ch, ch) for ch in norm(s).replace(" ", ""))


def owned(org, *texts) -> bool:
    """Источник принадлежит организации: отличительные слова названия + город (кириллицей или латиницей в URL)."""
    blob = norm(" ".join(texts))
    flat = translit(" ".join(texts))
    dt = distinctive(org["name"])
    city_ok = norm(org["city"])[:5] in blob or translit(org["city"])[:5] in flat
    if dt:
        hit = [t for t in dt if t in blob or translit(t) in flat]
        need = len(dt) if len(dt) <= 2 else len(dt) - 1
        return len(hit) >= need and city_ok
    street = [t for t in distinctive(org["address"]) if not t.isdigit()][:2]
    return bool(street) and all(t in blob for t in street) and city_ok


def handle_matches(org, url: str) -> bool:
    """Профиль Instagram: логин содержит отличительные слова названия (в том числе латиницей)."""
    m = re.match(r"https?://(?:www\.)?instagram\.com/([A-Za-z0-9_.]+)/?(?:\?|$)", url)
    if not m or m.group(1).lower() in ("reel", "p", "explore", "tv", "reels", "stories"):
        return False
    h = re.sub(r"[^a-z0-9]", "", m.group(1).lower())
    dt = [translit(t) for t in distinctive(org["name"])]
    return bool(dt) and all(t[:6] in h for t in dt[:2])


class HttpError(Exception):
    def __init__(self, status, text):
        super().__init__(f"HTTP {status}: {text[:200]}")
        self.status_code = status


def tavily_search(pool, query, domains=None, n=6):
    """REST-вызов Tavily (SDK тянет tiktoken, который не собирается на этой версии Python)."""

    def op(key):
        body = {"query": query, "max_results": n, "search_depth": "basic"}
        if domains:
            body["include_domains"] = domains
        r = requests.post("https://api.tavily.com/search", json=body, headers={"Authorization": f"Bearer {key}"}, timeout=60)
        if r.status_code != 200:
            raise HttpError(r.status_code, r.text)
        return r.json()

    return pool.call(op).get("results", [])


def gis_contacts(org) -> dict:
    """Страница организации в 2GIS (SSR): каноничная ссылка, телефоны, Instagram, WhatsApp."""
    gid = re.search(r"(\d{10,})", org.get("gis", ""))
    if not gid:
        return {}
    try:
        r = requests.get(f"https://2gis.kz/firm/{gid.group(1)}", headers=UA, timeout=30)
    except Exception:
        return {}
    if r.status_code != 200 or "/firm/" not in r.url or r.url.rstrip("/").endswith("/firm"):
        return {}
    found = {}
    for m in re.finditer(r'\{[^{}]*"type":"(phone|instagram|whatsapp)"[^{}]*\}', r.text):
        try:
            o = json.loads(m.group(0))
        except Exception:
            continue
        v = o.get("value") or o.get("url")
        if v:
            found.setdefault(o["type"], [])
            if v not in found[o["type"]]:
                found[o["type"]].append(v)
    wa = [re.sub(r"\?.*", "", w) for w in found.get("whatsapp", [])]
    return {"url": r.url, "phones": found.get("phone", []), "instagram": found.get("instagram", [])[:1], "whatsapp": wa[:1]}


def gather(org, tpool, gis=None):
    """Источники: [{url, kind, text}] только принадлежащие организации."""
    name, city = org["name"], org["city"]
    queries = [
        (f"{name} {city} официальный сайт телефон офтальмолог", None),
        (f"{name} {city} врачи услуги цены", ["idoctor.kz", "103.kz", "ydoc.kz", "doqs.kz"]),
        (f"{name} {city} instagram", ["instagram.com"]),
    ]
    found, seen = [], set()
    for q, domains in queries:
        if gis and gis.get("instagram") and domains == ["instagram.com"]:
            continue
        try:
            res = tavily_search(tpool, q, domains)
        except KeysUnavailable:
            raise
        except Exception as e:
            print(f"   поиск не удался ({e.__class__.__name__})", flush=True)
            continue
        for r in res:
            u = r.get("url", "")
            if not u or u in seen or EXCLUDED.search(u + r.get("title", "") + r.get("content", "")):
                continue
            if not (owned(org, u, r.get("title", ""), r.get("content", "")) or handle_matches(org, u)):
                continue
            seen.add(u)
            found.append({"url": u, "title": r.get("title", ""), "snippet": r.get("content", "")})
    sources, site = [], None
    for f in found:
        h = host(f["url"])
        if any(h.endswith(s) for s in SOCIAL):
            sources.append({"url": f["url"], "kind": "social", "text": f"{f['title']}\n{f['snippet']}"})
        elif any(d in h for d in DIRECTORIES):
            text, _ = fetch(f["url"])
            sources.append({"url": f["url"], "kind": "directory", "text": (text if owned(org, text) else "") or f["snippet"]})
        else:
            sources.append({"url": f["url"], "kind": "site", "text": f["snippet"]})
            site = site or f["url"]
    if site:  # главная и релевантные внутренние страницы официального сайта
        base = urllib.parse.urlparse(site)
        root = f"{base.scheme}://{base.netloc}/"
        text, links = fetch(root)
        if text and owned(org, text, root):
            sources.append({"url": root, "kind": "site", "text": text})
            inner = []
            for l in links:
                pl = urllib.parse.urlparse(l)
                if pl.netloc.lower().removeprefix("www.") == base.netloc.lower().removeprefix("www.") and PAGE_HINT.search(pl.path) and l not in inner and l.rstrip("/") != root.rstrip("/"):
                    inner.append(l)
            for l in inner[:5]:
                t, _ = fetch(l)
                if t:
                    sources.append({"url": l, "kind": "site", "text": t})
    return sources


# ---------------------------------------------------------------- Gemini
class Doctor(BaseModel):
    name: str = Field(description="ФИО как в источнике")
    specialty: str = Field(default="", description="Специальность/категория/степень как в источнике, например «Офтальмолог высшей категории»")
    experience: str = Field(default="", description="Стаж, например «12 лет»")
    source_url: str = Field(default="", description="URL источника, где назван врач")


class Extract(BaseModel):
    belongs_to_org: bool = Field(description="True, если источники явно относятся именно к этой организации в этом городе")
    org_type: str = Field(default="", description="Клиника | Оптика | Медцентр | Больница | Поликлиника; пусто если неизвестно")
    ophthalmology: bool = Field(default=False, description="Организация оказывает офтальмологические услуги или продаёт оптику/линзы")
    website: str = ""
    instagram: str = Field(default="", description="Профиль Instagram этой организации (https://www.instagram.com/<логин>)")
    email: str = ""
    whatsapp: str = ""
    phones: list[str] = []
    addresses: list[str] = []
    doctors: list[Doctor] = []
    services: list[str] = Field(default=[], description="Офтальмологические услуги")
    diagnostics: list[str] = []
    treatment: list[str] = []
    surgeries: list[str] = Field(default=[], description="Операции и хирургия глаза")
    lkz: str = Field(default="", description="Да — если лазерная коррекция зрения явно оказывается; Нет — если явно не оказывается; пусто — нет данных")
    cataract: str = Field(default="", description="Да — если операции при катаракте явно выполняются; Нет — если явно нет; пусто — нет данных")
    night_lenses: str = Field(default="", description="Да — подбор ночных линз/ортокератологии явно есть; Нет — явно нет; пусто — нет данных")
    night_lens_brands: list[str] = []
    night_lens_price: str = ""
    comment: str = Field(default="", description="Кратко: что подтверждено, чего не хватает")


PROMPT = """Ты извлекаешь данные об одной организации для базы офтальмологии Казахстана.
Организация: «{name}», {city} ({region}). Адрес по 2GIS: {address}. Тип по 2GIS: {type} ({rubrics}).

Правила:
- Используй ТОЛЬКО тексты источников ниже. Ничего не придумывай. Неизвестное оставляй пустым.
- Бери только то, что относится именно к этой организации в этом городе. Данные рекламы, соседних компаний, других филиалов других городов и сетей не переноси.
- Только офтальмология: услуги, диагностика, лечение, операции, оптика/контактные линзы, ЛКЗ, катаракта, ночные линзы (ортокератология).
- Врачей включай только если в источнике названы по ФИО и связаны с этой организацией; для оптик врачи обычно не указываются (оптометристы допустимы).
- «Да/Нет» для lkz, cataract, night_lenses ставь только при явном указании, иначе пусто. Отсутствие упоминания — не «Нет».
- Игнорируй Astana Vision / vision.kz.
- Instagram — только профиль этой организации (по названию/городу в профиле), не посты чужих.

ИСТОЧНИКИ:
{sources}
"""


def extract(org, sources, gpool):
    from google import genai

    blocks, total = [], 0
    order = sorted(sources, key=lambda s: {"site": 0, "directory": 1, "social": 2}[s["kind"]])
    for s in order:
        t = s["text"][:12000]
        if total + len(t) > 55000:
            break
        total += len(t)
        blocks.append(f"### {s['kind']} {s['url']}\n{t}")
    prompt = PROMPT.format(name=org["name"], city=org["city"], region=org["region"], address=org["address"], type=org["type"],
                           rubrics=org.get("rubrics", ""), sources="\n\n".join(blocks))

    def op(key):
        client = genai.Client(api_key=key)  # ссылка нужна: иначе клиент закрывается сборщиком мусора
        r = client.models.generate_content(
            model=MODEL, contents=prompt,
            config={"response_mime_type": "application/json", "response_json_schema": Extract.model_json_schema()})
        return Extract.model_validate_json(r.text)

    for attempt in range(5):
        try:
            return gpool.call(op)
        except KeysUnavailable:
            raise
        except Exception as e:
            if getattr(e, "code", None) in (500, 502, 503, 504) and attempt < 4:
                time.sleep(15 * (attempt + 1))
                continue
            raise


GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "openai/gpt-oss-120b"


def extract_groq(org, sources):
    """Запасной путь, когда квота Gemini исчерпана: Groq с компактным входом (малый лимит токенов в минуту)."""
    import os

    from dotenv import dotenv_values

    key = dotenv_values(ROOT / ".env").get("GROQ_API_KEY") or os.environ.get("GROQ_API_KEY")
    if not key:
        raise KeysUnavailable("groq")
    order = sorted(sources, key=lambda s: {"site": 0, "directory": 1, "social": 2}[s["kind"]])
    blocks, total = [], 0
    for s_ in order:
        t = s_["text"][:3500]
        if total + len(t) > 9000:
            break
        total += len(t)
        blocks.append(f"### {s_['kind']} {s_['url']}\n{t}")
    shape = json.dumps(Extract.model_json_schema()["properties"], ensure_ascii=False)
    prompt = PROMPT.format(name=org["name"], city=org["city"], region=org["region"], address=org["address"], type=org["type"],
                           rubrics=org.get("rubrics", ""), sources="\n\n".join(blocks))
    prompt += f"\nВерни ТОЛЬКО JSON-объект со свойствами по схеме (свойства и типы): {shape}"
    for attempt in range(6):
        r = requests.post(GROQ_URL, headers={"Authorization": f"Bearer {key}"}, timeout=120, json={
            "model": GROQ_MODEL, "messages": [{"role": "user", "content": prompt}], "temperature": 0,
            "response_format": {"type": "json_object"}, "max_completion_tokens": 2500})
        if r.status_code == 429:
            time.sleep(min(60, float(r.headers.get("retry-after", 20)) + 2))
            continue
        if r.status_code in (500, 502, 503):
            time.sleep(10)
            continue
        if r.status_code != 200:
            raise HttpError(r.status_code, r.text)
        return Extract.model_validate_json(r.json()["choices"][0]["message"]["content"])
    raise HttpError(429, "Groq: лимит")


# ---------------------------------------------------------------- запуск
def run(limit):
    CACHE.mkdir(parents=True, exist_ok=True)
    orgs = json.loads((OUT / "new_orgs.json").read_text(encoding="utf-8"))
    tpool, gpool = KeyPool("tavily"), KeyPool("gemini")
    done = 0
    use_groq = False
    for i, org in enumerate(orgs, 1):
        f = CACHE / f"{slug(org)}.json"
        if f.exists() and not json.loads(f.read_text(encoding="utf-8")).get("fast"):
            continue
        if limit and done >= limit:
            break
        print(f"[{i}/{len(orgs)}] {org['name']} — {org['city']}", flush=True)
        try:
            gis = gis_contacts(org)
            sources = gather(org, tpool, gis)
            if gis:
                sources.append({"url": gis["url"], "kind": "directory",
                                "text": f"2GIS: {org['name']}, {org['city']}, {org['address']}. Телефоны: {', '.join(gis['phones'])}. Instagram: {', '.join(gis['instagram'])}. WhatsApp: {', '.join(gis['whatsapp'])}"})
            ex = None
            # Gemini — только если есть что-то кроме карточки 2GIS (её телефоны/Instagram уже разобраны без LLM)
            if any(not (s["kind"] == "directory" and "2gis" in s["url"]) for s in sources):
                try:
                    ex = extract_groq(org, sources) if use_groq else extract(org, sources, gpool)
                except KeysUnavailable as e:
                    if use_groq or e.provider != "gemini":
                        raise
                    print("   Gemini исчерпан — перехожу на Groq", flush=True)
                    use_groq = True
                    ex = extract_groq(org, sources)
                time.sleep(3)
        except KeysUnavailable as e:
            print(f"СТОП: {e}")
            break
        except Exception as e:
            print(f"   ошибка: {e.__class__.__name__}: {str(e)[:200]}", flush=True)
            continue
        rec = {"org": org, "gis": gis, "sources": [{"url": s["url"], "kind": s["kind"]} for s in sources],
               "extract": ex.model_dump() if ex else None}
        f.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        done += 1
        print(f"   источников: {len(sources)}; врачей: {len(ex.doctors) if ex else 0}; сайт: {ex.website if ex else ''}", flush=True)
    report()


def fast():
    """Быстрый проход без LLM и поиска: карточка 2GIS (телефоны, Instagram, WhatsApp). LLM-ресерч потом дополнит (--run)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    orgs = json.loads((OUT / "new_orgs.json").read_text(encoding="utf-8"))
    n = 0
    for org in orgs:
        f = CACHE / f"{slug(org)}.json"
        if f.exists():
            continue
        gis = gis_contacts(org)
        f.write_text(json.dumps({"org": org, "gis": gis, "sources": [], "extract": None, "fast": True}, ensure_ascii=False, indent=1), encoding="utf-8")
        n += 1
        time.sleep(0.4)
    print(f"быстрый проход: {n} организаций")
    report()


def report():
    recs = [json.loads(p.read_text(encoding="utf-8")) for p in CACHE.glob("*.json")]
    ok = [r for r in recs if r["extract"] and r["extract"]["belongs_to_org"]]
    (OUT / "enriched.json").write_text(json.dumps(recs, ensure_ascii=False, indent=1), encoding="utf-8")
    c = lambda k: sum(bool(r["extract"][k]) for r in ok)
    print(f"обработано: {len(recs)}; с подтверждённой принадлежностью: {len(ok)}; сайт: {c('website')}; instagram: {c('instagram')}; "
          f"врачи: {sum(bool(r['extract']['doctors']) for r in ok)}; ЛКЗ: {c('lkz')}; катаракта: {c('cataract')}; ночные линзы: {c('night_lenses')}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    if a.build:
        build()
    if a.run:
        run(a.limit)
    if a.fast:
        fast()
    if a.report:
        report()
