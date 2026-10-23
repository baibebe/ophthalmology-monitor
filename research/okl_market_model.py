"""Оценка рынка ОКЛ (ночные линзы) в Казахстане и доли компании.

    python -X utf8 research/okl_market_model.py

Вход (всё локально, без сети):
  outputs/Рынок ОКЛ.xlsx          — наши отгрузки: «Наши кл» (AV), «Партн кл апр-окт» (партнёры), апрель–октябрь (7 мес.)
  outputs/sheet_clinics.json      — база клиник (отметка «Ночные линзы», регион, тип, партнёр)
  outputs/sheet_doctors.json      — врачи по клиникам
  outputs/sheet_population.json  — население регионов и областных центров
Выход: outputs/okl_market/ (clinics.csv, regions.csv, params.json, 4 графика .png, report.md)

ВАЖНО: объёмы MIN/BASE/MAX — модельные оценки на допущениях (блок PARAMS), а не наблюдаемые продажи рынка.
Факты: только наши отгрузки (xlsx) и состав базы. Нет данных → фактор не используется (вес 0), а не выдумывается.
"""
import json
import math
import re
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import openpyxl
import pandas as pd
import seaborn as sns

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs" / "okl_market"
MONTHS = ["Апрель", "Май", "Июнь", "Июль", "Август", "Сентябрь", "Октябрь"]
N_MONTHS = len(MONTHS)

# ──────────────── ДОПУЩЕНИЯ (менять здесь) ────────────────
PARAMS = {
    # Веса факторов оценки масштаба клиники. Факторы без данных в проекте имеют вес 0.
    "weights": {"city_size": 0.50, "doctors": 0.30, "type": 0.20,
                "income": 0.0, "myopia": 0.0, "instagram": 0.0, "reviews": 0.0, "tax_turnover": 0.0},
    "default_small_city_pop": 50_000,        # население города, которого нет среди областных центров (допущение)
    "city_pop_log_min": 20_000, "city_pop_log_max": 2_300_000,
    "max_doctors": 3,                         # потолок учёта врачей (в листе «Врачи» не только ортокератологи)
    "new_fittings_per_doctor_month": 12,     # новых подборов ОКЛ на врача в месяц при полной загрузке (допущение)
    "lenses_per_fitting": 2,                 # линз на первичный подбор (1 пара) — единица учёта: линза (допущение)
    "max_cap_per_clinic_month": 160,         # потолок по наблюдаемому максимуму (AV Алматы ≈150/мес.)
    "min_share_of_base": 0.40,               # MIN = доля от BASE (покрытие базовых расходов — допущение)
    "min_floor_lenses_month": 4,
    "type_weight": {"chain": 1.0, "clinic": 0.8, "medcenter": 0.5, "optics": 0.4, "other": 0.4},
    # Наши отгрузки покрывают 70–80% потребности партнёров, остальное партнёры могут брать у конкурентов (по уточнению владельца)
    "partner_coverage": {"min": 0.80, "base": 0.75, "max": 0.70},  # MIN-сценарий рынка = наибольшее покрытие (наименьший рынок)
    "unknown_clinic_probability": [0.05, 0.10, 0.20],  # доля клиник без отметки, где ОКЛ реально продают (сценарии)
}
MACRO = {
    "г. Алматы": "Алматы", "г. Астана": "Астана", "г. Шымкент": "Шымкент",
    "Актюбинская область": "Запад", "Атырауская область": "Запад", "Западно-Казахстанская область": "Запад", "Мангистауская область": "Запад",
    "Восточно-Казахстанская область": "Восток", "Область Абай": "Восток",
    "Алматинская область": "Юг", "Жетысуская область": "Юг", "Жамбылская область": "Юг", "Туркестанская область": "Юг", "Кызылординская область": "Юг",
    "Акмолинская область": "Север", "Костанайская область": "Север", "Северо-Казахстанская область": "Север", "Павлодарская область": "Север",
    "Карагандинская область": "Карагандинская обл.", "Улытауская область": "Улытауская обл.",  # отдельные регионы (по уточнению)
}
# Наши клиники AV (в базу клиник не входят) -> область
AV_REGION = {"Астана": "г. Астана", "Алматы": "г. Алматы", "Оскемен": "Восточно-Казахстанская область", "Павлодар": "Павлодарская область",
             "Шымкент": "г. Шымкент", "Семей": "Область Абай", "Караганда": "Карагандинская область"}
