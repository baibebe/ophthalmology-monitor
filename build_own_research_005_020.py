"""Build source-grounded, ophthalmology-only profiles for V2 indices 5–20.

Facts in this file were extracted manually from the URLs stored in
``source_coverage_005_020.json``.  The script contains no LLM calls and never
fills an unconfirmed field with a guess.
"""

import json
from datetime import datetime
from pathlib import Path


BASE = Path(__file__).resolve().parent
BRANCHES = BASE / "data" / "ophthalmology_v2_branches.json"
COVERAGE = BASE / "data" / "v2" / "own_engine" / "source_coverage_005_020.json"
OUT = BASE / "data" / "v2" / "own_engine"


def evidence(value=None, source=None):
    return {
        "Значение": value,
        "Уверенность": "подтверждено" if source else "не найдено",
        "Источник": source,
    }


FACTS = {
    5: {
        "Услуги": ["Консультация офтальмолога", "Подбор очков", "Подбор контактных линз", "Аппаратное лечение зрения у детей"],
        "Диагностика": ["Комплексная диагностика зрения", "Проверка остроты зрения", "Офтальмоскопия", "Тонометрия", "Автокераторефрактометрия", "Циклоплегия", "Осмотр глазного дна"],
        "Лечение": ["Промывание слёзных путей", "Массаж век", "Удаление инородного тела"],
        "Детская": True, "ОКТ": False,
        "Источники_фактов": {
            "Услуги": "https://actualoptic.kz/diagnostika-zreniya/",
            "Диагностика": "https://actualoptic.kz/diagnostika-zreniya/",
            "Лечение": "https://actualoptic.kz/staff_view/?staff_id=113",
        },
    },
    6: {"Услуги": ["Офтальмология", "Лечение заболеваний глаз"], "Диагностика": [], "Лечение": ["Лечение заболеваний глаз"], "Детская": False},
    7: {"Услуги": ["Офтальмология"], "Диагностика": [], "Лечение": ["Лечение глаукомы", "Лечение катаракты"], "Операции": [], "Детская": False},
    8: {"Услуги": [], "Диагностика": [], "Лечение": [], "Детская": False},
    9: {"Услуги": ["Проверка зрения", "Подбор контактных линз"], "Диагностика": ["Проверка зрения"], "Лечение": [], "Детская": False},
    10: {"Услуги": ["Проверка зрения", "Подбор контактных линз", "Подбор очков"], "Диагностика": ["Проверка зрения"], "Лечение": [], "Детская": False},
    11: {"Услуги": ["Проверка зрения", "Подбор очков", "Подбор контактных линз"], "Диагностика": ["Проверка зрения"], "Лечение": [], "Детская": False},
    12: {"Услуги": ["Проверка зрения", "Подбор очков", "Подбор контактных линз"], "Диагностика": ["Проверка зрения"], "Лечение": [], "Детская": False},
    13: {"Услуги": ["Проверка зрения", "Подбор очков", "Подбор контактных линз"], "Диагностика": ["Проверка зрения"], "Лечение": [], "Детская": False},
    14: {"Услуги": ["Проверка зрения", "Подбор очков", "Подбор контактных линз"], "Диагностика": ["Проверка зрения"], "Лечение": [], "Детская": False},
    15: {
        "Услуги": ["Приём офтальмолога", "Подбор очковой коррекции", "Амбулаторная офтальмологическая помощь"],
        "Диагностика": ["Рефрактометрия", "Биомикроскопия", "Тонометрия", "Визометрия", "Периметрия", "УЗИ глаза (А- и B-сканирование)", "Расчёт интраокулярной линзы", "Циклоскопия", "Гониоскопия", "Осмотр глазного дна"],
        "Лечение": ["Лазерное лечение глаукомы", "Лазерное лечение миопии"],
        "Операции": ["Экстракция катаракты с имплантацией ИОЛ", "Лазерная коагуляция сетчатки", "Удаление халязиона", "Удаление ячменя", "Аллопластика птеригиума"],
        "Врачи": [
            {"Имя": "Талипов Тулеген Каримович", "Специальность": "Офтальмолог-хирург", "Стаж": "Более 30 лет"},
            {"Имя": "Сатыбалдинов Данияр Рахимжанович", "Специальность": "Офтальмолог-хирург", "Стаж": None},
        ], "Детская": False,
    },
    16: {"Услуги": ["Изготовление очков", "Подбор контактных линз", "Аппаратная коррекция зрения", "Консультация офтальмолога"], "Диагностика": [], "Лечение": ["Аппаратная коррекция зрения"], "Детская": True},
    17: {"Услуги": ["Изготовление очков", "Подбор контактных линз", "Аппаратная коррекция зрения", "Консультация офтальмолога"], "Диагностика": [], "Лечение": ["Аппаратная коррекция зрения"], "Детская": True},
    18: {"Услуги": ["Проверка зрения"], "Диагностика": ["Проверка зрения"], "Лечение": [], "Детская": False},
    19: {"Услуги": ["Проверка зрения"], "Диагностика": ["Проверка зрения"], "Лечение": [], "Детская": False},
    20: {
        "Услуги": ["Консультация детского офтальмолога", "Контроль миопии", "Диагностика зрения у детей", "Подбор очков", "Подбор мягких дефокусных линз", "Подбор ночных линз", "Аппаратное лечение"],
        "Диагностика": ["Полная диагностика зрения", "Биометрия", "Анализ зрительных привычек"],
        "Лечение": ["Контроль миопии", "Лечение косоглазия", "Аппаратное лечение"],
        "Детская": True, "Ночные": True,
        "Источники_фактов": {
            "Услуги": "https://ozatoptics.kz/",
            "Диагностика": "https://ozatoptics.kz/",
            "Лечение": "https://ozatoptics.kz/",
        },
    },
}


