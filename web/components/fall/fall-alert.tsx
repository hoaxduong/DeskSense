"use client"

import {
  BellRing,
  CheckCircle2,
  ChevronDown,
  HeartHandshake,
  PhoneCall,
  Siren,
  Wifi,
} from "lucide-react"
import { useEffect, useMemo, useRef, useState } from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import {
  api,
  ApiError,
  type CsiPoint,
  type FallAction,
  type FallAlert,
  type FallStatus,
  type Wifi as WifiState,
} from "@/lib/api"
import { fmtTime } from "@/lib/format"
import { cn } from "@/lib/utils"

const SOUND_KEY = "desksense.sound"

/** Detector thresholds (hub: desksense/fall/detector.py FallConfig), for the chart. */
const PEAK = 5
const STILL = 0.35

export const WIFI_LEVEL_LABEL: Record<string, string> = {
  none: "Không có chuyển động",
  still: "Nằm / ngồi yên",
  light: "Cử động nhẹ",
  active: "Đi lại, vận động",
}

/** Client clock corrected to the hub's, ticking while `active`. */
export function useHubNow(serverTime: string | undefined, active: boolean, everyMs = 500) {
  const offset = useMemo(
    () => (serverTime ? Date.parse(serverTime) - Date.now() : 0),
    [serverTime],
  )
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!active) return
    const id = setInterval(() => setNow(Date.now()), everyMs)
    return () => clearInterval(id)
  }, [active, everyMs])
  return now + offset
}

export const isOpen = (fall: FallAlert | null | undefined): fall is FallAlert =>
  !!fall && fall.status !== "resolved"

/** The relative's phone only matters while relatives are being alerted. */
export const showsPhone = (fall: FallAlert) =>
  fall.status === "alerting" || fall.status === "acknowledged"

async function respond(fall: FallAlert, action: FallAction, by?: string) {
  try {
    await api.respondFall(fall.id, action, by)
    toast.success(
      action === "ok"
        ? "Đã huỷ cảnh báo, rất vui là bạn không sao"
        : action === "acknowledge"
          ? `${by ?? "Người thân"} đã xác nhận đang đến`
          : "Đã kết thúc cảnh báo",
    )
  } catch (err) {
    toast.error(
      err instanceof ApiError && (err.status === 404 || err.status === 409)
        ? "Cảnh báo đã được xử lý ở nơi khác."
        : "Không gửi được, thử lại.",
    )
  }
}

function alarm(times = 3) {
  try {
    const ctx = new AudioContext()
    for (let i = 0; i < times; i++) {
      const t = ctx.currentTime + i * 0.45
      const osc = ctx.createOscillator()
      const gain = ctx.createGain()
      osc.type = "square"
      osc.frequency.setValueAtTime(880, t)
      osc.frequency.setValueAtTime(660, t + 0.18)
      gain.gain.setValueAtTime(0.0001, t)
      gain.gain.exponentialRampToValueAtTime(0.12, t + 0.02)
      gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.36)
      osc.connect(gain).connect(ctx.destination)
      osc.start(t)
      osc.stop(t + 0.4)
    }
    setTimeout(() => void ctx.close(), times * 450 + 500)
  } catch {
    // Autoplay blocked until the user interacts with the page.
  }
}

const NOTIFY_TEXT: Partial<Record<FallStatus, [string, string]>> = {
  checking: [
    "DeskSense: Bạn có ổn không?",
    "Có vẻ bạn vừa bị ngã. Mở DeskSense và bấm “Tôi ổn” nếu không sao, nếu không người thân sẽ được báo.",
  ],
  alerting: ["DeskSense: Đã báo cho người thân", "Không có phản hồi, người thân đã được cảnh báo."],
}

/** Alarm sound and a system notification whenever the alert moves to a new status. */
export function useFallAlerts(fall: FallAlert | null | undefined) {
  const seen = useRef<string | null | undefined>(undefined)
  useEffect(() => {
    const key = fall ? `${fall.id}:${fall.status}` : null
    const first = seen.current === undefined
    if (key === seen.current) return
    seen.current = key
    if (!fall || first || !(fall.status in NOTIFY_TEXT)) return
    if (localStorage.getItem(SOUND_KEY) !== "off") alarm(fall.status === "checking" ? 4 : 2)
    if ("Notification" in window && Notification.permission === "granted") {
      const [title, body] = NOTIFY_TEXT[fall.status]!
      const n = new Notification(title, { body, tag: `fall-${fall.id}`, requireInteraction: true })
      n.onclick = () => {
        window.focus()
        n.close()
      }
    }
  }, [fall])
}

