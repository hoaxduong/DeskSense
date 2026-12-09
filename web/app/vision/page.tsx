import type { Metadata } from "next"

import { VisionPage } from "@/components/vision/vision-page"

export const metadata: Metadata = { title: "Camera & nhận diện · DeskSense" }

// Technical page (camera status, debug, calibration). Linked from the dashboard only in
// advanced mode; also reachable directly at http://desksense.local:8000/vision/.
export default function Page() {
  return <VisionPage />
}
