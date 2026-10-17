"use client";
import { ReactNode, useEffect, useState } from "react";
import { fetchJson } from "@/lib/http";
import type { QualityReport } from "@/lib/quality";
import type { AuditEntry } from "@/lib/types";

function Section({ title, count, children }: { title: string; count: number; children: ReactNode }) {
  return (
    <details className="card" style={{ marginBottom: 8 }}>
      <summary style={{ cursor: "pointer" }}>
        <strong>{title}</strong> <span className={count ? "badge" : "muted"}>{count}</span>
      </summary>
      <div className="tablebox" style={{ marginTop: 8, maxHeight: 360 }}>{children}</div>
    </details>
  );
}

export default function AdminPage() {
  const [report, setReport] = useState<QualityReport | null>(null);
  const [logs, setLogs] = useState<AuditEntry[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    fetchJson<QualityReport>("/api/admin/quality")
      .then(setReport)
      .catch((e: Error) => setError(e.message));
    // Журнал не должен блокировать отчёт, если лист «Логи» недоступен
    fetchJson<AuditEntry[]>("/api/admin/logs")
      .then(setLogs)
      .catch(() => setLogs([]));
  }, []);

  if (error) return <p className="error">{error}</p>;
  if (!report) return <p className="muted">Анализ данных…</p>;

  return (
    <>
      <h2 style={{ marginTop: 0 }}>Data Quality Control</h2>

      <Section title="Врачи на 3+ организации" count={report.multiClinicDoctors.length}>
        <table><tbody>
          {report.multiClinicDoctors.map((x) => (
            <tr key={x.name}><td>{x.name}</td><td>{x.clinics.join("; ")}</td></tr>
          ))}
        </tbody></table>
      </Section>

      <Section title="Географические аномалии (врач в разных городах)" count={report.geoAnomalies.length}>
        <table><tbody>
          {report.geoAnomalies.map((x) => (
            <tr key={x.name}><td>{x.name}</td><td>{x.cities.join(", ")}</td></tr>
          ))}
        </tbody></table>
      </Section>

      <Section title="Клиники без контактов" count={report.noContacts.length}>
        <table><tbody>
          {report.noContacts.map((c) => (
            <tr key={c.index}><td>{c.index}</td><td>{c.name}</td><td>{c.city}</td></tr>
          ))}
        </tbody></table>
      </Section>

      <Section title="Пропуски: область / город / тип" count={report.missingCategories.length}>
        <table><tbody>
          {report.missingCategories.map((x) => (
            <tr key={x.clinic.index}><td>{x.clinic.index}</td><td>{x.clinic.name}</td><td>{x.missing.join(", ")}</td></tr>
          ))}
        </tbody></table>
      </Section>

      <Section title="Дубликаты названий в одном городе" count={report.duplicates.length}>
        <table><tbody>
          {report.duplicates.map((x) => (
            <tr key={x.name + x.city}><td>{x.name}</td><td>{x.city}</td><td>индексы: {x.indices.join(", ")}</td></tr>
          ))}
        </tbody></table>
      </Section>

      <Section title="Сомнительные источники / статус (флаг 50/50)" count={report.doubtfulSources.length}>
        <table><tbody>
          {report.doubtfulSources.map((x, i) => (
            <tr key={i}>
              <td>{x.doctor.name}</td><td>{x.doctor.clinic}</td>
              <td><span className="badge">{x.flag}</span></td><td>{x.doctor.source}</td>
            </tr>
          ))}
        </tbody></table>
      </Section>

      <Section title="Журнал входов и экспорта" count={logs.length}>
        <table>
          <thead><tr><th>Время</th><th>Логин</th><th>Событие</th><th>IP</th><th>Детали</th></tr></thead>
          <tbody>
            {logs.map((l, i) => (
              <tr key={i}>
                <td>{new Date(l.ts).toLocaleString("ru-RU")}</td><td>{l.login}</td>
                <td>{l.event}</td><td>{l.ip}</td><td>{l.details}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Section>
    </>
  );
}
