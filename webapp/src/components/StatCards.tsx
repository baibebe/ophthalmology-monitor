import type { Stats } from "@/lib/stats";

const LABELS = [
  ["clinics", "Клиник"],
  ["regions", "Регионов"],
  ["cities", "Населённых пунктов"],
  ["doctors", "Врачей"],
] as const;

export default function StatCards({ stats }: { stats: Stats }) {
  return (
    <div className="cards">
      {LABELS.map(([key, label]) => (
        <div className="card" key={key}>
          <div className="num">{stats[key].toLocaleString("ru-RU")}</div>
          <div className="lbl">{label}</div>
        </div>
      ))}
    </div>
  );
}
