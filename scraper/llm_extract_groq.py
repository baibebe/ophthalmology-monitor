"""Groq-версия извлечения профиля клиники.

Отдельный файл: Gemini-экстрактор остаётся резервным и не изменяется.
Groq вызывается по OpenAI-совместимому HTTP API через уже установленный
requests, поэтому новый пакет устанавливать не требуется.
"""

import argparse
import json
import os
import random
import re
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

# Переиспользуем единую Pydantic-схему и промпт, чтобы JSON обеих моделей был
# совместим. Импорт не делает запросов Gemini.
try:
    from .llm_extract import ClinicResearch
except ImportError:
    from llm_extract import ClinicResearch


BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_INPUT_FILE = BASE_DIR / "data" / "firecrawl_test.json"
DEFAULT_OUTPUT_FILE = BASE_DIR / "data" / "clinic_research.json"

# Загружаем .env до чтения модели: иначе GROQ_MODEL из .env игнорируется.
load_dotenv(BASE_DIR / ".env")

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models"
# Llama 3.3 была отключена Groq 16 августа 2026 года. GPT-OSS 120B —
# официальный преемник и поддерживает JSON Object Mode.
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
MODEL_FALLBACKS = (
    "openai/gpt-oss-120b",
    "qwen/qwen3.6-27b",
    "openai/gpt-oss-20b",
)
RATE_STATE_FILE = BASE_DIR / "data" / "pilot" / ".groq_rate_state.json"

# Llama 3.3 70B поддерживает обычный Chat Completions и имеет большой контекст.
# Вход всё равно компактный, чтобы не посылать технический мусор 2GIS.
# За всю клинику берём больше материала, но разбиваем его на безопасные
# запросы. Так даже GPT-OSS 20B с лимитом 8K TPM не получает один огромный
# запрос вместе с потенциально длинным JSON-ответом.
MAX_SOURCES_FOR_LLM = 6
MAX_CHARS_PER_SOURCE = 1_750
MAX_TOTAL_SOURCE_CHARS = 8_000
MAX_CHARS_PER_REQUEST = 3_500
MAX_COMPLETION_TOKENS = 1_200
MIN_SECONDS_BETWEEN_SUCCESSFUL_REQUESTS = 62
MAX_ATTEMPTS = 4
TRUNCATION_NOTICE = "\n[ТЕКСТ ОБРЕЗАН ПО ЛИМИТУ]"

SECONDARY_SOURCE_MARKERS = (
    "2gis.", "103.", "idoctor.", "medelement.", "uchet.", "yandex.",
)
LOW_VALUE_SOURCE_MARKERS = (
    "/gallery/", "instagram.", "facebook.", "youtube.",
)

def parse_args():
    parser = argparse.ArgumentParser(
        description="Извлечь профиль клиники через Groq."
    )
    parser.add_argument("--input", default=str(DEFAULT_INPUT_FILE))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT_FILE))
    return parser.parse_args()


def resolve_available_model(api_key):
    """Выбирает модель только из списка, доступного конкретному API-ключу."""

    global GROQ_MODEL
    headers = {"Authorization": f"Bearer {api_key}"}
    try:
        response = requests.get(GROQ_MODELS_URL, headers=headers, timeout=30)
        response.raise_for_status()
        available = {
            item.get("id")
            for item in response.json().get("data", [])
            if item.get("active", True)
        }
    except requests.RequestException as error:
        # Список моделей — вспомогательная проверка. Если временно недоступен,
        # всё равно пробуем официальный основной идентификатор.
        print(f"Не удалось проверить каталог моделей Groq: {error}")
        return GROQ_MODEL

    candidates = (GROQ_MODEL, *MODEL_FALLBACKS)
    for candidate in candidates:
        if candidate in available:
            GROQ_MODEL = candidate
            print(f"Groq выбрал доступную модель: {GROQ_MODEL}")
            return GROQ_MODEL

    text_models = ", ".join(sorted(available)) or "нет доступных моделей"
    raise RuntimeError(
        "У ключа нет подходящей текстовой модели Groq. Доступны: "
        + text_models
    )


