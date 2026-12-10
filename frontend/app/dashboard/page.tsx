"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import Shell from "@/components/Shell";
import { api, ApiError, type Project } from "@/lib/api";

function Projects() {
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api<Project[]>("/projects").then(setProjects).catch((e) => setError(e.message));
  }, []);
  useEffect(load, [load]);

  async function create(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await api("/projects", { method: "POST", body: JSON.stringify({ name, description }) });
      setName(""); setDescription(""); load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not create project");
    }
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
      <section>
        <h1 className="mb-3">Projects</h1>
        <div className="panel">
          {projects === null && <p className="p-4 text-ink-soft">Loading…</p>}
          {projects?.length === 0 && <p className="p-4 text-ink-soft">No projects yet. Create one to upload a floor plan.</p>}
          <ul className="divide-y divide-paper-line">
            {projects?.map((p) => (
              <li key={p.id}>
                <Link href={`/projects/${p.id}`} className="flex items-center justify-between px-4 py-3 hover:bg-paper">
                  <span>
                    <span className="font-medium">{p.name}</span>
                    {p.description && <span className="ml-2 text-ink-soft">{p.description}</span>}
                  </span>
                  <span className="text-xs text-ink-faint">{new Date(p.updated_at).toLocaleDateString()}</span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      </section>
      <aside>
        <h2 className="mb-3">New project</h2>
        <form onSubmit={create} className="panel space-y-3 p-4">
          <div>
            <label className="label" htmlFor="pname">Name</label>
            <input id="pname" className="field" required maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div>
            <label className="label" htmlFor="pdesc">Description</label>
            <textarea id="pdesc" className="field" rows={3} maxLength={5000} value={description} onChange={(e) => setDescription(e.target.value)} />
          </div>
          {error && <p role="alert" className="text-sm text-danger">{error}</p>}
          <button className="btn btn-primary w-full">Create project</button>
        </form>
      </aside>
    </div>
  );
}

export default function DashboardPage() {
  return <Shell>{() => <Projects />}</Shell>;
}
