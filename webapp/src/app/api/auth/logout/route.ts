import { NextResponse } from "next/server";
import { safe } from "@/lib/api";
import { COOKIE } from "@/lib/auth";
import { logEvent } from "@/lib/audit";
import { clientIp, getSession } from "@/lib/server-session";

export const runtime = "nodejs";

export const POST = safe(async function POST() {
  const session = await getSession();
  if (session) await logEvent(session.login, "LOGOUT", clientIp());
  const res = NextResponse.json({ ok: true });
  res.cookies.set(COOKIE, "", { path: "/", maxAge: 0 });
  return res;
});
