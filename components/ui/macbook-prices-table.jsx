"use client";

import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";
import { useState, useEffect } from "react";
import { Check, ChevronDown, ChevronUp } from "lucide-react";
import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from "@/components/ui/command";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { vatPercentOn, vatRefundFor } from "@/lib/vat-refund";

// Filter option ordering.
const MAC_MODEL_ORDER = [
  "MacBook Neo",
  "MacBook Air",
  "MacBook Pro",
  "Mac mini",
  "iMac",
  "Mac Studio",
  "Mac Pro",
];
const rankIn = (order, value) =>
  order.includes(value) ? order.indexOf(value) : order.length;
const CHIP_VARIANT_ORDER = ["", "Pro", "Max", "Ultra"];
// "M5 Pro" -> [5, 1]; non-M chips (A18 Pro) sort after every M chip.
const chipSortKey = (chip) => {
  const match = chip.match(/^M(\d+)\s*(\w*)$/);
  if (!match) return [Infinity, 0];
  return [Number(match[1]), rankIn(CHIP_VARIANT_ORDER, match[2])];
};
const compareChips = (a, b) => {
  const [genA, variantA] = chipSortKey(a);
  const [genB, variantB] = chipSortKey(b);
  return genA - genB || variantA - variantB || a.localeCompare(b);
};
// "1TB" -> 1024, so storage sorts by size rather than as text.
const storageGb = (size) => {
  const match = size.match(/^(\d+)\s*(GB|TB)$/i);
  if (!match) return Infinity;
  return Number(match[1]) * (match[2].toUpperCase() === "TB" ? 1024 : 1);
};
// Newest first: "iPhone 18 Pro Max" before "iPhone 18 Pro" before
// "iPhone 17". Named models sit next to the generation they launched with.
const IPHONE_NAMED_GENERATION = { Duo: 18.5, Air: 17.5, SE: 0 };
const IPHONE_VARIANT_ORDER = ["Pro Max", "Pro", "Plus", "", "e", "mini"];
const iphoneSortKey = (model) => {
  const match = model.match(/^iPhone\s+(\d+)(e?)\s*(.*)$/);
  if (match) {
    const variant = match[2] || match[3];
    return [Number(match[1]), rankIn(IPHONE_VARIANT_ORDER, variant)];
  }
  const named = model.replace(/^iPhone\s+/, "");
  return [IPHONE_NAMED_GENERATION[named] ?? -1, 0];
};
const compareIphones = (a, b) => {
  const [genA, variantA] = iphoneSortKey(a);
  const [genB, variantB] = iphoneSortKey(b);
  return genB - genA || variantA - variantB || a.localeCompare(b);
};

// How new a product generation is, for the "Newest models first" sort.
// iPhones by generation, with Air and Duo grouped into the generation they
// launched beside (so the pre-order Duo doesn't outrank every iPhone 18 by
// itself); within a generation the cheapest comes first. Macs by chip
// generation. MacBook Neo's A18 Pro launched in 2026 alongside the M5
// Macs, so it ranks with M5.
const generationOf = (item) => {
  if (item.productLine === "iphone") {
    return Math.floor(iphoneSortKey(item.modelType)[0]);
  }
  const chip = item.category || "";
  const m = chip.match(/^M(\d+)/);
  if (m) return Number(m[1]);
  return /^A\d+/.test(chip) ? 5 : 0;
};

// What paying by card abroad adds on top of the price (the bank's foreign
// currency markup). Indian cards charge 18% GST on that markup, so the
// common 3.5% becomes 3.5 x 1.18 = 4.13%. Default is no fee, so prices only
// change when a visitor picks one.
const CARD_FEE_OPTIONS = [
  { value: "0", percent: 0, label: "No fee (cash / zero-forex card)" },
  { value: "1", percent: 1, label: "1% (premium travel card)" },
  { value: "2", percent: 2, label: "2%" },
  { value: "3", percent: 3, label: "3% (typical non-Indian card)" },
  { value: "4.13", percent: 4.13, label: "4.13% (Indian card: 3.5% + GST)" },
];
const CARD_FEE_STORAGE_KEY = "vietmac.cardFee";

