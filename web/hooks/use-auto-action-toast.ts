"use client"

import { useEffect, useRef } from "react"
import { toast } from "sonner"

import type { AutoAction } from "@/lib/api"
import { actuatorLabel, KIND_LABEL } from "@/lib/format"

const FRESH_MS = 15_000

/** "Đã tự bật điều hoà" when the hub switched an appliance on by itself (auto devices). */
export function useAutoActionToast(action: AutoAction | null | undefined) {
  const seen = useRef<string | null | undefined>(undefined)
  useEffect(() => {
    const at = action?.at ?? null
    const first = seen.current === undefined
    if (at === seen.current) return
    seen.current = at
    if (!action || !at) return
    // On page load only announce something that just happened.
    if (first && Date.now() - Date.parse(at) > FRESH_MS) return
    toast.success(`Đã tự bật ${actuatorLabel(action.actuator).toLowerCase()}`, {
      description: `${KIND_LABEL[action.kind]} · không cần hỏi (chế độ tự bật thiết bị)`,
    })
  }, [action])
}
