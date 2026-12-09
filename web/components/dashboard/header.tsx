"use client"

import { Bell, Box, Settings, SlidersHorizontal, Volume2 } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { Separator } from "@/components/ui/separator"
import { Switch } from "@/components/ui/switch"
import type { useReminderAlerts } from "@/hooks/use-reminder-alerts"
import { fmtTime, greeting } from "@/lib/format"
import { cn } from "@/lib/utils"

type Alerts = ReturnType<typeof useReminderAlerts>

function SettingRow({
  icon: Icon,
  title,
  description,
  control,
}: {
  icon: typeof Bell
  title: string
  description: string
  control: React.ReactNode
}) {
  return (
    <div className="flex items-start gap-3">
      <Icon className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
      <div className="min-w-0 flex-1">
        <div className="text-sm font-medium">{title}</div>
        <p className="text-xs text-muted-foreground">{description}</p>
      </div>
      {control}
    </div>
  )
}

function SettingsMenu({
  alerts,
  advanced,
  onAdvancedChange,
}: {
  alerts: Alerts
  advanced: boolean
  onAdvancedChange: (on: boolean) => void
}) {
  const notifyControl =
    alerts.permission === "granted" ? (
      <span className="text-xs text-emerald-700 dark:text-emerald-400">Đang bật</span>
    ) : alerts.permission === "denied" ? (
      <span className="text-xs text-muted-foreground">Bị chặn</span>
    ) : (
      <Button size="sm" variant="outline" onClick={alerts.requestPermission}>
        Bật
      </Button>
    )

  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button variant="outline" size="sm">
          <Settings />
          Cài đặt
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-80 space-y-4">
        <SettingRow
          icon={Volume2}
          title="Âm báo"
          description="Phát tiếng “bíp” khi có lời nhắc mới."
          control={<Switch checked={alerts.sound} onCheckedChange={alerts.toggleSound} />}
        />
        {alerts.permission !== "unsupported" && (
          <SettingRow
            icon={Bell}
            title="Thông báo trên máy tính"
            description={
              alerts.permission === "denied"
                ? "Trình duyệt đang chặn. Mở cài đặt trang web để cho phép."
                : "Hiện thông báo kể cả khi bạn đang mở tab khác."
            }
            control={notifyControl}
          />
        )}
        <Separator />
        <SettingRow
          icon={SlidersHorizontal}
          title="Chế độ nâng cao"
          description="Hiện số đo chi tiết, ngưỡng, biểu đồ và tình trạng thiết bị."
          control={<Switch checked={advanced} onCheckedChange={onAdvancedChange} />}
        />
      </PopoverContent>
    </Popover>
  )
}

export function Header({
  connected,
  loaded,
  serverTime,
  alerts,
  advanced,
  onAdvancedChange,
}: {
  connected: boolean
  /** First snapshot received: before that, "not connected" just means "still loading". */
  loaded: boolean
  serverTime?: string
  alerts: Alerts
  advanced: boolean
  onAdvancedChange: (on: boolean) => void
}) {
  const lost = loaded && !connected
  return (
    <header className="flex flex-wrap items-center justify-between gap-3">
      <div>
        <p className="text-sm text-muted-foreground">{greeting()}</p>
        <h1 className="text-2xl font-semibold tracking-tight">DeskSense</h1>
      </div>
      <div className="flex items-center gap-2">
        {/* Only call attention to the connection when something is wrong (or the user asked for detail). */}
        {(lost || (advanced && loaded)) && (
          <div
            className={cn(
              "flex items-center gap-2 rounded-full border px-3 py-1 text-xs",
              lost && "border-amber-500/50 text-amber-700 dark:text-amber-400",
            )}
          >
            <span
              className={cn(
                "size-2 rounded-full",
                connected ? "animate-pulse bg-emerald-500" : "bg-amber-500",
              )}
            />
            {connected ? "Realtime" : "Mất kết nối, đang thử lại…"}
            {connected && serverTime && (
              <span className="text-muted-foreground">· {fmtTime(serverTime)}</span>
            )}
          </div>
        )}
        <Button variant="outline" size="sm" asChild>
          <a href="/room/">
            <Box />
            Phòng 3D
          </a>
        </Button>
        <SettingsMenu alerts={alerts} advanced={advanced} onAdvancedChange={onAdvancedChange} />
      </div>
    </header>
  )
}
