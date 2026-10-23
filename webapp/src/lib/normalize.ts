const TITLES = /\b(д\.?\s?м\.?\s?н\.?|к\.?\s?м\.?\s?н\.?|проф(ессор)?|врач|доктор|dr)\b\.?/gi;

/** Нормализованное ФИО/название для сопоставления (регистр, ё/е, титулы, пунктуация). */
export function normalizeName(value: string): string {
  return value
    .toLowerCase()
    .replace(/ё/g, "е")
    .replace(TITLES, " ")
    .replace(/[^\p{L}\p{N}\s]/gu, " ")
    .replace(/\s+/g, " ")
    .trim();
}

export function parseNumber(value: string): number {
  const n = Number(String(value).replace(/[\s ]/g, "").replace(",", "."));
  return Number.isFinite(n) ? n : 0;
}

/** Организации, которые по правилам базы не попадают в каталог. */
export function isExcluded(...values: string[]): boolean {
  return values.some((v) => /astana\s*vision|vision\.kz/i.test(v));
}

const CITY_ALIASES: Record<string, string> = {
  "капчагай": "Конаев",
  "капшагай": "Конаев",
  "нур-султан": "Астана",
  "нурсултан": "Астана",
};

/** Актуальное название города (Капчагай → Конаев, Нур-Султан → Астана). */
export function canonicalCity(city: string): string {
  return CITY_ALIASES[city.trim().toLowerCase().replace(/ё/g, "е")] ?? city;
}
