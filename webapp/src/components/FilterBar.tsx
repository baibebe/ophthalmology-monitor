"use client";
import type { Clinic } from "@/lib/types";

export interface Filters {
  q: string;
  region: string;
  city: string;
  type: string;
  nightLenses: boolean;
}
export const EMPTY_FILTERS: Filters = { q: "", region: "", city: "", type: "", nightLenses: false };

export const hasNightLenses = (c: Clinic) =>
  /да|есть|подбор|\+/i.test(c.nightLenses) && !/^\s*(нет|no|-)\s*$/i.test(c.nightLenses);

export function applyFilters(clinics: Clinic[], f: Filters): Clinic[] {
  const q = f.q.trim().toLowerCase();
  return clinics.filter(
    (c) =>
      (!q || c.name.toLowerCase().includes(q) || c.address.toLowerCase().includes(q)) &&
      (!f.region || c.region === f.region) &&
      (!f.city || c.city === f.city) &&
      (!f.type || c.type === f.type) &&
      (!f.nightLenses || hasNightLenses(c)),
  );
}

const uniq = (xs: string[]) => Array.from(new Set(xs.filter(Boolean))).sort((a, b) => a.localeCompare(b, "ru"));

export default function FilterBar({
  clinics,
  value,
  onChange,
}: {
  clinics: Clinic[];
  value: Filters;
  onChange: (f: Filters) => void;
}) {
  const set = <K extends keyof Filters>(k: K, v: Filters[K]) => onChange({ ...value, [k]: v });
  const select = (key: "region" | "city" | "type", label: string, pool: Clinic[]) => (
    <select value={value[key]} onChange={(e) => set(key, e.target.value)} aria-label={label}>
      <option value="">{label}: все</option>
      {uniq(pool.map((c) => c[key])).map((v) => (
        <option key={v}>{v}</option>
      ))}
    </select>
  );

  return (
    <div className="filters">
      <input
        type="search"
        placeholder="Поиск по названию или адресу"
        value={value.q}
        onChange={(e) => set("q", e.target.value)}
      />
      {select("region", "Область", clinics)}
      {select("city", "Город", value.region ? clinics.filter((c) => c.region === value.region) : clinics)}
      {select("type", "Тип учреждения", clinics)}
      <label style={{ display: "flex", gap: 6, alignItems: "center" }}>
        <input type="checkbox" checked={value.nightLenses} onChange={(e) => set("nightLenses", e.target.checked)} />
        Ночные линзы
      </label>
      <button onClick={() => onChange(EMPTY_FILTERS)}>Сбросить</button>
    </div>
  );
}
