import { NextResponse } from "next/server";
import { safe } from "@/lib/api";
import { loadDataset } from "@/lib/data";
import { buildProfiles } from "@/lib/doctors";
import { requireRole } from "@/lib/server-session";

export const runtime = "nodejs";

export const GET = safe(async function GET() {
  const session = await requireRole("user");
  if (!session) return NextResponse.json({ error: "Не авторизован" }, { status: 401 });

  const data = await loadDataset();
  const profiles = buildProfiles(data.doctors);

  // Уникальные врачи по клиникам (числовые id, без имён) — для сводки у всех ролей
  const clinicDoctors: Record<string, number[]> = {};
  for (const p of profiles) {
    for (const pl of p.places) (clinicDoctors[pl.clinicIndex] ??= []).push(p.num);
  }

  return NextResponse.json({
    role: session.role,
    clinics: data.clinics,
    population: data.population,
    clinicDoctors,
    // Профили врачей — только для руководителей и администраторов
    doctors: session.role === "user" ? [] : profiles,
  });
});
