import { Instrument_Serif } from "next/font/google";
import Link from "next/link";
import { notFound } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { ListingLink } from "@/components/listing-link";
import { ModelLinks } from "@/components/model-links";
import { MODEL_PAGES, configurationRows, fullListUrl } from "@/lib/model-pages";
import { getPrices } from "@/lib/prices";
import { SHOP_NAMES, SITE_URL } from "@/lib/site";
import { refundShareOfPrice } from "@/lib/vat-refund";

const instrumentSerif = Instrument_Serif({ subsets: ["latin"], weight: "400" });

// Rebuilt at most hourly for the exchange rate, and on every price update
// (each one deploys the site).
export const revalidate = 3600;
export const dynamicParams = false;

// Longer lists stop being easy to scan; the rest is one link away.
const MAX_ROWS = 8;

export function generateStaticParams() {
  return MODEL_PAGES.map((page) => ({ model: page.slug }));
}

const rupees = (amount) => `₹${amount.toLocaleString("en-US")}`;
const dong = (amount) => `₫${amount.toLocaleString("en-US")}`;
// Scraper times are Indian local time without a zone.
const day = (localTime) =>
  new Date(`${localTime}+05:30`).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "Asia/Kolkata",
  });

async function load(params) {
  const { model } = await params;
  const page = MODEL_PAGES.find((candidate) => candidate.slug === model);
  if (!page) notFound();
  const { marketplaces } = await getPrices("INR");
  const rows = configurationRows(page, marketplaces);
  const comparesIndia = rows.some((row) => row.india);
  return {
    page,
    rows,
    heading: `${page.name} price in Vietnam${comparesIndia ? " vs India" : ""}`,
  };
}

// "₹5,000 less than in India" for the row's cheapest offer.
function difference({ best, india }) {
  const saving = india.price - best.finalPrice;
  return saving >= 0
    ? { saves: true, text: `Save ${rupees(saving)}` }
    : { saves: false, text: `${rupees(-saving)} cheaper in India` };
}

function summary(page, rows) {
  // The cheapest configuration that can be compared, else the cheapest.
  const row = rows.find((candidate) => candidate.india) || rows[0];
  const shop = SHOP_NAMES[row.best.shop];
  const price = rupees(row.best.finalPrice);
  const start = `The ${page.name} (${row.label}) costs about ${price} at ${shop} in Vietnam after the tourist VAT refund.`;
  if (!row.india) return start;
  const saving = row.india.price - row.best.finalPrice;
  const result =
    saving >= 0
      ? `${rupees(saving)} more than in Vietnam`
      : `${rupees(-saving)} less than in Vietnam`;
  // Macs are compared with Apple's own price only (india_prices.py).
  const indian =
    page.productLine === "mac"
      ? `Apple India sells it for ${rupees(row.india.price)}`
      : `The best price we found in India is ${rupees(row.india.price)} at ${row.india.source}`;
  return `${start} ${indian}, ${result}.`;
}

export async function generateMetadata({ params }) {
  const { page, rows, heading } = await load(params);
  const url = `${SITE_URL}/prices/${page.slug}`;
  const description = rows.length
    ? summary(page, rows)
    : `Current ${page.name} prices at Vietnam's Apple resellers.`;
  return {
    // Searchers ask for "price in Vietnam in Indian rupees" and "vs India".
    title: `${heading} (Indian Rupees)`,
    description,
    alternates: { canonical: url },
    openGraph: { title: heading, description, url, siteName: "VietMac" },
    // Nothing to show searchers while every listing is sold out.
    ...(rows.length === 0 && { robots: { index: false } }),
  };
}

function Figure({ label, className, children }) {
  return (
    <div className={className}>
      <dt className="text-xs text-gray-600">{label}</dt>
      <dd className="mt-0.5">{children}</dd>
    </div>
  );
}

