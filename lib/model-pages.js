// The models that get their own page at /prices/<slug>. Kept to the ones
// visitors look for: they drew about 80% of shop clicks in Oct-Dec 2026. Pages
// for rarely clicked models would be thin and only add clutter.
//
// `match` is compared with the fields lib/prices.js gives each listing.
export const MODEL_PAGES = [
  iphone("iphone-18-pro", "iPhone 18 Pro"),
  iphone("iphone-18-pro-max", "iPhone 18 Pro Max"),
  iphone("iphone-17", "iPhone 17"),
  iphone("iphone-17-pro", "iPhone 17 Pro"),
  iphone("iphone-17-pro-max", "iPhone 17 Pro Max"),
  mac("macbook-air-m5", "MacBook Air", "M5"),
  // Third most searched Mac on Google (Oct-Dec 2026), after Air and Pro.
  {
    slug: "macbook-neo",
    name: "MacBook Neo",
    productLine: "mac",
    match: { modelType: "MacBook Neo" },
  },
  mac("macbook-pro-m5", "MacBook Pro", "M5"),
  mac("macbook-pro-m5-pro", "MacBook Pro", "M5 Pro"),
  mac("macbook-pro-m6", "MacBook Pro", "M6"),
  mac("mac-mini-m6", "Mac mini", "M6"),
];

function iphone(slug, modelType) {
  return { slug, name: modelType, productLine: "iphone", match: { modelType } };
}

function mac(slug, modelType, category) {
  return {
    slug,
    name: `${modelType} ${category}`,
    productLine: "mac",
    match: { modelType, category },
  };
}

// Same limit as hidden Vietnamese prices (lib/prices.js).
const MAX_INDIA_AGE_MS = 7 * 24 * 60 * 60 * 1000;

// What a buyer chooses between. Listings that leave out the RAM or storage
// can't be compared like for like, so they stay on the full list only.
function configurationOf(item) {
  if (item.productLine === "iphone") return item.storage || null;
  if (!item.ramGb || !item.storage) return null;
  // One chip and screen; not every shop repeats the GPU in the name.
  if (item.modelType === "MacBook Neo") {
    return `${item.ramGb}GB RAM · ${item.storage}`;
  }
  const name = item.configuration;
  return [
    item.screenSize,
    item.gpuCores && `${item.gpuCores}-core GPU`,
    `${item.ramGb}GB RAM`,
    item.storage,
    /\bXDR\b/i.test(name) && "PROLED XDR",
    /\bnano\b/i.test(name) && "nano-texture",
  ]
    .filter(Boolean)
    .join(" · ");
}

// One row per configuration, cheapest first: each shop's lowest price for it
// and, for iPhones, the best recent price in India.
export function configurationRows(page, marketplaces, now = Date.now()) {
  const rows = new Map();
  for (const item of Object.values(marketplaces).flat()) {
    const matches = Object.entries(page.match).every(
      ([field, value]) => item[field] === value,
    );
    const label = matches && item.finalPrice ? configurationOf(item) : null;
    if (!label) continue;
    if (!rows.has(label)) rows.set(label, { label, offers: new Map() });
    const { offers } = rows.get(label);
    const known = offers.get(item.shop);
    if (!known || item.finalPrice < known.finalPrice) {
      offers.set(item.shop, item);
    }
  }
  return [...rows.values()]
    .map(({ label, offers }) => {
      const sorted = [...offers.values()].sort(
        (a, b) => a.finalPrice - b.finalPrice,
      );
      const { india } = sorted[0];
      const indiaIsRecent =
        india &&
        now - Date.parse(`${india.checkedAt}+05:30`) < MAX_INDIA_AGE_MS;
      return {
        label,
        best: sorted[0],
        others: sorted.slice(1),
        india: indiaIsRecent ? india : null,
      };
    })
    .sort((a, b) => a.best.finalPrice - b.best.finalPrice);
}

// The home page's full list, filtered to this model.
export function fullListUrl(page) {
  const params = new URLSearchParams();
  if (page.productLine !== "mac") params.set("tab", page.productLine);
  params.set("model", page.match.modelType);
  if (page.match.category) params.set("chip", page.match.category);
  return `/?${params}`;
}
