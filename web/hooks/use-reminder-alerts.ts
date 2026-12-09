"use client"

import { useCallback, useEffect, useRef, useState } from "react"

import { showReminderToast } from "@/components/reminder-toast"
import type { Reminder } from "@/lib/api"
import { KIND_LABEL, suggestLabel } from "@/lib/format"

const SOUND_KEY = "desksense.sound"
const PROMPT_KEY = "desksense.notify-prompt"
// A reminder that is this fresh when the page opens still deserves an alert.
const FRESH_MS = 60_000

function beep() {
  try {
    const ctx = new AudioContext()
    const osc = ctx.createOscillator()
    const gain = ctx.createGain()
    osc.type = "sine"
    osc.frequency.value = 660
    gain.gain.setValueAtTime(0.0001, ctx.currentTime)
    gain.gain.exponentialRampToValueAtTime(0.15, ctx.currentTime + 0.02)
    gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + 0.6)
    osc.connect(gain).connect(ctx.destination)
    osc.start()
    osc.stop(ctx.currentTime + 0.6)
    osc.onended = () => void ctx.close()
  } catch {
    // Autoplay blocked until the user interacts with the page; ignore.
  }
}

function notify(r: Reminder) {
  const hint = r.suggestion ? `\n→ Mở DeskSense để ${suggestLabel(r.suggestion.actuator).toLowerCase()}` : ""
  const n = new Notification(`DeskSense: ${KIND_LABEL[r.kind]}`, {
    body: r.reason + hint,
    tag: r.id,
    requireInteraction: r.priority >= 3,
  })
  n.onclick = () => {
    window.focus()
    n.close()
  }
}

/**
 * Alerts when a *new* reminder becomes active: a beep, an in-page toast (with the
 * "switch the appliance on" shortcut when one is connected) and, while the user is in
 * another app or tab, a system notification. Also nudges when a connected appliance
 * becomes available for a reminder that is already showing.
 */
export function useReminderAlerts(
  active: Reminder | null | undefined,
  onUseSuggestion?: (r: Reminder) => void,
  { inPage = true }: { inPage?: boolean } = {},
) {
  const [sound, setSound] = useState(true)
  const [permission, setPermission] = useState<NotificationPermission | "unsupported">(
    "default",
  )
  const [promptDismissed, setPromptDismissed] = useState(true)
  // undefined = no snapshot yet; null = snapshot without an active reminder
  const lastId = useRef<string | null | undefined>(undefined)
  const lastSuggestion = useRef<string | null>(null)
  const useSuggestion = useRef(onUseSuggestion)
  useSuggestion.current = onUseSuggestion

  useEffect(() => {
    setSound(localStorage.getItem(SOUND_KEY) !== "off")
    setPermission("Notification" in window ? Notification.permission : "unsupported")
    setPromptDismissed(localStorage.getItem(PROMPT_KEY) === "dismissed")
  }, [])

  const toggleSound = useCallback(() => {
    setSound((s) => {
      localStorage.setItem(SOUND_KEY, s ? "off" : "on")
      return !s
    })
  }, [])

  const requestPermission = useCallback(async () => {
    if (!("Notification" in window)) return
    const p = await Notification.requestPermission()
    setPermission(p)
    if (p === "granted") {
      new Notification("DeskSense", { body: "Đã bật thông báo. Lời nhắc sẽ hiện ở đây." })
    }
  }, [])

  const dismissPrompt = useCallback(() => {
    localStorage.setItem(PROMPT_KEY, "dismissed")
    setPromptDismissed(true)
  }, [])

  useEffect(() => {
    if (active === undefined) return // state not loaded yet
    const id = active?.id ?? null
    const suggestionKey = active?.suggestion
      ? `${active.id}/${active.suggestion.device_id}/${active.suggestion.actuator}`
      : null
    const first = lastId.current === undefined
    const isNew = first
      ? active != null && Date.now() - Date.parse(active.created_at) < FRESH_MS
      : id !== lastId.current
    const newSuggestion =
      !isNew && suggestionKey !== null && suggestionKey !== lastSuggestion.current && !first
    lastId.current = id
    lastSuggestion.current = suggestionKey
    if (!active || !(isNew || newSuggestion)) return

    const onUseSuggestion = useSuggestion.current
    if (newSuggestion) {
      if (!inPage) return
      showReminderToast(active, {
        note: "Thiết bị phù hợp vừa kết nối, có thể xử lý ngay.",
        onUseSuggestion,
      })
      return
    }

    if (sound) beep()
    if (inPage) showReminderToast(active, { onUseSuggestion })
    // Notify unless the user is looking at this page right now.
    const looking = document.visibilityState === "visible" && document.hasFocus()
    if (permission === "granted" && !looking) notify(active)
  }, [active, sound, permission, inPage])

  return {
    sound,
    toggleSound,
    permission,
    requestPermission,
    /** Show the "turn on notifications" nudge. */
    showPrompt: permission === "default" && !promptDismissed,
    dismissPrompt,
  }
}