function Countdown({ fall, now }: { fall: FallAlert; now: number }) {
  const total = Date.parse(fall.check_until) - Date.parse(fall.detected_at)
  const left = Math.max(0, Date.parse(fall.check_until) - now)
  const pct = total > 0 ? (left / total) * 100 : 0
  return (
    <div className="space-y-1">
      <div className="flex items-baseline justify-between text-sm">
        <span className="text-red-900/80">Tự động báo người thân sau</span>
        <span className="font-mono text-2xl font-semibold text-red-700 tabular-nums">
          {Math.ceil(left / 1000)}s
        </span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-red-200">
        <div
          className="h-full rounded-full bg-red-600 transition-[width] duration-500 ease-linear"
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  )
}

/** Relatives who got the alert, for the summary once it is over. */
const notified = (fall: FallAlert) =>
  [...new Set(fall.notifications.filter((n) => n.kind === "alert").map((n) => n.to))].join(", ")

const OUTCOME_TEXT: Record<string, string> = {
  ok: "Bạn đã xác nhận không sao.",
  helped: "Người thân đã đến giúp.",
}

/** The person's side: "Bạn có ổn không?" with a countdown, then what the relatives know. */
export function FallAlertCard({
  fall,
  now,
  className,
}: {
  fall: FallAlert
  now: number
  className?: string
}) {
  const [busy, setBusy] = useState(false)
  const act = async (action: FallAction) => {
    setBusy(true)
    await respond(fall, action)
    setBusy(false)
  }

  if (fall.status === "resolved") {
    return (
      <div
        className={cn(
          "flex items-center gap-3 rounded-2xl border border-emerald-500/40 bg-emerald-50 p-4 text-emerald-950 shadow-sm",
          className,
        )}
      >
        <CheckCircle2 className="size-6 shrink-0 text-emerald-600" />
        <div className="text-sm">
          <div className="font-semibold">Cảnh báo ngã đã kết thúc</div>
          <div className="text-emerald-900/80">
            {OUTCOME_TEXT[fall.outcome ?? ""] ?? ""}{" "}
            {notified(fall)
              ? `Đã báo cho ${notified(fall)}. `
              : "Người thân chưa bị làm phiền. "}
            Phát hiện lúc {fmtTime(fall.detected_at)}
            {fall.resolved_at && `, xử lý lúc ${fmtTime(fall.resolved_at)}`}.
          </div>
        </div>
      </div>
    )
  }

  const checking = fall.status === "checking"
  return (
    <div
      role="alert"
      className={cn(
        "space-y-3 rounded-2xl border-2 border-red-500 bg-red-50 p-4 text-red-950 shadow-xl",
        className,
      )}
    >
      <div className="flex items-start gap-3">
        <div
          className={cn(
            "flex size-11 shrink-0 items-center justify-center rounded-xl bg-red-600 text-white",
            checking && "animate-pulse",
          )}
        >
          <Siren className="size-6" />
        </div>
        <div className="min-w-0 space-y-0.5">
          <div className="text-lg leading-tight font-semibold">
            {checking
              ? "Bạn có ổn không?"
              : fall.status === "acknowledged"
                ? `${fall.acknowledged_by ?? "Người thân"} đang đến`
                : "Đã báo cho người thân"}
          </div>
          <p className="text-sm text-red-900/80">
            {checking
              ? "Cảm biến WiFi nhận thấy dấu hiệu ngã: chuyển động mạnh đột ngột rồi nằm yên."
              : fall.status === "acknowledged"
                ? `Đã nhận tin lúc ${fmtTime(fall.acknowledged_at!)}. Cố gắng giữ bình tĩnh, nằm yên nếu đau.`
                : `Gửi lúc ${fmtTime(fall.alerted_at!)} · lần ${fall.rounds}. Đang chờ người thân xác nhận…`}
          </p>
          <p className="text-xs text-red-900/60">
            Phát hiện lúc {fmtTime(fall.detected_at)} · độ tin cậy{" "}
            {Math.round(fall.confidence * 100)}%
          </p>
        </div>
      </div>
      {checking && <Countdown fall={fall} now={now} />}
      <Button
        size="lg"
        disabled={busy}
        onClick={() => act("ok")}
        className={cn(
          "w-full text-base",
          checking
            ? "h-12 bg-emerald-600 text-white hover:bg-emerald-700"
            : "border border-red-300 bg-white text-red-800 hover:bg-red-100",
        )}
      >
        <CheckCircle2 />
        {checking ? "Tôi ổn, không sao" : "Tôi ổn rồi, huỷ cảnh báo"}
      </Button>
    </div>
  )
}

