"use client"

import { Bell, BellOff, Volume2, VolumeX } from "lucide-react"

import { DevicesCard } from "@/components/dashboard/devices-card"
import { EnvCards } from "@/components/dashboard/env-cards"
import { EnvChart } from "@/components/dashboard/env-chart"
import { HistoryCard } from "@/components/dashboard/history-card"
import { PresenceCard } from "@/components/dashboard/presence-card"
import { ReminderCard } from "@/components/dashboard/reminder-card"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { TELEMETRY_WINDOW_MIN, useHub } from "@/hooks/use-hub"
import { useActionToasts } from "@/hooks/use-action-toasts"
import { useReminderAlerts } from "@/hooks/use-reminder-alerts"
import { fmtTime } from "@/lib/format"
import { cn } from "@/lib/utils"

function Header({
  connected,
  serverTime,
  alerts,
}: {
  connected: boolean
  serverTime?: string
  alerts: ReturnType<typeof useReminderAlerts>
}) {
  return (
    <header className="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">DeskSense</h1>
        <p className="text-sm text-muted-foreground">Lời nhắc theo ngữ cảnh cho bàn làm việc</p>
      </div>
      <div className="flex items-center gap-2">
        <div className="flex items-center gap-2 rounded-full border px-3 py-1 text-xs">
          <span
            className={cn(
              "size-2 rounded-full",
              connected ? "animate-pulse bg-emerald-500" : "bg-red-500",
            )}
          />
          {connected ? "Realtime" : "Đang kết nối lại…"}
          {serverTime && <span className="text-muted-foreground">· {fmtTime(serverTime)}</span>}
        </div>
        <Tooltip>
          <TooltipTrigger asChild>
            <Button variant="ghost" size="icon" onClick={alerts.toggleSound} aria-label="Âm báo">
              {alerts.sound ? <Volume2 /> : <VolumeX />}
            </Button>
          </TooltipTrigger>
          <TooltipContent>{alerts.sound ? "Tắt âm báo" : "Bật âm báo"}</TooltipContent>
        </Tooltip>
        {alerts.permission !== "unsupported" && (
          <Tooltip>
            <TooltipTrigger asChild>
              <Button
                variant="ghost"
                size="icon"
                onClick={alerts.requestPermission}
                disabled={alerts.permission !== "default"}
                aria-label="Thông báo trình duyệt"
              >
                {alerts.permission === "granted" ? <Bell /> : <BellOff />}
              </Button>
            </TooltipTrigger>
            <TooltipContent>
              {alerts.permission === "granted"
                ? "Thông báo trình duyệt đang bật"
                : alerts.permission === "denied"
                  ? "Thông báo bị chặn trong cài đặt trình duyệt"
                  : "Bật thông báo khi tab không mở"}
            </TooltipContent>
          </Tooltip>
        )}
      </div>
    </header>
  )
}

export function Dashboard() {
  const { state, telemetry, connected } = useHub()
  const alerts = useReminderAlerts(state?.active_reminder)
  useActionToasts(state ? state.last_action : undefined)

  return (
    <main className="mx-auto max-w-6xl space-y-6 p-4 md:p-8">
      <Header connected={connected} serverTime={state?.server_time} alerts={alerts} />

      {!state ? (
        <div className="grid gap-4 md:grid-cols-3">
          <Skeleton className="h-40 md:col-span-2" />
          <Skeleton className="h-40" />
          <Skeleton className="h-28 md:col-span-3" />
        </div>
      ) : (
        <>
          {state.env.stale && (
            <Alert>
              <AlertTitle>Dữ liệu cảm biến không còn mới</AlertTitle>
              <AlertDescription>
                Chưa nhận số đo trong 5 phút gần đây: các gợi ý về không khí và ánh sáng tạm dừng.
              </AlertDescription>
            </Alert>
          )}

          <div className="grid gap-4 md:grid-cols-3">
            <div className="space-y-4 md:col-span-2">
              <ReminderCard reminder={state.active_reminder} />
              <EnvCards state={state} />
            </div>
            <PresenceCard state={state} />
          </div>

          <div className="grid gap-4 lg:grid-cols-3">
            <div className="lg:col-span-2">
              <EnvChart
                telemetry={telemetry}
                thresholds={state.thresholds}
                windowMinutes={TELEMETRY_WINDOW_MIN}
              />
            </div>
            <DevicesCard devices={state.devices} envStale={state.env.stale} />
          </div>

          <HistoryCard activeId={state.active_reminder?.id ?? null} />
        </>
      )}
    </main>
  )
}