def build_compact_sources(data):
    clinic = data.get("clinic", {})
    pages = data.get("pages", [])

    print("=" * 80)
    print("GROQ АНАЛИЗ КЛИНИКИ")
    print("=" * 80)
    print(f"МОДЕЛЬ: {GROQ_MODEL}")
    print(f"КЛИНИКА: {clinic.get('Название', 'Неизвестная клиника')}")
    print(f"ГОРОД: {clinic.get('Город', '')}")
    print()

    useful_pages = []
    for page in pages:
        url = page.get("url", "")
        lower_url = url.lower()

        if "vision.kz" in lower_url:
            print(f"ИСКЛЮЧЕН ИСТОЧНИК: {url}")
            continue
        if any(marker in lower_url for marker in LOW_VALUE_SOURCE_MARKERS):
            print(f"ИСКЛЮЧЕН НИЗКОПРИОРИТЕТНЫЙ ИСТОЧНИК: {url}")
            continue

        useful_pages.append(page)

    def priority(page):
        url = page.get("url", "").lower()
        return 2 if any(marker in url for marker in SECONDARY_SOURCE_MARKERS) else 1

    useful_pages.sort(key=priority)

    selected_pages = []
    total_chars = 0

    for page in useful_pages:
        if len(selected_pages) >= MAX_SOURCES_FOR_LLM:
            break

        remaining = MAX_TOTAL_SOURCE_CHARS - total_chars
        if remaining <= 0:
            break

        original_content = str(page.get("content", ""))
        allowed = min(MAX_CHARS_PER_SOURCE, remaining)
        truncated = len(original_content) > allowed

        if truncated:
            # Маркер тоже входит в лимит, иначе 12 000 незаметно превращаются
            # в 12 026 символов на каждом обрезанном источнике.
            allowed_content_chars = max(0, allowed - len(TRUNCATION_NOTICE))
            content = original_content[:allowed_content_chars] + TRUNCATION_NOTICE
        else:
            content = original_content

        selected_pages.append({**page, "_groq_content": content})
        total_chars += len(content)
        number = len(selected_pages)
        print(
            f"[{number}] {page.get('title', '')} "
            f"({len(content)} символов{' — обрезано' if truncated else ''})"
        )
    source_batches = []
    batch_blocks = []
    batch_chars = 0
    for number, page in enumerate(selected_pages, 1):
        content = str(page.get("_groq_content", ""))
        block = f"""
============================================================
ИСТОЧНИК {number}
============================================================
Название страницы: {page.get('title', '')}
URL: {page.get('url', '')}
СОДЕРЖИМОЕ:
{content}
"""
        if batch_blocks and batch_chars + len(content) > MAX_CHARS_PER_REQUEST:
            source_batches.append("\n".join(batch_blocks))
            batch_blocks = []
            batch_chars = 0
        batch_blocks.append(block)
        batch_chars += len(content)

    if batch_blocks:
        source_batches.append("\n".join(batch_blocks))

    print(
        f"\nВ Groq отобрано: {len(selected_pages)} источника(ов), "
        f"{total_chars} символов из лимита {MAX_TOTAL_SOURCE_CHARS}. "
        f"Будет запросов: {len(source_batches)}."
    )
    return clinic, selected_pages, source_batches


def build_groq_prompt(clinic, source_text):
    """Короткий промпт для ограниченного контекста Groq."""

    return f"""
Извлеки данные офтальмологической клиники строго из источников ниже.
Клиника: {clinic.get('Название', '')}; город: {clinic.get('Город', '')}.

Верни только JSON. Не придумывай факты. Для отсутствующих одиночных значений
используй null, для списков []. Врача добавляй только при явном указании;
у каждого врача укажи Источник и Статус_подтверждения (официальный_сайт либо
вторичный_источник). Ночные линзы true — только при прямом подтверждении;
иначе Значение null и Уверенность не найдено. Источники будут заполнены кодом.

Используй по возможности эти ключи: Название, Город, Адрес, Телефоны, Email,
Сайт, Instagram, WhatsApp, Врачи, Врачи_требуют_проверки, Операции, Услуги,
Диагностика, Лечение, Детская_офтальмология, Хирургия, Лазерные_процедуры,
Оборудование, Другие_направления, Ночные_линзы, Бренды_ночных_линз,
Ключевые_признаки, Количество_врачей, Количество_врачей_требуют_проверки.

Для Ночные_линзы используй объект {{"Значение": null|true|false,
"Уверенность": "подтверждено"|"не найдено"|"неоднозначно", "Источник": null|URL}}.
Для Бренды_ночных_линз: {{"Значения": [], "Уверенность": "не найдено",
"Источники": []}}. Для Ключевые_признаки используй такие же объекты для
Лазерная_коррекция, Катаракта, Глаукома, Детская_офтальмология, Хирургия, ОКТ;
а Количество_врачей: {{"Значение": 0, "Уверенность": "не найдено", "Источники": []}}.

ИСТОЧНИКИ:
{source_text}
"""


