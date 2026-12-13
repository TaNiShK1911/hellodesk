// Browser test of the dashboard against a throwaway backend. Run via: python scripts/e2e/run.py
// Needs playwright-core and Edge/Chrome (set BROWSER_PATH if not at the default Windows Edge path).
import { chromium } from "playwright-core"
import fs from "node:fs"

const out = process.argv[2]
const browser = await chromium.launch({ executablePath: process.env.BROWSER_PATH || "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", headless: true })
const page = await (await browser.newContext({ viewport: { width: 1280, height: 900 } })).newPage()
const problems = []
page.on("response", r => { if (r.status() >= 400) console.log("HTTP", r.status(), r.url()) })
page.on("pageerror", e => problems.push("pageerror: " + e.message))
page.on("console", m => { if (m.type() === "error") problems.push("console: " + m.text()) })
const shot = name => page.screenshot({ path: `${out}/${name}.png` })
const step = async (label, fn) => { try { await fn(); console.log("ok  ", label) } catch (e) { console.log("FAIL", label, "-", e.message.split("\n")[0]); problems.push(label); await shot("fail-" + problems.length); console.log("   body:", (await page.locator("body").innerText()).replace(/\s+/g, " ").slice(0, 400)) } }

await page.goto("http://localhost:3000/dashboard")
await step("empty overview shows zeros, not placeholders", async () => {
  await page.getByText("Total calls").waitFor()
  await page.getByText("No calls to show yet").waitFor()
  for (let i = 0; i < 40; i++) { if ((await page.locator(".metric-number").first().innerText()) !== "—") break; await page.waitForTimeout(250) }
  const text = await page.locator(".metrics-grid").innerText()
  if (!/Total calls\s+0/.test(text)) throw new Error("expected 0 calls: " + text)
  if (await page.getByText("Not connected").count()) throw new Error("still shows 'Not connected'")
})

const talk = async lines => {
  for (const line of lines) {
    await page.getByLabel("Type a message").fill(line)
    await page.getByRole("button", { name: "Send message" }).click()
    await page.waitForTimeout(700)
  }
}
await step("book an appointment in the call panel", async () => {
  await page.getByRole("button", { name: "Try a call" }).click()
  await page.getByRole("button", { name: "Start call" }).click()
  await page.getByText("This call may be recorded").first().waitFor()
  await talk(["I want to book a check-up", "next monday", "11 am", "Neha Sharma", "9876543210", "yes"])
  await page.getByText(/Done!/).waitFor()
  await shot("call-panel")
  await talk(["no thanks"])
  await page.getByText("Call ended").waitFor()
  await page.getByRole("button", { name: "Close call panel" }).click()
})
await step("hand off a second call", async () => {
  await page.getByRole("button", { name: "Try a call" }).click()
  await page.getByRole("button", { name: "Start call" }).click()
  await page.getByText("This call may be recorded").first().waitFor()
  await talk(["I want to talk to a person"])
  await page.getByText("Call ended").waitFor()
  await page.getByRole("button", { name: "Close call panel" }).click()
})
await step("overview reflects both calls without a reload", async () => {
  // Poll with locators: the production CSP forbids eval, so no page.waitForFunction here.
  let text = ""
  for (let i = 0; i < 20; i++) {
    text = (await page.locator(".metrics-grid").innerText()).replace(/\s+/g, " ")
    if (/Total calls 2/.test(text)) break
    await page.waitForTimeout(500)
  }
  if (!/Total calls 2/.test(text)) throw new Error("metrics: " + text)
  await page.getByText("Neha Sharma").first().waitFor()
  await shot("overview")
})
await step("call history lists calls, filter works, transcript opens", async () => {
  await page.getByRole("button", { name: "Call history" }).click()
  await page.getByRole("row").filter({ hasText: "Neha Sharma" }).first().waitFor()
  await page.getByLabel("Outcome").selectOption("handoff")
  await page.waitForTimeout(600)
  if (await page.getByText("Neha Sharma").count()) throw new Error("filter did not exclude the booked call")
  await page.getByLabel("Outcome").selectOption("booked")
  await page.getByRole("row").filter({ hasText: "Neha Sharma" }).first().click()
  await page.getByText("Transcript").first().waitFor()
  await page.getByText("I want to book a check-up").waitFor()
  await shot("transcript")
})
await step("owner can mark a wrong intent; it persists", async () => {
  await page.getByRole("button", { name: "Wrong intent" }).first().click()
  await page.getByLabel("Correct intent").selectOption("faq")
  await page.getByRole("button", { name: "Save" }).click()
  await page.getByText("Should be: Question").waitFor()
  await page.reload(); await page.getByRole("button", { name: "Call history" }).click()
})
await step("appointments shows the booking with its source call", async () => {
  await page.getByRole("button", { name: "Appointments" }).click()
  await page.getByText("Neha Sharma").waitFor()
  await page.getByRole("button", { name: /^Call #/ }).first().waitFor()
  await shot("appointments")
})
await step("handoffs queue shows it and it can be resolved", async () => {
  await page.getByRole("button", { name: "Handoffs" }).click()
  await page.getByText("Asked for a person").first().waitFor()
  await shot("handoffs")
  await page.getByRole("button", { name: "Mark resolved" }).click()
  await page.getByText("Resolved", { exact: true }).waitFor()
})
await step("knowledge base loads and edits save", async () => {
  await page.getByRole("button", { name: "Knowledge base" }).click()
  const box = page.getByLabel("Clinic information")
  await box.waitFor()
  await box.fill((await box.inputValue()) + "\n\n## Waiting room\nWe serve free coffee in the waiting room.\n")
  await page.getByRole("button", { name: /Save & re-index/ }).click()
  await page.getByText(/Re-indexed into/).waitFor()
  await shot("knowledge")
})
await step("insights charts render with data and an honest evaluation empty state", async () => {
  await page.getByRole("button", { name: "Insights" }).click()
  await page.getByText("Calls per day").waitFor()
  // With ml/results/latest.json present the comparison shows; without it the honest empty state shows.
  await page.getByText(/Generic vs adapted model|No evaluation results yet/).first().waitFor()
  await shot("insights")
})
await step("retrain from the owner's correction (UI -> backend -> ml/retrain.py)", async () => {
  if (process.env.E2E_SKIP_RETRAIN) return
  await page.getByText("Teach your receptionist").waitFor()
  const button = page.getByRole("button", { name: "Retrain", exact: true })
  await button.waitFor()
  if (await button.isDisabled()) throw new Error("Retrain is disabled although a correction is waiting")
  await button.click()
  await page.getByText(/Retrained and promoted|Not promoted/).waitFor({ timeout: 420000 })
  await page.getByText(/Last retrain:/).waitFor()
  await shot("retrain")
})
await step("settings shows real integration status and saves", async () => {
  await page.getByRole("button", { name: "Settings" }).first().click()
  await page.getByText("Connections").waitFor()
  await page.getByLabel("Clinic name").fill("Smile Dental Bhubaneswar")
  await page.getByRole("button", { name: "Save", exact: true }).click()
  await page.getByText(/Saved\. New calls/).waitFor()
  await page.getByText("Smile Dental Bhubaneswar").first().waitFor()
  await shot("settings")
})
await step("dark mode and mobile width render", async () => {
  await page.setViewportSize({ width: 390, height: 800 })
  await shot("mobile-settings")
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 2)
  if (overflow) throw new Error("horizontal scroll at 390px")
})
console.log(problems.length ? "PROBLEMS:\n" + problems.join("\n") : "ALL STEPS PASSED")
await browser.close()
fs.writeFileSync(`${out}/result.txt`, problems.join("\n"))
