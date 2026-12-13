"use client"

import { useState } from "react"
import { useRouter } from "next/navigation"

export default function DemoLoginForm() {
  const router = useRouter()
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    setBusy(true)
    setError("")
    try {
      const res = await fetch("/api/demo-login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: data.get("email"), password: data.get("password") }),
      })
      if (res.ok) { router.push("/dashboard"); return }
      setError((await res.json().catch(() => ({}))).error || "Could not sign in. Please try again.")
    } catch {
      setError("Could not reach the server. Please try again.")
    }
    setBusy(false)
  }

  return <form className="access-form" onSubmit={onSubmit} noValidate={false}>
    <fieldset className="access-fields live" disabled={busy}>
      <label htmlFor="email">Email address</label>
      <input id="email" name="email" type="email" placeholder="you@yourclinic.com" autoComplete="email" required />
      <label htmlFor="password">Password</label>
      <input id="password" name="password" type="password" placeholder="••••••••" autoComplete="current-password" required />
      {error && <p className="access-error" role="alert">{error}</p>}
      <button type="submit">{busy ? "Signing in…" : "Sign in"}</button>
    </fieldset>
  </form>
}
