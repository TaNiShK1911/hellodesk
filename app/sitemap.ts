import type { MetadataRoute } from "next"

const SITE_URL = "https://hellodesk-henna.vercel.app"

export default function sitemap(): MetadataRoute.Sitemap {
  return ["/", "/sign-in", "/sign-up"].map((path) => ({ url: `${SITE_URL}${path}` }))
}
