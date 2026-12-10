export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

const TOKEN_KEY = "immersion.token";
export const getToken = () =>
  typeof window === "undefined" ? null : window.localStorage.getItem(TOKEN_KEY);
export const setToken = (t: string | null) => {
  if (t) window.localStorage.setItem(TOKEN_KEY, t);
  else window.localStorage.removeItem(TOKEN_KEY);
};

export class ApiError extends Error {
  constructor(public status: number, message: string, public details?: unknown) {
    super(message);
  }
}

async function parseError(res: Response): Promise<ApiError> {
  let message = `Request failed (${res.status})`;
  let details: unknown;
  try {
    const body = await res.json();
    message = body?.error?.message ?? body?.detail ?? message;
    details = body?.error?.details;
  } catch {
    /* non-JSON error body */
  }
  return new ApiError(res.status, message, details);
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type"))
    headers.set("Content-Type", "application/json");
  const res = await fetch(`${API_URL}${path}`, { ...init, headers });
  if (res.status === 401 && typeof window !== "undefined" && !path.startsWith("/auth/login")) {
    setToken(null);
    window.location.href = "/login";
  }
  if (!res.ok) throw await parseError(res);
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}

export async function fetchBlob(path: string): Promise<ArrayBuffer> {
  const token = getToken();
  const res = await fetch(`${API_URL}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) throw await parseError(res);
  return res.arrayBuffer();
}

// ---- types mirroring backend/shared IR (subset used by the UI) ----
export type Provenance = "supplied" | "extracted" | "inferred" | "default";
export interface FloatValue { value: number; provenance: Provenance; confidence: number }
export interface Pt { x: number; y: number }
export interface Wall {
  id: string; start: Pt; end: Pt; thickness: FloatValue; height: FloatValue;
  is_exterior: boolean | null; origin: "detected" | "manual"; confidence: number;
}
export interface Opening {
  id: string; wall_id: string; kind: "door" | "window"; offset: FloatValue; width: FloatValue;
  height: FloatValue; sill_height: FloatValue; style: string | null;
  origin: "detected" | "manual"; confidence: number;
}
export interface Room {
  id: string; name: string; name_provenance: Provenance; room_type: string; polygon: Pt[];
  origin: "detected" | "manual"; confidence: number;
}
export interface Furniture {
  id: string; catalog_id: string; room_id: string | null; x: number; y: number;
  rotation_deg: number; width: FloatValue; depth: FloatValue; height: FloatValue;
  placement_provenance: Provenance; origin: "detected" | "manual"; confidence: number;
}
export interface InteriorReport {
  room_id: string; name: string; room_type: string; placed: string[];
  skipped: { item: string; reason: string }[];
}
export interface Floor {
  id: string; level: number; elevation: FloatValue; ceiling_height: FloatValue;
  floor_thickness: FloatValue; walls: Wall[]; openings: Opening[]; rooms: Room[];
  staircases: unknown[]; dimensions: unknown[]; furniture: Furniture[];
}
export interface IR {
  schema_version: string; units: "meters";
  metadata: { project_name: string; notes: string[]; [k: string]: unknown };
  scale: { pixels_per_meter: FloatValue | null };
  floors: Floor[];
}
export interface Project { id: string; name: string; description: string; updated_at: string }
export interface FileRec { id: string; kind: string; original_filename: string; size_bytes: number; created_at: string }
export interface Job {
  id: string; kind: string; status: "queued" | "running" | "succeeded" | "failed";
  stage: string; error: string | null; result: Record<string, unknown> | null;
}
export interface IRResponse {
  version: number; source: "detected" | "manual" | "interior"; ir: IR;
  issues: { level: "error" | "warning"; path: string; message: string }[];
}
