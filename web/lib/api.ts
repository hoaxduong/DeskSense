// Typed client for the hub API. Types are generated from the hub's OpenAPI schema:
// run `make api-types` after changing hub/src/desksense/api/schemas.py.
import type { components } from "./api-types"

type Schemas = components["schemas"]
export type State = Schemas["StateOut"]
export type Reminder = Schemas["ReminderOut"]
export type ReminderKind = Reminder["kind"]
export type ReminderStatus = Reminder["status"]
export type TelemetryPoint = Schemas["TelemetryPoint"]
export type Presence = Schemas["PresenceOut"]["state"]
export type UserResponse = Schemas["ResponseIn"]["action"]
export type Device = Schemas["DeviceOut"]
export type Thresholds = Schemas["ThresholdsOut"]
export type Vision = Schemas["VisionOut"]
export type ActionKind = Schemas["ActionOut"]["kind"]
export type VisionControl = Schemas["VisionControlIn"]

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message)
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  })
  if (!res.ok) throw new ApiError(res.status, await res.text())
  return (await res.json()) as T
}

export const api = {
  state: () => request<State>("/api/state"),
  telemetry: (minutes: number) => request<TelemetryPoint[]>(`/api/telemetry?minutes=${minutes}`),
  reminders: (limit = 20) => request<Reminder[]>(`/api/reminders?limit=${limit}`),
  respond: (id: string, action: UserResponse) =>
    request<Reminder>(`/api/reminders/${encodeURIComponent(id)}/response`, {
      method: "POST",
      body: JSON.stringify({ action }),
    }),
  setPresence: (state: Presence) =>
    request<State>("/api/presence", { method: "PUT", body: JSON.stringify({ state }) }),
  vision: () => request<Vision>("/api/vision"),
  controlVision: (body: VisionControl) =>
    request<Vision>("/api/vision", { method: "PATCH", body: JSON.stringify(body) }),
  calibrateVision: () =>
    request<{ seated_shoulder_y: number }>("/api/vision/calibrate", { method: "POST" }),
}

export const EVENTS_URL = "/api/events"
