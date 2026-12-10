import type { IR, Pt, Wall } from "./api";

export const wallLength = (w: Wall) => Math.hypot(w.end.x - w.start.x, w.end.y - w.start.y);

export const snap = (v: number, grid = 0.05) => Math.round(v / grid) * grid;

export function bounds(ir: IR): { minX: number; minY: number; maxX: number; maxY: number } {
  const pts: Pt[] = [];
  for (const f of ir.floors) {
    for (const w of f.walls) pts.push(w.start, w.end);
    for (const r of f.rooms) pts.push(...r.polygon);
  }
  if (!pts.length) return { minX: 0, minY: 0, maxX: 10, maxY: 10 };
  return {
    minX: Math.min(...pts.map((p) => p.x)), maxX: Math.max(...pts.map((p) => p.x)),
    minY: Math.min(...pts.map((p) => p.y)), maxY: Math.max(...pts.map((p) => p.y)),
  };
}

/** Remove a wall and every opening hosted on it (keeps IR referentially valid). */
export function removeWall(ir: IR, wallId: string): IR {
  const next = structuredClone(ir);
  for (const f of next.floors) {
    f.walls = f.walls.filter((w) => w.id !== wallId);
    f.openings = f.openings.filter((o) => o.wall_id !== wallId);
  }
  return next;
}

export function nextId(prefix: string, existing: string[]): string {
  let n = existing.length + 1;
  while (existing.includes(`${prefix}${n}`)) n++;
  return `${prefix}${n}`;
}

export function addWall(ir: IR, a: Pt, b: Pt, thickness: number, height: number): IR {
  const next = structuredClone(ir);
  const f = next.floors[0];
  f.walls.push({
    id: nextId("w", f.walls.map((w) => w.id)),
    start: a, end: b,
    thickness: { value: thickness, provenance: "supplied", confidence: 1 },
    height: { value: height, provenance: "supplied", confidence: 1 },
    is_exterior: null, origin: "manual", confidence: 1,
  });
  return next;
}
