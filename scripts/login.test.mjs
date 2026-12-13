// Demo login endpoint. Run: SEO_BASE=http://localhost:3000 node --test scripts/login.test.mjs
import { test } from "node:test"
import assert from "node:assert/strict"

const BASE = process.env.SEO_BASE || "http://localhost:3000"
const post = (body) => fetch(BASE + "/api/demo-login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })

test("demo credentials are accepted", async () => {
  const r = await post({ email: "demo@hellodesk.app", password: "Hellodesk#Demo26" })
  assert.equal(r.status, 200)
})
test("wrong password is rejected", async () => assert.equal((await post({ email: "demo@hellodesk.app", password: "nope" })).status, 401))
test("missing fields are a 400", async () => assert.equal((await post({})).status, 400))
test("sign-in page keeps the demo button and shows the demo account", async () => {
  const h = await (await fetch(BASE + "/sign-in")).text()
  assert.match(h, /Continue to demo/); assert.match(h, /demo@hellodesk\.app/); assert.match(h, /type="submit"/)
})
