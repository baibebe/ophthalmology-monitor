import { NextResponse } from "next/server";
import { safe } from "@/lib/api";
import { readLogs } from "@/lib/audit";
import { requireRole } from "@/lib/server-session";

export const runtime = "nodejs";

export const GET = safe(async function GET() {
  if (!(await requireRole("admin"))) return NextResponse.json({ error: "Недостаточно прав" }, { status: 403 });
  return NextResponse.json(await readLogs());
});