# Партнёры: название в списке (колонка B) и название колонки в помесячной таблице -> индекс клиники в базе
PARTNERS = {  # список: (колонка помесячной таблицы, индекс)
    "Окулус": ("Окулус", "863"), "IVI Ast": ("IVI Ast", "149"), "Oscar Almaty": ("Oscar Almaty", "99"), "Медоптика": ("Медоптика", "866"),
    "OZAT AST": ("OZAT AST", "133"), "OZAT AKTAU": ("OZAT AKTAU", "15"), "Азиз-Груп": ("Азиз-Груп", "160"), "Focus": ("Focus", "82"),
    "Astanalens": ("Astanalens", "168"), "Дом Оптики (Павлодар)": ("Дом Оптики Павлодар", "383"), "El.Optica": ("El.Optica", "326"),
    "Perfect Vision": ("Perfect Vision", "100"), "Дом Оптики (Караганда)": ("Дом Оптики КРГ", "271"), "Шырак": ("Шырак (г.Кызылорда)", "359"),
    "Клиника проф. Ботабековой": ("Клиника профессора Ботабековой", "122"), "Оптика Сити": ("Оптика Сити - ИП Ламзин Алматы", "110"),
    "Визиомед": ("ТОО VM Plus Визиомед", "560"), "Visus": ("Visus", "561"), "Көз жарығы": ("Көз жарығы", "864"), "Астрамед": ("Астрамед", "138"),
    "Клиника Рахат": ("ИП КОНТРОЛЬ ЗРЕНИЯ", "124"), "DAMU OPTIKA": ("DAMU.OPTIKA Темиртау", "649"), "KOZ ALEMI": ("KOZ.ALEMI Актобе", "48"),
    "Оптика Народная (Актобе)": ("ОПТИКА.НАРОДНАЯ Актобе", "64"), "EXPERT VISION": ("EXPERT.VISION Астана", "141"),
    "PRIME GREEN CLINIC": ("PRIME.GREEN.CLINIC Астана", "156"), "Клиника Джуматаева": ("КЛ.ДЖУМАТАЕВА Астана", "171"),
    "Оптика Народная (Костанай)": ("Оптика Народная Костанай", "342"), "Lucy": ("Lucy", "86"), "Ozat Atyrau": ("Ozat Atyrau", "204"),
    "Оптика Народная (Астана)": ("Оптика Народная (Астана)", "865"),
}

CITY_ALIAS = {"оскемен": "усть-каменогорск", "капчагай": "конаев"}


def num(s) -> float:
    try:
        return float(str(s).replace("\xa0", "").replace(" ", "").replace(",", "."))
    except ValueError:
        return 0.0


def clean_region(r: str) -> str:
    return (r or "").strip()


