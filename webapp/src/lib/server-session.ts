import "server-only";
import { cookies, headers } from "next/headers";
import { COOKIE, hasRole, verifySession } from "./auth";
import type { Role, Session } from "./types";

export async function getSession(): Promise<Session | null> {
  return verifySession(cookies().get(COOKIE)?.value);
}

/** Для API-роутов: возвращает сессию либо null, если нет прав. */
export async function requireRole(min: Role): Promise<Session | null> {
  const s = await getSession();
  return s && hasRole(s.role, min) ? s : null;
}

export function clientIp(): string {
  const h = headers();
  return h.get("x-forwarded-for")?.split(",")[0].trim() || h.get("x-real-ip") || "unknown";
}
