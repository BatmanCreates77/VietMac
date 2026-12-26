import { MODEL_PAGES } from "@/lib/model-pages";
import { SITE_URL } from "@/lib/site";

export default function sitemap() {
  return [
    { url: SITE_URL, changeFrequency: "daily", priority: 1 },
    ...MODEL_PAGES.map((page) => ({
      url: `${SITE_URL}/prices/${page.slug}`,
      changeFrequency: "daily",
      priority: 0.8,
    })),
  ];
}
