import type { Metadata } from "next"

import { RoomPage } from "@/components/room/room-page"
import "./room.css"

export const metadata: Metadata = { title: "Phòng 3D · DeskSense" }

// 3D digital twin of the desk: live readings, or the virtual sensor (make sim-run) for demos.
export default function Page() {
  return <RoomPage />
}
