"use client";
import { useEffect, useState } from "react";
import { fetchJson } from "@/lib/http";
import type { Clinic, Doctor, PopulationRow, Role } from "@/lib/types";

export interface CatalogData {
  role: Role;
  stats: { clinics: number; regions: number; cities: number; doctors: number };
  clinics: Clinic[];
  doctors: Doctor[];
  population: PopulationRow[];
}

export function useCatalog() {
  const [data, setData] = useState<CatalogData | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    fetchJson<CatalogData>("/api/data")
      .then(setData)
      .catch((e: Error) => setError(e.message || "Не удалось загрузить данные"));
  }, []);

  return { data, error };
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
