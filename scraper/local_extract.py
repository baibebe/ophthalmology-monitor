"""Консервативное извлечение из уже сохранённых Firecrawl-источников.

Не использует Gemini, Groq и интернет. Поля без прямого подтверждения остаются
пустыми: задача скрипта — подготовить честный базовый профиль и отчёт о пробелах.
"""

import argparse
import json
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse


BASE_DIR = Path(__file__).resolve().parent.parent
PILOT_DIR = BASE_DIR / "data" / "pilot"
DIRECTORY_DOMAINS = ("2gis.", "idoctor.", "medelement.", "prg.kz", "uchet.")
LOW_VALUE_DOMAINS = ("vision.kz",)

FEATURES = {
    "Лазерная_коррекция": (r"лазерн\w*\s+(?:коррекц|операц|лечен)", "Лазерная коррекция зрения"),
    "Катаракта": (r"катаракт", "Лечение катаракты"),
    "Глаукома": (r"глауком", "Лечение глаукомы"),
    "Детская_офтальмология": (r"детск\w*\s+офтальм", "Детская офтальмология"),
    "Хирургия": (r"(?:микро)?хирург|хирургическ\w*\s+(?:лечен|операц)", "Хирургическое лечение заболеваний глаз"),
    "ОКТ": (r"(?:оптическ\w*\s+когерентн\w*\s+томограф|\bОКТ\b)", "Оптическая когерентная томография (ОКТ)"),
}

SERVICE_RULES = (
    (r"консультац\w*\s+(?:врача[ -])?офтальм", "Консультация офтальмолога"),
    (r"диагностик\w*\s+(?:зрени|глаз|заболеван)", "Диагностика зрения"),
    (r"подбор\w*\s+(?:очк|контактн\w*\s+линз)", "Подбор очков и контактных линз"),
    (r"ортокератол|ночн\w*\s+линз", "Подбор ортокератологических (ночных) линз"),
    (r"узи\s*(?:глаз|органа зрения)?", "УЗИ глаз"),
    (r"факоэмульсификац", "Хирургия катаракты"),
    (r"витрэктом", "Витреоретинальная хирургия"),
    (r"косоглаз", "Лечение косоглазия"),
)


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--indices", default="46,60-111")
    return parser.parse_args()


def parse_indices(value):
    result = set()
    for part in value.split(","):
        part = part.strip()
        if "-" in part:
            start, end = (int(item) for item in part.split("-", 1))
            result.update(range(start, end + 1))
        elif part:
            result.add(int(part))
    return sorted(result)


def clean_text(value):
    return re.sub(r"\s+", " ", str(value or " ")).strip()


def unique(values):
    output = []
    seen = set()
    for value in values:
        value = clean_text(value)
        key = value.casefold()
        if value and key not in seen:
            output.append(value)
            seen.add(key)
    return output


def evidence(value=None, confidence="не найдено", source=None):
    return {"Значение": value, "Уверенность": confidence, "Источник": source}


def source_kind(url):
    host = urlparse(url).netloc.lower()
    return "вторичный_источник" if any(item in host for item in DIRECTORY_DOMAINS) else "официальный_сайт"


def find_phones(text):
    pattern = r"(?<!\d)(?:\+7|8)[\s()\-]*(?:7\d{2})[\s()\-]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}"
    values = []
    for match in re.findall(pattern, text):
        digits = re.sub(r"\D", "", match)
        if len(digits) == 11:
            values.append("+7 " + digits[1:4] + " " + digits[4:7] + " " + digits[7:9] + " " + digits[9:])
    return unique(values)


def find_doctors(text, url):
    doctors = []
    # Карточки iDoctor/похожих каталогов: заголовок и следующая строка со специальностью.
    pattern = re.compile(
        r"###\s*\[([^\]\n]{5,100})\][\s\S]{0,450}?\[([^\]\n]*(?:офтальмолог|окулист|хирург)[^\]\n]*)\]",
        re.IGNORECASE,
    )
    for match in pattern.finditer(text):
        name = clean_text(match.group(1))
        role = clean_text(match.group(2))
        if not re.fullmatch(r"[А-ЯЁІЇӘҒҚҢӨҰҮҺA-Z][А-ЯЁІЇӘҒҚҢӨҰҮҺA-Zа-яёіїәғқңөұүһ\- ]{4,100}", name):
            continue
        experience = re.search(r"стаж\s*(\d+)\s*лет", role, re.IGNORECASE)
        specialty = re.split(r"\s*[•·]\s*", role)[0]
        doctors.append({
            "Имя": name,
            "Специальность": specialty,
            "Стаж": f"{experience.group(1)} лет" if experience else None,
            "Источник": url,
            "Статус_подтверждения": source_kind(url),
        })
    seen = set()
    return [doctor for doctor in doctors if not (doctor["Имя"] in seen or seen.add(doctor["Имя"]))]


