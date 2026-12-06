"use client"

import { useMemo, useState } from "react"
import { CartesianGrid, Line, LineChart, ReferenceLine, XAxis, YAxis } from "recharts"

import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import {
  type ChartConfig,
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
} from "@/components/ui/chart"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import type { TelemetryPoint, Thresholds } from "@/lib/api"
import { fmtTime } from "@/lib/format"

type MetricKey = "co2_ppm" | "pm25_ugm3" | "lux"

const METRICS: Record<
  MetricKey,
  { label: string; unit: string; color: string; threshold: (th: Thresholds) => number }
> = {
  co2_ppm: { label: "CO₂", unit: "ppm", color: "oklch(0.55 0.17 250)", threshold: (th) => th.co2_ventilate_ppm },
  pm25_ugm3: {
    label: "PM₂.₅",
    unit: "µg/m³",
    color: "oklch(0.6 0.15 300)",
    threshold: (th) => th.pm25_purifier_ugm3,
  },
  lux: { label: "Ánh sáng", unit: "lux", color: "oklch(0.7 0.16 75)", threshold: (th) => th.min_lux },
}

export function EnvChart({
  telemetry,
  thresholds,
  windowMinutes,
}: {
  telemetry: TelemetryPoint[]
  thresholds: Thresholds
  windowMinutes: number
}) {
  const [metric, setMetric] = useState<MetricKey>("co2_ppm")
  const m = METRICS[metric]
  const config = { value: { label: m.label, color: m.color } } satisfies ChartConfig

  const data = useMemo(
    () =>
      telemetry
        .filter((p) => p[metric] != null)
        .map((p) => ({ t: Date.parse(p.t), value: p[metric] as number })),
    [telemetry, metric],
  )

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Môi trường {Math.round(windowMinutes / 60)} giờ qua</CardTitle>
        <CardAction>
          <Tabs value={metric} onValueChange={(v) => setMetric(v as MetricKey)}>
            <TabsList>
              {(Object.keys(METRICS) as MetricKey[]).map((k) => (
                <TabsTrigger key={k} value={k}>
                  {METRICS[k].label}
                </TabsTrigger>
              ))}
            </TabsList>
          </Tabs>
        </CardAction>
      </CardHeader>
      <CardContent>
        {data.length < 2 ? (
          <div className="flex h-[240px] items-center justify-center text-sm text-muted-foreground">
            Chưa đủ dữ liệu {m.label} để vẽ biểu đồ.
          </div>
        ) : (
          <ChartContainer config={config} className="h-[240px] w-full">
            <LineChart data={data} margin={{ left: 4, right: 12, top: 8 }}>
              <CartesianGrid vertical={false} />
              <XAxis
                dataKey="t"
                type="number"
                scale="time"
                domain={["dataMin", "dataMax"]}
                tickFormatter={(t: number) => fmtTime(t)}
                tickLine={false}
                axisLine={false}
                minTickGap={40}
              />
              <YAxis width={48} tickLine={false} axisLine={false} />
              <ReferenceLine
                y={m.threshold(thresholds)}
                stroke="var(--destructive)"
                strokeDasharray="4 4"
                label={{ value: "ngưỡng", position: "insideTopRight", fontSize: 11 }}
              />
              <ChartTooltip
                content={
                  <ChartTooltipContent
                    labelFormatter={(_, payload) =>
                      payload?.[0] ? fmtTime((payload[0].payload as { t: number }).t) : ""
                    }
                    formatter={(value) => `${Number(value).toLocaleString("vi-VN")} ${m.unit}`}
                  />
                }
              />
              <Line
                dataKey="value"
                type="monotone"
                stroke="var(--color-value)"
                strokeWidth={2.5}
                dot={false}
                isAnimationActive={false}
              />
            </LineChart>
          </ChartContainer>
        )}
      </CardContent>
    </Card>
  )
}
