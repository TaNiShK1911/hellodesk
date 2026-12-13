// Demo-only sign-in. The dashboard itself stays open ("Continue to demo"), so this is not access control:
// it exists so testers (and scanners) can exercise a real login form with a published demo account.
const DEMO_EMAIL = "demo@hellodesk.app"
const DEMO_PASSWORD = "Hellodesk#Demo26"

export async function POST(request: Request) {
  let body: { email?: unknown; password?: unknown } = {}
  try { body = await request.json() } catch { /* fall through to 400 */ }
  if (typeof body.email !== "string" || typeof body.password !== "string") {
    return Response.json({ error: "Enter your email and password." }, { status: 400 })
  }
  if (body.email.trim().toLowerCase() !== DEMO_EMAIL || body.password !== DEMO_PASSWORD) {
    return Response.json({ error: "That email or password is not right." }, { status: 401 })
  }
  return Response.json({ ok: true })
}
