import type { Clinic } from "@/lib/types";

export default function ClinicsTable({ clinics }: { clinics: Clinic[] }) {
  return (
    <div className="tablebox">
      <table>
        <thead>
          <tr>
            <th>Клиника</th><th>Область</th><th>Город</th><th>Адрес</th><th>Контакты</th>
            <th>Тип</th><th>Ночные линзы</th><th>Бренд</th><th>Цена</th><th>Диагностика / Операции</th>
          </tr>
        </thead>
        <tbody>
          {clinics.map((c) => (
            <tr key={c.index}>
              <td><strong>{c.name}</strong></td>
              <td>{c.region}</td>
              <td>{c.city}</td>
              <td>{c.address}</td>
              <td>{c.contacts}</td>
              <td>{c.type}</td>
              <td>{c.nightLenses}</td>
              <td>{c.brand}</td>
              <td>{c.nightLensPrice}</td>
              <td>
                {c.diagnostics && <div><span className="muted">Диагн.: </span>{c.diagnostics}</div>}
                {c.surgeries && <div><span className="muted">Операции: </span>{c.surgeries}</div>}
              </td>
            </tr>
          ))}
          {!clinics.length && (
            <tr><td colSpan={10} className="muted">Ничего не найдено</td></tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
