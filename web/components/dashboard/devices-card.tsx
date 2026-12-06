import { Cpu, Wifi, WifiOff } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import type { Device } from "@/lib/api"
import { fmtTime } from "@/lib/format"

export function DevicesCard({ devices, envStale }: { devices: Device[]; envStale: boolean }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <Cpu className="size-4" /> Thiết bị cảm biến
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {devices.length === 0 && (
          <p className="text-sm text-muted-foreground">
            Chưa có ESP32 nào gửi dữ liệu. Thiết bị publish lên{" "}
            <code className="rounded bg-muted px-1">desksense/v1/&lt;device_id&gt;/telemetry</code>.
          </p>
        )}
        {devices.map((d) => {
          const online = d.state === "online" && !envStale
          return (
            <div key={d.device_id} className="flex items-start justify-between gap-3 text-sm">
              <div className="space-y-1">
                <div className="flex items-center gap-2 font-medium">
                  {online ? (
                    <Wifi className="size-4 text-emerald-600" />
                  ) : (
                    <WifiOff className="size-4 text-muted-foreground" />
                  )}
                  {d.device_id}
                </div>
                <div className="text-xs text-muted-foreground">
                  {d.fw ? `fw ${d.fw}` : "fw ?"}
                  {d.rssi != null && ` · RSSI ${d.rssi} dBm`}
                  {d.last_seen && ` · ${fmtTime(d.last_seen)}`}
                </div>
                {Object.keys(d.sensors).length > 0 && (
                  <div className="flex flex-wrap gap-1">
                    {Object.entries(d.sensors).map(([name, status]) => (
                      <Badge
                        key={name}
                        variant={status === "ok" ? "outline" : "destructive"}
                        className="font-mono text-[11px]"
                      >
                        {name}: {status}
                      </Badge>
                    ))}
                  </div>
                )}
              </div>
              <Badge variant={online ? "secondary" : "outline"}>
                {online ? "Online" : envStale && d.state === "online" ? "Dữ liệu cũ" : "Offline"}
              </Badge>
            </div>
          )
        })}
      </CardContent>
    </Card>
  )
}
