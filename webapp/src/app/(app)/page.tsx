"use client";
import { useMemo } from "react";
import FilterBar from "@/components/FilterBar";
import RegionsTable from "@/components/RegionsTable";
import StatCards from "@/components/StatCards";
import { useCatalog } from "@/components/useCatalog";
import { applyFilters } from "@/lib/filters";
import { computeStats } from "@/lib/stats";

export default function OverviewPage() {
  const { data, error, filters, setFilters } = useCatalog();
  const filtered = useMemo(() => (data ? applyFilters(data.clinics, filters) : []), [data, filters]);
  const stats = useMemo(() => (data ? computeStats(filtered, data.clinicDoctors) : null), [data, filtered]);

  if (error) return <p className="error">{error}</p>;
  if (!data || !stats) return <p className="muted">Загрузка…</p>;

  return (
    <>
      <StatCards stats={stats} />
      <FilterBar clinics={data.clinics} value={filters} onChange={setFilters} />
      <h2 style={{ marginTop: 0 }}>Регионы</h2>
      <RegionsTable population={data.population} clinics={filtered} />
    </>
  );
}
