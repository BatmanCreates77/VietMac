import { vatPercentOn, vatRefundFor } from "@/lib/vat-refund";

import { readFileSync } from "fs";
import { join } from "path";

// Load the scraper's output: { products, timestamp }
function loadScrapedData() {
  try {
    const filePath = join(
      process.cwd(),
      "macbook_scraper",
      "output",
      "latest_products.json",
    );
    const data = JSON.parse(readFileSync(filePath, "utf-8"));
    return { products: data.products || [], timestamp: data.timestamp || null };
  } catch (error) {
    console.error("Error loading scraped data:", error.message);
    return { products: [], timestamp: null };
  }
}

// Best Indian price per iPhone model + storage (india_prices.py), keyed
// "iPhone 18 Pro 256GB". Each entry carries when its source was checked:
// Indian prices change daily, so the page always shows that date.
function loadIndiaPrices() {
  try {
    const filePath = join(
      process.cwd(),
      "macbook_scraper",
      "output",
      "india_prices.json",
    );
    const data = JSON.parse(readFileSync(filePath, "utf-8"));
    const india = {};
    // Macs: Apple India's official price per exact configuration, under the
    // keys macKey() below builds.
    const macs = data.sources?.["Apple India (Mac)"];
    for (const offer of macs?.offers || []) {
      india[offer.key] = {
        price: offer.price,
        source: "Apple India",
        url: offer.url,
        checkedAt: macs.checked_at,
      };
    }
    for (const [key, entry] of Object.entries(data.products || {})) {
      india[key] = {
        price: entry.best_price,
        source: entry.best_source,
        url: entry.best_url,
        checkedAt: data.sources?.[entry.best_source]?.checked_at || data.timestamp,
      };
    }
    return india;
  } catch (error) {
    console.error("Error loading India prices:", error.message);
    return {};
  }
}

// The Mac's exact configuration, in the same form as mac_key() in
// india_prices.py. Null when a part is unknown, so that only identical
// machines are ever compared.
function macKey(item) {
  if (item.modelType === "MacBook Neo") {
    return item.storage ? `MacBook Neo|${item.storage}` : null;
  }
  const { modelType, category, gpuCores, ramGb, storage } = item;
  const screen = item.screenSize.replace('"', "");
  const hasScreen = !["Mac mini", "Mac Studio"].includes(modelType);
  if (!gpuCores || !ramGb || !storage || (hasScreen && !screen)) return null;
  // Apple India lists no PROLED XDR configurations.
  if (/\bXDR\b/i.test(item.configuration)) return null;
  const glass = /\bnano\b/i.test(item.configuration) ? "nano" : "standard";
  return [modelType, category, screen, gpuCores, ramGb, storage, glass].join(
    "|",
  );
}

// Transform scraped product to marketplace product format
function transformScrapedProduct(product) {
  const modelName = product.model || "";
  const modelLower = modelName.toLowerCase();
  const specs = product.specs || {};
  // Data written before iPhones were added has no product_line: all Macs.
  const productLine = product.product_line || "mac";
  const common = {
    productLine,
    configuration: modelName, // Use full original name as configuration
    id: modelName.toLowerCase().replace(/\s+/g, "-").substring(0, 100),
    vndPrice: product.price_vnd,
    url: product.url,
    available: true,
    shop: product.shop,
    storage: specs.storage_display || "",
    storageGb: specs.storage_gb || null,
    scrapedAt: product.scraped_at || null,
    // True when this shop's latest scrape failed and these are its
    // last-known-good prices carried forward by the scraper.
    stale: Boolean(product.stale),
  };

  if (productLine === "iphone") {
    const modelType = specs.model_type || "iPhone";
    return {
      ...common,
      model: modelType,
      modelType,
      screenSize: "",
      category: "",
    };
  }

  // Prefer the scraper's parsed specs; the name-based guesses below are only
  // a fallback (a bare "pro" check misfiles "MacBook Neo ... A18 Pro").
  let modelType = specs.model_type || "MacBook";
  if (!specs.model_type) {
    if (modelLower.includes("air")) modelType = "MacBook Air";
    else if (modelLower.includes("pro")) modelType = "MacBook Pro";
  }

  let screenSize = specs.screen_size || "";
  if (!screenSize) {
    if (modelType === "MacBook Air") {
      if (modelLower.includes("13")) screenSize = '13"';
      else if (modelLower.includes("15")) screenSize = '15"';
    } else if (modelType === "MacBook Pro") {
      if (modelLower.includes("14")) screenSize = '14"';
      else if (modelLower.includes("16")) screenSize = '16"';
    }
  }

  let category = "Unknown";
  if (specs.chip) {
    category = specs.chip_variant ? `${specs.chip} ${specs.chip_variant}` : specs.chip;
  } else {
    const chip = modelName.match(/\b(M[1-9]|A1[89])(?:\s*(Pro|Max|Ultra)\b)?/i);
    if (chip) {
      category = chip[2]
        ? `${chip[1].toUpperCase()} ${chip[2][0].toUpperCase()}${chip[2].slice(1).toLowerCase()}`
        : chip[1].toUpperCase();
    } else if (modelType === "MacBook Neo") {
      category = "A18 Pro";
    }
  }

  return {
    ...common,
    model: screenSize ? `${modelType} ${screenSize}` : modelType,
    modelType: modelType,
    screenSize: screenSize,
    category: category,
    gpuCores: specs.gpu_cores || null,
    ramGb: specs.ram_gb || null,
  };
}

