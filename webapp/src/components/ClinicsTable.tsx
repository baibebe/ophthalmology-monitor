import Link from "next/link";
import { nightLensLabel, typeOf } from "@/lib/filters";
import type { Clinic } from "@/lib/types";

export default function ClinicsTable({ clinics }: { clinics: Clinic[] }) {
  return (
    <div className="tablebox">
      <table>
        <thead>
          <tr>
            <th>Клиника</th><th>Адрес</th><th>Контакты</th><th>Ночные линзы</th>
          </tr>
        </thead>
        <tbody>
          {clinics.map((c) => (
            <tr key={c.index}>
              <td>
                <Link href={`/clinics/${encodeURIComponent(c.index)}`}><strong>{c.name}</strong></Link>
                <div className="muted">{typeOf(c)}</div>
              </td>
              <td>{c.address || "—"}</td>
              <td>{c.contacts || "—"}</td>
              <td>{nightLensLabel(c)}</td>
            </tr>
          ))}
          {!clinics.length && (
            <tr><td colSpan={4} className="muted">Ничего не найдено</td></tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
