"use client";
import Link from "next/link";
import { useMemo, useState } from "react";
import type { Clinic, PopulationRow } from "@/lib/types";

type SortKey = "region" | "center" | "centerPopulation" | "count";

/** Обзор регионов: число клиник (с учётом фильтра), центр и его население. Сортировка по любому столбцу. */
export default function RegionsTable({ population, clinics }: { population: PopulationRow[]; clinics: Clinic[] }) {
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: "count", dir: -1 });

  const rows = useMemo(() => {
    const counts = new Map<string, number>();
    for (const c of clinics) counts.set(c.region, (counts.get(c.region) ?? 0) + 1);
    const known = new Set(population.map((p) => p.region));
    const all = [
      ...population.map((p) => ({ region: p.region, center: p.center, centerPopulation: p.centerPopulation })),
      // регионы из клиник, которых нет в листе «Население»
      ...Array.from(counts.keys())
        .filter((r) => r && !known.has(r))
        .map((region) => ({ region, center: "", centerPopulation: 0 })),
    ].map((r) => ({ ...r, count: counts.get(r.region) ?? 0 }));
    const { key, dir } = sort;
    return all.sort((a, b) => {
      const x = a[key];
      const y = b[key];
      const d = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y), "ru");
      return d * dir || a.region.localeCompare(b.region, "ru");
    });
  }, [population, clinics, sort]);

  const th = (key: SortKey, label: string, num = false) => (
    <th
      className={`sortable${num ? " num" : ""}`}
      aria-sort={sort.key === key ? (sort.dir === 1 ? "ascending" : "descending") : "none"}
      onClick={() =>
        setSort({ key, dir: sort.key === key ? (sort.dir === 1 ? -1 : 1) : key === "region" || key === "center" ? 1 : -1 })
      }
    >
      {label} {sort.key === key ? (sort.dir === 1 ? "▲" : "▼") : ""}
    </th>
  );

  return (
    <div className="tablebox">
      <table>
        <thead>
          <tr>
            {th("region", "Регион")}
            {th("center", "Областной центр")}
            {th("centerPopulation", "Население центра", true)}
            {th("count", "Клиник", true)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.region} className={r.count ? undefined : "zero"}>
              <td><Link href={`/region/${encodeURIComponent(r.region)}`}>{r.region}</Link></td>
              <td>{r.center || "—"}</td>
              <td className="num">{r.centerPopulation ? r.centerPopulation.toLocaleString("ru-RU") : "—"}</td>
              <td className="num"><strong>{r.count}</strong></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
