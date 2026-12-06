import type {
  ActionKind,
  Presence,
  ReminderKind,
  ReminderStatus,
  Thresholds,
  UserResponse,
} from "./api"

export const PRESENCE_LABEL: Record<Presence, string> = {
  sitting: "Đang ngồi",
  standing: "Đang đứng",
  away: "Rời bàn",
  unknown: "Không đủ dữ liệu",
}

export const PRESENCE_SHORT: Record<Presence, string> = {
  sitting: "Ngồi",
  standing: "Đứng",
  away: "Rời bàn",
  unknown: "Không rõ",
}

export const KIND_LABEL: Record<ReminderKind, string> = {
  move: "Nghỉ vận động",
  hydrate: "Uống nước",
  light_on: "Bật đèn",
  ventilate: "Thông gió",
  purifier_on: "Bật máy lọc không khí",
}

export const ACTION_KIND_LABEL: Record<ActionKind, string> = {
  drink: "uống nước",
  stretch: "vươn vai",
  exercise: "vận động tại chỗ",
}

export const ACTION_LABEL: Record<UserResponse, string> = {
  done: "Đã làm",
  snooze: "Nhắc sau",
  dismiss: "Bỏ qua",
}

export const STATUS_LABEL: Record<ReminderStatus, string> = {
  active: "Đang nhắc",
  done: "Đã làm",
  snoozed: "Nhắc sau",
  dismissed: "Bỏ qua",
  cleared: "Tự hết",
}

const timeFmt = new Intl.DateTimeFormat("vi-VN", { hour: "2-digit", minute: "2-digit" })
const dateTimeFmt = new Intl.DateTimeFormat("vi-VN", {
  hour: "2-digit",
  minute: "2-digit",
  day: "2-digit",
  month: "2-digit",
})

export const fmtTime = (iso: string | number) => timeFmt.format(new Date(iso))
export const fmtDateTime = (iso: string) => dateTimeFmt.format(new Date(iso))

export function fmtMinutes(minutes: number | null | undefined): string {
  if (minutes == null) return "—"
  const m = Math.floor(minutes)
  if (m < 60) return `${m} phút`
  return `${Math.floor(m / 60)} giờ ${m % 60} phút`
}

export function fmtNumber(value: number | null | undefined, digits = 0): string {
  return value == null ? "—" : value.toLocaleString("vi-VN", { maximumFractionDigits: digits })
}

export type Level = "good" | "fair" | "poor" | "unknown"

export function co2Level(v: number | null | undefined, th: Thresholds): Level {
  if (v == null) return "unknown"
  if (v < 800) return "good"
  if (v < th.co2_ventilate_ppm) return "fair"
  return "poor"
}

export function pm25Level(v: number | null | undefined, th: Thresholds): Level {
  if (v == null) return "unknown"
  if (v <= 15) return "good" // WHO 2021 24h guideline
  if (v < th.pm25_purifier_ugm3) return "fair"
  return "poor"
}

export function luxLevel(v: number | null | undefined, th: Thresholds): Level {
  if (v == null) return "unknown"
  if (v >= 500) return "good" // EN 12464-1 desk work
  if (v >= th.min_lux) return "fair"
  return "poor"
}

export const LEVEL_LABEL: Record<Level, string> = {
  good: "Tốt",
  fair: "Tạm ổn",
  poor: "Cần xử lý",
  unknown: "Không có dữ liệu",
}

export const LEVEL_DOT: Record<Level, string> = {
  good: "bg-emerald-500",
  fair: "bg-amber-500",
  poor: "bg-red-500",
  unknown: "bg-muted-foreground/40",
}
