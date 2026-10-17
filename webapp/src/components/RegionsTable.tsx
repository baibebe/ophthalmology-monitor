import type { Clinic, PopulationRow } from "@/lib/types";

export default function RegionsTable({
  population,
  clinics,
  selected,
  onSelect,
}: {
  population: PopulationRow[];
  clinics: Clinic[];
  selected: string;
  onSelect: (region: string) => void;
}) {
  const counts = new Map<string, number>();
  for (const c of clinics) counts.set(c.region, (counts.get(c.region) ?? 0) + 1);

  return (
    <div className="tablebox">
      <table>
        <thead>
          <tr>
            <th>Регион</th>
            <th className="num">Население</th>
            <th className="num">Клиник</th>
            <th className="num" title="Клиник на 100 тыс. жителей">на 100 тыс.</th>
          </tr>
        </thead>
        <tbody>
          {population.map((p) => {
            const n = counts.get(p.region) ?? 0;
            return (
              <tr
                key={p.region}
                onClick={() => onSelect(selected === p.region ? "" : p.region)}
                style={{ cursor: "pointer", fontWeight: selected === p.region ? 700 : 400 }}
              >
                <td>{p.region}</td>
                <td className="num">{p.population.toLocaleString("ru-RU")}</td>
                <td className="num">{n}</td>
                <td className="num">{p.population ? ((n / p.population) * 1e5).toFixed(1) : "—"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
