"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Fragment } from "react";
import ClinicLinks from "@/components/ClinicLinks";
import { useCatalog } from "@/components/useCatalog";
import { nightLensLabel, typeOf } from "@/lib/filters";
import { statusLabel, type ServiceStatus } from "@/lib/services";

const decode = (s: string) => {
  try {
    return decodeURIComponent(s);
  } catch {
    return s;
  }
};

function Info({ rows }: { rows: [string, string][] }) {
  return (
    <div className="card">
      <dl className="info">
        {rows.filter(([, v]) => v && v.trim()).map(([k, v]) => (
          <Fragment key={k}><dt>{k}</dt><dd>{v}</dd></Fragment>
        ))}
      </dl>
    </div>
  );
}

export default function ClinicPage() {
  const index = decode(String(useParams<{ index: string }>().index));
  const { data, error } = useCatalog();

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Загрузка…</p>;
  const c = data.clinics.find((x) => x.index === index);
  if (!c) return <p>Клиника не найдена. <Link href="/">На главную</Link></p>;

  const doctors = data.doctors.filter((d) => d.places.some((p) => p.clinicIndex === c.index));
  const doctorCount = data.clinicDoctors[c.index]?.length ?? 0;
  const rawLenses = c.nightLenses.trim();

  return (
    <>
      <div className="crumbs">
        <Link href="/">Регионы</Link> / <Link href={`/region/${encodeURIComponent(c.region)}`}>{c.region}</Link>
      </div>
      <h1 style={{ margin: "0 0 12px" }}>{c.name}</h1>
      <div style={{ marginBottom: 12 }}><ClinicLinks clinic={c} labels /></div>

      <h2>Основная информация</h2>
      <Info rows={[
        ["Тип учреждения", typeOf(c)], ["Область", c.region], ["Город", c.city], ["Адрес", c.address],
        ["Контакты", c.contacts], ["Услуги", c.services], ["Диагностика", c.diagnostics],
        ["Лечение", c.treatment], ["Операции", c.surgeries], ["Комментарий", c.comment],
      ]} />

      <h2>Услуги</h2>
      <Info rows={[
        ["ЛКЗ (лазерная коррекция зрения)", statusLabel(c.lkz as ServiceStatus)],
        ["Катаракта", statusLabel(c.cataract as ServiceStatus)],
      ]} />

      <h2>Ночные линзы</h2>
      <Info rows={[
        ["Ночные линзы", nightLensLabel(c) + (rawLenses && !/^(да|нет)$/i.test(rawLenses) ? ` — ${rawLenses}` : "")],
        ["Бренд", c.brand], ["Цена", c.nightLensPrice], ["Срок доставки", c.delivery],
      ]} />

      <h2>Врачи ({doctorCount})</h2>
      {data.role === "user" ? (
        <p className="muted">Список врачей доступен руководителям.</p>
      ) : (
        <div className="tablebox">
          <table>
            <thead><tr><th>Врач</th><th>Специальность</th><th>Стаж</th><th>Подтверждение</th></tr></thead>
            <tbody>
              {doctors.map((d) => {
                const p = d.places.find((x) => x.clinicIndex === c.index)!;
                return (
                  <tr key={d.id}>
                    <td><Link href={`/doctors/${encodeURIComponent(d.id)}`}>{d.name}</Link></td>
                    <td>{p.specialty || "—"}</td><td>{p.experience || "—"}</td><td>{p.status || "—"}</td>
                  </tr>
                );
              })}
              {!doctors.length && <tr><td colSpan={4} className="muted">Нет данных о врачах</td></tr>}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
