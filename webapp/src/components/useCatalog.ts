"use client";
import { createContext, createElement, useContext, useEffect, useState, type ReactNode } from "react";
import { fetchJson } from "@/lib/http";
import { EMPTY_FILTERS, type Filters } from "@/lib/filters";
import type { Clinic, DoctorProfile, PopulationRow, Role } from "@/lib/types";

export interface CatalogData {
  role: Role;
  clinics: Clinic[];
  doctors: DoctorProfile[];
  population: PopulationRow[];
  /** clinicIndex -> номера уникальных врачей */
  clinicDoctors: Record<string, number[]>;
}

interface Ctx {
  data: CatalogData | null;
  error: string;
  filters: Filters;
  setFilters: (f: Filters) => void;
}
const CatalogContext = createContext<Ctx | null>(null);

/** Загружает каталог один раз и хранит глобальный фильтр между страницами. */
export function CatalogProvider({ children }: { children: ReactNode }) {
  const [data, setData] = useState<CatalogData | null>(null);
  const [error, setError] = useState("");
  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS);

  useEffect(() => {
    fetchJson<CatalogData>("/api/data")
      .then(setData)
      .catch((e: Error) => setError(e.message || "Не удалось загрузить данные"));
  }, []);

  return createElement(CatalogContext.Provider, { value: { data, error, filters, setFilters } }, children);
}

export function useCatalog() {
  const ctx = useContext(CatalogContext);
  if (!ctx) throw new Error("useCatalog вне CatalogProvider");
  return ctx;
}

export async function downloadExport(scope: "clinics" | "doctors", ids?: string[]) {
  const res = await fetch("/api/export", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ scope, ids }),
  });
  if (!res.ok) {
    const text = await res.text();
    let msg = `Экспорт недоступен (${res.status})`;
    try {
      msg = JSON.parse(text).error ?? msg;
    } catch {
      /* пустой или не JSON ответ */
    }
    return alert(msg);
  }
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: `${scope}.csv` });
  a.click();
  URL.revokeObjectURL(url);
}