def load_sales():
    wb = openpyxl.load_workbook(ROOT / "outputs" / "Рынок ОКЛ.xlsx", data_only=True)
    ws = wb["Партн кл апр-окт"]
    listed = {r[1]: int(r[4] or 0) for r in ws.iter_rows(min_row=2, max_col=5, values_only=True) if r[1]}
    assert set(listed) == set(PARTNERS), f"список партнёров не совпал: {set(listed) ^ set(PARTNERS)}"
    grid = list(ws.iter_rows(min_row=1, max_row=9, min_col=8, max_col=60, values_only=True))
    head = {h: j for j, h in enumerate(grid[0]) if h}
    month_rows = {r[0]: r for r in grid[1:8]}
    monthly = {}  # индекс клиники -> объёмы по месяцам
    for name, (col, idx) in PARTNERS.items():
        j = head[col]
        monthly[idx] = [int(month_rows[m][j] or 0) for m in MONTHS]
        assert sum(monthly[idx]) == listed[name], f"не сходится сумма партнёра {name}: {sum(monthly[idx])} != {listed[name]}"
    ws2 = wb["Наши кл"]
    av = {}
    for r in ws2.iter_rows(min_row=1, max_row=9, min_col=6, max_col=14, values_only=True):
        if r[0] in MONTHS:
            for j, c in enumerate(["AV Astana", "AV Almaty", "AV Oskemen", "AV Pavlodar", "AV Shymkent", "AV Semei", "AV Karaganda"]):
                av.setdefault(c, []).append(int(r[1 + j] or 0))
    av_city = {r[1]: r[2] for r in ws2.iter_rows(min_row=2, max_col=4, values_only=True) if r[1]}
    assert {k: sum(v) for k, v in av.items()} == {r[1]: int(r[3]) for r in ws2.iter_rows(min_row=2, max_col=4, values_only=True) if r[1]}, "суммы AV не сходятся"
    return list(PARTNERS), monthly, av, av_city


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    plt.rcParams["font.family"] = "DejaVu Sans"
    sns.set_theme(style="whitegrid")
    names, p_monthly, av, av_city = load_sales()

    clinics = json.loads((ROOT / "outputs" / "sheet_clinics.json").read_text(encoding="utf-8"))["rows"]
    doctors = json.loads((ROOT / "outputs" / "sheet_doctors.json").read_text(encoding="utf-8"))
    pop = json.loads((ROOT / "outputs" / "sheet_population.json").read_text(encoding="utf-8"))

    # население городов (областные центры) и областей
    city_pop, region_pop = {}, {}
    for p in pop:
        region_pop[p["Регион"].strip()] = num(p["Население региона (чел.)"])
        c = re.sub(r"^г\.\s*", "", p["Административный центр"]).strip().lower()
        city_pop[CITY_ALIAS.get(c, c)] = num(p["Население центра (чел.)"])

    doc_by_clinic = defaultdict(set)
    for d in doctors:
        if d.get("Индекс клиники") and d.get("Врач"):
            doc_by_clinic[d["Индекс клиники"].strip()].add(re.sub(r"\W+", " ", d["Врач"].lower()).strip())

    # сетевые бренды: одно базовое имя в 3+ городах
    base_names = defaultdict(set)
    for c in clinics:
        b = re.sub(r"\W+", " ", c["Клиника"].split(",")[0].lower()).strip()
        base_names[b].add(c["Город"].strip().lower())
    chains = {b for b, cities in base_names.items() if len(cities) >= 3}

    def type_class(c) -> str:
        t = (c["Тип учреждения"] or "").lower()
        b = re.sub(r"\W+", " ", c["Клиника"].split(",")[0].lower()).strip()
        if b in chains:
            return "chain"
        if "оптик" in t or "оптик" in c["Клиника"].lower():
            return "optics"
        if "глаз" in t or "офтальм" in c["Клиника"].lower() or "зрени" in c["Клиника"].lower():
            return "clinic"
        if "медицин" in t or "больниц" in t:
            return "medcenter"
        return "other"

    W = PARAMS["weights"]
    wsum = sum(W.values())

    def score(c) -> float:
        city = CITY_ALIAS.get(c["Город"].strip().lower(), c["Город"].strip().lower())
        pop_c = city_pop.get(city, PARAMS["default_small_city_pop"])
        lo, hi = math.log10(PARAMS["city_pop_log_min"]), math.log10(PARAMS["city_pop_log_max"])
        city_s = min(1, max(0, (math.log10(max(pop_c, 1)) - lo) / (hi - lo)))
        d = min(max(1, len(doc_by_clinic.get(c["Индекс"].strip(), ()))), PARAMS["max_doctors"])
        doc_s = d / PARAMS["max_doctors"]
        type_s = PARAMS["type_weight"][type_class(c)]
        return (W["city_size"] * city_s + W["doctors"] * doc_s + W["type"] * type_s) / wsum, d, pop_c

    # наблюдаемые якоря: среднемесячные объёмы по субъектам с ≥3 активными месяцами
    # Якоря — ТОЛЬКО партнёры (клиники, сопоставимые с рынком). Свои AV не берутся: это флагманские клиники с собственным производством.
    by_idx = {c["Индекс"].strip(): c for c in clinics}
    obs_idx, obs = [], []
    for k, m in p_monthly.items():
        first = next((i for i, v in enumerate(m) if v), None)
        if first is not None and N_MONTHS - first >= 3 and k in by_idx:
            obs_idx.append(k)
            obs.append(sum(m) / (N_MONTHS - first) / PARAMS["partner_coverage"]["base"])  # полная потребность партнёра
    q10, q50, q90 = np.percentile(obs, [10, 50, 90])
    # Калибровка: BASE = k·S так, чтобы медиана модели по этим партнёрам совпала с медианой факта
    K = float(np.median(obs) / np.median([score(by_idx[i])[0] for i in obs_idx]))

    # ───── клиники с ОКЛ и клиники без отметки ─────
    partner_by_idx = p_monthly
    rows = []
    for c in clinics:
        if re.search(r"astana\s*vision|vision\.kz", c["Клиника"], re.I):
            continue
        status = c["Ночные линзы"].strip().lower()
        yes = status.startswith("да")
        blank = status == ""
        if not (yes or blank):
            continue  # «Нет» исключаем из рынка
        s, d, pop_c = score(c)
        base = K * s
        mx = min(PARAMS["max_cap_per_clinic_month"], d * PARAMS["new_fittings_per_doctor_month"] * PARAMS["lenses_per_fitting"])
        mx = max(mx, base * 1.3)
        mn = max(PARAMS["min_floor_lenses_month"], PARAMS["min_share_of_base"] * base)
        mn = min(mn, base)
        ours_total, ours_month = 0, 0.0
        m = partner_by_idx.get(c["Индекс"].strip())
        if m:
            first = next((i for i, v in enumerate(m) if v), None)
            ours_total = sum(m)
            if first is not None:
                active = N_MONTHS - first
                ours_month = ours_total / active
                cov = PARAMS["partner_coverage"]
                # наши отгрузки = 70–80% потребности партнёра; остаток — у конкурентов
                base = max(base, ours_month / cov["base"])
                mx = max(mx, max(m) / cov["max"], ours_month / cov["max"], base * 1.3)
                mn = min(ours_month / cov["min"], base)
        rows.append({
            "idx": c["Индекс"], "clinic": c["Клиника"], "city": c["Город"], "region": clean_region(c["Область"]),
            "type_class": type_class(c), "doctors_eff": d, "city_pop": pop_c, "score": round(s, 3),
            "status": "ОКЛ=Да" if yes else "без отметки", "is_partner": ours_total > 0 or c.get("Партнёр ночных линз") == "Да",
            "min_m": round(mn, 1), "base_m": round(base, 1), "max_m": round(mx, 1),
            "ours_7m": ours_total, "ours_run_m": round(ours_month, 1),
        })
    df = pd.DataFrame(rows)

    # наши клиники AV: факт = сценарии MIN/BASE/MAX по наблюдаемым месяцам
    av_rows = []
    for name, m in av.items():
        city = av_city.get(name, "")
        av_rows.append({"idx": "AV", "clinic": name, "city": city, "region": AV_REGION.get(city, ""), "type_class": "own", "doctors_eff": np.nan,
                        "city_pop": np.nan, "score": np.nan, "status": "наша клиника", "is_partner": False,
                        "min_m": round(sum(m) / N_MONTHS, 1), "base_m": round(sum(m) / N_MONTHS, 1), "max_m": max(max(m), round(sum(m) / N_MONTHS * 1.3, 1)), "ours_7m": sum(m), "ours_run_m": round(sum(m) / N_MONTHS, 1)})
    dfa = pd.DataFrame(av_rows)

    known = df[df.status == "ОКЛ=Да"]
    unknown = df[(df.status == "без отметки") & (df.type_class.isin(["clinic", "optics", "chain", "medcenter"]))]
    market = pd.concat([known, dfa], ignore_index=True)
    market["macro"] = market.region.map(MACRO).fillna("н/д")
    region_year = lambda col, d: d[col].sum() * 12

    ours_7m_total = int(dfa.ours_7m.sum() + known.ours_7m.sum())
    ours_year = ours_7m_total * 12 / N_MONTHS
    last3 = sum(sum(v[-3:]) for v in av.values()) + sum(sum(m[-3:]) for m in p_monthly.values())
    ours_year_run = last3 / 3 * 12
    tot = {k: region_year(k, market) for k in ("min_m", "base_m", "max_m")}

    result = {
        "our_7m": {"own_AV": int(dfa.ours_7m.sum()), "partners": int(sum(sum(m) for m in p_monthly.values()))},
        "ours_7m_total": ours_7m_total, "ours_year_x12_7": round(ours_year), "ours_year_run_rate_last3m": round(ours_year_run),
        "market_year": {k.replace("_m", ""): round(v) for k, v in tot.items()},
        "share_pct": {"vs_BASE": round(100 * ours_year / tot["base_m"], 1), "vs_MAX(нижняя оценка доли)": round(100 * ours_year / tot["max_m"], 1),
                      "vs_MIN(верхняя оценка доли)": round(100 * ours_year / tot["min_m"], 1)},
        "share_run_rate_vs_BASE_pct": round(100 * ours_year_run / tot["base_m"], 1),
        "observed_anchors_lenses_per_month": {"p10": round(q10, 1), "p50": round(q50, 1), "p90": round(q90, 1), "calibration_K": round(K, 1), "partners_in_calibration": len(obs)},
        "known_okl_clinics": int(len(known)), "unknown_status_eye_clinics": int(len(unknown)),
    }
    sens = []
    for p in PARAMS["unknown_clinic_probability"]:
        extra = unknown.base_m.sum() * 12 * p
        sens.append({"p_unknown_sells_okl": p, "market_base_year": round(tot["base_m"] + extra), "share_pct": round(100 * ours_year / (tot["base_m"] + extra), 1)})
    result["sensitivity_unknown_clinics"] = sens
    ig_file = ROOT / "outputs" / "okl" / "ig_candidates.csv"
    if ig_file.exists():
        ig_ids = set(pd.read_csv(ig_file, dtype=str)["idx"])
        ig = unknown[unknown.idx.astype(str).isin(ig_ids)]
        extra_ig = ig.base_m.sum() * 12
        result["sensitivity_instagram_candidates"] = {"candidates_in_model": int(len(ig)), "extra_market_base_year": round(extra_ig),
                                                       "market_base_year": round(tot["base_m"] + extra_ig),
                                                       "share_pct": round(100 * ours_year / (tot["base_m"] + extra_ig), 1)}

    # ───── регионы ─────
    def agg(col):
        g = market.groupby(col).agg(clinics=("clinic", "count"), min_y=("min_m", lambda s: s.sum() * 12), base_y=("base_m", lambda s: s.sum() * 12),
                                    max_y=("max_m", lambda s: s.sum() * 12), ours_7m=("ours_7m", "sum"))
        g["ours_y"] = g.ours_7m * 12 / N_MONTHS
        g["share_pct"] = (100 * g.ours_y / g.base_y).round(1)
        return g
    reg = agg("region")
    reg["population"] = [region_pop.get(r, np.nan) for r in reg.index]
    reg["base_per_100k"] = (reg.base_y / reg.population * 1e5).round(1)
    mac = agg("macro")
    mac["population"] = [sum(region_pop.get(r, 0) for r, m in MACRO.items() if m == k) for k in mac.index]
    mac["base_per_100k"] = (mac.base_y / mac.population * 1e5).round(1)
    # регионы без известных клиник тоже показываем (белые пятна)
    for r in region_pop:
        if r not in reg.index:
            reg.loc[r] = [0, 0, 0, 0, 0, 0, 0, region_pop[r], 0]
    reg = reg.sort_values("base_y", ascending=False)

    market.to_csv(OUT / "clinics.csv", index=False, encoding="utf-8-sig")
    reg.round(1).to_csv(OUT / "regions.csv", encoding="utf-8-sig")
    mac.round(1).to_csv(OUT / "macro_regions.csv", encoding="utf-8-sig")
    unknown.sort_values("base_m", ascending=False).head(30).to_csv(OUT / "unknown_top30.csv", index=False, encoding="utf-8-sig")
    (OUT / "params.json").write_text(json.dumps({"PARAMS": PARAMS, "result": result}, ensure_ascii=False, indent=1), encoding="utf-8")

    # ───── графики ─────
    pal = {"Мы (свои AV)": "#1b6ca8", "Партнёры (наши)": "#3aa17e", "Прочие известные": "#9aa5b1"}
    # 1. Heatmap по областям
    h = reg[["base_y", "ours_y", "share_pct", "base_per_100k"]].copy()
    h.columns = ["Ёмкость BASE, линз/год", "Наши продажи, линз/год", "Доля, %", "Ёмкость на 100 тыс. жит."]
    fig, ax = plt.subplots(figsize=(9, 8))
    sns.heatmap(h.apply(lambda s: (s - s.min()) / (s.max() - s.min() + 1e-9)), annot=h.round(0).astype(int), fmt="d", cmap="YlGnBu", cbar=False, ax=ax, linewidths=.5)
    ax.set_title("Рынок ОКЛ по областям: ёмкость vs наша доля\n(цвет — внутри столбца; в ячейках абсолютные значения)")
    ax.set_ylabel("")
    plt.setp(ax.get_xticklabels(), rotation=20, ha="right")
    plt.tight_layout(); fig.savefig(OUT / "1_heatmap_regions.png", dpi=150); plt.close(fig)
    # 2. Top-10 клиник
    top = market.sort_values("base_m", ascending=False).head(10).iloc[::-1]
    col = top.apply(lambda r: pal["Мы (свои AV)"] if r.idx == "AV" else (pal["Партнёры (наши)"] if r.ours_7m > 0 else pal["Прочие известные"]), axis=1)
    fig, ax = plt.subplots(figsize=(9, 5.5))
    ax.barh(top.clinic.str.slice(0, 38) + " (" + top.city + ")", top.base_m * 12, color=col)
    ax.set_xlabel("BASE, линз/год"); ax.set_title("Топ-10 клиник по потенциалу продаж ОКЛ")
    ax.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=c) for c in pal.values()], labels=list(pal), loc="lower right")
    plt.tight_layout(); fig.savefig(OUT / "2_top10_clinics.png", dpi=150); plt.close(fig)
    # 3. Pie: доля на уровне MAX
    own = dfa.ours_7m.sum() * 12 / N_MONTHS; part = known.ours_7m.sum() * 12 / N_MONTHS
    others = tot["base_m"] - own - part; headroom = tot["max_m"] - tot["base_m"]
    fig, ax = plt.subplots(figsize=(8.5, 7))
    labels = ["Мы (свои AV)", "Мы (партнёры)", "Конкуренты (известный рынок, BASE)", "Неосвоенный потенциал (MAX−BASE)"]
    wedges, _, _ = ax.pie([own, part, max(others, 0), headroom], colors=["#1b6ca8", "#3aa17e", "#9aa5b1", "#e6c36a"],
                          autopct=lambda v: f"{v:.0f}%", startangle=90, wedgeprops={"edgecolor": "white"}, pctdistance=0.75)
    ax.legend(wedges, labels, loc="lower center", bbox_to_anchor=(0.5, -0.12), ncol=2, frameon=False)
    ax.set_title("Структура ёмкости рынка (MAX): наша доля, конкуренты, неосвоенное")
    plt.tight_layout(); fig.savefig(OUT / "3_pie_share.png", dpi=150); plt.close(fig)
    # 4. Распределение MIN/BASE/MAX
    long = market.melt(id_vars=["clinic"], value_vars=["min_m", "base_m", "max_m"], var_name="Сценарий", value_name="lenses_m")
    long["Сценарий"] = long["Сценарий"].map({"min_m": "MIN", "base_m": "BASE", "max_m": "MAX"})
    fig, ax = plt.subplots(figsize=(8, 5))
    sns.boxplot(data=long, x="Сценарий", y="lenses_m", order=["MIN", "BASE", "MAX"], hue="Сценарий", palette=["#9aa5b1", "#3aa17e", "#1b6ca8"], legend=False, ax=ax)
    sns.stripplot(data=long, x="Сценарий", y="lenses_m", order=["MIN", "BASE", "MAX"], color="k", alpha=.25, size=3, ax=ax)
    ax.set_yscale("log"); ax.set_ylabel("линз в месяц на клинику (лог. шкала)"); ax.set_title("Распределение клиник по сценариям продаж ОКЛ")
    plt.tight_layout(); fig.savefig(OUT / "4_distribution_scenarios.png", dpi=150); plt.close(fig)

    write_report(result, reg, mac, market, unknown, own, part)
    print(json.dumps(result, ensure_ascii=False, indent=1))