// Filters per product line. `field` is the row property filtered on;
// `event`/`prop` keep the PostHog names analytics already records.
const FILTERS = {
  mac: [
    {
      field: "modelType",
      label: "Model",
      prop: "model",
      event: "filter_model_selected",
      width: "md:w-[180px]",
      compare: (a, b) =>
        rankIn(MAC_MODEL_ORDER, a) - rankIn(MAC_MODEL_ORDER, b),
    },
    {
      field: "screenSize",
      label: "Screen Size",
      prop: "screen_size",
      event: "filter_screen_size_selected",
      width: "md:w-[140px]",
      compare: (a, b) => parseFloat(a) - parseFloat(b),
    },
    {
      field: "category",
      label: "Chipset",
      prop: "chipset",
      event: "filter_chipset_selected",
      width: "md:w-[140px]",
      compare: compareChips,
      // "New" badge on the latest base M chip.
      isNew: (value, options) =>
        value === options.filter((chip) => /^M\d+$/.test(chip)).at(-1),
    },
  ],
  iphone: [
    {
      field: "modelType",
      label: "Model",
      prop: "model",
      event: "filter_model_selected",
      width: "md:w-[200px]",
      compare: compareIphones,
    },
    {
      field: "storage",
      label: "Storage",
      prop: "storage",
      event: "filter_storage_selected",
      width: "md:w-[140px]",
      compare: (a, b) => storageGb(a) - storageGb(b),
    },
  ],
};

