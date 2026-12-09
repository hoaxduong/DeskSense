"use client"

import { BellRing, Camera, ChevronRight, CloudOff } from "lucide-react"

import { DevicesCard } from "@/components/dashboard/devices-card"
import { EnvChart } from "@/components/dashboard/env-chart"
import {
  CsiChart,
  FallAlertCard,
  isOpen,
  RelativePhone,
  showsPhone,
  useFallAlerts,
  useHubNow,
} from "@/components/fall/fall-alert"
import { Header } from "@/components/dashboard/header"
import { HistoryCard } from "@/components/dashboard/history-card"
import { PresenceCard } from "@/components/dashboard/presence-card"
import { ReminderCard } from "@/components/dashboard/reminder-card"
import { WorkspaceCard } from "@/components/dashboard/workspace-card"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import { useActionToasts } from "@/hooks/use-action-toasts"
import { useAdvancedMode } from "@/hooks/use-advanced-mode"
import { TELEMETRY_WINDOW_MIN, useHub } from "@/hooks/use-hub"
import { useAutoActionToast } from "@/hooks/use-auto-action-toast"
import { useReminderAlerts } from "@/hooks/use-reminder-alerts"
import type { State } from "@/lib/api"
import { co2Level, luxLevel, pm25Level } from "@/lib/format"
import { applySuggestion } from "@/lib/reminder-actions"

/** What the hero says when there is no reminder: a one-line read of the room. */
function calmSummary(state: State): { title: string; message: string } {
  const { env, thresholds: th } = state
  if (env.stale) {
    return {
      title: "Không có lời nhắc",
      message: "Lời nhắc về vận động và uống nước vẫn hoạt động bình thường.",
    }
  }
  const notes: string[] = []
  if (co2Level(env.co2_ppm, th) === "fair") notes.push("không khí hơi bí")
  if (pm25Level(env.pm25_ugm3, th) === "fair") notes.push("có chút bụi mịn")
  if (luxLevel(env.lux, th) === "fair") notes.push("ánh sáng hơi yếu")
  if (notes.length === 0) {
    return {
      title: "Mọi thứ đều ổn",
      message: "Cứ tập trung làm việc, DeskSense sẽ nhắc khi bạn cần nghỉ hoặc điều chỉnh.",
    }
  }
  const text = notes.join(", ")
  return {
    title: "Chưa cần làm gì",
    message: `${text.charAt(0).toUpperCase()}${text.slice(1)}, nhưng chưa đến mức cần xử lý.`,
  }
}

function NotifyPrompt({ alerts }: { alerts: ReturnType<typeof useReminderAlerts> }) {
  if (!alerts.showPrompt) return null
  return (
    <Alert>
      <BellRing />
      <AlertTitle>Bật thông báo để không bỏ lỡ lời nhắc</AlertTitle>
      <AlertDescription>
        <p>Khi bạn đang dùng ứng dụng khác, DeskSense sẽ báo bằng thông báo của máy.</p>
        <div className="mt-2 flex gap-2">
          <Button size="sm" onClick={alerts.requestPermission}>
            Bật thông báo
          </Button>
          <Button size="sm" variant="ghost" onClick={alerts.dismissPrompt}>
            Để sau
          </Button>
        </div>
      </AlertDescription>
    </Alert>
  )
}

function SensorNotice({ state }: { state: State }) {
  const noDevice = state.devices.length === 0
  if (!noDevice && !state.env.stale) return null
  return (
    <Alert>
      <CloudOff />
      <AlertTitle>{noDevice ? "Chưa kết nối cảm biến" : "Cảm biến tạm mất kết nối"}</AlertTitle>
      <AlertDescription>
        {noDevice
          ? "Cắm điện cho hộp cảm biến và chờ một lát. Khi kết nối xong, thông tin về không khí và ánh sáng sẽ hiện ở đây."
          : "Chưa nhận được số đo mới trong 5 phút. Kiểm tra hộp cảm biến còn cắm điện và có Wi-Fi. Trong lúc này, lời nhắc về không khí và ánh sáng tạm dừng."}
      </AlertDescription>
    </Alert>
  )
}

function VisionLink() {
  return (
    <Card className="py-0">
      <a href="/vision/" className="block rounded-xl transition-colors hover:bg-muted/50">
        <CardContent className="flex items-center gap-3 py-4">
          <Camera className="size-5 text-muted-foreground" />
          <div className="flex-1">
            <div className="text-sm font-medium">Camera &amp; nhận diện</div>
            <p className="text-xs text-muted-foreground">
              Trạng thái camera, xem debug, hiệu chỉnh tư thế ngồi
            </p>
          </div>
          <ChevronRight className="size-4 text-muted-foreground" />
        </CardContent>
      </a>
    </Card>
  )
}

export function Dashboard() {
  const { state, telemetry, csi, connected } = useHub()
  const alerts = useReminderAlerts(state?.active_reminder, applySuggestion)
  useAutoActionToast(state?.auto_action)
  const [advanced, setAdvanced] = useAdvancedMode()
  useActionToasts(state ? state.last_action : undefined)
  useFallAlerts(state?.fall)
  const fallOpen = isOpen(state?.fall)
  const hubNow = useHubNow(state?.server_time, fallOpen || advanced)

  const calm = state ? calmSummary(state) : null

  return (
    <main className="mx-auto max-w-5xl space-y-6 p-4 md:p-8">
      <Header
        connected={connected}
        loaded={state != null}
        serverTime={state?.server_time}
        alerts={alerts}
        advanced={advanced}
        onAdvancedChange={setAdvanced}
      />

      {!state || !calm ? (
        <div className="grid gap-4 md:grid-cols-2">
          <Skeleton className="h-28 md:col-span-2" />
          <Skeleton className="h-56" />
          <Skeleton className="h-56" />
        </div>
      ) : (
        <>
          {state.fall && <FallAlertCard fall={state.fall} now={hubNow} />}
          {state.fall && showsPhone(state.fall) && (
            <RelativePhone
              key={state.fall.id}
              fall={state.fall}
              contacts={state.fall_contacts}
            />
          )}

          {!fallOpen && (
            <ReminderCard
              reminder={state.active_reminder}
              advanced={advanced}
              calmTitle={calm.title}
              calmMessage={calm.message}
            />
          )}

          <NotifyPrompt alerts={alerts} />
          <SensorNotice state={state} />

          <div className="grid gap-4 md:grid-cols-2">
            <PresenceCard state={state} advanced={advanced} />
            <WorkspaceCard state={state} advanced={advanced} />
          </div>

          <DevicesCard
            devices={state.devices}
            envStale={state.env.stale}
            advanced={advanced}
            source={state.sensor_source}
            autoDevices={state.auto_devices}
          />

          {advanced && (
            <section className="space-y-4">
              <h2 className="pt-2 text-sm font-medium text-muted-foreground">Chi tiết kỹ thuật</h2>
              <EnvChart
                telemetry={telemetry}
                thresholds={state.thresholds}
                windowMinutes={TELEMETRY_WINDOW_MIN}
              />
              {state.wifi && (
                <Card>
                  <CardContent>
                    <CsiChart points={csi} wifi={state.wifi} now={hubNow} />
                  </CardContent>
                </Card>
              )}
              <VisionLink />
            </section>
          )}

          <HistoryCard activeId={state.active_reminder?.id ?? null} advanced={advanced} />
        </>
      )}
    </main>
  )
}
