import { NextRequest, NextResponse } from "next/server";
import { safe } from "@/lib/api";
import { logEvent } from "@/lib/audit";
import { loadDataset } from "@/lib/data";
import { statusLabel, type ServiceStatus } from "@/lib/services";
import { clientIp, requireRole } from "@/lib/server-session";

export const runtime = "nodejs";

// Защита от CSV-инъекций в Excel/Sheets
const cell = (v: string) => {
  const s = /^[=+\-@\t\r]/.test(v) ? `'${v}` : v;
  return `"${s.replace(/"/g, '""')}"`;
};

export const POST = safe(async function POST(req: NextRequest) {
  const session = await requireRole("executive");
  if (!session) return NextResponse.json({ error: "Недостаточно прав" }, { status: 403 });

  const body = await req.json().catch(() => ({}));
  const scope = body?.scope === "doctors" ? "doctors" : "clinics";
  const ids: Set<string> | null = Array.isArray(body?.ids) ? new Set(body.ids.map(String)) : null;

  const data = await loadDataset();
  let header: string[];
  let rows: string[][];
  if (scope === "clinics") {
    const list = data.clinics.filter((c) => !ids || ids.has(c.index));
    header = ["Индекс", "Клиника", "Область", "Город", "Адрес", "Тип", "Контакты", "Ночные линзы", "Бренд", "Цена", "ЛКЗ", "Катаракта", "Instagram", "2GIS"];
    rows = list.map((c) => [c.index, c.name, c.region, c.city, c.address, c.type, c.contacts, c.nightLenses, c.brand, c.nightLensPrice, statusLabel(c.lkz as ServiceStatus), statusLabel(c.cataract as ServiceStatus), c.instagram, c.gis]);
  } else {
    const list = data.doctors.filter((d) => !ids || ids.has(d.clinicIndex));
    header = ["Индекс клиники", "Клиника", "Город", "Врач", "Специальность", "Стаж", "Статус подтверждения", "Источник"];
    rows = list.map((d) => [d.clinicIndex, d.clinic, d.city, d.name, d.specialty, d.experience, d.status, d.source]);
  }

  await logEvent(session.login, "EXPORT", clientIp(), `scope=${scope}; rows=${rows.length}; filtered=${!!ids}`);

  const csv = "﻿" + [header, ...rows].map((r) => r.map(cell).join(",")).join("\r\n");
  return new NextResponse(csv, {
    headers: {
      "Content-Type": "text/csv; charset=utf-8",
      "Content-Disposition": `attachment; filename="${scope}.csv"`,
    },
  });
});
