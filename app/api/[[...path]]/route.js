import { NextResponse } from "next/server";
import { getPrices } from "@/lib/prices";

export async function GET(request) {
  try {
    const { pathname, searchParams } = new URL(request.url);

    if (pathname.includes("/api/macbook-prices")) {
      const prices = await getPrices(searchParams.get("currency") || "INR");
      return NextResponse.json(prices);
    }

    if (pathname.includes("/api/health")) {
      return NextResponse.json({
        status: "healthy",
        timestamp: new Date().toISOString(),
      });
    }

    return NextResponse.json({ error: "Endpoint not found" }, { status: 404 });
  } catch (error) {
    console.error("API Error:", error);
    return NextResponse.json(
      // Details stay in the server log; callers get a generic message.
      { success: false, error: "Could not load prices" },
      { status: 500 },
    );
  }
}

export async function POST(request) {
  return NextResponse.json({ error: "Method not allowed" }, { status: 405 });
}