// Filter out used/refurbished products and invalid prices
function filterValidProducts(products) {
  return products.filter((p) => {
    // Filter out used MacBooks (keywords: Cũ, Trôi BH, Like New, Refurbished)
    const modelLower = (p.model || "").toLowerCase();
    const rawNameLower = (p.raw_name || "").toLowerCase();
    const isUsed =
      modelLower.includes("cũ") ||
      modelLower.includes("trôi bh") ||
      modelLower.includes("like new") ||
      modelLower.includes("refurbished") ||
      rawNameLower.includes("cũ") ||
      rawNameLower.includes("trôi bh");

    // Filter out invalid prices (less than 1 million VND)
    const hasValidPrice = p.price_vnd && p.price_vnd >= 1000000;

    return !isUsed && hasValidPrice;
  });
}

// A price this old may no longer be what the shop charges, so it isn't shown.
const MAX_PRICE_AGE_DAYS = 7;

// scraped_at is the scraper's local (Indian) time, written without a zone.
function scrapedTime(product) {
  const time = Date.parse(`${product.scraped_at}+05:30`);
  return Number.isNaN(time) ? null : time;
}

// How long the page mentions a shop it no longer has prices for.
const MENTION_OUTDATED_DAYS = 30;
const DAY_MS = 24 * 60 * 60 * 1000;

// Splits off outdated prices. `outdated` has one entry per shop and product
// line; lastChecked (ms) is when its newest hidden price was read.
function splitByAge(products, now = Date.now()) {
  const cutoff = now - MAX_PRICE_AGE_DAYS * DAY_MS;
  const recent = [];
  const outdated = {};
  for (const product of products) {
    const time = scrapedTime(product);
    if (time !== null && time >= cutoff) {
      recent.push(product);
      continue;
    }
    const productLine = product.product_line || "mac";
    const entry = (outdated[`${product.shop}/${productLine}`] ||= {
      shop: product.shop,
      productLine,
      lastChecked: null,
    });
    entry.lastChecked = Math.max(entry.lastChecked ?? 0, time ?? 0) || null;
  }
  return {
    recent,
    outdated: Object.values(outdated).filter(
      (entry) => entry.lastChecked >= now - MENTION_OUTDATED_DAYS * DAY_MS,
    ),
  };
}

// Marketplace prices, from scraped data only. A shop with no scraped data
// (TopZone today — its site is unreachable from the scraper's network)
// returns an empty list: invented "estimate" prices used to be shown in
// their place, unlabeled, as if they were that shop's real prices.
function getMarketplacePrices(scrapedProducts) {
  const valid = filterValidProducts(scrapedProducts);
  const forShop = (shop) =>
    valid.filter((p) => p.shop === shop).map(transformScrapedProduct);

  return {
    fptShop: forShop("fptshop"),
    shopDunk: forShop("shopdunk"),
    topZone: forShop("topzone"),
    cellphones: forShop("cellphones"),
  };
}

const SUPPORTED_CURRENCIES = ["INR", "USD", "EUR"];
const RATE_CACHE_MS = 60 * 60 * 1000;
const rateCache = new Map(); // currency -> { rate, source, fetchedAt }

