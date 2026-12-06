"use client"

import { useEffect, useRef } from "react"
import { toast } from "sonner"

import type { State } from "@/lib/api"
import { ACTION_KIND_LABEL, KIND_LABEL } from "@/lib/format"

type LastAction = State["last_action"]

/** Toast when the camera counts a new action (drink / stretch / exercise). */
export function useActionToasts(action: LastAction | undefined) {
  // undefined = no snapshot yet: don't toast for an action that happened before the page opened
  const lastAt = useRef<string | null | undefined>(undefined)

  useEffect(() => {
    if (action === undefined) return
    const at = action?.at ?? null
    if (lastAt.current === undefined || at === lastAt.current) {
      lastAt.current = at
      return
    }
    lastAt.current = at
    if (!action?.counted) return
    const what = ACTION_KIND_LABEL[action.kind]
    toast.success(
      action.confirmed
        ? `Camera ghi nhận: ${what}. Đã tự xác nhận “${KIND_LABEL[action.confirmed]}”.`
        : `Camera ghi nhận: ${what}.`,
    )
  }, [action])
}
