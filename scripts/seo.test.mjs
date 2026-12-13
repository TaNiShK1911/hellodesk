// SEO checks against a running server. Run: SEO_BASE=http://localhost:3000 node --test scripts/seo.test.mjs
import { test } from "node:test"
import assert from "node:assert/strict"

const BASE = process.env.SEO_BASE || "http://localhost:3000"
const html = async () => (await fetch(BASE + "/")).text()

test("Open Graph title, description, image present", async () => {
  const h = await html()
  for (const p of ["og:title", "og:description", "og:image"]) assert.match(h, new RegExp(`property="${p}"`), p)
})
test("canonical link present", async () => assert.match(await html(), /<link rel="canonical" href="[^"]+"/))
test("robots.txt served and points at sitemap", async () => {
  const r = await fetch(BASE + "/robots.txt"); assert.equal(r.status, 200)
  assert.match(await r.text(), /Sitemap: .*\/sitemap\.xml/)
})
test("sitemap.xml served", async () => {
  const r = await fetch(BASE + "/sitemap.xml"); assert.equal(r.status, 200)
  assert.match(await r.text(), /<urlset/)
})
