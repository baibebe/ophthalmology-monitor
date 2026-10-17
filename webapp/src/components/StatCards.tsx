const LABELS = [
  ["clinics", "Клиник в базе"],
  ["regions", "Регионов"],
  ["cities", "Населённых пунктов"],
  ["doctors", "Врачей в базе"],
] as const;

export default function StatCards({ stats }: { stats: Record<(typeof LABELS)[number][0], number> }) {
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
