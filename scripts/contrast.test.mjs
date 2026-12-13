// WCAG AA (4.5:1) check for text colours declared in app/landing.css (landing + sign-in/up pages).
// Run: node --test scripts/contrast.test.mjs
import { test } from "node:test"
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"

const rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16))
const lum = (c) => {
  const [r, g, b] = c.map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4 })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}
const ratio = (a, b) => { const [x, y] = [lum(rgb(a)), lum(rgb(b))].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05) }

// Section backgrounds that differ from the page canvas (#fbfcfa landing, #f8faf8 access, white cards).
const TINT = { "landing-trust": "#edf5f0", "landing-how": "#e6f3eb", "access-notice": "#eff7f2" }
const SKIP = ["icon", "svg"]

test("landing.css text colours meet WCAG AA contrast", () => {
  const css = readFileSync(new URL("../app/landing.css", import.meta.url), "utf8")
  const failures = []
  for (const [, sel, body] of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    if (sel.trim().startsWith("@") || SKIP.some((k) => sel.includes(k))) continue
    const bgDecl = body.match(/(?<![-\w])background:(#[0-9a-fA-F]{6})\b/)
    const tint = Object.entries(TINT).find(([k]) => sel.includes(k))
    let bg = bgDecl ? bgDecl[1] : tint ? tint[1] : "#f8faf8"
    if (bg.toLowerCase() === "#ffffff") bg = "#f8faf8"
    for (const [, fg] of body.matchAll(/(?<![-\w])color:(#[0-9a-fA-F]{6})\b/g)) {
      if (fg.toLowerCase() === "#ffffff" && bgDecl) continue // white on --green checked below
      const r = ratio(fg, bg)
      if (r < 4.5) failures.push(`${sel.trim().slice(0, 60)}: ${fg} on ${bg} = ${r.toFixed(2)}`)
    }
  }
  assert.deepEqual(failures, [])
})

test("white text on the brand green buttons meets AA", () => {
  assert.ok(ratio("#ffffff", "#287f6d") >= 4.5)
})
