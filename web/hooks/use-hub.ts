"use client"

import { useEffect, useState } from "react"

import { api, type CsiPoint, EVENTS_URL, type State, type TelemetryPoint } from "@/lib/api"

export const TELEMETRY_WINDOW_MIN = 180
/** WiFi sensing (CSI) motion kept for the chart. */
export const CSI_WINDOW_S = 40

/**
 * Live hub state over SSE. Each `state` event is a full snapshot (the hub is the single
 * source of truth), so after a reconnect the first event brings the UI fully up to date.
 */
export function useHub() {
  const [state, setState] = useState<State | null>(null)
  const [telemetry, setTelemetry] = useState<TelemetryPoint[]>([])
  const [csi, setCsi] = useState<CsiPoint[]>([])
  const [connected, setConnected] = useState(false)

  useEffect(() => {
    let cancelled = false
    // Paint immediately from a plain request; SSE keeps it fresh afterwards.
    api
      .state()
      .then((snapshot) => !cancelled && setState((prev) => prev ?? snapshot))
      .catch(() => {})
    api
      .telemetry(TELEMETRY_WINDOW_MIN)
      .then((points) => !cancelled && setTelemetry(points))
      .catch(() => {})

    api
      .csi(CSI_WINDOW_S)
      .then((points) => !cancelled && setCsi((prev) => (prev.length ? prev : points)))
      .catch(() => {})

    const es = new EventSource(EVENTS_URL)
    es.onopen = () => setConnected(true)
    es.onerror = () => setConnected(false) // EventSource retries automatically
    es.addEventListener("state", (e) => {
      setConnected(true)
      setState(JSON.parse((e as MessageEvent<string>).data) as State)
    })
    es.addEventListener("telemetry", (e) => {
      const point = JSON.parse((e as MessageEvent<string>).data) as TelemetryPoint
      const cutoff = Date.now() - TELEMETRY_WINDOW_MIN * 60_000
      setTelemetry((prev) => [...prev.filter((p) => Date.parse(p.t) >= cutoff), point])
    })
    es.addEventListener("csi", (e) => {
      const points = JSON.parse((e as MessageEvent<string>).data) as CsiPoint[]
      if (!points.length) return
      const cutoff = Date.parse(points[points.length - 1].t) - CSI_WINDOW_S * 1000
      setCsi((prev) => [...prev.filter((p) => Date.parse(p.t) >= cutoff), ...points])
    })
    return () => {
      cancelled = true
      es.close()
    }
  }, [])

  return { state, setState, telemetry, csi, connected }
}
