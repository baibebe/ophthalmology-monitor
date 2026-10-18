import type { Clinic } from "./types";

export interface Filters {
  /** Типы учреждений, которые сняты с галочки. Пусто = выбраны все. */
  excludedTypes: string[];
  nightLenses: boolean;
  region: string;
  city: string;
}
export const EMPTY_FILTERS: Filters = { excludedTypes: [], nightLenses: false, region: "", city: "" };

export const UNKNOWN_TYPE = "Не указан";
export const typeOf = (c: Clinic) => c.type.trim() || UNKNOWN_TYPE;

export const hasNightLenses = (c: Clinic) =>
  /да|есть|подбор|\+/i.test(c.nightLenses) && !/^\s*(нет|no|-)\s*$/i.test(c.nightLenses);

export function nightLensLabel(c: Clinic): string {
  if (!c.nightLenses.trim()) return "—";
  return hasNightLenses(c) ? "Да" : "Нет";
}

export const inLocation = (c: Clinic, f: Pick<Filters, "region" | "city">) =>
  (!f.region || c.region === f.region) && (!f.city || c.city === f.city);

export function applyFilters(clinics: Clinic[], f: Filters): Clinic[] {
  const off = new Set(f.excludedTypes);
  return clinics.filter((c) => !off.has(typeOf(c)) && (!f.nightLenses || hasNightLenses(c)) && inLocation(c, f));
}
