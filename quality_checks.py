"""Локальная проверка качества результата исследования одной клиники.

Скрипт не вызывает API и ничего не изменяет. Он проверяет, что ссылки в
доказательствах взяты из собранных источников и что зависимые поля не
противоречат друг другу.
"""

import argparse
import json
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
RESULT_FILE = BASE_DIR / "data" / "clinic_research.json"


def add_issue(issues, level, message):
    issues.append((level, message))


def validate_boolean_evidence(name, evidence, sources, issues):
    if not isinstance(evidence, dict):
        add_issue(issues, "ERROR", f"{name}: ожидается объект доказательства.")
        return

    value = evidence.get("Значение")
    confidence = evidence.get("Уверенность")
    source = evidence.get("Источник")

    if confidence == "подтверждено":
        if value is None:
            add_issue(issues, "ERROR", f"{name}: подтверждено без значения.")
        if source not in sources:
            add_issue(issues, "ERROR", f"{name}: источник не входит в Источники.")
    elif confidence == "не найдено":
        if value is not None:
            add_issue(issues, "ERROR", f"{name}: «не найдено» должно иметь значение null.")
        if source is not None:
            add_issue(issues, "WARNING", f"{name}: при «не найдено» источник лучше оставить null.")
    elif confidence == "неоднозначно":
        if source not in sources:
            add_issue(issues, "ERROR", f"{name}: неоднозначный факт должен ссылаться на источник.")
    else:
        add_issue(issues, "ERROR", f"{name}: неизвестная уверенность «{confidence}».")


def validate_list_evidence(name, evidence, sources, issues):
    if not isinstance(evidence, dict):
        add_issue(issues, "ERROR", f"{name}: ожидается объект доказательства.")
        return

    values = evidence.get("Значения", [])
    confidence = evidence.get("Уверенность")
    evidence_sources = evidence.get("Источники", [])

    if not isinstance(values, list) or not isinstance(evidence_sources, list):
        add_issue(issues, "ERROR", f"{name}: значения и источники должны быть списками.")
        return

    invalid_sources = [url for url in evidence_sources if url not in sources]
    if invalid_sources:
        add_issue(issues, "ERROR", f"{name}: неизвестные источники: {invalid_sources}")

    if confidence == "подтверждено" and (not values or not evidence_sources):
        add_issue(issues, "ERROR", f"{name}: подтверждение требует значений и источников.")
    elif confidence == "не найдено" and (values or evidence_sources):
        add_issue(issues, "ERROR", f"{name}: «не найдено» должно иметь пустые списки.")
    elif confidence not in {"подтверждено", "не найдено", "неоднозначно"}:
        add_issue(issues, "ERROR", f"{name}: неизвестная уверенность «{confidence}».")


def parse_args():
    parser = argparse.ArgumentParser(
        description="Проверить качество одного JSON-результата клиники."
    )
    parser.add_argument(
        "--input",
        default=str(RESULT_FILE),
        help="Путь к JSON с результатом исследования.",
    )
    parser.add_argument(
        "--report",
        help="Путь для машиночитаемого отчёта QA в JSON.",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    result_file = Path(args.input)

    if not result_file.exists():
        raise FileNotFoundError(f"Не найден результат: {result_file}")

    with result_file.open(encoding="utf-8") as file:
        result = json.load(file)

    issues = []
    sources = result.get("Источники", [])

    if not isinstance(sources, list) or not sources:
        add_issue(issues, "ERROR", "Поле Источники должно содержать хотя бы один URL.")
        sources = []

    validate_boolean_evidence(
        "Ночные_линзы", result.get("Ночные_линзы"), sources, issues
    )
    validate_list_evidence(
        "Бренды_ночных_линз", result.get("Бренды_ночных_линз"), sources, issues
    )

    features = result.get("Ключевые_признаки", {})
    for field in (
        "Лазерная_коррекция",
        "Катаракта",
        "Глаукома",
        "Детская_офтальмология",
        "Хирургия",
        "ОКТ",
    ):
        validate_boolean_evidence(field, features.get(field), sources, issues)

    doctors = result.get("Врачи", [])
    count = result.get("Количество_врачей")
    if count != len(doctors):
        add_issue(issues, "ERROR", "Количество_врачей не совпадает с длиной Врачи.")

    doctors_to_review = result.get("Врачи_требуют_проверки", [])

    for doctor in doctors:
        name = doctor.get("Имя", "Неизвестный врач")
        source = doctor.get("Источник")

        if source not in sources:
            add_issue(
                issues,
                "ERROR",
                f"Врач {name}: источник должен входить в Источники.",
            )

        if doctor.get("Статус_подтверждения") == "вторичный_источник":
            add_issue(
                issues,
                "WARNING",
                f"Врач {name} в основном списке подтверждён только вторичным источником.",
            )

    for doctor in doctors_to_review:
        name = doctor.get("Имя", "Неизвестный врач")
        source = doctor.get("Источник")

        if source not in sources:
            add_issue(
                issues,
                "ERROR",
                f"Врач на проверке {name}: источник должен входить в Источники.",
            )

        if doctor.get("Статус_подтверждения") != "вторичный_источник":
            add_issue(
                issues,
                "ERROR",
                f"Врач на проверке {name}: неверный статус подтверждения.",
            )

    if result.get("Количество_врачей_требуют_проверки") != len(doctors_to_review):
        add_issue(
            issues,
            "ERROR",
            "Количество_врачей_требуют_проверки не совпадает со списком.",
        )

    count_evidence = features.get("Количество_врачей", {})
    if count_evidence.get("Значение") != len(doctors):
        add_issue(issues, "ERROR", "Доказательство количества врачей не совпадает с Врачи.")
    for url in count_evidence.get("Источники", []):
        if url not in sources:
            add_issue(issues, "ERROR", f"Количество_врачей: неизвестный источник {url}")

    surgery = features.get("Хирургия", {})
    if surgery.get("Значение") is True and not result.get("Операции"):
        add_issue(
            issues,
            "WARNING",
            "Хирургия подтверждена, но Операции пусты: проверьте источники вручную.",
        )

    print("=" * 80)
    print("ПРОВЕРКА КАЧЕСТВА")
    print("=" * 80)
    print(f"Клиника: {result.get('Название', 'Неизвестно')}")
    print(f"Источников: {len(sources)}")

    if not issues:
        print("Результат: OK — противоречий не найдено.")
        return

    for level, message in issues:
        print(f"{level}: {message}")

    errors = sum(level == "ERROR" for level, _ in issues)
    warnings = sum(level == "WARNING" for level, _ in issues)
    print(f"Итог: ошибок {errors}, предупреждений {warnings}.")

    if args.report:
        report = {
            "status": "error" if errors else "warning" if warnings else "ok",
            "errors_count": errors,
            "warnings_count": warnings,
            "issues": [
                {"level": level, "message": message}
                for level, message in issues
            ],
        }

        report_file = Path(args.report)
        report_file.parent.mkdir(parents=True, exist_ok=True)

        with report_file.open("w", encoding="utf-8") as file:
            json.dump(report, file, ensure_ascii=False, indent=2)

    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
