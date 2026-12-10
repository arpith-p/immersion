"use client";

import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { PointerLockControls } from "three/examples/jsm/controls/PointerLockControls.js";

const EYE_HEIGHT = 1.6;
const BODY_RADIUS = 0.3;
const WALK_SPEED = 2.2; // m/s
const RUN_SPEED = 4.0;

type Mode = "orbit" | "walk";

export default function Viewer({ glb }: { glb: ArrayBuffer }) {
  const mount = useRef<HTMLDivElement>(null);
  const modeRef = useRef<Mode>("orbit");
  const apiRef = useRef<{ setMode: (m: Mode) => void } | null>(null);
  const [mode, setModeState] = useState<Mode>("orbit");
  const [error, setError] = useState<string | null>(null);
  const [locked, setLocked] = useState(false);

  useEffect(() => {
    const el = mount.current;
    if (!el) return;
    let disposed = false;
    let raf = 0;

    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(el.clientWidth, el.clientHeight);
    el.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0xe9ecef);
    scene.add(new THREE.HemisphereLight(0xffffff, 0x8a8f94, 1.1));
    const sun = new THREE.DirectionalLight(0xffffff, 1.2);
    sun.position.set(6, 12, 4);
    scene.add(sun);

    const camera = new THREE.PerspectiveCamera(70, el.clientWidth / el.clientHeight, 0.05, 500);
    const orbit = new OrbitControls(camera, renderer.domElement);
    const fps = new PointerLockControls(camera, renderer.domElement);
    fps.addEventListener("lock", () => setLocked(true));
    fps.addEventListener("unlock", () => setLocked(false));

    const blockers: THREE.Object3D[] = [];
    const floors: THREE.Object3D[] = [];
    const box = new THREE.Box3();
    const keys = new Set<string>();
    const ray = new THREE.Raycaster();
    let spawn = new THREE.Vector3();

    new GLTFLoader().parse(
      glb, "",
      (gltf) => {
        if (disposed) return;
        scene.add(gltf.scene);
        gltf.scene.traverse((o) => {
          if (["walls", "glass", "furniture", "upholstery", "fixtures"].includes(o.name)) blockers.push(o);
          if (o.name === "floors") floors.push(o);
        });
        box.setFromObject(gltf.scene);
        const c = box.getCenter(new THREE.Vector3());
        const size = box.getSize(new THREE.Vector3());
        const dist = Math.max(size.x, size.z) * 1.1 + 4;
        camera.position.set(c.x + dist * 0.6, size.y + dist * 0.7, c.z + dist * 0.6);
        orbit.target.copy(c);
        orbit.update();
        spawn = pickSpawn(floors, c);
      },
      (err) => setError(`Could not load model: ${(err as { message?: string }).message ?? "invalid GLB"}`),
    );

    function floorHeightAt(x: number, z: number): number | null {
      ray.set(new THREE.Vector3(x, 50, z), new THREE.Vector3(0, -1, 0));
      const hit = ray.intersectObjects(floors, true)[0];
      return hit ? hit.point.y : null;
    }
    function pickSpawn(f: THREE.Object3D[], c: THREE.Vector3): THREE.Vector3 {
      const tries = [c, ...[[1, 0], [-1, 0], [0, 1], [0, -1]].map(([dx, dz]) =>
        new THREE.Vector3(c.x + dx * 2, 0, c.z + dz * 2))];
      for (const p of tries) {
        const h = floorHeightAt(p.x, p.z);
        if (h !== null && f.length) return new THREE.Vector3(p.x, h + EYE_HEIGHT, p.z);
      }
      return new THREE.Vector3(c.x, EYE_HEIGHT, c.z);
    }
    function blocked(from: THREE.Vector3, dir: THREE.Vector3, dist: number): boolean {
      // Probe at knee and chest height so low sills and walls both stop the camera.
      for (const dy of [-1.2, -0.4]) {
        ray.set(new THREE.Vector3(from.x, from.y + dy, from.z), dir);
        ray.far = dist + BODY_RADIUS;
        if (ray.intersectObjects(blockers, true).length) { ray.far = Infinity; return true; }
      }
      ray.far = Infinity;
      return false;
    }

    function setMode(m: Mode) {
      modeRef.current = m;
      setModeState(m);
      orbit.enabled = m === "orbit";
      if (m === "walk") {
        camera.position.copy(spawn);
        camera.rotation.set(0, 0, 0);
        fps.lock();
      } else if (fps.isLocked) {
        fps.unlock();
      }
    }
    apiRef.current = { setMode };

    const onKey = (e: KeyboardEvent, down: boolean) => {
      const k = e.code;
      if (["KeyW", "KeyA", "KeyS", "KeyD", "ShiftLeft", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(k)) {
        if (modeRef.current === "walk") e.preventDefault();
        if (down) keys.add(k); else keys.delete(k);
      }
    };
    const kd = (e: KeyboardEvent) => onKey(e, true);
    const ku = (e: KeyboardEvent) => onKey(e, false);
    window.addEventListener("keydown", kd);
    window.addEventListener("keyup", ku);

    const clock = new THREE.Clock();
    const fwd = new THREE.Vector3();
    const right = new THREE.Vector3();
    const move = new THREE.Vector3();
    const tick = () => {
      raf = requestAnimationFrame(tick);
      const dt = Math.min(clock.getDelta(), 0.1);
      if (modeRef.current === "walk" && fps.isLocked) {
        camera.getWorldDirection(fwd);
        fwd.y = 0; fwd.normalize();
        right.crossVectors(fwd, camera.up).normalize();
        move.set(0, 0, 0);
        if (keys.has("KeyW") || keys.has("ArrowUp")) move.add(fwd);
        if (keys.has("KeyS") || keys.has("ArrowDown")) move.sub(fwd);
        if (keys.has("KeyD") || keys.has("ArrowRight")) move.add(right);
        if (keys.has("KeyA") || keys.has("ArrowLeft")) move.sub(right);
        if (move.lengthSq() > 0) {
          move.normalize();
          const step = (keys.has("ShiftLeft") ? RUN_SPEED : WALK_SPEED) * dt;
          // Axis-separated movement lets the player slide along walls.
          for (const axis of [new THREE.Vector3(move.x, 0, 0), new THREE.Vector3(0, 0, move.z)]) {
            if (axis.lengthSq() === 0) continue;
            const d = axis.clone().normalize();
            if (blocked(camera.position, d, step)) continue;
            const nx = camera.position.x + axis.x * step;
            const nz = camera.position.z + axis.z * step;
            if (floors.length && floorHeightAt(nx, nz) === null) continue; // do not walk off the floor
            camera.position.x = nx;
            camera.position.z = nz;
          }
        }
        const fh = floorHeightAt(camera.position.x, camera.position.z);
        if (fh !== null) camera.position.y += (fh + EYE_HEIGHT - camera.position.y) * Math.min(1, dt * 12);
      } else {
        orbit.update();
      }
      renderer.render(scene, camera);
    };
    tick();

    const onResize = () => {
      camera.aspect = el.clientWidth / el.clientHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(el.clientWidth, el.clientHeight);
    };
    const ro = new ResizeObserver(onResize);
    ro.observe(el);

    return () => {
      disposed = true;
      cancelAnimationFrame(raf);
      ro.disconnect();
      window.removeEventListener("keydown", kd);
      window.removeEventListener("keyup", ku);
      fps.dispose();
      orbit.dispose();
      scene.traverse((o) => {
        if (o instanceof THREE.Mesh) {
          o.geometry.dispose();
          (Array.isArray(o.material) ? o.material : [o.material]).forEach((m) => m.dispose());
        }
      });
      renderer.dispose();
      renderer.domElement.remove();
    };
  }, [glb]);

  return (
    <div className="relative h-full min-h-[420px] w-full">
      <div ref={mount} className="absolute inset-0" />
      <div className="absolute left-3 top-3 flex gap-1">
        <button className={`btn ${mode === "orbit" ? "btn-primary" : ""}`} onClick={() => apiRef.current?.setMode("orbit")}>
          Orbit
        </button>
        <button className={`btn ${mode === "walk" ? "btn-primary" : ""}`} onClick={() => apiRef.current?.setMode("walk")}>
          Walk
        </button>
      </div>
      {mode === "walk" && (
        <div className="pointer-events-none absolute bottom-3 left-3 border border-paper-line bg-paper-raised px-3 py-2 text-xs text-ink-soft">
          {locked
            ? "WASD move · Shift run · mouse look · Esc release"
            : "Click the view to capture the mouse, or press Walk again"}
        </div>
      )}
      {error && (
        <div role="alert" className="absolute inset-x-3 top-14 border border-danger bg-paper-raised p-3 text-sm text-danger">
          {error}
        </div>
      )}
    </div>
  );
}
