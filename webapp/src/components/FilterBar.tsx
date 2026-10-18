"use client";
import { useEffect, useRef, useState } from "react";
import { EMPTY_FILTERS, typeOf, type Filters } from "@/lib/filters";
import type { Clinic } from "@/lib/types";

const uniq = (xs: string[]) => Array.from(new Set(xs.filter(Boolean))).sort((a, b) => a.localeCompare(b, "ru"));

/** Регион + город (город зависит от региона). */
export function LocationFilter({
  clinics,
  value,
  onChange,
  showRegion = true,
}: {
  clinics: Clinic[];
  value: Filters;
  onChange: (f: Filters) => void;
  showRegion?: boolean;
}) {
  const cityPool = value.region ? clinics.filter((c) => c.region === value.region) : clinics;
  return (
    <>
      {showRegion && (
        <select value={value.region} onChange={(e) => onChange({ ...value, region: e.target.value, city: "" })} aria-label="Регион">
          <option value="">Регион: все</option>
          {uniq(clinics.map((c) => c.region)).map((r) => <option key={r}>{r}</option>)}
        </select>
      )}
      <select value={value.city} onChange={(e) => onChange({ ...value, city: e.target.value })} aria-label="Город">
        <option value="">Город: все</option>
        {uniq(cityPool.map((c) => c.city)).map((r) => <option key={r}>{r}</option>)}
      </select>
    </>
  );
}

/** Выпадающий список типов учреждений с чекбоксами. */
export function TypeDropdown({
  clinics,
  value,
  onChange,
}: {
  clinics: Clinic[];
  value: Filters;
  onChange: (f: Filters) => void;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: Event) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !ref.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  const counts = new Map<string, number>();
  for (const c of clinics) counts.set(typeOf(c), (counts.get(typeOf(c)) ?? 0) + 1);
  const types = Array.from(counts.keys()).sort((a, b) => a.localeCompare(b, "ru"));
  const off = new Set(value.excludedTypes);
  const selected = types.length - types.filter((t) => off.has(t)).length;

  const toggle = (t: string) => {
    const next = new Set(off);
    if (!next.delete(t)) next.add(t);
    onChange({ ...value, excludedTypes: Array.from(next) });
  };
  const label = !off.size ? "Тип: все" : selected === 0 ? "Тип: ничего" : `Тип: ${selected} из ${types.length}`;

  return (
    <div className="dropdown" ref={ref}>
      <button type="button" aria-expanded={open} aria-haspopup="true" onClick={() => setOpen(!open)}>
        {label} ▾
      </button>
      {open && (
        <div className="dropdown-panel" role="group" aria-label="Типы учреждений">
          <div className="dropdown-actions">
            <button type="button" onClick={() => onChange({ ...value, excludedTypes: [] })}>Все</button>
            <button type="button" onClick={() => onChange({ ...value, excludedTypes: types })}>Снять все</button>
          </div>
          {types.map((t) => (
            <label key={t} className="dropdown-item">
              <input type="checkbox" checked={!off.has(t)} onChange={() => toggle(t)} />
              <span>{t}</span>
              <span className="muted">{counts.get(t)}</span>
            </label>
          ))}
        </div>
      )}
    </div>
  );
}

/** Глобальный фильтр главной: регион, город, типы (выпадающий список), ночные линзы. */
export default function FilterBar({
  clinics,
  value,
  onChange,
  showRegion = true,
}: {
  clinics: Clinic[];
  value: Filters;
  onChange: (f: Filters) => void;
  showRegion?: boolean;
}) {
  const dirty = value.excludedTypes.length > 0 || value.nightLenses || !!value.region || !!value.city;
  return (
    <div className="filters">
      <LocationFilter clinics={clinics} value={value} onChange={onChange} showRegion={showRegion} />
      <TypeDropdown clinics={clinics} value={value} onChange={onChange} />
      <label style={{ display: "flex", gap: 6, alignItems: "center" }}>
        <input type="checkbox" checked={value.nightLenses} onChange={(e) => onChange({ ...value, nightLenses: e.target.checked })} />
        Ночные линзы
      </label>
      {dirty && <button onClick={() => onChange(EMPTY_FILTERS)}>Сбросить</button>}
    </div>
  );
}
