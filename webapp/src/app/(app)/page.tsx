"use client";
import { useMemo, useState } from "react";
import ClinicsTable from "@/components/ClinicsTable";
import FilterBar, { EMPTY_FILTERS, Filters, applyFilters } from "@/components/FilterBar";
import RegionsTable from "@/components/RegionsTable";
import StatCards from "@/components/StatCards";
import { downloadExport, useCatalog } from "@/components/useCatalog";

export default function CatalogPage() {
  const { data, error } = useCatalog();
  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS);
  const filtered = useMemo(() => (data ? applyFilters(data.clinics, filters) : []), [data, filters]);

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Загрузка…</p>;
  const executive = data.role !== "user";

  return (
    <>
      <StatCards stats={data.stats} />
      <FilterBar clinics={data.clinics} value={filters} onChange={setFilters} />
      <div style={{ display: "flex", gap: 12, alignItems: "center", marginBottom: 8 }}>
        <span className="muted">Найдено: {filtered.length}</span>
        {executive && (
          <button onClick={() => downloadExport("clinics", filtered.map((c) => c.index))}>Экспорт CSV</button>
        )}
      </div>
      <div className={executive ? "layout" : undefined}>
        {executive && (
          <RegionsTable
            population={data.population}
            clinics={data.clinics}
            selected={filters.region}
            onSelect={(region) => setFilters({ ...filters, region, city: "" })}
          />
        )}
        <ClinicsTable clinics={filtered} />
      </div>
    </>
  );
}
