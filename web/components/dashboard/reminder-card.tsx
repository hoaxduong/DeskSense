"use client"

import { useState } from "react"
import {
  AirVent,
  Check,
  CircleCheck,
  Clock,
  Footprints,
  GlassWater,
  Lightbulb,
  type LucideIcon,
  Power,
  Snowflake,
  Wind,
  X,
} from "lucide-react"
import { toast } from "sonner"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { api, ApiError, type Reminder, type ReminderKind, type UserResponse } from "@/lib/api"
import {
  ACTION_LABEL,
  actuatorLabel,
  fmtTime,
  KIND_LABEL,
  suggestLabel,
} from "@/lib/format"
import { cn } from "@/lib/utils"

export const KIND_ICON: Record<ReminderKind, LucideIcon> = {
  move: Footprints,
  hydrate: GlassWater,
  light_on: Lightbulb,
  ventilate: Wind,
  purifier_on: AirVent,
  cool_on: Snowflake,
}

const PRIORITY_LABEL: Record<number, string> = { 1: "Thấp", 2: "Trung bình", 3: "Cao" }

const ACTIONS: { action: UserResponse; icon: LucideIcon; variant: "default" | "outline" | "ghost" }[] =
  [
    { action: "done", icon: Check, variant: "default" },
    { action: "snooze", icon: Clock, variant: "outline" },
    { action: "dismiss", icon: X, variant: "ghost" },
  ]

export function ReminderCard({
  reminder,
  advanced,
  calmTitle,
  calmMessage,
}: {
  reminder: Reminder | null | undefined
  advanced: boolean
  /** Shown when there is nothing to do right now. */
  calmTitle: string
  calmMessage: string
}) {
  const [pending, setPending] = useState<UserResponse | "device" | null>(null)

  if (!reminder) {
    return (
      <Card className="border-emerald-500/30 bg-emerald-500/5">
        <CardHeader>
          <div className="flex items-center gap-4">
            <div className="flex size-12 shrink-0 items-center justify-center rounded-xl bg-emerald-500/10 text-emerald-600">
              <CircleCheck className="size-6" />
            </div>
            <div className="min-w-0 space-y-1">
              <CardTitle className="text-xl">{calmTitle}</CardTitle>
              <CardDescription className="text-base">{calmMessage}</CardDescription>
            </div>
          </div>
        </CardHeader>
      </Card>
    )
  }

  const Icon = KIND_ICON[reminder.kind]

  const suggestion = reminder.suggestion

  async function respond(action: UserResponse, useDevice = false) {
    if (!reminder) return
    setPending(useDevice ? "device" : action)
    try {
      await api.respond(reminder.id, action, useDevice)
      toast.success(
        useDevice && suggestion
          ? `Đã bật ${actuatorLabel(suggestion.actuator).toLowerCase()}`
          : `${KIND_LABEL[reminder.kind]}: ${ACTION_LABEL[action]}`,
      )
    } catch (err) {
      toast.error(
        err instanceof ApiError && err.status === 409
          ? "Lời nhắc này đã được xử lý ở nơi khác."
          : "Không gửi được phản hồi, thử lại sau.",
      )
    } finally {
      setPending(null)
    }
  }

  return (
    <Card
      role="alert"
      className={cn(
        "border-2 shadow-md",
        reminder.priority >= 3 ? "border-red-500/60" : "border-amber-500/60",
      )}
    >
      <CardHeader>
        <div className="flex items-start gap-4">
          <div
            className={cn(
              "flex size-12 shrink-0 items-center justify-center rounded-xl",
              reminder.priority >= 3 ? "bg-red-500/10 text-red-600" : "bg-amber-500/10 text-amber-600",
            )}
          >
            <Icon className="size-6" />
          </div>
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <CardTitle className="text-xl">{KIND_LABEL[reminder.kind]}</CardTitle>
              {advanced && (
                <Badge variant={reminder.priority >= 3 ? "destructive" : "secondary"}>
                  Ưu tiên {PRIORITY_LABEL[reminder.priority]}
                </Badge>
              )}
            </div>
            <CardDescription className="text-base text-foreground/80">
              {reminder.reason}
            </CardDescription>
            <p className="text-xs text-muted-foreground">Nhắc lúc {fmtTime(reminder.created_at)}</p>
          </div>
        </div>
      </CardHeader>
      <CardContent className="space-y-2">
        {suggestion && (
          <Button
            size="lg"
            className="h-auto w-full flex-col gap-0.5 bg-emerald-600 py-2.5 text-white hover:bg-emerald-700"
            disabled={pending !== null}
            onClick={() => respond("done", true)}
          >
            <span className="flex items-center gap-2 text-base">
              <Power />
              {suggestLabel(suggestion.actuator)}
            </span>
            <span className="text-xs font-normal opacity-85">
              Qua thiết bị {suggestion.device_id} đang kết nối
            </span>
          </Button>
        )}
        <div className="grid grid-cols-3 gap-2">
          {ACTIONS.map(({ action, icon: ActionIcon, variant }) => (
            <Button
              key={action}
              size="lg"
              variant={suggestion && variant === "default" ? "outline" : variant}
              disabled={pending !== null}
              onClick={() => respond(action)}
            >
              <ActionIcon />
              {ACTION_LABEL[action]}
            </Button>
          ))}
        </div>
      </CardContent>
    </Card>
  )
}
