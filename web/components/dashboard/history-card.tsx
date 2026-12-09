"use client"

import { useEffect, useState } from "react"

import { KIND_ICON } from "@/components/dashboard/reminder-card"
import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { api, type Reminder, type ReminderStatus } from "@/lib/api"
import { fmtDateTime, fmtTime, KIND_LABEL, STATUS_LABEL } from "@/lib/format"
import { cn } from "@/lib/utils"

const STATUS_VARIANT: Record<ReminderStatus, "default" | "secondary" | "outline" | "destructive"> = {
  active: "destructive",
  done: "default",
  snoozed: "secondary",
  dismissed: "outline",
  cleared: "outline",
}

const STATUS_TEXT: Record<ReminderStatus, string> = {
  active: "text-red-700 dark:text-red-400",
  done: "text-emerald-700 dark:text-emerald-400",
  snoozed: "text-muted-foreground",
  dismissed: "text-muted-foreground",
  cleared: "text-muted-foreground",
}

const SIMPLE_ROWS = 5

/** Refetches whenever the active reminder changes (new, answered or cleared). */
export function HistoryCard({ activeId, advanced }: { activeId: string | null; advanced: boolean }) {
  const [rows, setRows] = useState<Reminder[]>([])

  useEffect(() => {
    let cancelled = false
    api
      .reminders(20)
      .then((r) => !cancelled && setRows(r))
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [activeId])

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{advanced ? "Lịch sử lời nhắc" : "Lời nhắc gần đây"}</CardTitle>
      </CardHeader>
      <CardContent>
        {rows.length === 0 ? (
          <p className="text-sm text-muted-foreground">Chưa có lời nhắc nào.</p>
        ) : advanced ? (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Thời điểm</TableHead>
                <TableHead>Lời nhắc</TableHead>
                <TableHead className="hidden md:table-cell">Lý do</TableHead>
                <TableHead className="text-right">Kết quả</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((r) => (
                <TableRow key={r.id}>
                  <TableCell className="tabular-nums">{fmtDateTime(r.created_at)}</TableCell>
                  <TableCell>{KIND_LABEL[r.kind]}</TableCell>
                  <TableCell className="hidden max-w-[28rem] truncate text-muted-foreground md:table-cell">
                    {r.reason}
                  </TableCell>
                  <TableCell className="text-right">
                    <Badge variant={STATUS_VARIANT[r.status]}>{STATUS_LABEL[r.status]}</Badge>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        ) : (
          <ul className="divide-y">
            {rows.slice(0, SIMPLE_ROWS).map((r) => {
              const Icon = KIND_ICON[r.kind]
              return (
                <li key={r.id} className="flex items-center gap-3 py-2.5 text-sm">
                  <Icon className="size-4 shrink-0 text-muted-foreground" />
                  <span className="flex-1 truncate">{KIND_LABEL[r.kind]}</span>
                  <span className={cn("text-xs", STATUS_TEXT[r.status])}>
                    {STATUS_LABEL[r.status]}
                  </span>
                  <span className="w-12 text-right text-xs tabular-nums text-muted-foreground">
                    {fmtTime(r.created_at)}
                  </span>
                </li>
              )
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}
