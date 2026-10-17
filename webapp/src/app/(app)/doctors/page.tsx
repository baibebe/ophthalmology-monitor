"use client";
import { useMemo, useState } from "react";
import { downloadExport, useCatalog } from "@/components/useCatalog";
import { normalizeName } from "@/lib/normalize";

export default function DoctorsPage() {
  const { data, error } = useCatalog();
  const [q, setQ] = useState("");
  const [view, setView] = useState<"cards" | "table">("cards");

  const list = useMemo(() => {
    const needle = normalizeName(q);
    return (data?.doctors ?? []).filter((d) => !needle || normalizeName(d.name).includes(needle));
  }, [data, q]);

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Загрузка…</p>;

  return (
    <>
      <div className="filters">
        <input type="search" placeholder="Поиск по ФИО" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="tabs" style={{ margin: 0 }}>
          <button aria-pressed={view === "cards"} onClick={() => setView("cards")}>Карточки</button>
          <button aria-pressed={view === "table"} onClick={() => setView("table")}>Таблица</button>
        </div>
        <button onClick={() => downloadExport("doctors")}>Экспорт CSV</button>
        <span className="muted" style={{ alignSelf: "center" }}>Записей: {list.length}</span>
      </div>

      {view === "cards" ? (
        <div className="grid">
          {list.map((d, i) => (
            <div className="card" key={`${d.clinicIndex}-${d.name}-${i}`}>
              <strong>{d.name}</strong>
              <div>{d.specialty}</div>
              <div className="muted">{d.clinic}, {d.city}</div>
              <div className="muted">Стаж: {d.experience || "—"}</div>
              <span className="badge">{d.status || "не указан"}</span>
            </div>
          ))}
        </div>
      ) : (
        <div className="tablebox">
          <table>
            <thead>
              <tr><th>Врач</th><th>Специальность</th><th>Стаж</th><th>Клиника</th><th>Город</th><th>Статус</th></tr>
            </thead>
            <tbody>
              {list.map((d, i) => (
                <tr key={`${d.clinicIndex}-${d.name}-${i}`}>
                  <td>{d.name}</td><td>{d.specialty}</td><td>{d.experience}</td>
                  <td>{d.clinic}</td><td>{d.city}</td><td>{d.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
