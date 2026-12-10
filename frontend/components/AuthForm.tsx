"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, ApiError, setToken } from "@/lib/api";

export default function AuthForm({ mode }: { mode: "login" | "register" }) {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [org, setOrg] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      if (mode === "register") {
        await api("/auth/register", {
          method: "POST",
          body: JSON.stringify({ email, password, full_name: fullName, organization_name: org || null }),
        });
      }
      const t = await api<{ access_token: string }>("/auth/login", {
        method: "POST", body: JSON.stringify({ email, password }),
      });
      setToken(t.access_token);
      router.push("/dashboard");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-sm flex-col justify-center px-4">
      <h1 className="mb-1">Immersion</h1>
      <p className="mb-6 text-ink-soft">{mode === "login" ? "Sign in to your workspace" : "Create an architect account"}</p>
      <form onSubmit={submit} className="panel space-y-4 p-5" noValidate>
        {mode === "register" && (
          <>
            <div>
              <label className="label" htmlFor="name">Full name</label>
              <input id="name" className="field" value={fullName} onChange={(e) => setFullName(e.target.value)} />
            </div>
            <div>
              <label className="label" htmlFor="org">Studio / organisation (optional)</label>
              <input id="org" className="field" value={org} onChange={(e) => setOrg(e.target.value)} />
            </div>
          </>
        )}
        <div>
          <label className="label" htmlFor="email">Email</label>
          <input id="email" type="email" required autoComplete="email" className="field" value={email} onChange={(e) => setEmail(e.target.value)} />
        </div>
        <div>
          <label className="label" htmlFor="password">Password {mode === "register" && "(8–72 characters)"}</label>
          <input id="password" type="password" required minLength={mode === "register" ? 8 : undefined} maxLength={72}
            autoComplete={mode === "login" ? "current-password" : "new-password"}
            className="field" value={password} onChange={(e) => setPassword(e.target.value)} />
        </div>
        {error && <p role="alert" className="text-sm text-danger">{error}</p>}
        <button className="btn btn-primary w-full" disabled={busy}>
          {busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}
        </button>
      </form>
      <p className="mt-4 text-sm text-ink-soft">
        {mode === "login" ? (
          <>No account? <Link className="text-accent underline" href="/register">Register</Link></>
        ) : (
          <>Already registered? <Link className="text-accent underline" href="/login">Sign in</Link></>
        )}
      </p>
    </main>
  );
}
