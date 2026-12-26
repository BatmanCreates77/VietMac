import { SITE_URL } from "@/lib/site";

// /api/ stays open: Google needs it to load the prices on the home page.
export default function robots() {
  return {
    rules: { userAgent: "*", allow: "/" },
    sitemap: `${SITE_URL}/sitemap.xml`,
  };
}
