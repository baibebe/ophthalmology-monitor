"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo, useState } from "react";
import ClinicsTable from "@/components/ClinicsTable";
import { TypeDropdown } from "@/components/FilterBar";
import { downloadExport, useCatalog } from "@/components/useCatalog";
import { applyFilters, NO_LOCATION } from "@/lib/filters";

const decode = (s: string) => {
  try {
    return decodeURIComponent(s);
  } catch {
    return s;
  }
};

export default function RegionPage() {
  const region = decode(String(useParams<{ name: string }>().name));
  const { data, error, filters, setFilters } = useCatalog();
  const [q, setQ] = useState("");
  const [city, setCity] = useState("");

  const inRegion = useMemo(() => (data?.clinics ?? []).filter((c) => c.region === region), [data, region]);
  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return applyFilters(inRegion, { ...filters, ...NO_LOCATION }).filter(
      (c) =>
        (!city || c.city === city) &&
        (!needle || c.name.toLowerCase().includes(needle) || c.address.toLowerCase().includes(needle)),
    );
  }, [inRegion, filters, q, city]);

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Загрузка…</p>;

  const cities = Array.from(new Set(inRegion.map((c) => c.city).filter(Boolean))).sort((a, b) => a.localeCompare(b, "ru"));
  const executive = data.role !== "user";

  return (
    <>
      <div className="crumbs"><Link href="/">← Все регионы</Link></div>
      <h1 style={{ margin: "0 0 12px" }}>{region}</h1>
      <div className="filters">
        <input type="search" placeholder="Поиск по названию или адресу" value={q} onChange={(e) => setQ(e.target.value)} />
        <TypeDropdown clinics={inRegion} value={filters} onChange={setFilters} />
        <label style={{ display: "flex", gap: 6, alignItems: "center" }}>
          <input type="checkbox" checked={filters.nightLenses} onChange={(e) => setFilters({ ...filters, nightLenses: e.target.checked })} />
          Ночные линзы
        </label>
        <select value={city} onChange={(e) => setCity(e.target.value)} aria-label="Город">
          <option value="">Город: все</option>
          {cities.map((c) => <option key={c}>{c}</option>)}
        </select>
        <span className="muted" style={{ alignSelf: "center" }}>Найдено: {filtered.length}</span>
        {executive && <button onClick={() => downloadExport("clinics", filtered.map((c) => c.index))}>Экспорт CSV</button>}
      </div>
      <ClinicsTable clinics={filtered} clinicDoctors={data.clinicDoctors} />
    </>
  );
}
