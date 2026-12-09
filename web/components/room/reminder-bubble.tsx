"use client"

import { Check, Clock, Power, X } from "lucide-react"

import { KIND_ICON } from "@/components/dashboard/reminder-card"
import type { RoomView } from "@/components/room/room-state"
import type { UserResponse } from "@/lib/api"
import { ACTION_LABEL, KIND_LABEL, suggestLabel } from "@/lib/format"

const BUBBLE_ACTIONS: { action: UserResponse; icon: typeof Check }[] = [
  { action: "done", icon: Check },
  { action: "snooze", icon: Clock },
  { action: "dismiss", icon: X },
]

/** Speech bubble over the person; positioned by the scene's BubbleAnchor. */
export function BubbleCard({
  r,
  onRespond,
}: {
  r: NonNullable<RoomView["reminder"]>
  onRespond: (action: UserResponse, useDevice?: boolean) => void
}) {
  const Icon = KIND_ICON[r.kind]
  const urgent = r.priority >= 3
  return (
      <div className="relative w-72 animate-in fade-in zoom-in-95 rounded-2xl border bg-white/95 p-3 text-zinc-900 shadow-2xl backdrop-blur">
        <div className="flex items-start gap-2.5">
          <div
            className={
              "flex size-9 shrink-0 items-center justify-center rounded-xl " +
              (urgent ? "bg-red-500/15 text-red-600" : "bg-amber-500/15 text-amber-600")
            }
          >
            <Icon className="size-5" />
          </div>
          <div className="min-w-0">
            <div className="font-semibold leading-tight">{KIND_LABEL[r.kind]}</div>
            <div className="mt-0.5 text-xs text-zinc-600">{r.reason}</div>
          </div>
        </div>
        {r.suggestion && (
          <button
            onClick={() => onRespond("done", true)}
            className="mt-2.5 flex w-full items-center justify-center gap-1.5 rounded-lg bg-emerald-600 px-2 py-2 text-sm font-medium text-white transition hover:bg-emerald-700"
          >
            <Power className="size-4" />
            {suggestLabel(r.suggestion.actuator)}
          </button>
        )}
        <div className="mt-1.5 grid grid-cols-3 gap-1.5">
          {BUBBLE_ACTIONS.map(({ action, icon: A }) => (
            <button
              key={action}
              onClick={() => onRespond(action)}
              className={
                "flex items-center justify-center gap-1 rounded-lg px-1.5 py-1.5 text-xs font-medium whitespace-nowrap transition " +
                (action === "done" && !r.suggestion
                  ? "bg-zinc-900 text-white hover:bg-zinc-700"
                  : "bg-zinc-100 hover:bg-zinc-200")
              }
            >
              <A className="size-3.5" />
              {ACTION_LABEL[action]}
            </button>
          ))}
        </div>
        <div className="absolute -bottom-1.5 left-1/2 size-3 -translate-x-1/2 rotate-45 border-r border-b bg-white" />
      </div>
  )
}
