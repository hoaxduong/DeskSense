"use client"

import { useState } from "react"
import {
  AirVent,
  BellRing,
  Check,
  Clock,
  Footprints,
  GlassWater,
  Lightbulb,
  type LucideIcon,
  Wind,
  X,
} from "lucide-react"
import { toast } from "sonner"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { api, ApiError, type Reminder, type ReminderKind, type UserResponse } from "@/lib/api"
import { ACTION_LABEL, fmtTime, KIND_LABEL } from "@/lib/format"
import { cn } from "@/lib/utils"

export const KIND_ICON: Record<ReminderKind, LucideIcon> = {
  move: Footprints,
  hydrate: GlassWater,
  light_on: Lightbulb,
  ventilate: Wind,
  purifier_on: AirVent,
}

const PRIORITY_LABEL: Record<number, string> = { 1: "Thấp", 2: "Trung bình", 3: "Cao" }

const ACTIONS: { action: UserResponse; icon: LucideIcon; variant: "default" | "outline" | "ghost" }[] =
  [
    { action: "done", icon: Check, variant: "default" },
    { action: "snooze", icon: Clock, variant: "outline" },
    { action: "dismiss", icon: X, variant: "ghost" },
  ]

export function ReminderCard({ reminder }: { reminder: Reminder | null | undefined }) {
  const [pending, setPending] = useState<UserResponse | null>(null)

  if (!reminder) {
    return (
      <Card className="border-dashed">
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <BellRing className="size-4 text-muted-foreground" />
            Không có lời nhắc
          </CardTitle>
          <CardDescription>
            Mọi thứ ổn. Lời nhắc sẽ hiện ở đây kèm lý do và ba lựa chọn khi cần.
          </CardDescription>
        </CardHeader>
      </Card>
    )
  }

  const Icon = KIND_ICON[reminder.kind]

  async function respond(action: UserResponse) {
    if (!reminder) return
    setPending(action)
    try {
      await api.respond(reminder.id, action)
      toast.success(`${KIND_LABEL[reminder.kind]}: ${ACTION_LABEL[action]}`)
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
              <Badge variant={reminder.priority >= 3 ? "destructive" : "secondary"}>
                Ưu tiên {PRIORITY_LABEL[reminder.priority]}
              </Badge>
            </div>
            <CardDescription className="text-base text-foreground/80">
              <span className="font-medium text-foreground">Lý do: </span>
              {reminder.reason}
            </CardDescription>
            <p className="text-xs text-muted-foreground">Từ {fmtTime(reminder.created_at)}</p>
          </div>
        </div>
      </CardHeader>
      <CardContent>
        <div className="grid grid-cols-3 gap-2">
          {ACTIONS.map(({ action, icon: ActionIcon, variant }) => (
            <Button
              key={action}
              size="lg"
              variant={variant}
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
