"use client"

import {
  Activity,
  AirVent,
  Armchair,
  ArrowLeft,
  CloudFog,
  CloudMoon,
  DoorOpen,
  FlaskConical,
  GlassWater,
  Hourglass,
  Lightbulb,
  type LucideIcon,
  PersonStanding,
  Radio,
  RotateCcw,
  Shuffle,
  Snowflake,
  Sun,
  Thermometer,
  ThermometerSun,
  Users,
  Wand2,
  Wind,
} from "lucide-react"
import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react"
import { toast } from "sonner"

import { BubbleCard } from "@/components/room/reminder-bubble"
import { type Actuator, type RoomView, roomView } from "@/components/room/room-state"
import { Button } from "@/components/ui/button"
import { useHub } from "@/hooks/use-hub"
import { useAutoActionToast } from "@/hooks/use-auto-action-toast"
import { useReminderAlerts } from "@/hooks/use-reminder-alerts"
import {
  api,
  ApiError,
  type DemoScenario,
  type Presence,
  type SensorSource,
  type State,
  type UserResponse,
} from "@/lib/api"
import {
  ACTION_LABEL,
  actuatorLabel,
  CO2_TEXT,
  DEMO_EVENT_LABEL,
  fmtNumber,
  KIND_LABEL,
  type Level,
  LEVEL_DOT,
  LUX_TEXT,
  PM25_TEXT,
} from "@/lib/format"
import { applySuggestion } from "@/lib/reminder-actions"
import { cn } from "@/lib/utils"

// three.js and the models only load on this page.
const RoomScene = lazy(() => import("@/components/room/scene"))
const Loader = lazy(() => import("@/components/room/scene").then((m) => ({ default: m.Loader })))

function Stat({
  icon: Icon,
  label,
  value,
  level,
}: {
  icon: LucideIcon
  label: string
  value: string
  level: Level
}) {
  return (
    <div className="flex items-center gap-2 rounded-full border border-white/60 bg-white/75 py-1.5 pr-3.5 pl-2.5 text-sm shadow-sm backdrop-blur-md">
      <Icon className="size-4 text-zinc-500" />
      <span className="text-zinc-500">{label}</span>
      <span className="flex items-center gap-1.5 font-medium text-zinc-900">
        <span className={cn("size-2 rounded-full", LEVEL_DOT[level])} />
        {value}
      </span>
    </div>
  )
}

function Glass({ className, children }: { className?: string; children: React.ReactNode }) {
  return (
    <div
      className={cn(
        "rounded-2xl border border-white/60 bg-white/75 shadow-lg backdrop-blur-md",
        className,
      )}
    >
      {children}
    </div>
  )
}

const SCENARIOS: { name: string; label: string; icon: LucideIcon }[] = [
  { name: "reset", label: "Bình thường", icon: RotateCcw },
  { name: "stuffy", label: "Phòng bí", icon: Users },
  { name: "smoky", label: "Khói bụi", icon: CloudFog },
  { name: "dark", label: "Trời tối", icon: CloudMoon },
  { name: "hot", label: "Trời nóng", icon: ThermometerSun },
  { name: "sit_long", label: "Ngồi lâu", icon: Hourglass },
  { name: "thirsty", label: "Khát nước", icon: GlassWater },
]

/** Scenarios that live in the hub (timers), not in the virtual sensor. */
const HUB_SCENARIOS = new Set(["sit_long", "thirsty"])

const APPLIANCES: { key: Actuator; label: string; icon: LucideIcon }[] = [
  { key: "window", label: "Cửa sổ", icon: Wind },
  { key: "purifier", label: "Máy lọc", icon: AirVent },
  { key: "lamp", label: "Đèn bàn", icon: Lightbulb },
  { key: "ac", label: "Điều hoà", icon: Snowflake },
]

const PEOPLE: { state: Presence; label: string; icon: LucideIcon }[] = [
  { state: "sitting", label: "Ngồi", icon: Armchair },
  { state: "standing", label: "Đứng", icon: PersonStanding },
  { state: "away", label: "Rời bàn", icon: DoorOpen },
]

