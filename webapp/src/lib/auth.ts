import { SignJWT, jwtVerify } from "jose";
import type { Role, Session } from "./types";

export const COOKIE = "av_session";
export const SESSION_HOURS = 8;

const ROLE_RANK: Record<Role, number> = { user: 0, executive: 1, admin: 2 };
export const hasRole = (role: Role, min: Role) => ROLE_RANK[role] >= ROLE_RANK[min];

function secret() {
  const s = process.env.JWT_SECRET;
  if (!s || s.length < 32) throw new Error("JWT_SECRET должен быть не короче 32 символов");
  return new TextEncoder().encode(s);
}

export async function signSession(session: Session): Promise<string> {
  return new SignJWT({ role: session.role })
    .setProtectedHeader({ alg: "HS256" })
    .setSubject(session.login)
    .setIssuedAt()
    .setExpirationTime(`${SESSION_HOURS}h`)
    .sign(secret());
}

export async function verifySession(token: string | undefined): Promise<Session | null> {
  if (!token) return null;
  try {
    const { payload } = await jwtVerify(token, secret(), { algorithms: ["HS256"] });
    const role = payload.role as Role;
    if (!payload.sub || !(role in ROLE_RANK)) return null;
    return { login: payload.sub, role };
  } catch {
    return null;
  }
}
