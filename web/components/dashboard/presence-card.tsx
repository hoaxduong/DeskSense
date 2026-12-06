"use client"

import { Armchair, CircleHelp, DoorOpen, type LucideIcon, PersonStanding } from "lucide-react"
import { toast } from "sonner"

import { Badge } from "@/components/ui/badge"
import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Separator } from "@/components/ui/separator"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { api, type Presence, type State } from "@/lib/api"
import { fmtMinutes, fmtTime, PRESENCE_LABEL, PRESENCE_SHORT } from "@/lib/format"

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
        className={pct >= 100 ? "h-full bg-amber-500" : "h-full bg-primary"}
        style={{ width: `${pct}%` }}
      />
    </div>
  )
}

export function PresenceCard({ state }: { state: State }) {
  const { presence, thresholds } = state
  const Icon = PRESENCE_ICON[presence.state]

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
        <CardTitle className="text-sm font-medium text-muted-foreground">Trạng thái</CardTitle>
        <CardAction>
          <Badge variant="outline">{presence.source === "manual" ? "Thủ công" : "Camera"}</Badge>
        </CardAction>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex items-center gap-3">
          <Icon className="size-8" />
          <div>
            <div className="text-2xl font-semibold">{PRESENCE_LABEL[presence.state]}</div>
            <div className="text-xs text-muted-foreground">từ {fmtTime(presence.since)}</div>
          </div>
        </div>

        <div className="space-y-1.5">
          <div className="flex justify-between text-sm">
            <span>Ngồi liên tục</span>
            <span className="tabular-nums text-muted-foreground">
              {fmtMinutes(presence.seated_minutes)} / {thresholds.max_seated_minutes} phút
            </span>
          </div>
          <Progress value={presence.seated_minutes} max={thresholds.max_seated_minutes} />
        </div>
        <div className="space-y-1.5">
          <div className="flex justify-between text-sm">
            <span>Từ lần uống nước</span>
            <span className="tabular-nums text-muted-foreground">
              {fmtMinutes(presence.minutes_since_hydrate)} / {thresholds.hydrate_every_minutes} phút
            </span>
          </div>
          <Progress
            value={presence.minutes_since_hydrate ?? 0}
            max={thresholds.hydrate_every_minutes}
          />
        </div>

        {presence.source === "manual" && (
          <>
            <Separator />
            <div className="space-y-2">
              <p className="text-xs text-muted-foreground">
                Chưa có nhận diện camera: chọn trạng thái thủ công.
              </p>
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
                      className="h-auto flex-col gap-1 px-1 py-1.5 text-xs"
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
