"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, getToken, setToken } from "@/lib/api";

interface Me { email: string; full_name: string }

export default function Shell({ children }: { children: (me: Me) => React.ReactNode }) {
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);

  useEffect(() => {
    if (!getToken()) { router.replace("/login"); return; }
    api<Me>("/auth/me").then(setMe).catch(() => router.replace("/login"));
  }, [router]);

  if (!me) return <div className="p-8 text-ink-soft">Loading…</div>;
  return (
    <div className="min-h-screen">
      <header className="flex items-center justify-between border-b border-paper-line bg-paper-raised px-5 py-2.5">
        <nav className="flex items-center gap-5">
          <Link href="/dashboard" className="font-semibold">ArchVista</Link>
          <Link href="/dashboard" className="text-ink-soft hover:text-ink">Projects</Link>
        </nav>
        <div className="flex items-center gap-3 text-sm text-ink-soft">
          <span>{me.full_name || me.email}</span>
          <button className="btn" onClick={() => { setToken(null); router.push("/login"); }}>Sign out</button>
        </div>
      </header>
      <div className="mx-auto max-w-[1280px] p-5">{children(me)}</div>
    </div>
  );
}
