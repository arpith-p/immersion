"use client";

import dynamic from "next/dynamic";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import PlanEditor from "@/components/PlanEditor";
import Shell from "@/components/Shell";
import {
  api, ApiError, fetchBlob, type FileRec, type IR, type IRResponse, type InteriorReport, type Job, type Project,
} from "@/lib/api";

const Viewer = dynamic(() => import("@/components/Viewer"), { ssr: false });

type Tab = "setup" | "review" | "model";

function Workspace() {
  const { id } = useParams<{ id: string }>();
  const [project, setProject] = useState<Project | null>(null);
  const [files, setFiles] = useState<FileRec[]>([]);
  const [tab, setTab] = useState<Tab>("setup");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [fileId, setFileId] = useState("");
  const [knownPx, setKnownPx] = useState("");
  const [knownM, setKnownM] = useState("");
  const [job, setJob] = useState<Job | null>(null);
  const poll = useRef<ReturnType<typeof setInterval> | null>(null);

  const [irResp, setIrResp] = useState<IRResponse | null>(null);
  const [draft, setDraft] = useState<IR | null>(null);
  const [dirty, setDirty] = useState(false);
  const [glb, setGlb] = useState<ArrayBuffer | null>(null);
  const [layoutReport, setLayoutReport] = useState<InteriorReport[] | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);

  const fail = (e: unknown) => setError(e instanceof ApiError ? e.message : "Unexpected error");

  const loadFiles = useCallback(async () => {
    const f = await api<FileRec[]>(`/projects/${id}/files`);
    setFiles(f);
    setFileId((cur) => cur || f.find((x) => x.kind === "original")?.id || "");
  }, [id]);

  const loadIR = useCallback(async () => {
    try {
      const r = await api<IRResponse>(`/projects/${id}/ir`);
      setIrResp(r); setDraft(r.ir); setDirty(false);
    } catch (e) {
      if (!(e instanceof ApiError && e.status === 404)) fail(e);
    }
  }, [id]);

  useEffect(() => {
    api<Project>(`/projects/${id}`).then(setProject).catch(fail);
    loadFiles().catch(fail);
    loadIR();
    return () => { if (poll.current) clearInterval(poll.current); };
  }, [id, loadFiles, loadIR]);

  useEffect(() => () => { if (previewUrl) URL.revokeObjectURL(previewUrl); }, [previewUrl]);

  function track(jobId: string, onDone: (j: Job) => void) {
    if (poll.current) clearInterval(poll.current);
    poll.current = setInterval(async () => {
      try {
        const j = await api<Job>(`/projects/${id}/jobs/${jobId}`);
        setJob(j);
        if (j.status === "succeeded" || j.status === "failed") {
          clearInterval(poll.current!);
          onDone(j);
        }
      } catch (e) { clearInterval(poll.current!); fail(e); }
    }, 800);
  }

  async function upload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setError(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const rec = await api<FileRec>(`/projects/${id}/files`, { method: "POST", body: fd });
      await loadFiles();
      setFileId(rec.id);
      setNotice(`Uploaded ${rec.original_filename}`);
    } catch (err) { fail(err); }
    e.target.value = "";
  }

  async function analyze(confirm = false) {
    setError(null); setNotice(null);
    const body: Record<string, unknown> = { file_id: fileId, confirm_overwrite: confirm };
    if (knownPx && knownM) { body.known_pixel_distance = Number(knownPx); body.known_real_meters = Number(knownM); }
    try {
      const j = await api<Job>(`/projects/${id}/analyze`, { method: "POST", body: JSON.stringify(body) });
      setJob(j);
      track(j.id, async (done) => {
        if (done.status === "succeeded") {
          await loadIR(); await loadFiles(); setTab("review");
          const pid = done.result?.preview_file_id as string | undefined;
          if (pid) {
            const buf = await fetchBlob(`/projects/${id}/files/${pid}/download`);
            setPreviewUrl(URL.createObjectURL(new Blob([buf], { type: "image/png" })));
          }
        }
      });
    } catch (err) {
      if (err instanceof ApiError && err.status === 409 &&
          window.confirm(`${err.message}\n\nCreate a new detected version?`)) return analyze(true);
      fail(err);
    }
  }

  async function save() {
    if (!draft) return;
    setError(null);
    try {
      await api(`/projects/${id}/ir`, {
        method: "PUT",
        body: JSON.stringify({ ir: draft, note: "Manual correction", base_version: irResp?.version }),
      });
      await loadIR();
      setNotice("Saved as a new version");
    } catch (err) { fail(err); }
  }

  async function furnish() {
    setError(null); setNotice(null);
    if (dirty) { setError("Save your corrections before suggesting furniture."); return; }
    try {
      const r = await api<{ version: number; placed: number; report: InteriorReport[] }>(
        `/projects/${id}/interior`, { method: "POST", body: JSON.stringify({}) });
      setLayoutReport(r.report);
      await loadIR();
      setNotice(`Suggested ${r.placed} furniture items (version ${r.version}). These are suggestions: move, rotate or remove them below.`);
    } catch (err) { fail(err); }
  }

  async function generate() {
    setError(null);
    if (dirty) { setError("Save your corrections before generating the 3D model."); return; }
    try {
      const j = await api<Job>(`/projects/${id}/generate`, { method: "POST", body: JSON.stringify({}) });
      setJob(j);
      track(j.id, async (done) => {
        if (done.status === "succeeded") {
          setGlb(await fetchBlob(`/projects/${id}/model`)); setTab("model");
        }
      });
    } catch (err) { fail(err); }
  }

  async function openModel() {
    try { setGlb(await fetchBlob(`/projects/${id}/model`)); setTab("model"); } catch (e) { fail(e); }
  }

  const originals = files.filter((f) => f.kind === "original");
  const errors = irResp?.issues.filter((i) => i.level === "error") ?? [];
  const warnings = irResp?.issues.filter((i) => i.level === "warning") ?? [];
  const busy = job?.status === "queued" || job?.status === "running";

  return (
    <div className="space-y-4">
      <div className="flex items-end justify-between">
        <div>
          <h1>{project?.name ?? "Project"}</h1>
          {project?.description && <p className="text-ink-soft">{project.description}</p>}
        </div>
        {irResp && <span className="text-xs text-ink-soft">IR version {irResp.version} · {irResp.source}</span>}
      </div>

      <div className="flex gap-1 border-b border-paper-line">
        {(["setup", "review", "model"] as Tab[]).map((t) => (
          <button key={t} onClick={() => (t === "model" ? openModel() : setTab(t))}
            className={`-mb-px border border-b-0 px-4 py-2 capitalize ${tab === t ? "border-paper-line bg-paper-raised font-medium" : "border-transparent text-ink-soft"}`}>
            {t === "setup" ? "1. Floor plan" : t === "review" ? "2. Review & correct" : "3. Walkthrough"}
          </button>
        ))}
      </div>

      {error && <p role="alert" className="border border-danger bg-paper-raised p-3 text-danger">{error}</p>}
      {notice && <p className="border border-paper-line bg-paper-raised p-3 text-ink-soft">{notice}</p>}
      {job && (
        <p className="text-sm text-ink-soft" aria-live="polite">
          {job.kind === "analyze" ? "Analysis" : "3D generation"}: <strong>{job.status}</strong>
          {job.status === "running" && ` (${job.stage})`}
          {job.status === "failed" && <span className="text-danger"> — failed at “{job.stage}”: {job.error}</span>}
        </p>
      )}

      {tab === "setup" && (
        <div className="grid gap-4 md:grid-cols-2">
          <section className="panel space-y-3 p-4">
            <h2>Upload</h2>
            <p className="text-xs text-ink-soft">
              PNG, JPG or PDF. Supported today: clean, dimensioned, axis-aligned, single-floor residential plans.
            </p>
            <input type="file" accept="image/png,image/jpeg,application/pdf" onChange={upload} aria-label="Upload floor plan" />
            <ul className="divide-y divide-paper-line border border-paper-line text-sm">
              {originals.length === 0 && <li className="p-2 text-ink-soft">No files yet.</li>}
              {originals.map((f) => (
                <li key={f.id} className="flex items-center gap-2 p-2">
                  <input type="radio" name="src" checked={fileId === f.id} onChange={() => setFileId(f.id)} aria-label={f.original_filename} />
                  <span className="flex-1 truncate">{f.original_filename}</span>
                  <span className="text-xs text-ink-faint">{(f.size_bytes / 1024).toFixed(0)} KB</span>
                </li>
              ))}
            </ul>
          </section>
          <section className="panel space-y-3 p-4">
            <h2>Scale calibration</h2>
            <p className="text-xs text-ink-soft">
              Measure one labelled dimension on the original image in pixels and enter its real length. Without it,
              the scale is <strong>assumed</strong> and every measurement is marked unverified.
            </p>
            <div className="grid grid-cols-2 gap-3">
              <div><label className="label" htmlFor="kpx">Known length (pixels)</label>
                <input id="kpx" className="field" type="number" min="1" value={knownPx} onChange={(e) => setKnownPx(e.target.value)} /></div>
              <div><label className="label" htmlFor="km">Real length (metres)</label>
                <input id="km" className="field" type="number" min="0.1" step="0.01" value={knownM} onChange={(e) => setKnownM(e.target.value)} /></div>
            </div>
            <button className="btn btn-primary" disabled={!fileId || busy || (!!knownPx !== !!knownM)} onClick={() => analyze()}>
              {busy ? "Processing…" : "Analyse floor plan"}
            </button>
          </section>
        </div>
      )}

      {tab === "review" && (
        <div className="space-y-3">
          {!draft && <p className="panel p-4 text-ink-soft">Nothing to review yet. Upload and analyse a plan first.</p>}
          {draft && (
            <>
              <div className="flex flex-wrap items-center gap-3">
                <button className="btn btn-primary" disabled={!dirty} onClick={save}>Save corrections</button>
                <button className="btn" disabled={dirty || busy || errors.length > 0} onClick={furnish}>Suggest furniture</button>
                <button className="btn" disabled={dirty || busy || errors.length > 0} onClick={generate}>Generate 3D model</button>
                {dirty && <span className="text-sm text-warn">Unsaved changes</span>}
                <span className="text-sm text-ink-soft">
                  {draft.floors[0].walls.length} walls · {draft.floors[0].rooms.length} rooms · {draft.floors[0].openings.length} openings
                </span>
              </div>
              {(draft.metadata.notes.length > 0 || warnings.length > 0 || errors.length > 0) && (
                <div className="panel space-y-1 p-3 text-sm">
                  {errors.map((i, k) => <p key={`e${k}`} className="text-danger">Error · {i.message}</p>)}
                  {draft.metadata.notes.map((n, k) => <p key={`n${k}`} className="text-warn">Note · {n}</p>)}
                  {warnings.map((i, k) => <p key={`w${k}`} className="text-warn">Review · {i.message} <span className="text-ink-faint">({i.path})</span></p>)}
                </div>
              )}
              {layoutReport && layoutReport.some((r) => r.skipped.length > 0) && (
                <div className="panel space-y-1 p-3 text-sm">
                  <h2>Interior layout notes</h2>
                  {layoutReport.flatMap((r) => r.skipped.map((s, k) => (
                    <p key={`${r.room_id}${k}`} className="text-warn">
                      {r.name} ({r.room_type}) · {s.item === "*" ? "not furnished" : s.item}: {s.reason}
                    </p>
                  )))}
                </div>
              )}
              <PlanEditor ir={draft} onChange={(next) => { setDraft(next); setDirty(true); }} />
              {previewUrl && (
                <details className="panel p-3">
                  <summary className="cursor-pointer text-sm">Preprocessed drawing (detected strokes in blue)</summary>
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={previewUrl} alt="Preprocessed drawing preview" className="mt-3 max-h-[480px]" />
                </details>
              )}
              <p className="text-xs text-ink-faint">
                Wall heights, door and window sizes shown as DEFAULT are assumptions, not measurements from the drawing.
                Room outlines are not recomputed when walls are added or removed.
              </p>
            </>
          )}
        </div>
      )}

      {tab === "model" && (
        <div className="panel h-[640px]">
          {glb ? <Viewer glb={glb} /> : <p className="p-4 text-ink-soft">No model yet. Generate one from the review step.</p>}
        </div>
      )}
    </div>
  );
}

export default function ProjectPage() {
  return <Shell>{() => <Workspace />}</Shell>;
}
