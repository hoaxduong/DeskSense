"use client"

import { ArrowLeft } from "lucide-react"

import { Button } from "@/components/ui/button"
import { VisionCard } from "@/components/vision/vision-card"

export function VisionPage() {
  return (
    <main className="mx-auto max-w-6xl space-y-6 p-4 md:p-8">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Camera &amp; nhận diện</h1>
          <p className="text-sm text-muted-foreground">
            Trang kỹ thuật: trạng thái camera, debug và hiệu chỉnh
          </p>
        </div>
        <Button variant="outline" size="sm" asChild>
          <a href="/">
            <ArrowLeft />
            Dashboard
          </a>
        </Button>
      </header>
      <VisionCard />
    </main>
  )
}
