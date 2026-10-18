"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Fragment } from "react";
import { useCatalog } from "@/components/useCatalog";

const decode = (s: string) => {
  try {
    return decodeURIComponent(s);
  } catch {
    return s;
  }
};
const isUrl = (s: string) => /^https?:\/\//i.test(s.trim());

export default function DoctorPage() {
  const id = decode(String(useParams<{ id: string }>().id));
  const { data, error } = useCatalog();

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Загрузка…</p>;
  const d = data.doctors.find((x) => x.id === id);
  if (!d) return <p>Врач не найден. <Link href="/doctors">К реестру врачей</Link></p>;

  const statuses = Array.from(new Set(d.places.map((p) => p.status).filter(Boolean)));
  const info: [string, string][] = [
    ["Звание", d.titles.join(", ")],
    ["Специальность", d.specialties.join(", ")],
    ["Стаж", d.experience],
    ["Актуальность данных", statuses.join("; ")],
    ["Мест работы", String(d.places.length)],
  ];

  return (
    <>
      <div className="crumbs"><Link href="/doctors">← Реестр врачей</Link></div>
      <h1 style={{ margin: "0 0 12px" }}>{d.name}</h1>

      <div className="card">
        <dl className="info">
          {info.filter(([, v]) => v).map(([k, v]) => (
            <Fragment key={k}><dt>{k}</dt><dd>{v}</dd></Fragment>
          ))}
        </dl>
      </div>

      <h2>Клиники, где ведёт приём</h2>
      <div className="tablebox">
        <table>
          <thead>
            <tr><th>Клиника</th><th>Адрес</th><th>Специальность</th><th>Стаж</th><th>Подтверждение</th><th>Источник</th></tr>
          </thead>
          <tbody>
            {d.places.map((p) => (
              <tr key={`${p.clinicIndex}-${p.source}`}>
                <td>
                  <Link href={`/clinics/${encodeURIComponent(p.clinicIndex)}`}><strong>{p.clinic}</strong></Link>
                  <div className="muted">{p.city}</div>
                </td>
                <td>{p.address || "—"}</td>
                <td>{p.specialty || "—"}</td>
                <td>{p.experience || "—"}</td>
                <td>{p.status || "—"}</td>
                <td>
                  {p.source ? (isUrl(p.source) ? <a href={p.source} target="_blank" rel="noreferrer">{p.source}</a> : p.source) : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
