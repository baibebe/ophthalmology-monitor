import Link from "next/link";
import { nightLensLabel, typeOf } from "@/lib/filters";
import { statusLabel, type ServiceStatus } from "@/lib/services";
import ClinicLinks from "./ClinicLinks";
import type { Clinic } from "@/lib/types";

/** `clinicDoctors` — индекс клиники → уникальные врачи (из /api/data). */
export default function ClinicsTable({
  clinics,
  clinicDoctors,
}: {
  clinics: Clinic[];
  clinicDoctors: Record<string, number[]>;
}) {
  return (
    <div className="tablebox">
      <table>
        <thead>
          <tr>
            <th>Клиника</th><th>Адрес</th><th>Контакты</th><th className="num">Врачей</th><th>Ночные линзы</th><th>ЛКЗ</th><th>Катаракта</th><th>Ссылки</th>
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
              <td className="num">{clinicDoctors[c.index]?.length || "—"}</td>
              <td>{nightLensLabel(c)}</td>
              <td>{statusLabel(c.lkz as ServiceStatus)}</td>
              <td>{statusLabel(c.cataract as ServiceStatus)}</td>
              <td><ClinicLinks clinic={c} /></td>
            </tr>
          ))}
          {!clinics.length && (
            <tr><td colSpan={8} className="muted">Ничего не найдено</td></tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
