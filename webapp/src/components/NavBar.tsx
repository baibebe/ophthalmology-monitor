import Link from "next/link";
import { hasRole } from "@/lib/auth";
import type { Session } from "@/lib/types";
import LogoutButton from "./LogoutButton";

export default function NavBar({ session }: { session: Session }) {
  return (
    <header className="nav">
      <strong>Каталог офтальмологии</strong>
      <Link href="/">Клиники</Link>
      {hasRole(session.role, "executive") && <Link href="/doctors">Реестр врачей</Link>}
      {hasRole(session.role, "admin") && <Link href="/admin">Data Quality</Link>}
      <span className="grow" />
      <span className="muted">{session.login} · {session.role}</span>
      <LogoutButton />
    </header>
  );
}
