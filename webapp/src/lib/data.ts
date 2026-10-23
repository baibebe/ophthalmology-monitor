import "server-only";
import { readSheet } from "./sheets";
import { canonicalCity, isExcluded, parseNumber } from "./normalize";
import { findUrl, resolveStatus, safeUrl } from "./services";
import type { Clinic, Dataset, Doctor, PopulationRow } from "./types";

const TTL_MS = 60_000;
let cache: { at: number; data: Dataset } | null = null;

type Row = Record<string, string>;
const pick = (row: Row, ...keys: string[]) => {
  for (const k of keys) if (row[k] !== undefined && row[k] !== "") return row[k];
  return "";
};

const toClinic = (r: Row): Clinic => ({
  index: pick(r, "Индекс"),
  name: pick(r, "Клиника"),
  region: pick(r, "Область"),
  city: canonicalCity(pick(r, "Город")),
  address: pick(r, "Адрес"),
  type: pick(r, "Тип учреждения"),
  contacts: pick(r, "Контакты"),
  doctors: pick(r, "Врачи"),
  services: pick(r, "Услуги"),
  diagnostics: pick(r, "Диагностика"),
  treatment: pick(r, "Лечение"),
  surgeries: pick(r, "Операции"),
  nightLenses: pick(r, "Ночные линзы"),
  brand: pick(r, "Бренд"),
  nightLensPrice: pick(r, "Цена ночных линз"),
  delivery: pick(r, "Срок доставки"),
  comment: pick(r, "Коментарий", "Комментарий"),
  instagram:
    safeUrl(pick(r, "Instagram", "Инстаграм"), "instagram") ||
    findUrl(`${pick(r, "Контакты")} ${pick(r, "Коментарий", "Комментарий")}`, "instagram"),
  gis:
    safeUrl(pick(r, "2GIS", "2ГИС", "2gis"), "2gis") ||
    findUrl(`${pick(r, "Контакты")} ${pick(r, "Коментарий", "Комментарий")}`, "2gis"),
  lkz: resolveStatus(pick(r, "ЛКЗ"), "lkz", pick(r, "Услуги"), pick(r, "Лечение"), pick(r, "Операции")),
  cataract: resolveStatus(pick(r, "Катаракта"), "cataract", pick(r, "Услуги"), pick(r, "Лечение"), pick(r, "Операции")),
});

const toDoctor = (r: Row): Doctor => ({
  clinicIndex: pick(r, "Индекс клиники"),
  clinic: pick(r, "Клиника"),
  city: canonicalCity(pick(r, "Город")),
  address: pick(r, "Адрес"),
  name: pick(r, "Врач"),
  specialty: pick(r, "Специальность"),
  experience: pick(r, "Стаж"),
  status: pick(r, "Статус подтверждения"),
  source: pick(r, "Источник"),
});

const toPopulation = (r: Row): PopulationRow => ({
  region: pick(r, "Регион"),
  population: parseNumber(pick(r, "Население региона (чел.)", "Население")),
  center: pick(r, "Административный центр", "Центр"),
  centerPopulation: parseNumber(pick(r, "Население центра (чел.)", "Население центра")),
});

/** Читает первый существующий лист из списка имён (в таблице лист называется «Клиника»). */
async function readFirstSheet(tabs: string[]): Promise<Row[]> {
  let lastError: unknown;
  for (const tab of tabs) {
    try {
      return await readSheet(tab);
    } catch (e) {
      lastError = e;
    }
  }
  throw new Error(`Лист не найден (${tabs.join(" / ")}): ${(lastError as Error)?.message ?? lastError}`);
}

export async function loadDataset(): Promise<Dataset> {
  if (cache && Date.now() - cache.at < TTL_MS) return cache.data;

  const [clinicRows, doctorRows, populationRows] = await Promise.all([
    readFirstSheet(["Клиника", "Клиники"]),
    readSheet("Врачи"),
    readSheet("Население"),
  ]);

  const clinics = clinicRows
    .map(toClinic)
    .filter((c) => c.index && c.name && !isExcluded(c.name, c.contacts, c.comment));
  // Индексы очереди сохраняются как есть; врачей отбираем по оставшимся клиникам
  const known = new Set(clinics.map((c) => c.index));
  const doctors = doctorRows
    .map(toDoctor)
    .filter((d) => d.name && known.has(d.clinicIndex) && !isExcluded(d.clinic, d.source));

  const data = { clinics, doctors, population: populationRows.map(toPopulation) };
  cache = { at: Date.now(), data };
  return data;
}