def read_last_success_at():
    """Общее время последнего запроса для отдельных процессов run_pilot."""

    try:
        with RATE_STATE_FILE.open(encoding="utf-8") as file:
            return float(json.load(file).get("last_success_at", 0))
    except (FileNotFoundError, OSError, ValueError, json.JSONDecodeError):
        return 0.0


def save_last_success_at():
    RATE_STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with RATE_STATE_FILE.open("w", encoding="utf-8") as file:
        json.dump({"last_success_at": time.time()}, file)


def wait_for_success_window():
    elapsed = time.time() - read_last_success_at()
    delay = MIN_SECONDS_BETWEEN_SUCCESSFUL_REQUESTS - elapsed
    if delay > 0:
        print(f"Ожидание минутного лимита Groq: {delay:.0f} сек...")
        time.sleep(delay)


def retry_delay(response):
    value = response.headers.get("retry-after")
    if value:
        try:
            return max(1, int(float(value)))
        except ValueError:
            pass

    reset = response.headers.get("x-ratelimit-reset-tokens")
    if reset:
        try:
            return max(1, int(float(reset.rstrip("s"))))
        except ValueError:
            pass

    return 60


def extract_json_object(text):
    """Убирает Markdown-обёртку, если модель всё же добавила её."""

    text = text.strip()
    fenced = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, flags=re.DOTALL)

    if fenced:
        return fenced.group(1).strip()

    start = text.find("{")
    end = text.rfind("}")

    if start >= 0 and end > start:
        return text[start:end + 1]

    return text


def normalize_groq_payload(raw_result):
    """Приводит допустимые вариации JSON-модели к нашей строгой схеме.

    JSON Object Mode гарантирует синтаксис JSON, но не типы полей. Например,
    модель может вернуть null вместо [] или один URL вместо массива URL. Это
    не должно отменять весь результат исследования.
    """

    data = json.loads(raw_result)
    if not isinstance(data, dict):
        raise ValueError("Groq вернул JSON, но корневой элемент не объект.")

    string_fields = ("Название", "Город", "Адрес")
    list_fields = (
        "Телефоны", "Email", "Сайт", "Instagram", "WhatsApp", "Врачи",
        "Врачи_требуют_проверки", "Операции", "Услуги", "Диагностика",
        "Лечение", "Хирургия", "Лазерные_процедуры", "Оборудование",
        "Другие_направления", "Источники",
    )

    for field in string_fields:
        if data.get(field) is None:
            data[field] = ""
        elif not isinstance(data.get(field), str):
            data[field] = str(data[field])

    for field in list_fields:
        value = data.get(field)
        if value is None or isinstance(value, (int, float, bool)):
            data[field] = []
        elif isinstance(value, str):
            data[field] = [value]
        elif not isinstance(value, list):
            data[field] = []

    if data.get("Детская_офтальмология") is None:
        data["Детская_офтальмология"] = False
    elif not isinstance(data.get("Детская_офтальмология"), bool):
        data["Детская_офтальмология"] = False

    key_features = data.get("Ключевые_признаки")
    if not isinstance(key_features, dict):
        key_features = {}
        data["Ключевые_признаки"] = key_features

    # Модели нередко кладут доказательство количества в одноимённое поле,
    # хотя в итоговой схеме число и доказательства разделены.
    for field in ("Количество_врачей", "Количество_врачей_требуют_проверки"):
        value = data.get(field)
        if isinstance(value, dict):
            if field == "Количество_врачей":
                key_features["Количество_врачей"] = value
            data[field] = value.get("Значение", 0)
        elif value is None or not isinstance(value, int):
            data[field] = 0

    return json.dumps(data, ensure_ascii=False)