/**
 * The relative's phone (simulated in-app channel), floating in the bottom-right corner:
 * messages from DeskSense and the two answers a relative can give. Switch between contacts
 * to see each one's phone; minimise it to a small button with an unread count.
 */
export function RelativePhone({ fall, contacts }: { fall: FallAlert; contacts: string[] }) {
  const [who, setWho] = useState(contacts[0] ?? "Người thân")
  const [busy, setBusy] = useState(false)
  const [open, setOpen] = useState(true)
  const [seen, setSeen] = useState(0)
  const messages = fall.notifications.filter((n) => n.to === who)
  const unread = Math.max(0, messages.length - seen)
  const listRef = useRef<HTMLDivElement>(null)

  // A new message pops the phone open again (that is what a ringing phone does).
  useEffect(() => {
    if (messages.length > seen) setOpen(true)
  }, [messages.length]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!open) return
    setSeen(messages.length)
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: "smooth" })
  }, [open, messages.length])

  const act = async (action: FallAction) => {
    setBusy(true)
    await respond(fall, action, who)
    setBusy(false)
  }

  const time = new Date().toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" })
  return (
    <div
      className={cn(
        "fixed right-4 bottom-0 z-50 transition-transform duration-500 ease-[cubic-bezier(.2,.9,.3,1.15)] md:right-8",
        "animate-in slide-in-from-bottom-full",
        open ? "-translate-y-5" : "translate-y-[calc(100%-5.5rem)]",
      )}
    >
      {/* the hand-held phone: frame, side buttons, screen */}
      <div className="relative-phone-frame relative h-[min(36rem,calc(100dvh-7rem))] w-[17.5rem] rounded-[3rem] bg-gradient-to-b from-zinc-700 via-zinc-900 to-zinc-800 p-[0.6rem] shadow-[0_30px_80px_-15px_rgba(0,0,0,0.6)] ring-1 ring-zinc-500/60">
        <span className="absolute top-28 -left-[3px] h-7 w-[3px] rounded-l bg-zinc-600" />
        <span className="absolute top-40 -left-[3px] h-12 w-[3px] rounded-l bg-zinc-600" />
        <span className="absolute top-56 -left-[3px] h-12 w-[3px] rounded-l bg-zinc-600" />
        <span className="absolute top-44 -right-[3px] h-16 w-[3px] rounded-r bg-zinc-600" />

        <div className="relative flex h-full flex-col overflow-hidden rounded-[2.45rem] bg-gradient-to-br from-indigo-200 via-rose-100 to-amber-100 text-zinc-900">
          {/* status bar + island; tap to raise/lower */}
          <button
            onClick={() => setOpen((o) => !o)}
            aria-label={open ? "Hạ điện thoại xuống" : "Xem điện thoại người thân"}
            className="relative flex shrink-0 items-center justify-between bg-white/85 px-6 pt-3 pb-1.5 text-[11px] font-semibold backdrop-blur"
          >
            <span>{time}</span>
            <span className="absolute top-2 left-1/2 h-[1.4rem] w-[5.5rem] -translate-x-1/2 rounded-full bg-black" />
            <span className="flex items-center gap-1">
              <Wifi className="size-3" />
              <span className="h-2.5 w-5 rounded-[4px] border border-zinc-900 p-px">
                <span className="block h-full w-3/4 rounded-[2px] bg-zinc-900" />
              </span>
            </span>
          </button>

          {/* chat header */}
          <button
            onClick={() => setOpen((o) => !o)}
            className="flex shrink-0 items-center gap-2 border-b border-zinc-200/70 bg-white/85 px-3 pb-2 text-left backdrop-blur"
          >
            <span className="relative flex size-9 items-center justify-center rounded-full bg-red-600 text-white">
              <BellRing className="size-4" />
              {!open && unread > 0 && (
                <span className="absolute -top-1 -right-1 flex size-4 items-center justify-center rounded-full bg-white text-[10px] font-bold text-red-600 ring-1 ring-red-200">
                  {unread}
                </span>
              )}
            </span>
            <span className="min-w-0 flex-1 leading-tight">
              <span className="block text-sm font-semibold">DeskSense</span>
              <span className="block text-[10px] text-zinc-500">
                {open ? `Điện thoại của ${who} · mô phỏng` : `${unread || messages.length} tin · bấm để xem`}
              </span>
            </span>
            <ChevronDown
              className={cn("size-4 text-zinc-400 transition-transform", !open && "rotate-180")}
            />
          </button>
          {contacts.length > 1 && (
            <div className="flex shrink-0 justify-center gap-1 bg-white/60 py-1.5 text-[10px] backdrop-blur">
              {contacts.map((c) => (
                <button
                  key={c}
                  onClick={() => setWho(c)}
                  className={cn(
                    "rounded-full px-2.5 py-0.5 transition",
                    c === who ? "bg-zinc-900 font-semibold text-white" : "text-zinc-600 hover:bg-white",
                  )}
                >
                  {c}
                </button>
              ))}
            </div>
          )}

          <div ref={listRef} className="min-h-0 flex-1 space-y-2 overflow-y-auto p-3">
            {messages.map((m, i) => (
              <div
                key={i}
                className={cn(
                  "animate-in fade-in slide-in-from-bottom-1 max-w-[92%] rounded-2xl rounded-tl-md px-3 py-2 text-[13px] leading-snug shadow-sm",
                  m.kind === "all_clear"
                    ? "bg-emerald-100"
                    : m.kind === "update"
                      ? "bg-sky-100"
                      : "bg-white ring-1 ring-red-200",
                )}
              >
                {m.text}
                <div className="mt-0.5 text-right text-[10px] text-zinc-400">{fmtTime(m.at)}</div>
              </div>
            ))}
          </div>

          <div className="grid shrink-0 grid-cols-2 gap-2 bg-white/85 px-3 pt-2.5 pb-1 backdrop-blur">
            <Button
              size="sm"
              variant="outline"
              className="rounded-full"
              disabled={busy || fall.status !== "alerting"}
              onClick={() => act("acknowledge")}
            >
              <PhoneCall />
              Đang đến
            </Button>
            <Button
              size="sm"
              disabled={busy}
              onClick={() => act("resolve")}
              className="rounded-full bg-emerald-600 text-white hover:bg-emerald-700"
            >
              <HeartHandshake />
              Đã giúp
            </Button>
          </div>
          <div className="flex shrink-0 justify-center bg-white/85 pt-1.5 pb-2 backdrop-blur">
            <span className="h-1 w-24 rounded-full bg-zinc-900/80" />
          </div>
        </div>
      </div>
    </div>
  )
}