def make_record(index, branch, coverage):
    facts = FACTS[index]
    source_urls = coverage["sources"]
    # 2GIS remains a supplementary locator only. It is not counted toward the
    # required independent-source threshold.
    locator = f"https://2gis.kz/firm/{branch['2GIS_ID']}"
    sources = list(dict.fromkeys([*source_urls, locator]))
    fact_source = source_urls[0] if source_urls else locator
    fact_sources = facts.get("Источники_фактов", {})
    evidence_by_section = {
        section: fact_sources.get(section, fact_source)
        for section, values in {
            "Врачи": facts.get("Врачи", []),
            "Операции": facts.get("Операции", []),
            "Услуги": facts.get("Услуги", []),
            "Диагностика": facts.get("Диагностика", []),
            "Лечение": facts.get("Лечение", []),
        }.items()
        if values
    }
    doctors = []
    for doctor in facts.get("Врачи", []):
        doctors.append({**doctor, "Источник": fact_source, "Статус_подтверждения": "вторичный_источник"})
    surgery = bool(facts.get("Операции"))
    result = {
        "Название": branch["Название"], "Город": branch["Город"], "Адрес": branch["Адрес"],
        "Телефоны": [], "Email": [], "Сайт": [], "Instagram": [], "WhatsApp": [],
        "Врачи": doctors, "Врачи_требуют_проверки": [],
        "Операции": facts.get("Операции", []), "Услуги": facts["Услуги"], "Диагностика": facts["Диагностика"], "Лечение": facts["Лечение"],
        "Детская_офтальмология": facts.get("Детская", False),
        "Хирургия": ["Офтальмологическая хирургия"] if surgery else [],
        "Лазерные_процедуры": [item for item in facts.get("Лечение", []) if "Лазер" in item] + [item for item in facts.get("Операции", []) if "Лазер" in item],
        "Оборудование": [], "Другие_направления": [],
        "Ночные_линзы": evidence(True, fact_source) if facts.get("Ночные") else evidence(),
        "Бренды_ночных_линз": {"Значения": [], "Уверенность": "не найдено", "Источники": []},
        "Ключевые_признаки": {
            "Лазерная_коррекция": evidence(True, fact_source) if any("миопии" in x.lower() for x in facts.get("Лечение", [])) else evidence(),
            "Катаракта": evidence(True, fact_source) if any("катаракт" in x.lower() for x in [*facts.get("Лечение", []), *facts.get("Операции", [])]) else evidence(),
            "Глаукома": evidence(True, fact_source) if any("глауком" in x.lower() for x in facts.get("Лечение", [])) else evidence(),
            "Детская_офтальмология": evidence(True, fact_source) if facts.get("Детская") else evidence(),
            "Хирургия": evidence(True, fact_source) if surgery else evidence(),
            "ОКТ": evidence(),
            "Количество_врачей": {"Значение": len(doctors), "Уверенность": "подтверждено" if doctors else "не найдено", "Источники": [fact_source] if doctors else []},
        },
        "Источники": sources, "Количество_врачей": len(doctors), "Количество_врачей_требуют_проверки": 0,
        "Доказательства": evidence_by_section,
        "2GIS_ID": branch["2GIS_ID"],
        "_meta": {"Провайдер": "Codex direct web research", "Модель": "Без LLM", "Индекс_филиала": index, "Независимых_источников": coverage["independent_sources"], "Статус_источников": coverage["status"], "Дата обработки": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "Примечание": "Только прямо подтверждённые офтальмологические данные."},
    }
    return result


def main():
    branches = json.loads(BRANCHES.read_text(encoding="utf-8"))
    coverage = {item["branch_index"]: item for item in json.loads(COVERAGE.read_text(encoding="utf-8"))}
    manifest = []
    for index in range(5, 21):
        result = make_record(index, branches[index], coverage[index])
        filename = OUT / f"{index:04d}_research.json"
        filename.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        manifest.append({"branch_index": index, "research_file": str(filename.relative_to(BASE)), "status": coverage[index]["status"]})
    (OUT / "research_manifest_005_020.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Создано карточек: {len(manifest)}")


if __name__ == "__main__":
    main()