// Wise's live mid-market rate, from the JSON feed its own converter uses
// (e.g. {"source":"INR","target":"VND","value":270.238,...}).
async function getWiseRate(currency) {
  const response = await fetch(
    `https://wise.com/rates/live?source=${currency}&target=VND`,
    { headers: { Accept: "application/json" } },
  );
  if (!response.ok) throw new Error(`Wise HTTP ${response.status}`);
  const data = await response.json();
  if (!(data.value > 0)) throw new Error("Wise returned no rate");
  return data.value;
}

async function getFallbackRate(currency) {
  const response = await fetch(
    `https://api.exchangerate-api.com/v4/latest/${currency}`,
  );
  const data = await response.json();
  if (!(data.rates?.VND > 0)) throw new Error("ExchangeRate-API returned no rate");
  return data.rates.VND;
}

// Returns { rate, source }: source is "Wise", "ExchangeRate-API" or
// "fallback", and the page only credits Wise when it really is Wise.
// Cached for an hour per currency so page loads don't hit Wise each time.
async function getExchangeRate(currency) {
  const cached = rateCache.get(currency);
  if (cached && Date.now() - cached.fetchedAt < RATE_CACHE_MS) return cached;

  let result;
  try {
    result = { rate: await getWiseRate(currency), source: "Wise" };
  } catch (wiseError) {
    console.warn(`Wise rate unavailable for ${currency}:`, wiseError.message);
    try {
      result = { rate: await getFallbackRate(currency), source: "ExchangeRate-API" };
    } catch (error) {
      console.error("Exchange rate error:", error.message);
      const fallbackRates = { INR: 270, USD: 26000, EUR: 30000 };
      return { rate: fallbackRates[currency], source: "fallback" };
    }
  }
  rateCache.set(currency, { ...result, fetchedAt: Date.now() });
  return result;
}

function calculatePrices(priceData, exchangeRate) {
  return priceData.map((item) => {
    if (!item.vndPrice) {
      return {
        ...item,
        convertedPrice: null,
        vatRefund: null,
        finalPrice: null,
      };
    }

    const convertedPrice = item.vndPrice / exchangeRate;
    const vatRefund = vatRefundFor(convertedPrice);
    const finalPrice = convertedPrice - vatRefund;

    return {
      ...item,
      convertedPrice: Math.round(convertedPrice),
      vatRefund: Math.round(vatRefund),
      finalPrice: Math.round(finalPrice),
    };
  });
}

// Every current price, converted and with the VAT refund taken off. Used by
// /api/macbook-prices and by the model pages, so both always agree.
export async function getPrices(requestedCurrency = "INR") {
  const requested = requestedCurrency.toUpperCase();
  const currency = SUPPORTED_CURRENCIES.includes(requested) ? requested : "INR";
  const { rate: exchangeRate, source: rateSource } =
    await getExchangeRate(currency);

  const scraped = loadScrapedData();
  const { recent, outdated } = splitByAge(scraped.products);
  const marketplacePrices = getMarketplacePrices(recent);
  const india = loadIndiaPrices();
  for (const products of Object.values(marketplacePrices)) {
    for (const item of products) {
      const key =
        item.productLine === "iphone"
          ? `${item.modelType} ${item.storage}`
          : macKey(item);
      item.india = india[key] || null;
    }
  }

  const fptWithConverted = calculatePrices(
    marketplacePrices.fptShop,
    exchangeRate,
  );
  const shopDunkWithConverted = calculatePrices(
    marketplacePrices.shopDunk,
    exchangeRate,
  );
  const topZoneWithConverted = calculatePrices(
    marketplacePrices.topZone,
    exchangeRate,
  );
  const cellphonesWithConverted = calculatePrices(
    marketplacePrices.cellphones,
    exchangeRate,
  );

  const scrapedCount = Object.values(marketplacePrices).reduce(
    (sum, products) => sum + products.length,
    0,
  );

  return {
    success: true,
    marketplaces: {
      fptShop: fptWithConverted,
      shopDunk: shopDunkWithConverted,
      topZone: topZoneWithConverted,
      cellphones: cellphonesWithConverted,
    },
    exchangeRate: exchangeRate,
    rateSource,
    currency,
    vatPercent: vatPercentOn(),
    timestamp: new Date().toISOString(),
    source: "Scraped from retailer websites",
    scrapedProductsCount: scrapedCount,
    // Shops whose prices are hidden for being too old.
    outdatedShops: outdated,
    // When the scraper last ran (its local time, as the scraper wrote
    // it) — not the time of this request.
    lastScraped: scraped.timestamp,
  };
}
