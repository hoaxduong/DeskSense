import type { Metadata } from "next"

import { VisionPage } from "@/components/vision/vision-page"

export const metadata: Metadata = { title: "Camera & nhận diện · DeskSense" }

// Technical page (camera status, debug, calibration). Not linked from the dashboard:
// open http://desksense.local:8000/vision/ directly.
export default function Page() {
  return <VisionPage />
}