function MacBookPricesTable({
  data,
  currency,
  analytics,
  productLine = "mac",
  initialFilters,
}) {
  const filters = FILTERS[productLine] || FILTERS.mac;
  // India comparison: iPhones only (india_prices.py covers iPhones), and
  // only in rupees, the currency the Indian prices are in.
  // Hidden entirely when no India data has been published yet.
  const showIndia =
    productLine === "iphone" &&
    currency === "INR" &&
    data.some((item) => item.india);
  // { field: selected value }; a missing field means "All". Reset by the
  // parent remounting this table (key) when the product tab changes.
  const [selected, setSelected] = useState(initialFilters || {});
  const valueOf = (field) => selected[field] || "All";

  const selectFilter = (filter, value) => {
    const next = { ...selected, [filter.field]: value };
    setSelected(next);
    if (value !== "All") {
      const properties = { product_line: productLine };
      for (const f of filters) properties[f.prop] = next[f.field] || "All";
      analytics?.capture(filter.event, properties);
    }
  };

  // Options are built from the data, so a new model, chip or storage size
  // shows up without a code change.
  const optionsFor = (filter) => {
    const values = new Set(
      data
        .map((item) => item[filter.field])
        .filter((v) => v && v !== "Unknown"),
    );
    return ["All", ...[...values].sort(filter.compare)];
  };

  // Newest first by default: sorting by price alone put iPhone 11 and M2
  // Macs at the top (feedback on r/AppleIndia).
  const [sortOrder, setSortOrder] = useState("newest");
  const [isMobile, setIsMobile] = useState(false);
  const [bargainDiscount, setBargainDiscount] = useState(0); // 0-10% typical bargaining discount
  const [showBargainSlider, setShowBargainSlider] = useState(false);
  const [cardFee, setCardFee] = useState("0");
  const cardFeePercent =
    CARD_FEE_OPTIONS.find((o) => o.value === cardFee)?.percent ?? 0;

  // Remember the visitor's payment choice on this device.
  useEffect(() => {
    try {
      const saved = localStorage.getItem(CARD_FEE_STORAGE_KEY);
      if (CARD_FEE_OPTIONS.some((o) => o.value === saved)) setCardFee(saved);
    } catch {}
  }, []);

  const selectCardFee = (value) => {
    setCardFee(value);
    analytics?.capture("card_fee_selected", { card_fee_percent: value });
    try {
      localStorage.setItem(CARD_FEE_STORAGE_KEY, value);
    } catch {}
  };
  const [showFilters, setShowFilters] = useState(false);

  const getCurrencySymbol = (currency) => {
    const symbols = {
      INR: "₹",
      USD: "$",
      EUR: "€",
    };
    return symbols[currency] || currency;
  };

  // Detect mobile screen size
  useEffect(() => {
    const checkMobile = () => {
      setIsMobile(window.innerWidth < 768);
    };
    checkMobile();
    window.addEventListener("resize", checkMobile);
    return () => window.removeEventListener("resize", checkMobile);
  }, []);

  const filterAndSortData = () => {
    let filtered = data.filter((item) =>
      filters.every(
        (f) => valueOf(f.field) === "All" || item[f.field] === valueOf(f.field),
      ),
    );

    // Apply bargaining discount to prices
    filtered = filtered.map((item) => {
      if (!item.vndPrice) return item;

      // Calculate bargain discount in VND (not converted currency)
      const discountAmountVND = item.vndPrice * (bargainDiscount / 100);
      const bargainedPriceVND = item.vndPrice - discountAmountVND;

      // The refund is a share of what is actually paid, so it follows the
      // bargained price (in the selected currency).
      const paidConverted = item.convertedPrice * (1 - bargainDiscount / 100);
      const vatRefund = vatRefundFor(paidConverted);
      // The card fee is charged on what goes on the card; the refund is
      // paid back in VND cash at the airport, so it carries no card fee.
      const cardFeeAmount = paidConverted * (cardFeePercent / 100);
      const finalPrice = paidConverted + cardFeeAmount - vatRefund;

      return {
        ...item,
        bargainedPriceVND: Math.round(bargainedPriceVND),
        bargainDiscountVND: Math.round(discountAmountVND),
        vatRefund: Math.round(vatRefund),
        cardFeeAmount: Math.round(cardFeeAmount),
        finalPrice: Math.round(finalPrice),
      };
    });

    if (sortOrder === "newest") {
      filtered = [...filtered].sort(
        (a, b) =>
          generationOf(b) - generationOf(a) ||
          (a.finalPrice || 0) - (b.finalPrice || 0),
      );
    } else if (sortOrder === "low-to-high") {
      filtered = [...filtered].sort(
        (a, b) => (a.finalPrice || 0) - (b.finalPrice || 0),
      );
    } else if (sortOrder === "high-to-low") {
      filtered = [...filtered].sort(
        (a, b) => (b.finalPrice || 0) - (a.finalPrice || 0),
      );
    }

    return filtered;
  };

  const filteredData = filterAndSortData();

  // Find min and max final prices
  const finalPrices = filteredData
    .map((item) => item.finalPrice)
    .filter((price) => price != null);
  const minPrice = Math.min(...finalPrices);
  const maxPrice = Math.max(...finalPrices);

  const getPriceHighlightClass = (finalPrice) => {
    if (!finalPrice || finalPrices.length === 0) return "";
    if (finalPrice === minPrice) return "bg-green-50";
    if (finalPrice === maxPrice) return "bg-red-50";
    return "";
  };

  return (
    <div className="bg-white rounded-lg shadow-table-shadow overflow-hidden">
      <div className="flex flex-col gap-4 p-4 bg-white border-b border-gray-200">
        {/* Bargaining Toggle */}
        <div className="flex items-center justify-between p-3 bg-gray-50 rounded-lg border border-gray-200">
          <div className="flex items-center gap-3">
            <span className="text-sm font-medium text-gray-700">
              💰 Did you bargain at the store?
            </span>
            {showBargainSlider && bargainDiscount > 0 && (
              <Badge
                variant="outline"
                className="bg-yellow-100 text-yellow-800 border-yellow-300"
              >
                -{bargainDiscount}% OFF
              </Badge>
            )}
          </div>
          <button
            onClick={() => {
              const newState = !showBargainSlider;
              analytics?.capture("bargain_toggle_clicked", {
                enabled: newState,
              });
              setShowBargainSlider(newState);
              if (showBargainSlider) {
                setBargainDiscount(0);
              }
            }}
            className={cn(
              "relative inline-flex h-6 w-11 items-center rounded-full transition-all duration-300 hover:scale-110",
              showBargainSlider ? "bg-blue-600" : "bg-gray-300",
            )}
          >
            <span
              className={cn(
                "inline-block h-4 w-4 transform rounded-full bg-white transition-all duration-300 shadow-md",
                showBargainSlider ? "translate-x-6" : "translate-x-1",
              )}
            />
          </button>
        </div>

        {/* Bargaining Discount Slider - Collapsible */}
        {showBargainSlider && (
          <div className="w-full bg-gradient-to-r from-blue-50 to-indigo-50 rounded-lg p-4 border border-blue-200">
            <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-3">
              <div className="flex-1">
                <div className="flex items-center gap-2 mb-2">
                  <span className="text-sm font-semibold text-gray-900">
                    Adjust Your Bargaining Discount
                  </span>
                </div>
                <p className="text-xs text-gray-600">
                  Typical discounts: 2-5% (average negotiation) or 5-10%
                  (skilled bargaining)
                </p>
              </div>
              <div className="flex items-center gap-4 md:min-w-[300px]">
                <input
                  type="range"
                  min="0"
                  max="10"
                  step="0.5"
                  value={bargainDiscount}
                  onChange={(e) =>
                    setBargainDiscount(parseFloat(e.target.value))
                  }
                  className="flex-1 h-2 bg-blue-200 rounded-lg appearance-none cursor-pointer accent-blue-600"
                />
                <div className="text-right min-w-[60px]">
                  <div className="text-lg font-bold text-blue-600">
                    {bargainDiscount}%
                  </div>
                  <div className="text-xs text-gray-500">discount</div>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Card / forex fee */}
        <div className="flex flex-col gap-2 p-3 bg-gray-50 rounded-lg border border-gray-200 md:flex-row md:items-center md:justify-between">
          <label
            htmlFor="card-fee"
            className="text-sm font-medium text-gray-700"
          >
            💳 How will you pay?
            <span className="block text-xs font-normal text-gray-500">
              Card forex fees are added to the estimated price
            </span>
          </label>
          <Select value={cardFee} onValueChange={selectCardFee}>
            <SelectTrigger id="card-fee" className="w-full md:w-[340px]">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {CARD_FEE_OPTIONS.map((option) => (
                <SelectItem key={option.value} value={option.value}>
                  {option.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        {/* Filter Accordion - Mobile Only */}
        <div className="md:hidden border border-gray-200 rounded-lg overflow-hidden">
          {/* Accordion Header */}
          <button
            onClick={() => setShowFilters(!showFilters)}
            className="w-full flex justify-between items-center p-4 bg-white hover:bg-gray-50 transition-colors"
          >
            <span className="text-sm font-semibold text-gray-700">Filters</span>
            {showFilters ? (
              <ChevronUp className="h-5 w-5 text-gray-600" />
            ) : (
              <ChevronDown className="h-5 w-5 text-gray-600" />
            )}
          </button>

          {/* Accordion Content */}
          {showFilters && (
            <div className="p-4 bg-white border-t border-gray-200 animate-in fade-in slide-in-from-top-2 duration-300">
              <div className="flex flex-col md:flex-row gap-4 items-start md:items-center justify-between">
                <div className="flex flex-col md:flex-row gap-3 w-full md:w-auto">
                  {filters.map((filter) => (
                    <FilterSelect
                      key={filter.field}
                      filter={filter}
                      value={valueOf(filter.field)}
                      options={optionsFor(filter)}
                      onChange={(value) => selectFilter(filter, value)}
                    />
                  ))}
                </div>

                <div className="flex gap-3 w-full md:w-auto">
                  {/* Sort Dropdown */}
                  <div className="flex flex-col gap-2 w-full md:w-auto">
                    <div className="text-sm font-semibold text-gray-700">
                      Sort
                    </div>
                    <Select value={sortOrder} onValueChange={setSortOrder}>
                      <SelectTrigger className="w-full md:w-[180px]">
                        <SelectValue placeholder="Sort by price" />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="newest">
                          Newest models first
                        </SelectItem>
                        <SelectItem value="low-to-high">
                          Price: Low to High
                        </SelectItem>
                        <SelectItem value="high-to-low">
                          Price: High to Low
                        </SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Filter Dropdowns - Desktop Only */}
        <div className="hidden md:flex flex-row gap-4 items-center justify-between">
          <div className="flex flex-row gap-3">
            {filters.map((filter) => (
              <FilterSelect
                key={filter.field}
                filter={filter}
                value={valueOf(filter.field)}
                options={optionsFor(filter)}
                onChange={(value) => selectFilter(filter, value)}
              />
            ))}
          </div>

          {/* Sort Dropdown */}
          <div className="flex flex-col gap-2">
            <div className="text-sm font-semibold text-gray-700">Sort</div>
            <Select value={sortOrder} onValueChange={setSortOrder}>
              <SelectTrigger className="w-[180px]">
                <SelectValue placeholder="Sort by price" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="newest">Newest models first</SelectItem>
                <SelectItem value="low-to-high">Price: Low to High</SelectItem>
                <SelectItem value="high-to-low">Price: High to Low</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </div>
      </div>

      {/* Mobile Card View */}
      {isMobile ? (
        <div className="space-y-4 p-4">
          {filteredData.length ? (
            filteredData.map((item, idx) => (
              <a
                key={`${item.shop}-${item.id}-${idx}`}
                href={item.url}
                target="_blank"
                rel="noopener noreferrer"
                onClick={() => {
                  analytics?.capture("macbook_listing_clicked", {
                    shop: item.shop,
                    model: item.model,
                    model_type: item.modelType,
                    screen_size: item.screenSize,
                    category: item.category,
                    chipset: item.category,
                    configuration: item.configuration,
                    product_line: item.productLine,
                    price_vnd: item.vndPrice,
                    price_converted: item.convertedPrice,
                    final_price: item.finalPrice,
                    vat_refund: item.vatRefund,
                    bargain_discount: bargainDiscount,
                    card_fee_percent: cardFeePercent,
                    currency: currency,
                    device: "mobile",
                  });
                }}
                className={cn(
                  "block border-0 rounded-xl p-5 space-y-4 shadow-lg ring-1 ring-gray-200/50 hover:shadow-xl hover:scale-[1.02] hover:-translate-y-1 transition-all duration-300 cursor-pointer",
                  getPriceHighlightClass(item.finalPrice) ||
                    "bg-white/95 backdrop-blur-md",
                )}
              >
                <div className="flex justify-between items-start">
                  <div className="flex flex-col gap-2">
                    <div className="flex gap-2 items-center flex-wrap">
                      <Badge
                        className={cn(
                          "w-fit transition-all duration-200 hover:scale-105",
                          item.shop === "FPT Shop" && "bg-blue-500 text-white",
                          item.shop === "ShopDunk" &&
                            "bg-purple-500 text-white",
                          item.shop === "TopZone" && "bg-green-500 text-white",
                          item.shop === "CellphoneS" &&
                            "bg-orange-500 text-white",
                        )}
                      >
                        {item.shop}
                      </Badge>
                    </div>
                    <Badge
                      variant="outline"
                      className="w-fit transition-all duration-200 hover:scale-105"
                    >
                      {item.productLine === "iphone"
                        ? item.storage
                        : item.category}
                    </Badge>
                  </div>
                  <div className="text-right">
                    <div className="text-3xl font-bold bg-gradient-to-r from-indigo-600 to-blue-600 bg-clip-text text-transparent animate-in fade-in zoom-in-50 duration-500">
                      {getCurrencySymbol(currency)}
                      {item.finalPrice?.toLocaleString() || "N/A"}
                    </div>
                    <div className={cn("text-xs font-medium", "text-gray-500")}>
                      Est. Price
                    </div>
                  </div>
                </div>

                <div className="border-t border-gray-200/50 pt-4">
                  <div className="font-semibold text-base text-gray-900">
                    {item.model}
                  </div>
                  <div className="text-sm text-gray-600 mt-1.5">
                    {item.configuration}
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-4 text-sm border-t border-gray-200/50 pt-4">
                  <div className="bg-gray-50/50 rounded-lg p-3">
                    <div className="text-gray-500 text-xs font-medium mb-1">
                      VND Price
                    </div>
                    <div className="font-bold text-gray-900">
                      ₫{item.vndPrice?.toLocaleString() || "N/A"}
                    </div>
                  </div>
                  <div className="bg-blue-50/50 rounded-lg p-3">
                    <div className="text-gray-500 text-xs font-medium mb-1">
                      {currency} Price
                    </div>
                    <div className="font-bold text-blue-900">
                      {getCurrencySymbol(currency)}
                      {item.convertedPrice?.toLocaleString() || "N/A"}
                    </div>
                  </div>
                  {bargainDiscount > 0 && item.bargainDiscountVND && (
                    <div className="bg-yellow-50/50 rounded-lg p-3 col-span-2">
                      <div className="text-gray-500 text-xs font-medium mb-1">
                        Bargaining Discount ({bargainDiscount}%)
                      </div>
                      <div className="font-bold text-yellow-700">
                        -₫{item.bargainDiscountVND?.toLocaleString()}
                      </div>
                    </div>
                  )}
                  {cardFeePercent > 0 && (
                    <div className="bg-red-50/50 rounded-lg p-3 col-span-2">
                      <div className="text-gray-500 text-xs font-medium mb-1">
                        Card fee ({cardFeePercent}%)
                      </div>
                      <div className="font-bold text-red-600">
                        +{getCurrencySymbol(currency)}
                        {item.cardFeeAmount?.toLocaleString()}
                      </div>
                    </div>
                  )}
                  <div className="bg-green-50/50 rounded-lg p-3 col-span-2">
                    <div className="text-gray-500 text-xs font-medium mb-1">
                      VAT Refund (85% of {vatPercentOn()}% VAT)
                    </div>
                    <div className="font-bold text-green-600 text-lg">
                      -{getCurrencySymbol(currency)}
                      {item.vatRefund?.toLocaleString() || "N/A"}
                    </div>
                  </div>
                  {showIndia && item.india && (
                    <div className="bg-gray-50 rounded-lg p-3 col-span-2">
                      <div className="text-gray-500 text-xs font-medium mb-1">
                        vs best price in India
                      </div>
                      <IndiaComparison item={item} />
                    </div>
                  )}
                </div>
              </a>
            ))
          ) : (
            <div className="text-center py-8 text-gray-500">
              No results found.
            </div>
          )}
        </div>
      ) : (
        <div className="overflow-x-auto">
          <Table className="w-full">
            <TableHeader>
              <TableRow className="border-b border-gray-200 bg-white hover:bg-white">
                <TableHead className="w-[150px] text-gray-900 font-semibold">
                  Shop
                </TableHead>
                <TableHead className="w-[180px] text-gray-900 font-semibold">
                  Model
                </TableHead>
                <TableHead className="w-[400px] text-gray-900 font-semibold">
                  Config
                </TableHead>
                <TableHead className="w-[130px] text-gray-900 font-semibold">
                  VND Price
                </TableHead>
                <TableHead className="w-[130px] text-gray-900 font-semibold">
                  {currency} Price
                </TableHead>
                {bargainDiscount > 0 && (
                  <TableHead className="w-[130px] text-yellow-700 font-semibold">
                    Bargain -{bargainDiscount}%
                  </TableHead>
                )}
                {cardFeePercent > 0 && (
                  <TableHead className="w-[130px] text-red-700 font-semibold">
                    Card fee +{cardFeePercent}%
                  </TableHead>
                )}
                <TableHead className="w-[130px] text-gray-900 font-semibold">
                  VAT Refund
                </TableHead>
                <TableHead className="w-[130px] text-gray-900 font-semibold">
                  Est. Price
                </TableHead>
                {showIndia && (
                  <TableHead className="w-[220px] text-gray-900 font-semibold">
                    vs India
                  </TableHead>
                )}
              </TableRow>
            </TableHeader>
            <TableBody>
              {filteredData.length ? (
                filteredData.map((item, idx) => (
                  <TableRow
                    key={`${item.shop}-${item.id}-${idx}`}
                    className={cn(
                      "cursor-pointer hover:bg-gray-50 hover:shadow-md transition-all duration-200 border-b border-gray-100",
                      getPriceHighlightClass(item.finalPrice),
                    )}
                    onClick={() => {
                      analytics?.capture("macbook_listing_clicked", {
                        shop: item.shop,
                        model: item.model,
                        model_type: item.modelType,
                        screen_size: item.screenSize,
                        category: item.category,
                        chipset: item.category,
                        configuration: item.configuration,
                        product_line: item.productLine,
                        price_vnd: item.vndPrice,
                        price_converted: item.convertedPrice,
                        final_price: item.finalPrice,
                        vat_refund: item.vatRefund,
                        bargain_discount: bargainDiscount,
                        card_fee_percent: cardFeePercent,
                        currency: currency,
                        device: "desktop",
                      });
                      window.open(item.url, "_blank", "noopener,noreferrer");
                    }}
                  >
                    <TableCell className="font-medium whitespace-nowrap text-gray-900">
                      {item.shop}
                    </TableCell>
                    <TableCell className="font-medium whitespace-nowrap text-gray-900">
                      {item.model}
                    </TableCell>
                    <TableCell className="whitespace-nowrap text-sm text-gray-700">
                      {item.configuration}
                    </TableCell>
                    <TableCell className="whitespace-nowrap text-gray-900">
                      ₫{item.vndPrice?.toLocaleString() || "N/A"}
                    </TableCell>
                    <TableCell className="whitespace-nowrap text-gray-900">
                      {getCurrencySymbol(currency)}
                      {item.convertedPrice?.toLocaleString() || "N/A"}
                    </TableCell>
                    {bargainDiscount > 0 && (
                      <TableCell className="whitespace-nowrap text-yellow-700 font-medium">
                        -₫{item.bargainDiscountVND?.toLocaleString() || "N/A"}
                      </TableCell>
                    )}
                    {cardFeePercent > 0 && (
                      <TableCell className="whitespace-nowrap text-red-600 font-medium">
                        +{getCurrencySymbol(currency)}
                        {item.cardFeeAmount?.toLocaleString() || "N/A"}
                      </TableCell>
                    )}
                    <TableCell className="whitespace-nowrap text-green-600 font-medium">
                      -{getCurrencySymbol(currency)}
                      {item.vatRefund?.toLocaleString() || "N/A"}
                    </TableCell>
                    <TableCell className="whitespace-nowrap font-bold text-gray-900">
                      {getCurrencySymbol(currency)}
                      {item.finalPrice?.toLocaleString() || "N/A"}
                    </TableCell>
                    {showIndia && (
                      <TableCell className="whitespace-nowrap">
                        {item.india ? (
                          <IndiaComparison item={item} />
                        ) : (
                          <span className="text-xs text-gray-400">
                            No Indian price found
                          </span>
                        )}
                      </TableCell>
                    )}
                  </TableRow>
                ))
              ) : (
                <TableRow>
                  <TableCell
                    colSpan={
                      7 +
                      (bargainDiscount > 0 ? 1 : 0) +
                      (cardFeePercent > 0 ? 1 : 0) +
                      (showIndia ? 1 : 0)
                    }
                    className="text-center py-6"
                  >
                    No results found.
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}

// Lists longer than this open with a search box (type or scroll); shorter
// ones stay a plain dropdown. Both scroll inside a capped height.
const SEARCHABLE_MIN_OPTIONS = 9;
const DROPDOWN_HEIGHT = "max-h-72";

function OptionLabel({ filter, option, options }) {
  return (
    <span className="flex items-center gap-2">
      {option}
      {filter.isNew?.(option, options) && (
        <span className="inline-flex items-center rounded-full bg-green-100 px-2 py-0.5 text-xs font-medium text-green-800">
          New
        </span>
      )}
    </span>
  );
}

// Vietnam's estimated price (after bargaining, card fee and VAT refund)
// against the lowest Indian price found, with where and when it was found.
function IndiaComparison({ item }) {
  const { price, source, url, checkedAt } = item.india;
  const difference = price - item.finalPrice;
  const checked = checkedAt
    ? new Date(checkedAt).toLocaleDateString("en-IN", {
        day: "numeric",
        month: "short",
      })
    : null;
  return (
    <div className="flex flex-col gap-0.5">
      {difference >= 0 ? (
        <span className="font-semibold text-green-700">
          Save ₹{difference.toLocaleString()} in Vietnam
        </span>
      ) : (
        <span className="font-semibold text-amber-700">
          ₹{(-difference).toLocaleString()} cheaper in India
        </span>
      )}
      <span className="text-xs text-gray-500">
        India: ₹{price.toLocaleString()} at{" "}
        <span
          role="link"
          tabIndex={0}
          className="underline hover:text-gray-700"
          onClick={(e) => {
            // Inside a row/card that itself opens the Vietnamese listing.
            e.preventDefault();
            e.stopPropagation();
            window.open(url, "_blank", "noopener,noreferrer");
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              e.stopPropagation();
              window.open(url, "_blank", "noopener,noreferrer");
            }
          }}
        >
          {source}
        </span>
        {checked && ` · checked ${checked}`}
      </span>
    </div>
  );
}

function FilterSelect({ filter, value, options, onChange }) {
  const searchable = options.length >= SEARCHABLE_MIN_OPTIONS;
  return (
    <div className="flex flex-col gap-2">
      <div className="text-sm font-semibold text-gray-700">{filter.label}</div>
      {searchable ? (
        <SearchableSelect
          filter={filter}
          value={value}
          options={options}
          onChange={onChange}
        />
      ) : (
        <Select value={value} onValueChange={onChange}>
          <SelectTrigger className={cn("w-full", filter.width)}>
            <SelectValue placeholder={`Select ${filter.label.toLowerCase()}`} />
          </SelectTrigger>
          <SelectContent className={DROPDOWN_HEIGHT}>
            {options.map((option) => (
              <SelectItem key={option} value={option}>
                <OptionLabel filter={filter} option={option} options={options} />
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      )}
    </div>
  );
}

function SearchableSelect({ filter, value, options, onChange }) {
  const [open, setOpen] = useState(false);
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          role="combobox"
          aria-expanded={open}
          aria-label={filter.label}
          className={cn(
            // Same look as SelectTrigger, so both kinds of filter match.
            "flex h-10 w-full items-center justify-between rounded-md border border-input bg-background px-3 py-2 text-sm ring-offset-background focus:outline-none focus:ring-2 focus:ring-ring focus:ring-offset-2",
            filter.width,
          )}
        >
          <span className="truncate">{value}</span>
          <ChevronDown className="h-4 w-4 shrink-0 opacity-50" />
        </button>
      </PopoverTrigger>
      <PopoverContent
        align="start"
        className="w-[--radix-popover-trigger-width] min-w-[12rem] p-0"
      >
        <Command>
          <CommandInput
            placeholder={`Search ${filter.label.toLowerCase()}…`}
            autoFocus
          />
          <CommandList className={DROPDOWN_HEIGHT}>
            <CommandEmpty>No match.</CommandEmpty>
            <CommandGroup>
              {options.map((option) => (
                <CommandItem
                  key={option}
                  value={option}
                  onSelect={() => {
                    onChange(option);
                    setOpen(false);
                  }}
                >
                  <Check
                    className={cn(
                      "h-4 w-4",
                      option === value ? "opacity-100" : "opacity-0",
                    )}
                  />
                  <OptionLabel
                    filter={filter}
                    option={option}
                    options={options}
                  />
                </CommandItem>
              ))}
            </CommandGroup>
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  );
}

export default MacBookPricesTable;