function Chip({
  active,
  icon: Icon,
  children,
  onClick,
}: {
  active?: boolean
  icon: LucideIcon
  children: React.ReactNode
  onClick: () => void
}) {
  return (
    <button
      onClick={onClick}
      className={cn(
        "flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium whitespace-nowrap transition",
        active
          ? "border-zinc-900 bg-zinc-900 text-white"
          : "border-zinc-200 bg-white text-zinc-700 hover:bg-zinc-50",
      )}
    >
      <Icon className="size-3.5" />
      {children}
    </button>
  )
}

async function switchSource(source: SensorSource) {
  try {
    await api.setSensorSource(source)
    toast.success(source === "sim" ? "Đã chuyển sang chế độ giả lập" : "Đã chuyển sang cảm biến thật")
  } catch {
    toast.error("Không đổi được nguồn dữ liệu.")
  }
}

function SourceSwitch({ source, hasSim }: { source: SensorSource; hasSim: boolean }) {
  if (source === "sim") {
    return (
      <Glass className="max-w-md space-y-2 px-4 py-3 text-sm text-zinc-600">
        <p>
          Đang ở <b className="text-zinc-900">chế độ giả lập</b> nhưng cảm biến ảo chưa chạy. Bật nó
          trên hub: <code className="rounded bg-zinc-100 px-1 text-xs">make sim-run</code>
        </p>
        <Chip icon={Radio} onClick={() => switchSource("real")}>
          Dùng cảm biến thật
        </Chip>
      </Glass>
    )
  }
  return (
    <Glass className="flex max-w-xl flex-wrap items-center gap-3 px-4 py-3 text-sm text-zinc-600">
      <span className="flex-1">
        Đang hiển thị <b className="text-zinc-900">cảm biến thật</b>.
        {hasSim
          ? " Chuyển sang giả lập để thử các tình huống (phòng bí, khói bụi…)."
          : " Muốn demo, bật cảm biến ảo trên hub: make sim-run."}
      </span>
      <Chip icon={FlaskConical} onClick={() => switchSource("sim")}>
        Chế độ giả lập
      </Chip>
    </Glass>
  )
}

