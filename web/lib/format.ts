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
  cool_on: "Làm mát phòng",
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

/** Appliances a device can switch (status `actuators`). Unknown names show as-is. */
export const ACTUATOR_LABEL: Record<string, string> = {
  window: "Cửa sổ",
  purifier: "Máy lọc không khí",
  lamp: "Đèn bàn",
  ac: "Điều hoà",
}

/** Button text for "fix it with the connected appliance". */
export const SUGGEST_LABEL: Record<string, string> = {
  window: "Mở cửa sổ ngay",
  purifier: "Bật máy lọc ngay",
  lamp: "Bật đèn ngay",
  ac: "Bật điều hoà ngay",
}

/** Random demo events (hub autopilot), as shown in the 3D room. */
export const DEMO_EVENT_LABEL: Record<string, string> = {
  stuffy: "Cả nhóm vào họp, phòng bí dần",
  smoky: "Ngoài trời có khói bụi",
  dark: "Mây đen kéo tới",
  hot: "Nắng nóng ập đến",
  sit_long: "Mải làm quên đứng dậy",
  thirsty: "Lâu rồi chưa uống nước",
  stand: "Đứng dậy làm việc một lúc",
  away: "Ra ngoài một lát",
  drink: "Tự giác uống nước",
  reset: "Mọi thứ trở lại bình thường",
  fall: "Đứng dậy đi ra ngoài…",
  drop: "Làm rơi túi xuống sàn",
}

export const actuatorLabel = (name: string) => ACTUATOR_LABEL[name] ?? name
export const suggestLabel = (name: string) => SUGGEST_LABEL[name] ?? `Bật ${name}`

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
  if (m >= 1440) return `${Math.floor(m / 1440)} ngày`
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

/** Text colour matching LEVEL_DOT, for a status word. */
export const LEVEL_TEXT: Record<Level, string> = {
  good: "text-emerald-700 dark:text-emerald-400",
  fair: "text-amber-700 dark:text-amber-400",
  poor: "text-red-700 dark:text-red-400",
  unknown: "text-muted-foreground",
}

/** Plain-language status per metric, for people who don't know what ppm or lux mean. */
export const CO2_TEXT: Record<Level, string> = {
  good: "Thoáng",
  fair: "Hơi bí",
  poor: "Bí, nên mở cửa",
  unknown: "Chưa có số đo",
}

export const PM25_TEXT: Record<Level, string> = {
  good: "Sạch",
  fair: "Có chút bụi",
  poor: "Nhiều bụi",
  unknown: "Chưa có số đo",
}

export const LUX_TEXT: Record<Level, string> = {
  good: "Đủ sáng",
  fair: "Hơi tối",
  poor: "Quá tối",
  unknown: "Chưa có số đo",
}

export function greeting(date = new Date()): string {
  const h = date.getHours()
  if (h < 11) return "Chào buổi sáng"
  if (h < 13) return "Chào buổi trưa"
  if (h < 18) return "Chào buổi chiều"
  return "Chào buổi tối"
}
