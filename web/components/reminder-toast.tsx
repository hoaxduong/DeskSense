"use client"

import { Power, X } from "lucide-react"
import { toast } from "sonner"

import { KIND_ICON } from "@/components/dashboard/reminder-card"
import type { Reminder } from "@/lib/api"
import { KIND_LABEL, suggestLabel } from "@/lib/format"
import { cn } from "@/lib/utils"

/**
 * In-page alert for a reminder, styled like the reminder card: kind icon, dark title,
 * muted reason and, when a connected appliance can fix it, the green "switch it on" button.
 */
export function showReminderToast(
  r: Reminder,
  {
    note,
    onUseSuggestion,
  }: { note?: string; onUseSuggestion?: (r: Reminder) => void } = {},
) {
  const Icon = KIND_ICON[r.kind]
  const urgent = r.priority >= 3
  const suggestion = onUseSuggestion ? r.suggestion : null

  toast.custom(
    (id) => (
      <div className="flex w-[22rem] max-w-[calc(100vw-2rem)] items-start gap-3 rounded-xl border bg-background p-3 text-foreground shadow-lg">
        <div
          className={cn(
            "flex size-9 shrink-0 items-center justify-center rounded-lg",
            urgent ? "bg-red-500/10 text-red-600" : "bg-amber-500/10 text-amber-600",
          )}
        >
          <Icon className="size-5" />
        </div>
        <div className="min-w-0 flex-1 space-y-2">
          <div>
            <div className="text-sm font-semibold">{KIND_LABEL[r.kind]}</div>
            <div className="text-sm text-muted-foreground">{note ?? r.reason}</div>
          </div>
          {suggestion && (
            <button
              onClick={() => {
                toast.dismiss(id)
                onUseSuggestion?.(r)
              }}
              className="flex items-center gap-1.5 rounded-md bg-emerald-600 px-3 py-1.5 text-sm font-medium text-white transition-colors hover:bg-emerald-700"
            >
              <Power className="size-4" />
              {suggestLabel(suggestion.actuator)}
            </button>
          )}
        </div>
        <button
          onClick={() => toast.dismiss(id)}
          aria-label="Đóng"
          className="-m-1 rounded-md p-1 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
        >
          <X className="size-4" />
        </button>
      </div>
    ),
    { id: `reminder-${r.id}`, duration: 10_000 },
  )
}