/** WiFi sensing motion over the last seconds, with the detector's thresholds. */
export function CsiChart({
  points,
  wifi,
  now,
  windowS = 30,
  className,
}: {
  points: CsiPoint[]
  wifi: WifiState | null | undefined
  now: number
  windowS?: number
  className?: string
}) {
  const W = 260
  const H = 72
  const max = 10
  const y = (v: number) => H - (Math.min(v, max) / max) * H
  // log-ish scale so typing and breathing stay visible next to a fall peak
  const scale = (v: number) => y((Math.log1p(v * 3) / Math.log1p(max * 3)) * max)
  const start = now - windowS * 1000
  const path = points
    .filter((p) => Date.parse(p.t) >= start)
    .map((p, i) => {
      const x = ((Date.parse(p.t) - start) / (windowS * 1000)) * W
      return `${i ? "L" : "M"}${x.toFixed(1)},${scale(p.motion).toFixed(1)}`
    })
    .join("")
  const ev = wifi?.last_event
  const evRecent = ev && now - Date.parse(ev.at) < 60_000

  return (
    <div className={cn("space-y-1.5", className)}>
      <div className="flex items-center gap-1.5 text-xs font-medium text-zinc-700">
        <Wifi className="size-3.5" />
        WiFi sensing
        <span className="ml-auto font-normal text-zinc-500">
          {wifi?.level ? WIFI_LEVEL_LABEL[wifi.level] : "Không có tín hiệu"}
        </span>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="h-[72px] w-full" preserveAspectRatio="none">
        <line x1={0} x2={W} y1={scale(PEAK)} y2={scale(PEAK)} stroke="#ef4444" strokeDasharray="3 3" strokeWidth={0.8} />
        <line x1={0} x2={W} y1={scale(STILL)} y2={scale(STILL)} stroke="#a1a1aa" strokeDasharray="2 3" strokeWidth={0.8} />
        <path d={path} fill="none" stroke="#0ea5e9" strokeWidth={1.4} strokeLinejoin="round" />
      </svg>
      <div className="flex justify-between text-[10px] text-zinc-400">
        <span>{windowS}s trước</span>
        <span className="text-red-400">ngưỡng va chạm</span>
        <span>bây giờ</span>
      </div>
      {evRecent && (
        <p
          className={cn(
            "rounded-lg px-2 py-1 text-[11px] leading-snug",
            ev.kind === "fall" ? "bg-red-100 text-red-800" : "bg-zinc-100 text-zinc-600",
          )}
        >
          {fmtTime(ev.at)}: {ev.reason}
        </p>
      )}
    </div>
  )
}
