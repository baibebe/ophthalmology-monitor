import { NextResponse } from "next/server";
import { safe } from "@/lib/api";
import { loadDataset } from "@/lib/data";
import { requireRole } from "@/lib/server-session";

export const runtime = "nodejs";

export const GET = safe(async function GET() {
  const session = await requireRole("user");
  if (!session) return NextResponse.json({ error: "Не авторизован" }, { status: 401 });

  const data = await loadDataset();
  // Список врачей — только для руководителей и администраторов
  const doctors = session.role === "user" ? [] : data.doctors;
  const count = (f: (c: (typeof data.clinics)[number]) => string) =>
    new Set(data.clinics.map(f).filter(Boolean)).size;

  return NextResponse.json({
    role: session.role,
    stats: {
      clinics: data.clinics.length,
      regions: count((c) => c.region),
      cities: count((c) => c.city),
      doctors: data.doctors.length,
    },
    clinics: data.clinics,
    doctors,
    population: data.population,
  });
});
