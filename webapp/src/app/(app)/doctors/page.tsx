"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { LocationFilter } from "@/components/FilterBar";
import { downloadExport, useCatalog } from "@/components/useCatalog";
import { NO_LOCATION, hasLocationFilter, inLocation } from "@/lib/filters";
import { normalizeName } from "@/lib/normalize";

export default function DoctorsPage() {
  const { data, error, filters, setFilters } = useCatalog();
  const router = useRouter();
  const [q, setQ] = useState("");

  const list = useMemo(() => {
    const needle = normalizeName(q);
    const clinicOf = new Map((data?.clinics ?? []).map((c) => [c.index, c]));
    const located = hasLocationFilter(filters);
    return (data?.doctors ?? []).filter(
      (d) =>
        (!located || d.places.some((p) => { const c = clinicOf.get(p.clinicIndex); return !!c && inLocation(c, filters); })) &&
        (!needle || d.id.includes(needle) || d.places.some((p) => normalizeName(p.clinic).includes(needle))),
    );
  }, [data, q, filters]);

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Загрузка…</p>;

  return (
    <>
      <div className="filters">
        <input type="search" placeholder="Поиск по ФИО врача или названию клиники" value={q} onChange={(e) => setQ(e.target.value)} />
        <LocationFilter clinics={data.clinics} value={filters} onChange={setFilters} />
        {hasLocationFilter(filters) && (
          <button onClick={() => setFilters({ ...filters, ...NO_LOCATION })}>Сбросить</button>
        )}
        <button onClick={() => downloadExport("doctors")}>Экспорт CSV</button>
        <span className="muted" style={{ alignSelf: "center" }}>Врачей: {list.length}</span>
      </div>
      <div className="tablebox">
        <table>
          <thead>
            <tr><th>Врач</th><th>Специальность</th><th>Стаж</th><th>Клиники</th></tr>
          </thead>
          <tbody>
            {list.map((d) => (
              <tr key={d.id} className="link" onClick={() => router.push(`/doctors/${encodeURIComponent(d.id)}`)}>
                <td><Link href={`/doctors/${encodeURIComponent(d.id)}`}><strong>{d.name}</strong></Link></td>
                <td>{d.specialties.join(", ") || "—"}</td>
                <td>{d.experience || "—"}</td>
                <td onClick={(e) => e.stopPropagation()}>
                  {d.places.map((p) => (
                    <div key={`${p.clinicIndex}-${p.source}`}>
                      <Link href={`/clinics/${encodeURIComponent(p.clinicIndex)}`}>{p.clinic}</Link>
                      {p.city && <span className="muted">, {p.city}</span>}
                    </div>
                  ))}
                </td>
              </tr>
            ))}
            {!list.length && <tr><td colSpan={4} className="muted">Ничего не найдено</td></tr>}
          </tbody>
        </table>
      </div>
    </>
  );
}
