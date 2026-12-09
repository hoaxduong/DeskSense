import type { Device, Presence, Reminder, State } from "@/lib/api"
import { co2Level, type Level, luxLevel, pm25Level } from "@/lib/format"

export type Actuator = "window" | "purifier" | "lamp" | "ac"

/** Everything the 3D scene needs, derived from one hub snapshot. Plain data: no three.js. */
export type RoomView = {
  presence: Presence
  reminder: Reminder | null
  /** Recent camera/manual action to animate (drink, stretch...), if under a few seconds old. */
  action: "drink" | "stretch" | "exercise" | null
  co2: number | null
  pm25: number | null
  lux: number | null
  tempC: number | null
  levels: { co2: Level; pm25: Level; lux: Level }
  /** 0 = clean, 1 = very dusty (drives particle count). */
  dust: number
  /** 0 = fresh, 1 = very stuffy (drives haze). */
  haze: number
  /** 0 = dark room, 1 = bright (drives light intensity). */
  brightness: number
  /** Appliance states: from the virtual sensor; for a real sensor we only know the readings. */
  actuators: Record<Actuator, boolean>
  sim: Device | null
  stale: boolean
  /** Hot room (≥ the cool_on threshold): the person sweats unless the AC is on. */
  hot: boolean
  /** Past the hydrate interval (the plant wilts, the sticky note complains). */
  thirsty: boolean
  /** On the floor: the scripted fall happened, or a fall alert is open. */
  fallen: boolean
  /**
   * Virtual room's scripted story (fall scenario): the phase and when it began, in this
   * browser's clock. Phases: stand_up, walk (toward the door), falling, fallen.
   */
  story: { phase: string; startMs: number } | null
  /** Bumps on every telemetry message: blinks the sensor LED. */
  measuredAt: string | null
}

const clamp01 = (v: number) => Math.min(1, Math.max(0, v))

/** The virtual room, only while the hub is in demo (sim) mode. */
export function simDevice(state: State): Device | null {
  if (state.sensor_source !== "sim") return null
  return state.devices.find((d) => d.simulated && d.state === "online") ?? null
}

/** Appliance states from the devices of the current source (real plugs or the virtual room). */
function actuatorState(state: State, name: Actuator): boolean {
  const sim = state.sensor_source === "sim"
  return state.devices.some(
    (d) => d.simulated === sim && d.state === "online" && d.actuators[name] === true,
  )
}

const ACTION_WINDOW_MS = 6000

/** `offsetMs`: hub clock minus this browser's clock (from `server_time`). */
export function roomView(state: State, now = Date.now(), offsetMs = 0): RoomView {
  const { env, thresholds: th } = state
  const sim = simDevice(state)
  const story =
    sim?.person && sim.person_at
      ? { phase: sim.person, startMs: Date.parse(sim.person_at) - offsetMs }
      : null
  const alertOpen = !!state.fall && state.fall.status !== "resolved"
  const act = state.last_action
  const recent = act && now - Date.parse(act.at) < ACTION_WINDOW_MS ? act.kind : null

  return {
    presence: state.presence.state,
    reminder: alertOpen || story ? null : state.active_reminder,
    action: recent,
    co2: env.co2_ppm,
    pm25: env.pm25_ugm3,
    lux: env.lux,
    tempC: env.temp_c,
    levels: {
      co2: co2Level(env.co2_ppm, th),
      pm25: pm25Level(env.pm25_ugm3, th),
      lux: luxLevel(env.lux, th),
    },
    dust: env.pm25_ugm3 == null ? 0 : clamp01((env.pm25_ugm3 - 5) / 95),
    haze: env.co2_ppm == null ? 0 : clamp01((env.co2_ppm - 700) / 1300),
    brightness: env.lux == null ? 0.7 : clamp01(env.lux / 700),
    actuators: {
      window: actuatorState(state, "window"),
      purifier: actuatorState(state, "purifier"),
      lamp: actuatorState(state, "lamp"),
      ac: actuatorState(state, "ac"),
    },
    sim,
    stale: env.stale,
    hot: env.temp_c != null && env.temp_c >= th.hot_c,
    thirsty:
      state.presence.minutes_since_hydrate != null &&
      state.presence.minutes_since_hydrate >= th.hydrate_every_minutes,
    fallen: alertOpen || story?.phase === "falling" || story?.phase === "fallen",
    story,
    measuredAt: env.measured_at,
  }
}
