import { ModelLinks } from "@/components/model-links";
import PriceTracker from "@/components/price-tracker";
import { MODEL_PAGES, configurationRows } from "@/lib/model-pages";
import { getPrices } from "@/lib/prices";
import { SITE_URL } from "@/lib/site";

export const revalidate = 3600;

export const metadata = {
  title: "MacBook & iPhone Price in Vietnam vs India (Indian Rupees)",
  description:
    "Today's MacBook Air, MacBook Pro, MacBook Neo and iPhone prices in Vietnam in Indian rupees, after the tourist VAT refund, next to the price in India.",
  alternates: { canonical: SITE_URL },
};

export default async function HomePage() {
  const { marketplaces } = await getPrices("INR");
  const fromPrices = Object.fromEntries(
    MODEL_PAGES.map((page) => [
      page.slug,
      configurationRows(page, marketplaces)[0]?.best.finalPrice,
    ]),
  );
  // The full list loads in the browser. These links put prices in the page
  // itself, where search engines read them.
  return (
    <PriceTracker>
      <ModelLinks title="Popular models" fromPrices={fromPrices} />
    </PriceTracker>
  );
}
