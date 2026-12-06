"use client"

import { useCallback, useEffect, useRef, useState } from "react"

import type { Reminder } from "@/lib/api"
import { KIND_LABEL } from "@/lib/format"

const SOUND_KEY = "desksense.sound"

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

/** Sound + browser notification when a *new* reminder becomes active. */
export function useReminderAlerts(active: Reminder | null | undefined) {
  const [sound, setSound] = useState(true)
  const [permission, setPermission] = useState<NotificationPermission | "unsupported">(
    "default",
  )
  // undefined = no snapshot yet; null = snapshot without an active reminder
  const lastId = useRef<string | null | undefined>(undefined)

  useEffect(() => {
    setSound(localStorage.getItem(SOUND_KEY) !== "off")
    setPermission("Notification" in window ? Notification.permission : "unsupported")
  }, [])

  const toggleSound = useCallback(() => {
    setSound((s) => {
      localStorage.setItem(SOUND_KEY, s ? "off" : "on")
      return !s
    })
  }, [])

  const requestPermission = useCallback(async () => {
    if (!("Notification" in window)) return
    setPermission(await Notification.requestPermission())
  }, [])

  useEffect(() => {
    if (active === undefined) return // state not loaded yet
    const id = active?.id ?? null
    if (lastId.current === undefined) {
      lastId.current = id // first snapshot: don't alert for a reminder that already existed
      return
    }
    if (id === lastId.current) return
    lastId.current = id
    if (!active) return

    if (sound) beep()
    if (permission === "granted" && document.visibilityState !== "visible") {
      new Notification(`DeskSense: ${KIND_LABEL[active.kind]}`, {
        body: active.reason,
        tag: active.id,
      })
    }
  }, [active, sound, permission])

  return { sound, toggleSound, permission, requestPermission }
}
