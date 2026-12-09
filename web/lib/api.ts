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
export type DeviceCommand = Schemas["DeviceCommandIn"]
export type Suggestion = Schemas["Suggestion"]
export type SensorSource = State["sensor_source"]
export type DemoScenario = Schemas["DemoIn"]["scenario"]
export type AutoAction = Schemas["AutoActionOut"]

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
  /** `useSuggestion` (with "done"): also switch on the suggested connected appliance. */
  respond: (id: string, action: UserResponse, useSuggestion = false) =>
    request<Reminder>(`/api/reminders/${encodeURIComponent(id)}/response`, {
      method: "POST",
      body: JSON.stringify({ action, use_suggestion: useSuggestion }),
    }),
  setPresence: (state: Presence) =>
    request<State>("/api/presence", { method: "PUT", body: JSON.stringify({ state }) }),
  vision: () => request<Vision>("/api/vision"),
  controlVision: (body: VisionControl) =>
    request<Vision>("/api/vision", { method: "PATCH", body: JSON.stringify(body) }),
  deviceCommand: (deviceId: string, body: DeviceCommand) =>
    request<Schemas["DeviceCommandOut"]>(`/api/devices/${encodeURIComponent(deviceId)}/cmd`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  setSensorSource: (source: SensorSource) =>
    request<State>("/api/sensor-source", { method: "PUT", body: JSON.stringify({ source }) }),
  /** Demo mode: jump the move/hydrate timers or fake a camera-detected drink/stretch. */
  demo: (scenario: DemoScenario) =>
    request<State>("/api/demo", { method: "POST", body: JSON.stringify({ scenario }) }),
  /** Switch matching appliances on by themselves instead of asking. */
  setAutoDevices: (on: boolean) =>
    request<State>("/api/auto-devices", { method: "PUT", body: JSON.stringify({ on }) }),
  /** Random demo events in the virtual room. */
  setDemoAuto: (on: boolean) =>
    request<State>("/api/demo/auto", { method: "PUT", body: JSON.stringify({ on }) }),
  setActuator: (deviceId: string, actuator: string, on: boolean) =>
    api.deviceCommand(deviceId, { op: "set", args: { [actuator]: on } }),
  calibrateVision: () =>
    request<{ seated_shoulder_y: number }>("/api/vision/calibrate", { method: "POST" }),
}

export const EVENTS_URL = "/api/events"