function SimPanel({
  view,
  source,
  hasSim,
  onToggle,
  onScenario,
  demoAuto,
  autoDevices,
}: {
  view: RoomView
  source: SensorSource
  hasSim: boolean
  demoAuto: boolean
  autoDevices: boolean
  onToggle: (a: Actuator) => void
  onScenario: (name: string) => void
}) {
  async function setPresence(state: Presence) {
    try {
      await api.setPresence(state)
    } catch {
      toast.error("Không cập nhật được trạng thái.")
    }
  }

  if (!view.sim) {
    return <SourceSwitch source={source} hasSim={hasSim} />
  }

  return (
    <Glass className="w-full max-w-4xl space-y-2.5 px-4 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="w-20 shrink-0 text-xs font-medium text-zinc-500">Nguồn</span>
        <Chip icon={Radio} onClick={() => switchSource("real")}>
          Cảm biến thật
        </Chip>
        <Chip icon={FlaskConical} active onClick={() => {}}>
          Giả lập · nhắc liên tục
        </Chip>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <span className="w-20 shrink-0 text-xs font-medium text-zinc-500">Tự động</span>
        <Chip icon={Shuffle} active={demoAuto} onClick={() => setMode(api.setDemoAuto, !demoAuto)}>
          Sự kiện ngẫu nhiên {demoAuto ? "· bật" : "· tắt"}
        </Chip>
        <Chip
          icon={Wand2}
          active={autoDevices}
          onClick={() => setMode(api.setAutoDevices, !autoDevices)}
        >
          Tự bật thiết bị {autoDevices ? "· bật" : "· tắt"}
        </Chip>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <span className="w-20 shrink-0 text-xs font-medium text-zinc-500">Tình huống</span>
        {SCENARIOS.map((s) => (
          <Chip key={s.name} icon={s.icon} onClick={() => onScenario(s.name)}>
            {s.label}
          </Chip>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <span className="w-20 shrink-0 text-xs font-medium text-zinc-500">Thiết bị</span>
        {APPLIANCES.map((a) => (
          <Chip
            key={a.key}
            icon={a.icon}
            active={view.actuators[a.key]}
            onClick={() => onToggle(a.key)}
          >
            {a.label} {view.actuators[a.key] ? "· bật" : "· tắt"}
          </Chip>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <span className="w-20 shrink-0 text-xs font-medium text-zinc-500">Người</span>
        {PEOPLE.map((p) => (
          <Chip
            key={p.state}
            icon={p.icon}
            active={view.presence === p.state}
            onClick={() => setPresence(p.state)}
          >
            {p.label}
          </Chip>
        ))}
        <span className="mx-1 h-5 w-px bg-zinc-300" />
        <Chip icon={GlassWater} onClick={() => demoAction("drink")}>
          Uống nước
        </Chip>
        <Chip icon={Activity} onClick={() => demoAction("stretch")}>
          Vươn vai
        </Chip>
      </div>
    </Glass>
  )
}

/** The latest random demo event, for a few seconds after it happens. */
function EventBanner({ event, now }: { event: State["demo_event"]; now: number }) {
  if (!event || now - Date.parse(event.at) > 8000) return null
  return (
    <div
      key={event.at}
      className="animate-in fade-in slide-in-from-bottom-2 flex items-center gap-2 rounded-full bg-zinc-900/85 px-4 py-1.5 text-sm font-medium text-white shadow-lg backdrop-blur"
    >
      <Shuffle className="size-4 text-amber-300" />
      {DEMO_EVENT_LABEL[event.name] ?? event.name}
    </div>
  )
}

async function setMode(set: (on: boolean) => Promise<unknown>, on: boolean) {
  try {
    await set(on)
  } catch {
    toast.error("Không đổi được chế độ.")
  }
}

async function demoAction(scenario: DemoScenario) {
  try {
    await api.demo(scenario)
  } catch {
    toast.error("Không chạy được tình huống này.")
  }
}

function useReducedMotion() {
  const [reduced, setReduced] = useState(false)
  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)")
    setReduced(mq.matches)
    const on = () => setReduced(mq.matches)
    mq.addEventListener("change", on)
    return () => mq.removeEventListener("change", on)
  }, [])
  return reduced
}

export function RoomPage() {
  const { state, connected } = useHub()
  // The speech bubble is this page's in-page alert: no toast on top of it.
  useReminderAlerts(state?.active_reminder, applySuggestion, { inPage: false })
  useAutoActionToast(state?.auto_action)
  const reducedMotion = useReducedMotion()
  const [mounted, setMounted] = useState(false)
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => setMounted(true), [])
  // Re-derive every second so short actions (drink, stretch) end on time.
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [])

  const bubbleRef = useRef<HTMLDivElement>(null)
  const view = useMemo(() => (state ? roomView(state, now) : null), [state, now])

  async function toggle(a: Actuator) {
    if (!view?.sim) return
    try {
      await api.deviceCommand(view.sim.device_id, {
        op: "set",
        args: { [a]: !view.actuators[a] },
      })
    } catch {
      toast.error("Không gửi được lệnh tới cảm biến ảo.")
    }
  }

  async function scenario(name: string) {
    if (!view?.sim) return
    if (HUB_SCENARIOS.has(name)) return demoAction(name as DemoScenario)
    if (name === "reset") void demoAction("reset")
    try {
      await api.deviceCommand(view.sim.device_id, { op: "sim_scenario", args: { name } })
    } catch {
      toast.error("Không gửi được lệnh tới cảm biến ảo.")
    }
  }

  async function respond(action: UserResponse, useDevice = false) {
    const r = view?.reminder
    if (!r) return
    try {
      await api.respond(r.id, action, useDevice)
      toast.success(
        useDevice && r.suggestion
          ? `Đã bật ${actuatorLabel(r.suggestion.actuator).toLowerCase()}`
          : `${KIND_LABEL[r.kind]}: ${ACTION_LABEL[action]}`,
      )
    } catch (err) {
      toast.error(
        err instanceof ApiError && err.status === 409
          ? "Lời nhắc này đã được xử lý ở nơi khác."
          : "Không gửi được phản hồi, thử lại sau.",
      )
    }
  }

  return (
    <main className="relative h-dvh w-full overflow-hidden bg-[#f3f4f6] text-zinc-900">
      <div className="absolute inset-0">
        {mounted && view && (
          <Suspense fallback={null}>
            <RoomScene
              view={view}
              onToggle={view.sim ? toggle : undefined}
              bubbleRef={bubbleRef}
              autoRotate={!reducedMotion}
            />
          </Suspense>
        )}
        {/* Positioned every frame by the scene (BubbleAnchor). */}
        <div
          ref={bubbleRef}
          className="pointer-events-none absolute top-0 left-0 z-20"
          style={{ visibility: "hidden" }}
        >
          {view?.reminder && (
            <div className="pointer-events-auto -translate-x-1/2 -translate-y-full">
              <BubbleCard r={view.reminder} onRespond={respond} />
            </div>
          )}
        </div>
        {mounted && (
          <Suspense fallback={null}>
            <Loader />
          </Suspense>
        )}
      </div>

      {/* top bar */}
      <div className="pointer-events-none absolute inset-x-0 top-0 flex flex-wrap items-start justify-between gap-3 p-4 md:p-6">
        <div className="pointer-events-auto flex items-center gap-3">
          <Button variant="outline" size="sm" asChild className="bg-white/80 backdrop-blur">
            <a href="/">
              <ArrowLeft />
              Dashboard
            </a>
          </Button>
          <div className="rounded-xl bg-white/70 px-3 py-1.5 backdrop-blur-md">
            <h1 className="text-lg leading-tight font-semibold tracking-tight">Phòng của bạn</h1>
            <p className="text-xs text-zinc-600">
              {!connected && state
                ? "Mất kết nối, đang thử lại…"
                : view?.sim
                  ? "Chế độ giả lập · cảm biến ảo"
                  : "Trực tiếp từ cảm biến"}
            </p>
          </div>
        </div>
        {view && (
          <div className="pointer-events-auto flex flex-wrap justify-end gap-2">
            <Stat
              icon={Wind}
              label="Không khí"
              value={`${CO2_TEXT[view.levels.co2]} · ${fmtNumber(view.co2)} ppm`}
              level={view.levels.co2}
            />
            <Stat
              icon={CloudFog}
              label="Bụi"
              value={`${PM25_TEXT[view.levels.pm25]} · ${fmtNumber(view.pm25, 1)}`}
              level={view.levels.pm25}
            />
            <Stat
              icon={Sun}
              label="Ánh sáng"
              value={`${LUX_TEXT[view.levels.lux]} · ${fmtNumber(view.lux)} lux`}
              level={view.levels.lux}
            />
            <Stat
              icon={Thermometer}
              label="Nhiệt độ"
              value={`${view.hot ? "Nóng" : "Dễ chịu"} · ${fmtNumber(view.tempC, 1)}°C`}
              level={view.tempC == null ? "unknown" : view.hot ? "poor" : "good"}
            />
          </div>
        )}
      </div>

      {/* bottom: simulation controls */}
      {view && (
        <div className="pointer-events-none absolute inset-x-0 bottom-0 flex flex-col items-center gap-2 p-4 md:p-6">
          {view.sim && <EventBanner event={state?.demo_event ?? null} now={now} />}
          <div className="pointer-events-auto w-full max-w-4xl">
            <SimPanel
              view={view}
              source={state?.sensor_source ?? "real"}
              hasSim={!!state?.devices.some((d) => d.simulated && d.state === "online")}
              onToggle={toggle}
              onScenario={scenario}
              demoAuto={!!state?.demo_auto}
              autoDevices={!!state?.auto_devices}
            />
          </div>
          <p className="pointer-events-auto text-[11px] text-zinc-500">
            Kéo để xoay · cuộn để phóng to
            {view.sim && " · bấm vào cửa sổ, máy lọc hoặc đèn để bật/tắt"} · Mô hình 3D:{" "}
            <a href="/models/CREDITS.md" className="underline underline-offset-2">
              NVIDIA SimReady (CC BY 4.0)
            </a>
          </p>
        </div>
      )}
    </main>
  )
}
