"use client"

import { useState } from "react"
import {
  AirVent,
  Cpu,
  FlaskConical,
  Lightbulb,
  type LucideIcon,
  Power,
  Radio,
  Snowflake,
  Wand2,
  Wind,
} from "lucide-react"
import { toast } from "sonner"

import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Switch } from "@/components/ui/switch"
import { api, type Device, type SensorSource } from "@/lib/api"
import { actuatorLabel, fmtTime } from "@/lib/format"
import { cn } from "@/lib/utils"

const ACTUATOR_ICON: Record<string, LucideIcon> = {
  window: Wind,
  purifier: AirVent,
  lamp: Lightbulb,
  ac: Snowflake,
}

const SENSOR_TEXT: Record<string, string> = {
  scd41: "CO₂",
  sht40: "Nhiệt độ · độ ẩm",
  pms5003: "Bụi mịn",
  bh1750: "Ánh sáng",
}

const SOURCES: { value: SensorSource; label: string; icon: LucideIcon }[] = [
  { value: "real", label: "Cảm biến thật", icon: Radio },
  { value: "sim", label: "Giả lập", icon: FlaskConical },
]

function deviceTitle(d: Device) {
  if (d.simulated) return "Phòng giả lập"
  if (Object.keys(d.actuators).length > 0 && Object.keys(d.sensors).length === 0)
    return "Thiết bị điều khiển"
  return "Cảm biến bàn làm việc"
}