def merge_chunk_results(results):
    """Объединяет независимые результаты частей сайта без нового LLM-запроса."""

    merged = results[0].model_dump(by_alias=True)
    list_fields = (
        "Телефоны", "Email", "Сайт", "Instagram", "WhatsApp", "Врачи",
        "Врачи_требуют_проверки", "Операции", "Услуги", "Диагностика",
        "Лечение", "Хирургия", "Лазерные_процедуры", "Оборудование",
        "Другие_направления",
    )

    for result in results[1:]:
        current = result.model_dump(by_alias=True)

        for field in ("Название", "Город", "Адрес"):
            if not merged.get(field) and current.get(field):
                merged[field] = current[field]

        for field in list_fields:
            seen = {
                json.dumps(item, ensure_ascii=False, sort_keys=True)
                for item in merged[field]
            }
            for item in current[field]:
                marker = json.dumps(item, ensure_ascii=False, sort_keys=True)
                if marker not in seen:
                    merged[field].append(item)
                    seen.add(marker)

        merged["Детская_офтальмология"] = (
            merged["Детская_офтальмология"]
            or current["Детская_офтальмология"]
        )

        # Для признаков сохраняем вариант с более сильным подтверждением.
        for field in ("Ночные_линзы",):
            old = merged[field]
            new = current[field]
            if new["Уверенность"] == "подтверждено" and old["Уверенность"] != "подтверждено":
                merged[field] = new

        for field in ("Бренды_ночных_линз",):
            old = merged[field]
            new = current[field]
            for value in new["Значения"]:
                if value not in old["Значения"]:
                    old["Значения"].append(value)
            for url in new["Источники"]:
                if url not in old["Источники"]:
                    old["Источники"].append(url)
            if new["Уверенность"] == "подтверждено":
                old["Уверенность"] = "подтверждено"

        for feature, new in current["Ключевые_признаки"].items():
            old = merged["Ключевые_признаки"][feature]
            if (
                new.get("Уверенность") == "подтверждено"
                and old.get("Уверенность") != "подтверждено"
            ):
                merged["Ключевые_признаки"][feature] = new

    return ClinicResearch.model_validate(merged)


class GroqAPIError(RuntimeError):
    def __init__(self, status_code, retry_after=None):
        super().__init__(f'Groq API {status_code}')
        self.status_code = status_code
        self.retry_after = retry_after


def generate_with_groq(prompt, api_key, response_schema=None, max_completion_tokens=None, rotate_on_rate_limit=False):
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": GROQ_MODEL,
        "temperature": 0,
        "max_completion_tokens": max_completion_tokens or MAX_COMPLETION_TOKENS,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Ты извлекаешь факты из источников. Ответь строго одним "
                    "валидным JSON-объектом без Markdown, комментариев и текста вне JSON."
                ),
            },
            {"role": "user", "content": prompt},
        ],
    }

    # JSON Object Mode гарантирует валидный JSON, но не навязывает модели
    # слишком сложную Pydantic-схему (она и была причиной 400 ранее).
    payload["response_format"] = {"type": "json_object"}
    if response_schema:
        if GROQ_MODEL.startswith('openai/gpt-oss-'):
            schema = json.loads(json.dumps(response_schema))
            def close_objects(node):
                if isinstance(node, dict):
                    if node.get('type') == 'object':
                        node['additionalProperties'] = False
                    for child in node.values():
                        close_objects(child)
                elif isinstance(node, list):
                    for child in node:
                        close_objects(child)
            close_objects(schema)
            payload['response_format'] = {'type': 'json_schema', 'json_schema': {
                'name': 'orthok_evidence', 'strict': True, 'schema': schema}}
        else:
            payload['messages'][1]['content'] += '\nJSON SCHEMA:\n' + json.dumps(response_schema, ensure_ascii=False)
    if GROQ_MODEL.startswith("openai/gpt-oss-"):
        payload["reasoning_effort"] = "low"

    for attempt in range(1, MAX_ATTEMPTS + 1):
        wait_for_success_window()
        response = requests.post(GROQ_URL, headers=headers, json=payload, timeout=120)

        if response.ok:
            save_last_success_at()
            body = response.json()
            if response_schema and body['choices'][0].get('finish_reason') == 'length':
                raise RuntimeError('Groq output truncated; reduce source batch size, no partial facts accepted')
            message = body["choices"][0]["message"]
            content = message.get("content")

            if content:
                return content

            # Не скрываем полезную диагностику провайдера за ошибкой Pydantic.
            raise RuntimeError(
                "Groq вернул пустой content: "
                + json.dumps(
                    {
                        "finish_reason": body["choices"][0].get("finish_reason"),
                        "message_keys": list(message.keys()),
                        "usage": body.get("usage"),
                    },
                    ensure_ascii=False,
                )
            )

        if rotate_on_rate_limit and response.status_code in (402, 429):
            raise GroqAPIError(response.status_code, retry_delay(response)) from None
        if response.status_code == 429 and attempt < MAX_ATTEMPTS:
            delay = retry_delay(response)
            print(
                f"Groq достиг лимита. Повтор {attempt + 1}/{MAX_ATTEMPTS} "
                f"через {delay} сек..."
            )
            time.sleep(delay)
            continue

        try:
            details = response.json()
        except ValueError:
            details = response.text
        raise RuntimeError(f"Groq API {response.status_code}: {details}")


