import "server-only";
import bcrypt from "bcryptjs";
import type { Role, Session } from "./types";

interface UserRecord {
  login: string;
  /** bcrypt-хеш. В .env Next раскрывает `$...`, поэтому надёжнее hashB64. */
  hash?: string;
  /** bcrypt-хеш в base64 (без символов `$`). */
  hashB64?: string;
  role: Role;
}

function users(): UserRecord[] {
  try {
    return JSON.parse(process.env.AUTH_USERS ?? "[]");
  } catch {
    throw new Error("AUTH_USERS содержит некорректный JSON");
  }
}

const hashOf = (u?: UserRecord) =>
  u?.hashB64 ? Buffer.from(u.hashB64, "base64").toString("utf8") : u?.hash;

// Фиктивный хеш выравнивает время ответа для несуществующего логина
const DUMMY_HASH = bcrypt.hashSync("not-a-real-password", 10);

export async function authenticate(login: string, password: string): Promise<Session | null> {
  const user = users().find((u) => u.login.toLowerCase() === login.trim().toLowerCase());
  const ok = await bcrypt.compare(password, hashOf(user) ?? DUMMY_HASH);
  return user && ok ? { login: user.login, role: user.role } : null;
}

// Простое ограничение перебора (в пределах одного инстанса функции)
const attempts = new Map<string, { n: number; until: number }>();
const MAX = 5;
const WINDOW_MS = 15 * 60_000;

export function isThrottled(key: string): boolean {
  const a = attempts.get(key);
  return !!a && a.n >= MAX && Date.now() < a.until;
}
export function recordFailure(key: string) {
  const a = attempts.get(key);
  const fresh = !a || Date.now() >= a.until;
  attempts.set(key, { n: fresh ? 1 : a.n + 1, until: fresh ? Date.now() + WINDOW_MS : a.until });
}
export function clearFailures(key: string) {
  attempts.delete(key);
}
