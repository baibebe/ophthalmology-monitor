import { NextRequest, NextResponse } from "next/server";
import { COOKIE, hasRole, verifySession } from "@/lib/auth";

const PUBLIC = ["/login", "/api/auth/login"];

export async function middleware(req: NextRequest) {
  const { pathname } = req.nextUrl;
  if (PUBLIC.includes(pathname)) return NextResponse.next();

  const session = await verifySession(req.cookies.get(COOKIE)?.value);
  const isApi = pathname.startsWith("/api/");

  if (!session) {
    if (isApi) return NextResponse.json({ error: "Не авторизован" }, { status: 401 });
    const url = new URL("/login", req.url);
    url.searchParams.set("next", pathname);
    return NextResponse.redirect(url);
  }

  const needsAdmin = pathname.startsWith("/admin") || pathname.startsWith("/api/admin");
  const needsExecutive = pathname.startsWith("/doctors");
  if ((needsAdmin && !hasRole(session.role, "admin")) || (needsExecutive && !hasRole(session.role, "executive"))) {
    if (isApi) return NextResponse.json({ error: "Недостаточно прав" }, { status: 403 });
    return NextResponse.redirect(new URL("/", req.url));
  }
  return NextResponse.next();
}

export const config = { matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"] };
