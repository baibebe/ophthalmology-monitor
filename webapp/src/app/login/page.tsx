"use client";
import { FormEvent, Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { fetchJson } from "@/lib/http";

function LoginForm() {
  const params = useSearchParams();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setError("");
    const f = new FormData(e.currentTarget);
    try {
      await fetchJson("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ login: f.get("login"), password: f.get("password") }),
      });
      const next = params.get("next");
      window.location.href = next && next.startsWith("/") && !next.startsWith("//") ? next : "/";
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ошибка входа");
      setBusy(false);
    }
  }

  return (
    <form className="login card" onSubmit={submit}>
      <h1 style={{ margin: 0, fontSize: 20 }}>Каталог офтальмологии</h1>
      <input name="login" placeholder="Логин" autoComplete="username" required />
      <input name="password" type="password" placeholder="Пароль" autoComplete="current-password" required />
      {error && <div className="error">{error}</div>}
      <button className="primary" disabled={busy}>{busy ? "Вход…" : "Войти"}</button>
    </form>
  );
}

export default function LoginPage() {
  return (
    <Suspense>
      <LoginForm />
    </Suspense>
  );
}
