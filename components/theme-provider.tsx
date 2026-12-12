"use client"

import { createContext, useContext, useState } from "react"
import { Moon, Sun } from "lucide-react"

type ThemeContextValue = { dark: boolean; toggleTheme: () => void }
const ThemeContext = createContext<ThemeContextValue | null>(null)

export function ThemeProvider({ children, initialDark }: { children: React.ReactNode; initialDark: boolean }) {
  const [dark, setDark] = useState(initialDark)
  const toggleTheme = () => {
    const nextDark = !dark
    document.cookie = `hellodesk-theme=${nextDark ? "dark" : "light"}; Path=/; Max-Age=31536000; SameSite=Lax${location.protocol === "https:" ? "; Secure" : ""}`
    setDark(nextDark)
  }
  return <ThemeContext.Provider value={{ dark, toggleTheme }}><div className={dark ? "theme-root theme-dark" : "theme-root"}>{children}</div></ThemeContext.Provider>
}

export function ThemeToggle() {
  const theme = useContext(ThemeContext)
  if (!theme) return null
  return <button type="button" className="theme-toggle" onClick={theme.toggleTheme} aria-label={theme.dark ? "Switch to light mode" : "Switch to dark mode"} title={theme.dark ? "Switch to light mode" : "Switch to dark mode"} aria-pressed={theme.dark}>{theme.dark ? <Sun size={18} aria-hidden="true" /> : <Moon size={18} aria-hidden="true" />}</button>
}
