const backend = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000"
const backendWs = backend.replace(/^http/, "ws")
const isProd = process.env.NODE_ENV === "production"

// Next.js injects small inline scripts/styles, so 'unsafe-inline' is needed for scripts without a nonce setup;
// dev mode also needs 'unsafe-eval' for hot reload, so the strict policy applies to production builds only.
const csp = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${isProd ? "" : " 'unsafe-eval'"}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  "media-src 'self' blob: data:",
  `connect-src 'self' ${backend} ${backendWs}`,
  "frame-ancestors 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "object-src 'none'",
].join("; ")

/** @type {import('next').NextConfig} */
const nextConfig = {
  images: {
    unoptimized: true,
  },
  poweredByHeader: false,
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "Content-Security-Policy", value: csp },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          // The call panel needs the microphone on this origin only; everything else is switched off.
          { key: "Permissions-Policy", value: "microphone=(self), camera=(), geolocation=(), payment=()" },
        ],
      },
    ]
  },
}

export default nextConfig
