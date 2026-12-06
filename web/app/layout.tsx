import type { Metadata, Viewport } from "next"
import { Inter } from "next/font/google"

import { Toaster } from "@/components/ui/sonner"
import { TooltipProvider } from "@/components/ui/tooltip"
import { cn } from "@/lib/utils"

import "./globals.css"

// Inter ships a Vietnamese subset (Geist does not), so diacritics render in one font.
const inter = Inter({ subsets: ["latin", "vietnamese"], variable: "--font-sans" })

export const metadata: Metadata = {
  title: "DeskSense",
  description: "Lời nhắc theo ngữ cảnh cho bàn làm việc",
}

export const viewport: Viewport = { width: "device-width", initialScale: 1 }

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="vi" className={cn("font-sans", inter.variable)}>
      <body>
        <TooltipProvider>{children}</TooltipProvider>
        <Toaster richColors position="top-center" />
      </body>
    </html>
  )
}