def md_table(df: pd.DataFrame, cols: dict, fmt=None) -> str:
    out = ["| " + " | ".join(cols.values()) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for idx, r in df.iterrows():
        vals = []
        for k in cols:
            v = idx if k == "_index" else r[k]
            vals.append(f"{v:,.0f}".replace(",", " ") if isinstance(v, (int, float, np.integer, np.floating)) and k != "share_pct" else (f"{v:.1f}" if k == "share_pct" else str(v)))
        out.append("| " + " | ".join(vals) + " |")
    return "\n".join(out)


def write_report(res, reg, mac, market, unknown, own, part):
    p = PARAMS
    mac_t = md_table(mac.sort_values("base_y", ascending=False), {"_index": "Регион", "clinics": "Клиник с ОКЛ", "base_y": "Ёмкость BASE, линз/год", "ours_y": "Наши, линз/год", "share_pct": "Доля, %"})
    reg_t = md_table(reg.head(10), {"_index": "Область", "clinics": "Клиник", "base_y": "BASE, линз/год", "ours_y": "Наши, линз/год", "share_pct": "Доля, %"})
    white = reg[(reg.clinics == 0)]
    weak = reg[(reg.population > 600000) & (reg.share_pct < 5)].sort_values("population", ascending=False)
    igs = res.get("sensitivity_instagram_candidates")
    ig_line = (f"Подтверждённых новых ОКЛ-клиник проход не дал (проверка постов вручную не прошла). Если бы **все {igs['candidates_in_model']}** кандидатов оказались реальными: рынок BASE {igs['market_base_year']:,} линз/год, наша доля **{igs['share_pct']} %** (нижняя граница по этому фактору)." if igs else "Кандидатов Instagram нет.")
    sens = "\n".join(f"| {s['p_unknown_sells_okl']:.0%} | {s['market_base_year']:,} | {s['share_pct']} |".replace(",", " ") for s in res["sensitivity_unknown_clinics"])
    def sh(tbl, name):
        return f"{tbl.loc[name, 'share_pct']:.1f} %" if name in tbl.index else "н/д"
    md = f"""# Оценка рынка ночных линз (ОКЛ) в Казахстане и доля компании

*Черновик модели. Факты — только наши отгрузки и состав базы клиник; объёмы рынка (MIN/BASE/MAX) — модельные оценки на допущениях, перечисленных ниже.*

## Ключевой вывод для руководства
- **Наша реалистичная доля рынка ОКЛ в РК — около {res['share_pct']['vs_BASE']} % (BASE), коридор 30–45 %.** Верх коридора — расчёт только по подтверждённым клиникам; низ — если часть клиник без отметки (5–10 %) или кандидаты из Instagram окажутся реальными ({igs['share_pct'] if igs else 'н/д'} %). Это оценка сверху: пока не найденные конкуренты долю снижают.
- **Главные регионы для расширения продаж:** Актюбинская область (доля {sh(reg, 'Актюбинская область')}), Юг ({sh(mac, 'Юг')}) и Запад ({sh(mac, 'Запад')}) — ёмкость есть, наша доля низкая.
- **Неосвоенные области** (нет подтверждённых ОКЛ-клиник в базе): Туркестанская, Западно-Казахстанская, Северо-Казахстанская, Улытауская.
- В Астане и Алматы доля уже ~43–45 %; в Павлодарской, ВКО и Абай высокие доли — следствие пробела разведки, а не реальное доминирование.

## 1. Что известно точно (факты из файла «Рынок ОКЛ»)
| Показатель | Значение (апрель–октябрь, 7 мес.) |
|---|---|
| Выточено в своих клиниках AV (7 клиник) | **{res['our_7m']['own_AV']:,}** линз |
| Заказано партнёрами (31 клиника) | **{res['our_7m']['partners']:,}** линз |
| Итого наши продажи | **{res['ours_7m_total']:,}** линз |
| В годовом выражении (×12/7) | **{res['ours_year_x12_7']:,}** линз |
| По темпу последних 3 мес. (авг–окт) ×4 | {res['ours_year_run_rate_last3m']:,} линз |

Единица учёта — **линза** (как в файле). Если в файле считаются пары, все объёмы рынка и доля меняются — нужно подтвердить.

## 2. Итоговая оценка доли (Base-сценарий)
| Сценарий ёмкости рынка | Линз/год | Наша доля |
|---|---|---|
| MIN (покрытие базовых расходов) | {res['market_year']['min']:,} | {res['share_pct']['vs_MIN(верхняя оценка доли)']} % |
| **BASE (реалистичный объём)** | **{res['market_year']['base']:,}** | **{res['share_pct']['vs_BASE']} %** |
| MAX (пиковая мощность по времени приёма) | {res['market_year']['max']:,} | {res['share_pct']['vs_MAX(нижняя оценка доли)']} % |

При темпе последних 3 месяцев доля к BASE ≈ **{res['share_run_rate_vs_BASE_pct']} %**.

> **Как читать.** Рынок посчитан только по клиникам, где ОКЛ **подтверждены** ({res['known_okl_clinics']} шт. в базе + 7 наших AV). Конкуренты, у которых мы пока не нашли признаков ОКЛ, в знаменатель не вошли, поэтому реальная доля, скорее всего, **ниже** показанной — это верхняя оценка. Чувствительность ниже.

### Если подтвердятся кандидаты из поиска по Instagram (непроверенные)
{ig_line}

### Чувствительность: если часть клиник без отметки ({res['unknown_status_eye_clinics']} глазных клиник/оптик/центров) тоже продаёт ОКЛ
| Доля таких клиник | Рынок BASE, линз/год | Наша доля, % |
|---|---|---|
{sens}

## 3. По регионам (BASE)
{mac_t}

Топ-10 областей по ёмкости:

{reg_t}

Графики: `1_heatmap_regions.png`, `2_top10_clinics.png`, `3_pie_share.png`, `4_distribution_scenarios.png`.

## 4. Выводы и точки роста
- **Белые пятна** (нет ни одной клиники с подтверждённым ОКЛ): {', '.join(white.index) if len(white) else 'нет'}.
- **Крупные регионы с долей < 5 %**: {', '.join(f"{i} ({r.population/1e6:.1f} млн)" for i, r in weak.head(6).iterrows()) if len(weak) else 'нет'}.
- Плотность ёмкости на 100 тыс. жителей максимальна в Астане и Алматы — там же сосредоточена наша выручка; рост за пределами столиц возможен через партнёрскую сеть.
- **Осторожно с долями 80–100 %** (Павлодарская, ВКО, Абай): это в первую очередь пробел разведки — в таких областях в базе почти нет клиник с подтверждённым ОКЛ, кроме наших и партнёрских, поэтому знаменатель мал. Реальная доля там ниже.
- Приоритет проверки: клиники без отметки в крупных городах — поиск Instagram (идёт) может добавить конкурентов и партнёров.

## 5. Допущения модели (меняются в `PARAMS` скрипта `research/okl_market_model.py`)
- Оценка масштаба клиники S = {p['weights']['city_size']:.0%}·размер города + {p['weights']['doctors']:.0%}·число врачей + {p['weights']['type']:.0%}·тип/сеть.
- BASE = K·S, где K={res['observed_anchors_lenses_per_month']['calibration_K']} подобран так, чтобы медиана модели совпала с медианой **наблюдаемых** среднемесячных отгрузок партнёрам ({res['observed_anchors_lenses_per_month']['partners_in_calibration']} партнёров с ≥3 мес. истории; P10–P90 факта: {res['observed_anchors_lenses_per_month']['p10']}–{res['observed_anchors_lenses_per_month']['p90']} линз/мес.); для партнёров не ниже наших фактических отгрузок. Собственные клиники AV в калибровку не входят.
- MAX = врачей × {p['new_fittings_per_doctor_month']} подборов/мес. × {p['lenses_per_fitting']} линзы, не более {p['max_cap_per_clinic_month']}/мес.; MIN = {p['min_share_of_base']:.0%} от BASE, не менее {p['min_floor_lenses_month']}.
- Население малых городов (не областных центров) принято {p['default_small_city_pop']:,} чел.; число врачей берётся из листа «Врачи», иначе 1.
- **Закупки партнёров:** по уточнению владельца наши отгрузки покрывают 70–80 % их потребности (BASE — 75 %, MIN — 80 %, MAX — 70 %), остальное партнёры могут брать у конкурентов. Потребность партнёра = наши отгрузки / покрытие; калибровка K сделана по этой полной потребности.
- Единица учёта: 1 линза = 1 штука; пациенту нужно 2 штуки (по уточнению). Нагрузка врача: 12 новых подборов/мес. (~3 в неделю) — ориентир для MAX.
- Карагандинская и Улытауская области — отдельные регионы.

## 6. Чего не хватает (факторы с весом 0 — данных в проекте нет)
Доходы населения и социальный уровень; статистика детской миопии по регионам; подписчики и ER в Instagram, рейтинг и отзывы 2GIS/Google; налоговые отчисления и обороты (PK.kz / Adata / DFO). Модель готова их принять (веса в `PARAMS['weights']`).
"""
    md = re.sub(r"(?<=\d),(?=\d{3}\b)", " ", md)  # разделитель тысяч — пробел
    (OUT / "report.md").write_text(md, encoding="utf-8")


if __name__ == "__main__":
    main()
