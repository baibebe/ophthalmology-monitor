import type { Clinic } from "./types";

export interface Filters {
  /** Типы учреждений, которые сняты с галочки. Пусто = выбраны все. */
  excludedTypes: string[];
  nightLenses: boolean;
  /** Услуги: если включено несколько — клиника должна оказывать все (И). */
  lkz: boolean;
  cataract: boolean;
  /** Регионы и города, снятые с галочки. Пусто = выбраны все. */
  excludedRegions: string[];
  excludedCities: string[];
}
export const EMPTY_FILTERS: Filters = { excludedTypes: [], nightLenses: false, lkz: false, cataract: false, excludedRegions: [], excludedCities: [] };

export const UNKNOWN_TYPE = "Не указан";
export const typeOf = (c: Clinic) => c.type.trim() || UNKNOWN_TYPE;

export const hasNightLenses = (c: Clinic) =>
  /да|есть|подбор|\+/i.test(c.nightLenses) && !/^\s*(нет|no|-)\s*$/i.test(c.nightLenses);

export function nightLensLabel(c: Clinic): string {
  if (!c.nightLenses.trim()) return "—";
  return hasNightLenses(c) ? "Да" : "Нет";
}

type Location = Pick<Filters, "excludedRegions" | "excludedCities">;
export const hasLocationFilter = (f: Location) => f.excludedRegions.length > 0 || f.excludedCities.length > 0;
export const NO_LOCATION: Location = { excludedRegions: [], excludedCities: [] };

export function inLocation(c: Clinic, f: Location): boolean {
  return !f.excludedRegions.includes(c.region) && !f.excludedCities.includes(c.city);
}

export function applyFilters(clinics: Clinic[], f: Filters): Clinic[] {
  const off = new Set(f.excludedTypes);
  return clinics.filter((c) => !off.has(typeOf(c)) && (!f.nightLenses || hasNightLenses(c)) && (!f.lkz || c.lkz === "Да") && (!f.cataract || c.cataract === "Да") && inLocation(c, f));
}
