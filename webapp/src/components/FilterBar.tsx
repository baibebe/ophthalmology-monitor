"use client";
import { useEffect, useRef, useState } from "react";
import { EMPTY_FILTERS, hasLocationFilter, typeOf, type Filters } from "@/lib/filters";
import type { Clinic } from "@/lib/types";

const byName = (a: string, b: string) => a.localeCompare(b, "ru");

function countBy(clinics: Clinic[], key: (c: Clinic) => string) {
  const counts = new Map<string, number>();
  for (const c of clinics) {
    const k = key(c);
    if (k) counts.set(k, (counts.get(k) ?? 0) + 1);
  }
  return counts;
}

/** Выпадающий список с чекбоксами. `excluded` — снятые значения (пусто = выбраны все). */
function MultiSelect({
  label,
  counts,
  excluded,
  onChange,
}: {
  label: string;
  counts: Map<string, number>;
  excluded: string[];
  onChange: (excluded: string[]) => void;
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

  const items = Array.from(counts.keys()).sort(byName);
  const off = new Set(excluded);
  const selected = items.filter((t) => !off.has(t)).length;
  const toggle = (t: string) => {
    const next = new Set(off);
    if (!next.delete(t)) next.add(t);
    onChange(Array.from(next));
  };
  const text = !items.some((t) => off.has(t)) ? `${label}: все` : selected === 0 ? `${label}: ничего` : `${label}: ${selected} из ${items.length}`;

  return (
    <div className="dropdown" ref={ref}>
      <button type="button" aria-expanded={open} aria-haspopup="true" onClick={() => setOpen(!open)}>
        {text} ▾
      </button>
      {open && (
        <div className="dropdown-panel" role="group" aria-label={label}>
          <div className="dropdown-actions">
            <button type="button" onClick={() => onChange(excluded.filter((e) => !counts.has(e)))}>Все</button>
            <button type="button" onClick={() => onChange(Array.from(new Set([...excluded, ...items])))}>Снять все</button>
          </div>
          {items.map((t) => (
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

interface Props {
  clinics: Clinic[];
  value: Filters;
  onChange: (f: Filters) => void;
}

/** Регион и город (города — только выбранных регионов). */
export function LocationFilter({ clinics, value, onChange }: Props) {
  const regions = countBy(clinics, (c) => c.region);
  const cityPool = clinics.filter((c) => !value.excludedRegions.includes(c.region));
  return (
    <>
      <MultiSelect label="Регион" counts={regions} excluded={value.excludedRegions} onChange={(excludedRegions) => onChange({ ...value, excludedRegions })} />
      <MultiSelect label="Город" counts={countBy(cityPool, (c) => c.city)} excluded={value.excludedCities} onChange={(excludedCities) => onChange({ ...value, excludedCities })} />
    </>
  );
}

/** Типы учреждений. */
export function TypeDropdown({ clinics, value, onChange }: Props) {
  return (
    <MultiSelect label="Тип" counts={countBy(clinics, typeOf)} excluded={value.excludedTypes} onChange={(excludedTypes) => onChange({ ...value, excludedTypes })} />
  );
}

/** Услуги: ночные линзы, ЛКЗ, катаракта. Несколько галочек = клиника оказывает все выбранные. */
export function ServiceChecks({ value, onChange }: Pick<Props, "value" | "onChange">) {
  const items = [
    ["nightLenses", "Ночные линзы"],
    ["lkz", "ЛКЗ"],
    ["cataract", "Катаракта"],
  ] as const;
  return (
    <>
      {items.map(([key, label]) => (
        <label key={key} style={{ display: "flex", gap: 6, alignItems: "center" }}>
          <input type="checkbox" checked={value[key]} onChange={(e) => onChange({ ...value, [key]: e.target.checked })} />
          {label}
        </label>
      ))}
    </>
  );
}

/** Глобальный фильтр главной: регион, город, тип, услуги. */
export default function FilterBar({ clinics, value, onChange }: Props) {
  const dirty = value.excludedTypes.length > 0 || value.nightLenses || value.lkz || value.cataract || hasLocationFilter(value);
  return (
    <div className="filters">
      <LocationFilter clinics={clinics} value={value} onChange={onChange} />
      <TypeDropdown clinics={clinics} value={value} onChange={onChange} />
      <ServiceChecks value={value} onChange={onChange} />
      {dirty && <button onClick={() => onChange(EMPTY_FILTERS)}>Сбросить</button>}
    </div>
  );
}
