"use client"

import { useEffect, useState } from "react"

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
import { fmtDateTime, KIND_LABEL, STATUS_LABEL } from "@/lib/format"

const STATUS_VARIANT: Record<ReminderStatus, "default" | "secondary" | "outline" | "destructive"> = {
  active: "destructive",
  done: "default",
  snoozed: "secondary",
  dismissed: "outline",
  cleared: "outline",
}

/** Refetches whenever the active reminder changes (new, answered or cleared). */
export function HistoryCard({ activeId }: { activeId: string | null }) {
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
        <CardTitle className="text-base">Lịch sử lời nhắc</CardTitle>
      </CardHeader>
      <CardContent>
        {rows.length === 0 ? (
          <p className="text-sm text-muted-foreground">Chưa có lời nhắc nào từ khi hub khởi động.</p>
        ) : (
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
        )}
      </CardContent>
    </Card>
  )
}
