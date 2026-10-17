import { NextRequest, NextResponse } from "next/server";
import { safe } from "@/lib/api";
import { COOKIE, SESSION_HOURS, signSession } from "@/lib/auth";
import { logEvent } from "@/lib/audit";
import { authenticate, clearFailures, isThrottled, recordFailure } from "@/lib/users";
import { clientIp } from "@/lib/server-session";

export const runtime = "nodejs";

export const POST = safe(async function POST(req: NextRequest) {
  const body = await req.json().catch(() => null);
  const login = typeof body?.login === "string" ? body.login.trim() : "";
  const password = typeof body?.password === "string" ? body.password : "";
  const ip = clientIp();
  const key = `${ip}|${login.toLowerCase()}`;

  if (!login || !password) return NextResponse.json({ error: "Введите логин и пароль" }, { status: 400 });
  if (isThrottled(key)) {
    await logEvent(login, "LOGIN_BLOCKED", ip, "слишком много попыток");
    return NextResponse.json({ error: "Слишком много попыток. Повторите позже" }, { status: 429 });
  }

  const session = await authenticate(login, password);
  if (!session) {
    recordFailure(key);
    await logEvent(login, "LOGIN_FAILED", ip);
    return NextResponse.json({ error: "Неверный логин или пароль" }, { status: 401 });
  }

  clearFailures(key);
  await logEvent(session.login, "LOGIN", ip, `role=${session.role}`);

  const res = NextResponse.json({ login: session.login, role: session.role });
  res.cookies.set(COOKIE, await signSession(session), {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    maxAge: SESSION_HOURS * 3600,
  });
  return res;
});