/** Real sensors vs. the virtual room: a two-option segmented control. */
function SourcePicker({ source }: { source: SensorSource }) {
  const [busy, setBusy] = useState(false)

  async function pick(value: SensorSource) {
    if (value === source || busy) return
    setBusy(true)
    try {
      await api.setSensorSource(value)
      toast.success(value === "sim" ? "Đã bật chế độ giả lập" : "Đã chuyển về cảm biến thật")
    } catch {
      toast.error("Không đổi được nguồn dữ liệu.")
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      role="radiogroup"
      aria-label="Nguồn dữ liệu"
      className="inline-flex shrink-0 rounded-lg bg-muted p-0.5"
    >
      {SOURCES.map(({ value, label, icon: Icon }) => {
        const active = value === source
        return (
          <button
            key={value}
            role="radio"
            aria-checked={active}
            disabled={busy}
            onClick={() => pick(value)}
            className={cn(
              "flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm font-medium transition-colors",
              active
                ? "bg-background text-foreground shadow-sm"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            <Icon className={cn("size-4", active && value === "sim" && "text-amber-600")} />
            {label}
          </button>
        )
      })}
    </div>
  )
}

/** Connected devices: sensors, plus a switch for every appliance a device can control. */
export function DevicesCard({
  devices,
  envStale,
  advanced,
  source,
  autoDevices,
}: {
  devices: Device[]
  envStale: boolean
  advanced: boolean
  source: SensorSource
  autoDevices: boolean
}) {
  const demo = source === "sim"
  // Optimistic switch positions until the device confirms via its retained status.
  const [pending, setPending] = useState<Record<string, boolean>>({})

  async function toggle(d: Device, actuator: string, on: boolean) {
    const key = `${d.device_id}/${actuator}`
    setPending((p) => ({ ...p, [key]: on }))
    try {
      await api.setActuator(d.device_id, actuator, on)
      toast.success(`${actuatorLabel(actuator)}: ${on ? "bật" : "tắt"}`)
    } catch {
      toast.error(`Không điều khiển được ${actuatorLabel(actuator).toLowerCase()}.`)
    } finally {
      // Let the next SSE snapshot (≈1 s) carry the real state.
      setTimeout(
        () =>
          setPending((p) => {
            const { [key]: _drop, ...rest } = p
            return rest
          }),
        2500,
      )
    }
  }

  // Devices of the current source first.
  const sorted = [...devices].sort(
    (a, b) => Number(a.simulated !== demo) - Number(b.simulated !== demo),
  )

  return (
    <Card>
      <CardHeader className="flex flex-wrap items-start justify-between gap-3 space-y-0">
        <div className="space-y-1.5">
          <CardTitle className="flex items-center gap-2 text-base">
            <Cpu className="size-4" /> Thiết bị kết nối
          </CardTitle>
          <CardDescription>
            {demo
              ? "Đang demo bằng phòng ảo: lời nhắc hiện lại sau vài giây."
              : devices.length === 0
                ? "Chưa có thiết bị nào. Cắm điện cảm biến DeskSense và chờ một chút."
                : "Thiết bị bật/tắt được sẽ được gợi ý khi có lời nhắc phù hợp."}
          </CardDescription>
        </div>
        <SourcePicker source={source} />
      </CardHeader>

      {devices.length > 0 && (
        <CardContent className="space-y-3">
          <AutoDevicesRow on={autoDevices} />
          {sorted.map((d) => {
            const inUse = d.simulated === demo
            const online = d.state === "online"
            const stale = online && inUse && envStale && Object.keys(d.sensors).length > 0
            const actuators = Object.entries(d.actuators)
            const sensors = Object.entries(d.sensors)
            return (
              <div
                key={d.device_id}
                className={cn("space-y-3 rounded-xl border p-3", !inUse && "opacity-60")}
              >
                <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                  <div className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-muted">
                    {d.simulated ? (
                      <FlaskConical className="size-4 text-muted-foreground" />
                    ) : (
                      <Radio className="size-4 text-muted-foreground" />
                    )}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 text-sm font-medium">
                      {deviceTitle(d)}
                      <span
                        className={cn(
                          "flex items-center gap-1.5 text-xs font-normal",
                          online && !stale ? "text-emerald-600" : "text-muted-foreground",
                        )}
                      >
                        <span
                          className={cn(
                            "size-1.5 rounded-full",
                            online && !stale ? "bg-emerald-500" : "bg-muted-foreground/40",
                          )}
                        />
                        {stale ? "Chưa có số đo mới" : online ? "Đang kết nối" : "Mất kết nối"}
                      </span>
                    </div>
                    <div className="truncate text-xs text-muted-foreground">
                      {d.device_id}
                      {!inUse && (demo ? " · không dùng khi giả lập" : " · chỉ dùng khi giả lập")}
                      {advanced && d.fw && ` · fw ${d.fw}`}
                      {advanced && d.rssi != null && ` · RSSI ${d.rssi} dBm`}
                      {advanced && d.last_seen && ` · ${fmtTime(d.last_seen)}`}
                    </div>
                  </div>
                  {sensors.length > 0 && (
                    <div className="flex flex-wrap gap-1">
                      {sensors.map(([name, status]) => (
                        <Badge
                          key={name}
                          variant={status === "ok" ? "secondary" : "destructive"}
                          className="font-normal"
                        >
                          {advanced ? `${name}: ${status}` : (SENSOR_TEXT[name] ?? name)}
                          {!advanced && status !== "ok" && " · lỗi"}
                        </Badge>
                      ))}
                    </div>
                  )}
                </div>

                {actuators.length > 0 && (
                  <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
                    {actuators.map(([name, value]) => {
                      const on = pending[`${d.device_id}/${name}`] ?? value
                      const Icon = ACTUATOR_ICON[name] ?? Power
                      return (
                        <label
                          key={name}
                          className={cn(
                            "flex cursor-pointer items-center gap-3 rounded-lg border px-3 py-2.5 transition-colors",
                            on
                              ? "border-emerald-500/40 bg-emerald-500/10"
                              : "bg-muted/40 hover:bg-muted",
                            !online && "cursor-not-allowed",
                          )}
                        >
                          <Icon
                            className={cn(
                              "size-5 shrink-0",
                              on ? "text-emerald-600" : "text-muted-foreground",
                            )}
                          />
                          <span className="min-w-0 flex-1">
                            <span className="block truncate text-sm font-medium">
                              {actuatorLabel(name)}
                            </span>
                            <span className="block text-xs text-muted-foreground">
                              {on ? "Đang bật" : "Đang tắt"}
                            </span>
                          </span>
                          <Switch
                            checked={on}
                            disabled={!online}
                            onCheckedChange={(v) => toggle(d, name, v)}
                            aria-label={actuatorLabel(name)}
                          />
                        </label>
                      )
                    })}
                  </div>
                )}
              </div>
            )
          })}
        </CardContent>
      )}
    </Card>
  )
}

/** Auto mode: the hub switches the matching appliance on by itself instead of asking. */
function AutoDevicesRow({ on }: { on: boolean }) {
  const [pending, setPending] = useState<boolean | null>(null)
  const checked = pending ?? on

  async function set(v: boolean) {
    setPending(v)
    try {
      await api.setAutoDevices(v)
      toast.success(v ? "Tự bật thiết bị: bật" : "Tự bật thiết bị: tắt, sẽ hỏi trước")
    } catch {
      toast.error("Không đổi được chế độ.")
    } finally {
      setTimeout(() => setPending(null), 1500)
    }
  }

  return (
    <label
      className={cn(
        "flex cursor-pointer items-center gap-3 rounded-xl border px-3 py-2.5 transition-colors",
        checked ? "border-violet-500/40 bg-violet-500/10" : "bg-muted/40 hover:bg-muted",
      )}
    >
      <Wand2 className={cn("size-5 shrink-0", checked ? "text-violet-600" : "text-muted-foreground")} />
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-medium">Tự bật thiết bị</span>
        <span className="block text-xs text-muted-foreground">
          {checked
            ? "Phòng nóng, bí hay nhiều bụi thì tự bật điều hoà, mở cửa, bật máy lọc, không cần hỏi."
            : "Tắt: hỏi bạn trước khi bật thiết bị."}
        </span>
      </span>
      <Switch checked={checked} onCheckedChange={set} aria-label="Tự bật thiết bị" />
    </label>
  )
}
