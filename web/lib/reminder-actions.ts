import { toast } from "sonner"

import { api, ApiError, type Reminder } from "@/lib/api"
import { actuatorLabel } from "@/lib/format"

/** "Đã làm" by switching on the connected appliance the hub suggested. */
export async function applySuggestion(r: Reminder): Promise<void> {
  try {
    await api.respond(r.id, "done", true)
    if (r.suggestion) toast.success(`Đã bật ${actuatorLabel(r.suggestion.actuator).toLowerCase()}`)
  } catch (err) {
    toast.error(
      err instanceof ApiError && err.status === 409
        ? "Lời nhắc này đã được xử lý ở nơi khác."
        : "Không bật được thiết bị, thử lại sau.",
    )
  }
}