function ConfigurationRow({ row, showIndia }) {
  const { best, others, india } = row;
  const result = india && difference(row);
  return (
    <li className="py-5">
      <h3 className="font-semibold text-gray-900">{row.label}</h3>
      <dl
        className={`mt-2 grid grid-cols-2 gap-x-4 gap-y-3 ${showIndia ? "md:grid-cols-4" : "md:grid-cols-2"}`}
      >
        <Figure label="Vietnam, after refund">
          <span className="text-lg font-semibold tabular-nums text-gray-900">
            {rupees(best.finalPrice)}
          </span>
        </Figure>
        {showIndia && (
          <Figure
            label={
              best.productLine === "mac"
                ? "Price in India"
                : "Best price in India"
            }
          >
            {india ? (
              <a
                href={india.url}
                target="_blank"
                rel="noopener noreferrer"
                className="underline-offset-4 hover:underline"
              >
                <span className="text-lg tabular-nums text-gray-900">
                  {rupees(india.price)}
                </span>{" "}
                <span className="whitespace-nowrap text-sm text-gray-600">
                  {india.source}
                </span>
              </a>
            ) : (
              <span className="text-sm text-gray-600">No price found</span>
            )}
          </Figure>
        )}
        {result && (
          <Figure label="Difference" className="col-span-2 md:col-span-1">
            <span
              className={`font-semibold tabular-nums ${result.saves ? "text-green-700" : "text-amber-700"}`}
            >
              {result.text}
            </span>
          </Figure>
        )}
        <Figure
          label="Shop prices, before refund"
          className="col-span-2 md:col-span-1"
        >
          <ul className="text-sm">
            {[best, ...others].map((item) => (
              <li key={item.shop}>
                <ListingLink
                  url={item.url}
                  details={{
                    shop: SHOP_NAMES[item.shop],
                    model: item.model,
                    model_type: item.modelType,
                    chipset: item.category,
                    configuration: item.configuration,
                    product_line: item.productLine,
                    price_vnd: item.vndPrice,
                    final_price: item.finalPrice,
                    currency: "INR",
                  }}
                  className="inline-block py-1 text-blue-700 underline-offset-4 hover:underline"
                >
                  {SHOP_NAMES[item.shop]}{" "}
                  <span className="tabular-nums">{dong(item.vndPrice)}</span>
                </ListingLink>
              </li>
            ))}
          </ul>
        </Figure>
      </dl>
    </li>
  );
}

export default async function ModelPage({ params }) {
  const { page, rows, heading } = await load(params);
  const shown = rows.slice(0, MAX_ROWS);
  const showIndia = rows.some((row) => row.india);
  // The oldest of the prices shown, so the date never flatters any of them.
  const checked = shown
    .flatMap((row) => [row.best, ...row.others])
    .map((item) => item.scrapedAt)
    .filter(Boolean)
    .sort()[0];

  return (
    <main className="min-h-screen bg-gray-50">
      <header className="bg-black px-4 pb-16 pt-6 text-white">
        <div className="mx-auto max-w-4xl">
          <Link
            href="/"
            className="inline-flex items-center gap-2 py-2 text-sm text-gray-300 hover:text-white"
          >
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            All Mac and iPhone prices
          </Link>
          <h1
            className={`${instrumentSerif.className} mt-4 text-balance text-4xl md:text-5xl`}
          >
            {heading}
          </h1>
          {rows.length > 0 && (
            <p className="mt-4 max-w-2xl text-gray-300">
              {summary(page, rows)}
            </p>
          )}
        </div>
      </header>

      <div className="px-4 pb-12">
        <div className="mx-auto -mt-8 max-w-4xl rounded-2xl bg-white p-5 shadow-lg md:p-8">
          {shown.length > 0 ? (
            <>
              <h2 className="sr-only">Prices by configuration</h2>
              <ul className="-my-5 divide-y divide-gray-200">
                {shown.map((row) => (
                  <ConfigurationRow
                    key={row.label}
                    row={row}
                    showIndia={showIndia}
                  />
                ))}
              </ul>
            </>
          ) : (
            <p className="text-gray-600">
              No shop we track lists the {page.name} right now.
            </p>
          )}

          <Link
            href={fullListUrl(page)}
            className="mt-8 inline-block rounded-lg bg-blue-600 px-5 py-3 text-sm font-semibold text-white transition-colors hover:bg-blue-700"
          >
            {rows.length > MAX_ROWS
              ? `See all ${rows.length} configurations`
              : "Compare in the full list"}
          </Link>

          <div className="mt-8 space-y-2 border-t border-gray-200 pt-6 text-sm text-gray-600">
            <h2 className="font-semibold text-gray-900">Before you buy</h2>
            <p>
              Foreign passport holders get about{" "}
              {(refundShareOfPrice() * 100).toFixed(1)}% back at the airport.
              Ask the shop for a VAT refund invoice before you pay.
            </p>
            <p>
              Indian cards often add about 4.13% when used abroad. These prices
              leave that out.
            </p>
            {showIndia && page.productLine === "mac" && (
              <p>
                Indian prices are Apple&apos;s official ones for the same
                configuration. Indian shops may charge less.
              </p>
            )}
            <p>
              Prices change often, so confirm the price and stock with the shop.
              {checked && ` Prices were last checked ${day(checked)} or later.`}
            </p>
          </div>

          <ModelLinks title="Other popular models" except={page.slug} />
        </div>
      </div>
    </main>
  );
}
