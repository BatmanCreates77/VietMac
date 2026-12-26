"use client";

import { useAnalytics } from "@/lib/use-analytics";

// A link to a shop's listing from a model page, recorded as the same event as
// a click in the home page's list (`page` tells them apart).
export function ListingLink({ url, details, children, className }) {
  const analytics = useAnalytics();
  return (
    <a
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      className={className}
      onClick={() =>
        analytics.capture("macbook_listing_clicked", {
          ...details,
          page: "model",
        })
      }
    >
      {children}
    </a>
  );
}
