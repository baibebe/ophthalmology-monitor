"use client";
import { EMPTY_FILTERS, typeOf, type Filters } from "@/lib/filters";
import type { Clinic } from "@/lib/types";

/** Глобальный фильтр: мультивыбор типов учреждений (галочки) + ночные линзы. */
export default function FilterBar({
  clinics,
  value,
  onChange,
}: {
  clinics: Clinic[];
  value: Filters;
  onChange: (f: Filters) => void;
}) {
  const counts = new Map<string, number>();
  for (const c of clinics) counts.set(typeOf(c), (counts.get(typeOf(c)) ?? 0) + 1);
  const types = Array.from(counts.keys()).sort((a, b) => a.localeCompare(b, "ru"));
  const off = new Set(value.excludedTypes);

  const toggle = (t: string) => {
    const next = new Set(off);
    if (!next.delete(t)) next.add(t);
    onChange({ ...value, excludedTypes: Array.from(next) });
  };
  const dirty = off.size > 0 || value.nightLenses;

  return (
    <div className="filterbox">
      <div className="chips" role="group" aria-label="Типы учреждений">
        {types.map((t) => (
          <label key={t} className={`chip${off.has(t) ? "" : " on"}`}>
            <input type="checkbox" checked={!off.has(t)} onChange={() => toggle(t)} />
            {t} <span className="muted">{counts.get(t)}</span>
          </label>
        ))}
      </div>
      <div className="filters" style={{ margin: 0 }}>
        <button onClick={() => onChange({ ...value, excludedTypes: [] })} disabled={!off.size}>Выбрать все типы</button>
        <button onClick={() => onChange({ ...value, excludedTypes: types })} disabled={off.size === types.length}>Снять все</button>
        <label style={{ display: "flex", gap: 6, alignItems: "center" }}>
          <input type="checkbox" checked={value.nightLenses} onChange={(e) => onChange({ ...value, nightLenses: e.target.checked })} />
          Только с ночными линзами
        </label>
        {dirty && <button onClick={() => onChange(EMPTY_FILTERS)}>Сбросить фильтр</button>}
      </div>
    </div>
  );
}
