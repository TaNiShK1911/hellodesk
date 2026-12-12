import type { Metadata, Viewport } from "next"
import { Geist } from "next/font/google"
import { cookies } from "next/headers"
import "./globals.css"
import "./landing.css"
import "./theme.css"
import { ThemeProvider } from "@/components/theme-provider"

const geist = Geist({ subsets: ["latin"], variable: "--font-geist" })

export const metadata: Metadata = {
  title: "Hellodesk | Your AI front desk",
  description: "A thoughtful front desk companion for your clinic.",
  icons: {
    icon: [
      { url: "/icon-light-32x32.png", media: "(prefers-color-scheme: light)" },
      { url: "/icon-dark-32x32.png", media: "(prefers-color-scheme: dark)" },
      { url: "/icon.svg", type: "image/svg+xml" },
    ],
    apple: "/apple-icon.png",
  },
}

export const viewport: Viewport = { themeColor: "#f8faf9", colorScheme: "light dark" }

export default async function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  const initialDark = (await cookies()).get("hellodesk-theme")?.value === "dark"
  return <html lang="en" className={`${geist.variable} bg-background`}><body className="font-sans antialiased"><ThemeProvider initialDark={initialDark}>{children}</ThemeProvider></body></html>
}
