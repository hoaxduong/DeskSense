import { CloudFog, Droplets, type LucideIcon, Sun, Thermometer, Wind } from "lucide-react"

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import type { State } from "@/lib/api"
import {
  co2Level,
  fmtNumber,
  type Level,
  LEVEL_DOT,
  LEVEL_LABEL,
  luxLevel,
  pm25Level,
} from "@/lib/format"
import { cn } from "@/lib/utils"

function Metric({
  title,
  icon: Icon,
  value,
  unit,
  level,
  hint,
}: {
  title: string
  icon: LucideIcon
  value: string
  unit: string
  level?: Level
  hint?: string
}) {
  return (
    <Card className="gap-2">
      <CardHeader className="flex flex-row items-center justify-between">
        <CardTitle className="text-sm font-medium text-muted-foreground">{title}</CardTitle>
        <Icon className="size-4 text-muted-foreground" />
      </CardHeader>
      <CardContent className="space-y-1">
        <div className="truncate text-3xl font-semibold tabular-nums">
          {value}
          <span className="ml-1 text-sm font-normal text-muted-foreground">{unit}</span>
        </div>
        {level ? (
          <div
            className="flex items-center gap-1.5 truncate text-xs text-muted-foreground"
            title={hint}
          >
            <span className={cn("size-2 shrink-0 rounded-full", LEVEL_DOT[level])} />
            {LEVEL_LABEL[level]}
          </div>
        ) : (
          hint && <div className="truncate text-xs text-muted-foreground">{hint}</div>
        )}
      </CardContent>
    </Card>
  )
}

export function EnvCards({ state }: { state: State }) {
  const { env, thresholds: th } = state
  return (
    <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
      <Metric
        title="CO₂"
        icon={Wind}
        value={fmtNumber(env.co2_ppm)}
        unit="ppm"
        level={co2Level(env.co2_ppm, th)}
        hint={`ngưỡng ${th.co2_ventilate_ppm}`}
      />
      <Metric
        title="PM₂.₅"
        icon={CloudFog}
        value={fmtNumber(env.pm25_ugm3, 1)}
        unit="µg/m³"
        level={pm25Level(env.pm25_ugm3, th)}
        hint={`ngưỡng ${th.pm25_purifier_ugm3}`}
      />
      <Metric
        title="Ánh sáng"
        icon={Sun}
        value={fmtNumber(env.lux)}
        unit="lux"
        level={luxLevel(env.lux, th)}
        hint={`tối thiểu ${th.min_lux}`}
      />
      <Metric
        title="Nhiệt độ / Độ ẩm"
        icon={env.rh != null ? Droplets : Thermometer}
        value={env.temp_c != null ? fmtNumber(env.temp_c, 1) : "—"}
        unit="°C"
        hint={env.rh != null ? `Độ ẩm ${fmtNumber(env.rh)}%` : undefined}
      />
    </div>
  )
}
