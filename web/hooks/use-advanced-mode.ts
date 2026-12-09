"use client"

import { useCallback, useEffect, useState } from "react"

const KEY = "desksense.advanced"

/** "Advanced mode" shows technical detail (raw numbers, thresholds, chart, devices). Off by default. */
export function useAdvancedMode() {
  const [advanced, setAdvanced] = useState(false)

  useEffect(() => {
    setAdvanced(localStorage.getItem(KEY) === "on")
  }, [])

  const set = useCallback((on: boolean) => {
    localStorage.setItem(KEY, on ? "on" : "off")
    setAdvanced(on)
  }, [])

  return [advanced, set] as const
}
