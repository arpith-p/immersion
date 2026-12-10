"use client";

import { useMemo, useState } from "react";
import type { IR, Pt, Provenance } from "@/lib/api";
import { FURNITURE_LABELS, addWall, bounds, furnitureFootprint, removeWall, snap, wallLength } from "@/lib/geometry";

const PROV_STYLE: Record<Provenance, string> = {
  supplied: "text-accent",
  extracted: "text-ink",
  inferred: "text-warn",
  default: "text-ink-faint",
};

export function ProvenanceTag({ p }: { p: Provenance }) {
  return <span className={`text-[11px] uppercase tracking-wide ${PROV_STYLE[p]}`}>{p}</span>;
}

type Tool = "select" | "wall";

export default function PlanEditor({
  ir, onChange,
}: { ir: IR; onChange: (next: IR) => void }) {
  const floor = ir.floors[0];
  const [selected, setSelected] = useState<{ kind: "wall" | "room" | "opening" | "furniture"; id: string } | null>(null);
  const [tool, setTool] = useState<Tool>("select");
  const [pending, setPending] = useState<Pt | null>(null);

  const b = useMemo(() => bounds(ir), [ir]);
  const pad = 1;
  const vb = { x: b.minX - pad, y: -(b.maxY + pad), w: b.maxX - b.minX + 2 * pad, h: b.maxY - b.minY + 2 * pad };
  const px = vb.w / 800; // metres per screen pixel for stroke sizing

  const toPlan = (e: React.MouseEvent<SVGSVGElement>): Pt => {
    const svg = e.currentTarget;
    const pt = svg.createSVGPoint();
    pt.x = e.clientX; pt.y = e.clientY;
    const p = pt.matrixTransform(svg.getScreenCTM()!.inverse());
    return { x: snap(p.x), y: snap(-p.y) };
  };

  const onCanvasClick = (e: React.MouseEvent<SVGSVGElement>) => {
    if (tool !== "wall") return;
    const p = toPlan(e);
    if (!pending) return setPending(p);
    if (Math.hypot(p.x - pending.x, p.y - pending.y) < 0.2) return setPending(null);
    const t = floor.walls[0]?.thickness.value ?? 0.115;
    const h = floor.walls[0]?.height.value ?? 2.7;
    onChange(addWall(ir, pending, p, t, h));
    setPending(null);
  };

  const wall = selected?.kind === "wall" ? floor.walls.find((w) => w.id === selected.id) : undefined;
  const room = selected?.kind === "room" ? floor.rooms.find((r) => r.id === selected.id) : undefined;
  const piece = selected?.kind === "furniture" ? floor.furniture?.find((x) => x.id === selected.id) : undefined;
  const opening = selected?.kind === "opening" ? floor.openings.find((o) => o.id === selected.id) : undefined;

  const patchFloor = (fn: (f: IR["floors"][number]) => void) => {
    const next = structuredClone(ir);
    fn(next.floors[0]);
    onChange(next);
  };
  const num = (v: string) => (Number.isFinite(parseFloat(v)) ? parseFloat(v) : null);

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_300px]">
      <div className="panel">
        <div className="flex items-center gap-1 border-b border-paper-line p-2">
          <button className={`btn ${tool === "select" ? "btn-primary" : ""}`} onClick={() => { setTool("select"); setPending(null); }}>Select</button>
          <button className={`btn ${tool === "wall" ? "btn-primary" : ""}`} onClick={() => setTool("wall")}>Add wall</button>
          <span className="ml-3 text-xs text-ink-soft">
            {tool === "wall" ? (pending ? "Click the end point" : "Click the start point") : "Click a wall, opening or room"}
          </span>
        </div>
        <svg
          viewBox={`${vb.x} ${vb.y} ${vb.w} ${vb.h}`}
          className="h-[520px] w-full bg-paper-raised"
          onClick={onCanvasClick}
          role="img"
          aria-label="Floor plan editor"
        >
          <g transform="scale(1,-1)">
            {floor.rooms.map((r) => (
              <polygon
                key={r.id}
                points={r.polygon.map((p) => `${p.x},${p.y}`).join(" ")}
                fill={selected?.id === r.id ? "#2f5d6233" : "#2f5d6211"}
                stroke="none"
                onClick={(e) => { if (tool === "select") { e.stopPropagation(); setSelected({ kind: "room", id: r.id }); } }}
                className="cursor-pointer"
              />
            ))}
            {(floor.furniture ?? []).map((f) => (
              <polygon
                key={f.id}
                points={furnitureFootprint(f).map((p) => `${p.x},${p.y}`).join(" ")}
                fill={selected?.id === f.id ? "#2f5d6244" : "#8c959f33"}
                stroke={f.origin === "manual" ? "#1f6feb" : "#57606a"}
                strokeWidth={px * 1.5}
                onClick={(e) => { if (tool === "select") { e.stopPropagation(); setSelected({ kind: "furniture", id: f.id }); } }}
                className="cursor-pointer"
              />
            ))}
            {floor.walls.map((w) => {
              const sel = selected?.id === w.id;
              const low = w.confidence < 0.5;
              return (
                <line
                  key={w.id}
                  x1={w.start.x} y1={w.start.y} x2={w.end.x} y2={w.end.y}
                  stroke={sel ? "#2f5d62" : w.origin === "manual" ? "#1f6feb" : low ? "#9a6700" : "#1f2328"}
                  strokeWidth={Math.max(w.thickness.value, px * 3)}
                  strokeDasharray={low ? `${px * 8} ${px * 5}` : undefined}
                  onClick={(e) => { if (tool === "select") { e.stopPropagation(); setSelected({ kind: "wall", id: w.id }); } }}
                  className="cursor-pointer"
                />
              );
            })}
            {floor.openings.map((o) => {
              const w = floor.walls.find((x) => x.id === o.wall_id);
              if (!w) return null;
              const L = wallLength(w) || 1;
              const ux = (w.end.x - w.start.x) / L, uy = (w.end.y - w.start.y) / L;
              const a = { x: w.start.x + ux * o.offset.value, y: w.start.y + uy * o.offset.value };
              const c = { x: a.x + ux * o.width.value, y: a.y + uy * o.width.value };
              return (
                <line
                  key={o.id}
                  x1={a.x} y1={a.y} x2={c.x} y2={c.y}
                  stroke={o.kind === "door" ? "#b3261e" : "#1f6feb"}
                  strokeWidth={w.thickness.value * 0.6}
                  opacity={selected?.id === o.id ? 1 : 0.75}
                  onClick={(e) => { if (tool === "select") { e.stopPropagation(); setSelected({ kind: "opening", id: o.id }); } }}
                  className="cursor-pointer"
                />
              );
            })}
            {pending && <circle cx={pending.x} cy={pending.y} r={px * 5} fill="#1f6feb" />}
          </g>
          {floor.rooms.map((r) => {
            const cx = r.polygon.reduce((s, p) => s + p.x, 0) / r.polygon.length;
            const cy = r.polygon.reduce((s, p) => s + p.y, 0) / r.polygon.length;
            return (
              <text key={r.id} x={cx} y={-cy} fontSize={px * 13} textAnchor="middle" fill="#57606a" pointerEvents="none">
                {r.name}
              </text>
            );
          })}
        </svg>
        <div className="flex flex-wrap gap-4 border-t border-paper-line p-2 text-xs text-ink-soft">
          <span>— detected</span><span className="text-[#1f6feb]">— manual</span>
          <span className="text-warn">- - low confidence</span>
          <span>▭ furniture</span><span className="text-danger">▬ door</span><span className="text-[#1f6feb]">▬ window</span>
        </div>
      </div>

      <aside className="panel p-3 text-sm">
        {!selected && <p className="text-ink-soft">Select an element to inspect or correct it. Corrections are saved as a new version; earlier versions are kept.</p>}

        {wall && (
          <div className="space-y-3">
            <h2>Wall {wall.id}</h2>
            <p className="text-xs text-ink-soft">
              Length {wallLength(wall).toFixed(2)} m · {wall.origin} · confidence {(wall.confidence * 100).toFixed(0)}%
            </p>
            {(["thickness", "height"] as const).map((key) => (
              <div key={key}>
                <label className="label">
                  {key === "thickness" ? "Thickness (m)" : "Height (m)"} <ProvenanceTag p={wall[key].provenance} />
                </label>
                <input
                  className="field" type="number" step="0.005" min="0.01"
                  value={wall[key].value}
                  onChange={(e) => {
                    const v = num(e.target.value);
                    if (v === null || v <= 0) return;
                    patchFloor((f) => {
                      const w = f.walls.find((x) => x.id === wall.id)!;
                      w[key] = { value: v, provenance: "supplied", confidence: 1 };
                      w.origin = "manual";
                    });
                  }}
                />
              </div>
            ))}
            <button className="btn btn-danger w-full" onClick={() => { onChange(removeWall(ir, wall.id)); setSelected(null); }}>
              Delete wall{floor.openings.some((o) => o.wall_id === wall.id) ? " and its openings" : ""}
            </button>
          </div>
        )}

        {opening && (
          <div className="space-y-3">
            <h2>{opening.kind} {opening.id}</h2>
            <p className="text-xs text-ink-soft">On wall {opening.wall_id} · confidence {(opening.confidence * 100).toFixed(0)}%</p>
            {(["offset", "width", "height", "sill_height"] as const).map((key) => (
              <div key={key}>
                <label className="label">{key.replace("_", " ")} (m) <ProvenanceTag p={opening[key].provenance} /></label>
                <input
                  className="field" type="number" step="0.01" min="0"
                  value={opening[key].value}
                  onChange={(e) => {
                    const v = num(e.target.value);
                    if (v === null || v < 0) return;
                    patchFloor((f) => {
                      const o = f.openings.find((x) => x.id === opening.id)!;
                      o[key] = { value: v, provenance: "supplied", confidence: 1 };
                      o.origin = "manual"; o.confidence = 1;
                    });
                  }}
                />
              </div>
            ))}
            <button className="btn w-full" onClick={() => patchFloor((f) => {
              const o = f.openings.find((x) => x.id === opening.id)!;
              o.kind = o.kind === "door" ? "window" : "door";
              o.sill_height = { value: o.kind === "door" ? 0 : 0.9, provenance: "supplied", confidence: 1 };
              o.origin = "manual";
            })}>
              Change to {opening.kind === "door" ? "window" : "door"}
            </button>
            <button className="btn btn-danger w-full" onClick={() => { patchFloor((f) => { f.openings = f.openings.filter((x) => x.id !== opening.id); }); setSelected(null); }}>
              Delete opening
            </button>
          </div>
        )}

        {piece && (
          <div className="space-y-3">
            <h2>{FURNITURE_LABELS[piece.catalog_id] ?? piece.catalog_id}</h2>
            <p className="text-xs text-ink-soft">
              Suggested placement <ProvenanceTag p={piece.placement_provenance} /> · size from catalog{" "}
              <ProvenanceTag p={piece.width.provenance} />
            </p>
            {(["x", "y"] as const).map((k) => (
              <div key={k}>
                <label className="label">{k.toUpperCase()} position (m)</label>
                <input className="field" type="number" step="0.05" value={Number(piece[k].toFixed(3))}
                  onChange={(e) => {
                    const v = num(e.target.value);
                    if (v === null) return;
                    patchFloor((f) => {
                      const it = f.furniture.find((x) => x.id === piece.id)!;
                      it[k] = v; it.origin = "manual"; it.placement_provenance = "supplied"; it.confidence = 1;
                    });
                  }} />
              </div>
            ))}
            <button className="btn w-full" onClick={() => patchFloor((f) => {
              const it = f.furniture.find((x) => x.id === piece.id)!;
              it.rotation_deg = (it.rotation_deg + 90) % 360;
              it.origin = "manual"; it.placement_provenance = "supplied"; it.confidence = 1;
            })}>Rotate 90°</button>
            <button className="btn btn-danger w-full" onClick={() => { patchFloor((f) => { f.furniture = f.furniture.filter((x) => x.id !== piece.id); }); setSelected(null); }}>
              Remove
            </button>
          </div>
        )}

        {room && (
          <div className="space-y-3">
            <h2>Room {room.id}</h2>
            <p className="text-xs text-ink-soft">{room.origin} · confidence {(room.confidence * 100).toFixed(0)}%</p>
            <div>
              <label className="label">Name <ProvenanceTag p={room.name_provenance} /></label>
              <input className="field" value={room.name} maxLength={80}
                onChange={(e) => patchFloor((f) => {
                  const r = f.rooms.find((x) => x.id === room.id)!;
                  r.name = e.target.value; r.name_provenance = "supplied"; r.origin = "manual";
                })} />
            </div>
            <div>
              <label className="label">Type</label>
              <select className="field" value={room.room_type}
                onChange={(e) => patchFloor((f) => {
                  const r = f.rooms.find((x) => x.id === room.id)!;
                  r.room_type = e.target.value; r.origin = "manual";
                })}>
                {["unknown", "living", "bedroom", "kitchen", "bathroom", "dining", "hallway", "storage", "utility", "balcony", "other"].map((t) => (
                  <option key={t}>{t}</option>
                ))}
              </select>
            </div>
          </div>
        )}
      </aside>
    </div>
  );
}
