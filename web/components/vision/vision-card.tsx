"use client"

import { Bug, Camera, CameraOff, Crosshair, Pause, Play } from "lucide-react"
import { useCallback, useEffect, useState } from "react"
import { toast } from "sonner"

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { api, ApiError, type Vision } from "@/lib/api"
import { ACTION_KIND_LABEL, fmtNumber, fmtTime, PRESENCE_LABEL } from "@/lib/format"
import { cn } from "@/lib/utils"

// Pixels never leave the Pi (ADR 0002): the debug view draws keypoints only.
type Keypoint = { x: number; y: number; score: number }

// COCO-17 skeleton
const EDGES: [number, number][] = [
  [0, 1], [0, 2], [1, 3], [2, 4], [5, 6], [5, 7], [7, 9], [6, 8], [8, 10],
  [5, 11], [6, 12], [11, 12], [11, 13], [13, 15], [12, 14], [14, 16],
]
const W = 640
const H = 480
const MIN_SCORE = 0.3

const STATUS: Record<string, { label: string; className: string }> = {
  running: { label: "Đang chạy", className: "bg-emerald-600 text-white" },
  starting: { label: "Đang khởi động", className: "" },
  paused: { label: "Tạm dừng", className: "" },
  error: { label: "Lỗi", className: "bg-red-600 text-white" },
  stopped: { label: "Đã dừng", className: "" },
  disabled: { label: "Chưa bật", className: "" },
}

function useVision() {
  const [vision, setVision] = useState<Vision | null>(null)
  const fast = vision?.debug != null
  const load = useCallback(() => {
    api
      .vision()
      .then(setVision)
      .catch(() => {})
  }, [])
  useEffect(() => {
    load()
    const id = setInterval(load, fast ? 1000 : 5000)
    return () => clearInterval(id)
  }, [load, fast])
  return { vision, setVision }
}

function Skeleton2D({ keypoints, vision }: { keypoints: Keypoint[] | null; vision: Vision }) {
  const seatedY = (vision.seated_shoulder_y ?? 0) * H
  const ls = keypoints?.[5]
  const rs = keypoints?.[6]
  const shouldersOk = ls && rs && ls.score >= MIN_SCORE && rs.score >= MIN_SCORE
  // Standing threshold: calibrated shoulder width if set, else how wide they look right now.
  const liveScale = shouldersOk ? Math.max(Math.hypot(ls.x - rs.x, ls.y - rs.y), 0.05) : null
  const scale = vision.seated_scale ?? liveScale
  const standY = scale != null ? seatedY - (vision.standing_rise ?? 1) * scale * H : null
  const p = (k: Keypoint) => ({ x: k.x * W, y: k.y * H })

  // Live frame from the Pi's RAM (debug only, never cached); the skeleton is drawn on top.
  const frameUrl = vision.updated_at
    ? `/api/vision/frame.jpg?t=${encodeURIComponent(vision.updated_at)}`
    : null
  return (
    <div className="relative aspect-[4/3] w-full overflow-hidden rounded-md border bg-zinc-950">
      {frameUrl && (
        <img
          src={frameUrl}
          alt="Ảnh camera trực tiếp"
          className="absolute inset-0 size-full object-fill"
          onError={(e) => {
            e.currentTarget.style.visibility = "hidden"
          }}
          onLoad={(e) => {
            e.currentTarget.style.visibility = "visible"
          }}
        />
      )}
    <svg
      viewBox={`0 0 ${W} ${H}`}
      className="absolute inset-0 size-full"
      role="img"
      aria-label="Khung xương nhận diện"
    >
      {[1, 2, 3].map((i) => (
        <line key={`v${i}`} x1={(W / 4) * i} y1={0} x2={(W / 4) * i} y2={H} stroke="#27272a" />
      ))}
      {[1, 2, 3].map((i) => (
        <line key={`h${i}`} x1={0} y1={(H / 4) * i} x2={W} y2={(H / 4) * i} stroke="#27272a" />
      ))}
      <line x1={0} y1={seatedY} x2={W} y2={seatedY} stroke="#38bdf8" strokeDasharray="8 6" />
      <text x={8} y={seatedY - 6} fill="#38bdf8" fontSize={16}>
        vai lúc ngồi (đã hiệu chỉnh)
      </text>
      {standY != null && (
        <>
          <line x1={0} y1={standY} x2={W} y2={standY} stroke="#f59e0b" strokeDasharray="8 6" />
          <text x={8} y={standY - 6} fill="#f59e0b" fontSize={16}>
            vai cao hơn mức này ⇒ đứng
          </text>
        </>
      )}
      {keypoints &&
        EDGES.map(([a, b]) => {
          const ka = keypoints[a]
          const kb = keypoints[b]
          const ok = ka.score >= MIN_SCORE && kb.score >= MIN_SCORE
          const pa = p(ka)
          const pb = p(kb)
          // Low-confidence bones are still drawn (dashed, dim) so you can see what the model guesses.
          return (
            <line
              key={`${a}-${b}`}
              x1={pa.x}
              y1={pa.y}
              x2={pb.x}
              y2={pb.y}
              stroke={ok ? "#a3e635" : "#71717a"}
              strokeWidth={ok ? 4 : 2}
              strokeDasharray={ok ? undefined : "4 6"}
              strokeLinecap="round"
            />
          )
        })}
      {keypoints?.map((k, i) => {
        const { x, y } = p(k)
        const ok = k.score >= MIN_SCORE
        return (
          <g key={i}>
            <circle cx={x} cy={y} r={ok ? 7 : 5} fill={ok ? "#a3e635" : "#a1a1aa"} />
            <text x={x + 9} y={y + 5} fill={ok ? "#d9f99d" : "#a1a1aa"} fontSize={13}>
              {k.score.toFixed(2)}
            </text>
          </g>
        )
      })}
      <text x={W - 8} y={H - 10} fill="#e4e4e7" fontSize={14} textAnchor="end">
        Ảnh trực tiếp · chỉ trong RAM, không lưu
      </text>
      {vision.debug?.detections.map((d, i) => {
        const [x0, y0, x1, y1] = d.box
        return (
          <g key={`det${i}`}>
            <rect
              x={x0 * W}
              y={y0 * H}
              width={(x1 - x0) * W}
              height={(y1 - y0) * H}
              fill="none"
              stroke={d.label === "hand" ? "#f472b6" : "#38bdf8"}
              strokeWidth={3}
            />
            <text
              x={x0 * W + 4}
              y={y0 * H - 6}
              fill={d.label === "hand" ? "#f472b6" : "#38bdf8"}
              fontSize={16}
            >
              {`${d.label} ${d.score.toFixed(2)}`}
            </text>
          </g>
        )
      })}
      {!keypoints && (
        <text x={W / 2} y={H / 2} fill="#a1a1aa" fontSize={20} textAnchor="middle">
          Không có pose
        </text>
      )}
    </svg>
    </div>
  )
}

