import { NextResponse } from "next/server";
import { safe } from "@/lib/api";
import { loadDataset } from "@/lib/data";
import { buildQualityReport } from "@/lib/quality";
import { requireRole } from "@/lib/server-session";

export const runtime = "nodejs";

export const GET = safe(async function GET() {
  if (!(await requireRole("admin"))) return NextResponse.json({ error: "Недостаточно прав" }, { status: 403 });
  return NextResponse.json(buildQualityReport(await loadDataset()));
});
