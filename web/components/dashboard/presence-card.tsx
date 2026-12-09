"use client"

import {
  Armchair,
  CircleHelp,
  DoorOpen,
  GlassWater,
  type LucideIcon,
  PersonStanding,
  Timer,
} from "lucide-react"
import { toast } from "sonner"

import { Badge } from "@/components/ui/badge"
import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Separator } from "@/components/ui/separator"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { api, type Presence, type State } from "@/lib/api"
import { fmtMinutes, fmtTime, PRESENCE_LABEL, PRESENCE_SHORT } from "@/lib/format"
import { cn } from "@/lib/utils"

const PRESENCE_ICON: Record<Presence, LucideIcon> = {
  sitting: Armchair,
  standing: PersonStanding,
  away: DoorOpen,
  unknown: CircleHelp,
}

const ORDER: Presence[] = ["sitting", "standing", "away", "unknown"]

function Progress({ value, max }: { value: number; max: number }) {
  const pct = Math.min(100, (value / max) * 100)
  return (
    <div className="h-2 w-full overflow-hidden rounded-full bg-muted" aria-hidden>
      <div
        className={cn("h-full transition-all", pct >= 100 ? "bg-amber-500" : "bg-emerald-500")}
        style={{ width: `${pct}%` }}
      />
    </div>
  )
}

/** One habit (sitting, drinking): a sentence a person can act on, plus a bar. */
function Habit({
  icon: Icon,
  title,
  status,
  next,
  value,
  max,
  detail,
}: {
  icon: LucideIcon
  title: string
  status: string
  next?: string
  value: number
  max: number
  detail?: string
}) {
  const due = value >= max
  return (
    <div className="space-y-2">
      <div className="flex items-start gap-3">
        <Icon className="mt-0.5 size-5 shrink-0 text-muted-foreground" />
        <div className="min-w-0 flex-1">
          <div className="text-sm text-muted-foreground">{title}</div>
          <div className="font-medium">{status}</div>
          {next && (
            <div
              className={cn(
                "text-sm",
                due ? "font-medium text-amber-700 dark:text-amber-400" : "text-muted-foreground",
              )}
            >
              {next}
            </div>
          )}
        </div>
        {detail && <span className="text-xs tabular-nums text-muted-foreground">{detail}</span>}
      </div>
      <Progress value={value} max={max} />
    </div>
  )
}

export function PresenceCard({ state, advanced }: { state: State; advanced: boolean }) {
  const { presence, thresholds: th } = state
  const Icon = PRESENCE_ICON[presence.state]

  const seated = presence.seated_minutes
  const seatLeft = Math.ceil(th.max_seated_minutes - seated)
  const hydrated = presence.minutes_since_hydrate
  const drinkLeft = hydrated == null ? null : Math.ceil(th.hydrate_every_minutes - hydrated)

  async function setPresence(value: string) {
    if (!value) return
    try {
      await api.setPresence(value as Presence)
    } catch {
      toast.error("Không cập nhật được trạng thái.")
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Bạn</CardTitle>
        <CardAction>
          <div className="flex items-center gap-2">
            {advanced && (
              <Badge variant="outline">{presence.source === "manual" ? "Thủ công" : "Camera"}</Badge>
            )}
            <div className="flex items-center gap-1.5 text-sm text-muted-foreground">
              <Icon className="size-4" />
              {PRESENCE_LABEL[presence.state]}
              {advanced && <span>· từ {fmtTime(presence.since)}</span>}
            </div>
          </div>
        </CardAction>
      </CardHeader>
      <CardContent className="space-y-5">
        <Habit
          icon={Timer}
          title="Ngồi liên tục"
          status={
            seated >= 1
              ? fmtMinutes(seated)
              : presence.state === "sitting"
                ? "Vừa ngồi xuống"
                : "Đang không ngồi"
          }
          next={
            presence.state !== "sitting"
              ? undefined
              : seatLeft > 0
                ? `Nên đứng dậy sau ${fmtMinutes(seatLeft)} nữa`
                : "Đã đến lúc đứng dậy đi lại"
          }
          value={seated}
          max={th.max_seated_minutes}
          detail={advanced ? `/ ${th.max_seated_minutes} phút` : undefined}
        />
        <Habit
          icon={GlassWater}
          title="Lần uống nước gần nhất"
          status={hydrated == null ? "Chưa ghi nhận" : `${fmtMinutes(hydrated)} trước`}
          next={
            drinkLeft == null
              ? undefined
              : drinkLeft > 0
                ? `Uống tiếp sau ${fmtMinutes(drinkLeft)} nữa`
                : "Đã đến lúc uống nước"
          }
          value={hydrated ?? 0}
          max={th.hydrate_every_minutes}
          detail={advanced ? `/ ${th.hydrate_every_minutes} phút` : undefined}
        />

        {presence.source === "manual" && (
          <>
            <Separator />
            <div className="space-y-2">
              <p className="text-sm text-muted-foreground">Bạn đang làm gì? Chọn để cập nhật:</p>
              <ToggleGroup
                type="single"
                variant="outline"
                size="sm"
                value={presence.state}
                onValueChange={setPresence}
                className="grid w-full grid-cols-4"
              >
                {ORDER.map((p) => {
                  const ItemIcon = PRESENCE_ICON[p]
                  return (
                    <ToggleGroupItem
                      key={p}
                      value={p}
                      aria-label={PRESENCE_LABEL[p]}
                      className="h-auto flex-col gap-1 px-1 py-2 text-xs"
                    >
                      <ItemIcon />
                      {PRESENCE_SHORT[p]}
                    </ToggleGroupItem>
                  )
                })}
              </ToggleGroup>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  )
}