function Cue({ on, children }: { on: boolean | undefined; children: React.ReactNode }) {
  return (
    <Badge
      variant="outline"
      className={cn(on ? "border-emerald-600 bg-emerald-600 text-white" : "text-muted-foreground")}
    >
      {children}
    </Badge>
  )
}

function ActionsPanel({ vision }: { vision: Vision }) {
  const a = vision.actions
  if (!a) return null
  const c = a.cues
  return (
    <div className="space-y-2 pt-4">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-sm font-medium">Hành động</h3>
        {a.burst && <Badge variant="secondary">Đang lấy mẫu nhanh</Badge>}
      </div>
      <div className="flex flex-wrap gap-1.5">
        <Cue on={c?.palm_at_mouth}>Bàn tay ở miệng</Cue>
        <Cue on={c?.face_hidden}>Mặt bị che</Cue>
        <Cue on={c?.hand_at_mouth}>Cổ tay ở miệng</Cue>
        <Cue on={c?.container_at_mouth}>Cốc/chai ở miệng</Cue>
        <Cue on={c?.arms_up}>Giơ tay qua đầu</Cue>
        <Cue on={c?.motion != null && c.motion >= 0.25}>
          Chuyển động {c?.motion != null ? fmtNumber(c.motion, 2) : "—"}
        </Cue>
      </div>
      {(!a.object_model || !a.hand_model) && (
        <p className="text-xs text-amber-600">
          Thiếu model {!a.hand_model && "bàn tay"} {!a.object_model && "cốc/chai"}: chạy{" "}
          <code>make vision-model</code> rồi deploy lại.
        </p>
      )}
      {a.recent.length === 0 ? (
        <p className="text-xs text-muted-foreground">Chưa ghi nhận hành động nào.</p>
      ) : (
        <ul className="space-y-1 text-sm">
          {a.recent.slice(0, 8).map((e) => (
            <li key={`${e.kind}-${e.at}`} className="flex justify-between gap-3">
              <span>
                {fmtTime(e.at)} · {ACTION_KIND_LABEL[e.kind]}
                <span className="text-muted-foreground"> · {e.reason}</span>
              </span>
              <span className="tabular-nums text-muted-foreground">
                {fmtNumber(e.confidence * 100)}%
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-3 text-sm">
      <span className="text-muted-foreground">{label}</span>
      <span className="text-right tabular-nums">{children}</span>
    </div>
  )
}

export function VisionCard() {
  const { vision, setVision } = useVision()
  const [busy, setBusy] = useState(false)

  if (!vision) return null
  const status = STATUS[vision.status] ?? { label: vision.status, className: "" }
  const obs = vision.observation
  const debugOn = vision.debug != null

  async function run(fn: () => Promise<void>) {
    setBusy(true)
    try {
      await fn()
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Không thực hiện được.")
    } finally {
      setBusy(false)
    }
  }
  const control = (body: Parameters<typeof api.controlVision>[0]) =>
    run(async () => setVision(await api.controlVision(body)))
  const calibrate = () =>
    run(async () => {
      const { seated_shoulder_y } = await api.calibrateVision()
      toast.success(`Đã hiệu chỉnh: vai lúc ngồi ở ${(seated_shoulder_y * 100).toFixed(0)}% chiều cao khung.`)
      setVision(await api.vision())
    })

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          {vision.paused || !vision.enabled ? (
            <CameraOff className="size-4" />
          ) : (
            <Camera className="size-4" />
          )}
          Camera &amp; nhận diện
          <Badge variant="outline" className={cn("ml-1", status.className)}>
            {status.label}
          </Badge>
        </CardTitle>
        {vision.enabled && (
          <CardAction className="flex gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={busy}
              onClick={() => control({ paused: !vision.paused })}
            >
              {vision.paused ? <Play /> : <Pause />}
              {vision.paused ? "Bật camera" : "Tạm dừng camera"}
            </Button>
            <Button
              variant={debugOn ? "destructive" : "outline"}
              size="sm"
              disabled={busy || vision.paused}
              onClick={() => control({ debug: !debugOn })}
            >
              <Bug />
              {debugOn ? "Tắt debug" : "Debug"}
            </Button>
          </CardAction>
        )}
      </CardHeader>
      <CardContent className="space-y-4">
        {vision.error && (
          <Alert variant="destructive">
            <AlertTitle>Lỗi camera/vision</AlertTitle>
            <AlertDescription>{vision.error}</AlertDescription>
          </Alert>
        )}
        {!vision.enabled && !vision.error && (
          <p className="text-sm text-muted-foreground">
            Vision chưa bật trên hub (<code>DESKSENSE_VISION_ENABLED=true</code>).
          </p>
        )}

        {vision.enabled && (
          <div className={cn("grid gap-6", debugOn && "lg:grid-cols-2")}>
            <div className="space-y-2">
              <Row label="Khung hình gần nhất">
                {obs ? (
                  <>
                    {PRESENCE_LABEL[obs.presence]} · {fmtNumber(obs.confidence * 100)}%
                  </>
                ) : (
                  "—"
                )}
              </Row>
              <Row label="Lý do">{obs?.reason ?? "—"}</Row>
              <Row label="Sau bộ lọc (gửi hub)">
                {vision.filtered ? PRESENCE_LABEL[vision.filtered] : "—"}
              </Row>
              <Row label="Đang chờ xác nhận">
                {vision.candidate && vision.candidate_since
                  ? `${PRESENCE_LABEL[vision.candidate]} từ ${fmtTime(vision.candidate_since)}`
                  : "—"}
              </Row>
              <Row label="Độ sáng (TB / độ lệch)">
                {fmtNumber(vision.brightness_mean)} / {fmtNumber(vision.brightness_std)}
              </Row>
              <Row label="FPS thực / mục tiêu">
                {fmtNumber(vision.fps_actual, 2)} / {fmtNumber(vision.fps_target, 1)}
              </Row>
              <Row label="Chụp / suy luận">
                {fmtNumber(vision.capture_ms, 1)} ms / {fmtNumber(vision.inference_ms, 1)} ms
              </Row>
              <Row label="Nhiệt độ CPU Pi">
                {vision.cpu_temp_c != null ? `${fmtNumber(vision.cpu_temp_c, 1)} °C` : "—"}
              </Row>
              <Row label="Vai lúc ngồi (hiệu chỉnh)">
                {vision.seated_shoulder_y != null
                  ? `${fmtNumber(vision.seated_shoulder_y * 100)}% chiều cao`
                  : "—"}
              </Row>
              <Row label="Cập nhật">{vision.updated_at ? fmtTime(vision.updated_at) : "—"}</Row>
              <ActionsPanel vision={vision} />
            </div>

            {debugOn && vision.debug && (
              <div className="space-y-3">
                <Skeleton2D keypoints={vision.debug.keypoints ?? null} vision={vision} />
                <p className="text-xs text-muted-foreground">
                  Xanh: điểm khớp tin cậy ≥ {MIN_SCORE}. Xám, nét đứt: model đoán nhưng không chắc.
                  Khi có người ngồi rõ trong khung, mặt và vai thường đạt trên 0,6.
                </p>
                <div className="flex items-center justify-between gap-3 text-xs text-muted-foreground">
                  <span>Điểm pose: {fmtNumber(vision.debug.pose_score, 2)}</span>
                  <Button variant="outline" size="sm" disabled={busy} onClick={calibrate}>
                    <Crosshair />
                    Hiệu chỉnh: tôi đang ngồi bình thường
                  </Button>
                </div>
              </div>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  )
}
