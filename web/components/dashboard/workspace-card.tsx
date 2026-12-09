import { CloudFog, type LucideIcon, Sun, Thermometer, Wind } from "lucide-react"

import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import type { State } from "@/lib/api"
import {
  CO2_TEXT,
  co2Level,
  fmtNumber,
  fmtTime,
  type Level,
  LEVEL_DOT,
  LEVEL_TEXT,
  LUX_TEXT,
  luxLevel,
  PM25_TEXT,
  pm25Level,
} from "@/lib/format"
import { cn } from "@/lib/utils"

/**
 * One row per measurement. Plain words first ("Thoáng", "Hơi tối"); the number and unit
 * stay visible but secondary, and the technical name and threshold appear in advanced mode.
 */
function Row({
  icon: Icon,
  title,
  techName,
  level,
  status,
  value,
  unit,
  threshold,
  advanced,
}: {
  icon: LucideIcon
  title: string
  techName?: string
  level?: Level
  status: string
  value: string
  unit: string
  threshold?: string
  advanced: boolean
}) {
  return (
    <div className="flex items-center gap-3 py-2.5">
      <Icon className="size-5 shrink-0 text-muted-foreground" />
      <div className="min-w-0 flex-1">
        <div className="text-sm text-muted-foreground">
          {title}
          {advanced && techName && <span className="ml-1">({techName})</span>}
        </div>
        <div className={cn("flex items-center gap-1.5 font-medium", level && LEVEL_TEXT[level])}>
          {level && <span className={cn("size-2 shrink-0 rounded-full", LEVEL_DOT[level])} />}
          {status}
        </div>
      </div>
      <div className="text-right">
        <div className="tabular-nums">
          {value}
          {value !== "—" && <span className="ml-1 text-xs text-muted-foreground">{unit}</span>}
        </div>
        {advanced && threshold && (
          <div className="text-xs text-muted-foreground">{threshold}</div>
        )}
      </div>
    </div>
  )
}

export function WorkspaceCard({ state, advanced }: { state: State; advanced: boolean }) {
  const { env, thresholds: th } = state
  const co2 = co2Level(env.co2_ppm, th)
  const pm = pm25Level(env.pm25_ugm3, th)
  const lux = luxLevel(env.lux, th)

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">Góc làm việc</CardTitle>
        {advanced && env.measured_at && (
          <CardAction className="text-xs text-muted-foreground">
            Đo lúc {fmtTime(env.measured_at)}
          </CardAction>
        )}
      </CardHeader>
      <CardContent className="divide-y">
        <Row
          icon={Wind}
          title="Không khí"
          techName="CO₂"
          level={co2}
          status={CO2_TEXT[co2]}
          value={fmtNumber(env.co2_ppm)}
          unit="ppm"
          threshold={`ngưỡng ${th.co2_ventilate_ppm}`}
          advanced={advanced}
        />
        <Row
          icon={CloudFog}
          title="Bụi mịn"
          techName="PM₂.₅"
          level={pm}
          status={PM25_TEXT[pm]}
          value={fmtNumber(env.pm25_ugm3, 1)}
          unit="µg/m³"
          threshold={`ngưỡng ${th.pm25_purifier_ugm3}`}
          advanced={advanced}
        />
        <Row
          icon={Sun}
          title="Ánh sáng"
          level={lux}
          status={LUX_TEXT[lux]}
          value={fmtNumber(env.lux)}
          unit="lux"
          threshold={`tối thiểu ${th.min_lux}`}
          advanced={advanced}
        />
        <Row
          icon={Thermometer}
          title="Nhiệt độ, độ ẩm"
          status={env.temp_c != null ? `${fmtNumber(env.temp_c, 1)}°C` : "Chưa có số đo"}
          value={fmtNumber(env.rh)}
          unit="% ẩm"
          advanced={advanced}
        />
      </CardContent>
    </Card>
  )
}