def official_sites(pages):
    sites = []
    for page in pages:
        url = page["url"]
        host = urlparse(url).netloc.lower()
        if host and not any(item in host for item in DIRECTORY_DOMAINS):
            sites.append(url)
        for candidate in re.findall(r"https?://[^\s)\]\\\"']+", page["text"]):
            host = urlparse(candidate).netloc.lower()
            if host and not any(item in host for item in DIRECTORY_DOMAINS + LOW_VALUE_DOMAINS):
                sites.append(candidate.rstrip(".,;"))
    return unique(sites)


def extract(input_file, output_file):
    with input_file.open(encoding="utf-8") as file:
        source_data = json.load(file)
    clinic = source_data.get("clinic", {})
    pages = []
    for page in source_data.get("pages", []):
        url = str(page.get("url", ""))
        if not url or any(domain in url.lower() for domain in LOW_VALUE_DOMAINS):
            continue
        pages.append({"url": url, "text": clean_text(page.get("content", ""))})

    all_text = "\n".join(page["text"] for page in pages)
    sources = [page["url"] for page in pages]
    feature_data = {}
    confirmed_services = []
    for field, (pattern, label) in FEATURES.items():
        page = next((item for item in pages if re.search(pattern, item["text"], re.IGNORECASE)), None)
        feature_data[field] = evidence(True if page else None, "подтверждено" if page else "не найдено", page["url"] if page else None)
        if page:
            confirmed_services.append(label)

    services = list(confirmed_services)
    for pattern, label in SERVICE_RULES:
        if re.search(pattern, all_text, re.IGNORECASE):
            services.append(label)
    services = unique(services)

    doctors = []
    for page in pages:
        doctors.extend(find_doctors(page["text"], page["url"]))
    seen = set()
    doctors = [doctor for doctor in doctors if not (doctor["Имя"] in seen or seen.add(doctor["Имя"]))]

    operations = []
    if feature_data["Катаракта"]["Значение"]:
        operations.append("Хирургия катаракты")
    if feature_data["Хирургия"]["Значение"]:
        operations.append("Хирургическое лечение заболеваний глаз")
    if feature_data["Лазерная_коррекция"]["Значение"]:
        operations.append("Лазерная коррекция зрения")

    result = {
        "Название": clinic.get("Название", ""),
        "Город": clinic.get("Город", ""),
        "Адрес": clinic.get("Адрес", ""),
        "Телефоны": find_phones(all_text),
        "Email": unique(re.findall(r"[\w.+-]+@[\w.-]+\.[A-Za-zА-Яа-я]{2,}", all_text)),
        "Сайт": official_sites(pages),
        "Instagram": unique(re.findall(r"https?://(?:www\.)?instagram\.com/[^\s)\]]+", all_text)),
        "WhatsApp": [],
        "Врачи": doctors,
        "Врачи_требуют_проверки": [],
        "Операции": operations,
        "Услуги": services,
        "Диагностика": ["Оптическая когерентная томография (ОКТ)"] if feature_data["ОКТ"]["Значение"] else [],
        "Лечение": unique([label for field, (_, label) in FEATURES.items() if field in {"Катаракта", "Глаукома"} and feature_data[field]["Значение"]]),
        "Детская_офтальмология": feature_data["Детская_офтальмология"]["Значение"] is True,
        "Хирургия": ["Хирургическое лечение заболеваний глаз"] if feature_data["Хирургия"]["Значение"] else [],
        "Лазерные_процедуры": ["Лазерная коррекция зрения"] if feature_data["Лазерная_коррекция"]["Значение"] else [],
        "Оборудование": ["Аппарат для ОКТ"] if feature_data["ОКТ"]["Значение"] else [],
        "Другие_направления": [],
        "Ночные_линзы": evidence(),
        "Бренды_ночных_линз": {"Значения": [], "Уверенность": "не найдено", "Источники": []},
        "Ключевые_признаки": {
            **feature_data,
            "Количество_врачей": {
                "Значение": len(doctors),
                "Уверенность": "подтверждено" if doctors else "не найдено",
                "Источники": unique([doctor["Источник"] for doctor in doctors]),
            },
        },
        "Источники": sources,
        "Количество_врачей": len(doctors),
        "Количество_врачей_требуют_проверки": 0,
        "2GIS_ID": clinic.get("2GIS_ID"),
        "_meta": {
            "Провайдер": "Codex local extraction",
            "Модель": "Без LLM",
            "Источников проанализировано": len(sources),
            "Дата обработки": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "2GIS_ID": clinic.get("2GIS_ID"),
            "Примечание": "Консервативное правило: неполное подтверждение оставлено пустым.",
        },
    }
    output_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def main():
    args = parse_args()
    report = []
    for index in parse_indices(args.indices):
        source_file = PILOT_DIR / f"{index:03d}_sources.json"
        output_file = PILOT_DIR / f"{index:03d}_research.json"
        if not source_file.exists():
            report.append({"index": index, "status": "no_sources"})
            continue
        result = extract(source_file, output_file)
        empty = [field for field in ("Врачи", "Услуги", "Операции", "Сайт", "Телефоны") if not result[field]]
        report.append({"index": index, "status": "ok", "empty_important_fields": empty})
        print(f"{index:03d}: готово; пусто: {', '.join(empty) or 'нет'}")
    (PILOT_DIR / "local_extraction_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