def main():
    args = parse_args()
    load_dotenv(BASE_DIR / ".env")
    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        raise ValueError("Не найден GROQ_API_KEY в .env")

    resolve_available_model(api_key)

    # llm_extract.load_data использует глобальный путь, поэтому здесь читаем
    # выбранный входной файл непосредственно.
    input_file = Path(args.input)
    if not input_file.exists():
        raise FileNotFoundError(f"Не найден файл: {input_file}")
    with input_file.open(encoding="utf-8") as file:
        data = json.load(file)

    clinic, pages, source_batches = build_compact_sources(data)
    if not pages:
        print("Нет подходящих источников для анализа.")
        return

    results = []
    for batch_number, source_text in enumerate(source_batches, 1):
        print(f"\nОтправляем часть {batch_number}/{len(source_batches)} в Groq...")
        raw_result = normalize_groq_payload(
            extract_json_object(
                generate_with_groq(build_groq_prompt(clinic, source_text), api_key)
            )
        )
        try:
            results.append(ClinicResearch.model_validate_json(raw_result))
        except Exception as error:
            print("Groq вернул JSON, который не проходит схему:")
            print(raw_result)
            raise error

    result = merge_chunk_results(results)

    result_dict = result.model_dump(by_alias=True)
    result_dict["Источники"] = [page.get("url") for page in pages if page.get("url")]
    result_dict["2GIS_ID"] = clinic.get("2GIS_ID")
    if clinic.get("Адрес"):
        result_dict["Адрес"] = clinic["Адрес"]

    result_dict["Количество_врачей"] = len(result_dict.get("Врачи", []))
    result_dict["Количество_врачей_требуют_проверки"] = len(
        result_dict.get("Врачи_требуют_проверки", [])
    )
    result_dict["Ключевые_признаки"]["Количество_врачей"]["Значение"] = (
        result_dict["Количество_врачей"]
    )
    result_dict["_meta"] = {
        "Провайдер": "Groq",
        "Модель": GROQ_MODEL,
        "Источников проанализировано": len(pages),
        "Дата обработки": time.strftime("%Y-%m-%d %H:%M:%S"),
        "2GIS_ID": clinic.get("2GIS_ID"),
    }

    output_file = Path(args.output)
    output_file.parent.mkdir(parents=True, exist_ok=True)
    with output_file.open("w", encoding="utf-8") as file:
        json.dump(result_dict, file, ensure_ascii=False, indent=2)

    print("\n" + "=" * 80)
    print("ГОТОВО (GROQ)")
    print("=" * 80)
    print(f"Результат сохранён: {output_file}")
    print(f"Врачей: {result_dict['Количество_врачей']}")
    print(f"Операций: {len(result_dict.get('Операции', []))}")


if __name__ == "__main__":
    main()
