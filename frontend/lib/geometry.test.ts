import assert from "node:assert/strict";
import { test } from "node:test";
import { addWall, furnitureFootprint, removeWall, snap, wallLength } from "./geometry.ts";

const base: any = {
  schema_version: "0.9.0", units: "meters", metadata: { project_name: "", notes: [] },
  scale: { pixels_per_meter: null },
  floors: [{
    id: "f0", level: 0, walls: [], openings: [], rooms: [], staircases: [], dimensions: [],
  }],
};

test("add then remove wall also removes hosted openings", () => {
  let ir = addWall(base, { x: 0, y: 0 }, { x: 3, y: 4 }, 0.2, 2.7);
  assert.equal(wallLength(ir.floors[0].walls[0]), 5);
  assert.equal(ir.floors[0].walls[0].origin, "manual");
  ir.floors[0].openings.push({ id: "o1", wall_id: "w1" } as any);
  ir = removeWall(ir, "w1");
  assert.equal(ir.floors[0].walls.length, 0);
  assert.equal(ir.floors[0].openings.length, 0);
});

test("snap rounds to grid", () => {
  assert.ok(Math.abs(snap(1.23) - 1.25) < 1e-9);
});

test("furniture footprint matches backend convention (front axis = rotation)", () => {
  const fv = (value: number) => ({ value, provenance: "default", confidence: 1 });
  // sofa 2.0 x 0.9 at (5,5) facing +y (90 deg): width runs along x, depth along y
  const pts = furnitureFootprint({
    x: 5, y: 5, rotation_deg: 90, width: fv(2), depth: fv(0.9), height: fv(0.85),
  } as any);
  const xs = pts.map((p) => p.x), ys = pts.map((p) => p.y);
  assert.ok(Math.abs(Math.max(...xs) - Math.min(...xs) - 2) < 1e-9);
  assert.ok(Math.abs(Math.max(...ys) - Math.min(...ys) - 0.9) < 1e-9);
});
