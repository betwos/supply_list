"""
Walmart aisle lookup via Playwright.

Drives walmart.com the way a person would: pick a store once, then search
each item and read the aisle label off the result. Deliberately slow and
single-session. If you get blocked, that is the site telling you to stop --
back off rather than reaching for stealth plugins.

    pip install playwright && playwright install chromium
    python school_supply.py --store 3520 --items items.txt --out aisles.json

First run, pass --headed so you can watch it and fix selectors.
"""

import argparse
import asyncio
import json
import random
import re
from pathlib import Path

from playwright.async_api import async_playwright

BASE = "https://www.walmart.com"

# Aisle labels look like "A21", "D2", "12", "Aisle A21".
AISLE_RE = re.compile(r"\b(?:aisle\s*)?([A-Z]{0,2}\d{1,3})\b", re.I)

# Multiple candidates because Walmart rotates these. First hit wins.
AISLE_SELECTORS = [
    '[data-testid="fulfillment-aisle"]',
    '[data-automation-id="aisle-location"]',
    'span:has-text("Aisle")',
    'div:has-text("Aisle") >> nth=0',
]


async def human_pause(lo=2.5, hi=6.0):
    await asyncio.sleep(random.uniform(lo, hi))


# async def set_store(page, store_id: str):
#     """Pin the session to one store. Aisle data only appears once this is set."""
#     await page.goto(f"{BASE}/store/{store_id}", wait_until="domcontentloaded")
#     await human_pause()

#     for label in ("Shop this store", "Make this my store", "Set as my store"):
#         btn = page.get_by_role("button", name=re.compile(label, re.I))
#         if await btn.count():
#             await btn.first.click()
#             await human_pause()
#             break
#     else:
#         print("  ! No store-select button found. Check the page manually.")

async def set_store(page, store_id: str):
    await page.goto(f"{BASE}/store/{store_id}", wait_until="domcontentloaded")

    selectors = [
        'button[aria-label*="my store" i]',
        'button[aria-label*="Shop this store" i]',
        'button:has-text("Make this my store")',
        'button:has-text("Shop this store")',
    ]

    for sel in selectors:
        loc = page.locator(sel).first
        try:
            # wait_for auto-waits; "attached" catches it even if not yet visible
            await loc.wait_for(state="attached", timeout=15000)
        except Exception:
            continue

        try:
            await loc.scroll_into_view_if_needed(timeout=3000)
            await loc.click(timeout=5000)
        except Exception:
            # hidden behind an overlay or not a11y-visible -> dispatch directly
            await loc.dispatch_event("click")

        await human_pause()
        print(f"  store set via {sel}")
        return

    await page.screenshot(path="store_page_debug.png", full_page=True)
    raise RuntimeError("no store-select button; see store_page_debug.png")

async def find_aisle(page, query: str, store_id: str):
    url = f"{BASE}/search?q={query.replace(' ', '+')}&stores={store_id}"
    await page.goto(url, wait_until="domcontentloaded")
    await human_pause()

    # Open the first organic result.
    tile = page.locator('[data-item-id]').first
    if not await tile.count():
        return {"item": query, "aisle": None, "url": None, "note": "no results"}

    href = await tile.locator("a").first.get_attribute("href")
    product_url = href if href.startswith("http") else BASE + href

    await page.goto(product_url, wait_until="domcontentloaded")
    await human_pause()

    aisle = None
    for sel in AISLE_SELECTORS:
        loc = page.locator(sel)
        if await loc.count():
            text = await loc.first.inner_text()
            m = AISLE_RE.search(text)
            if m:
                aisle = m.group(1).upper()
                break

    price = None
    price_loc = page.locator('[itemprop="price"], [data-testid="price-wrap"]')
    if await price_loc.count():
        price = (await price_loc.first.inner_text()).strip().split("\n")[0]

    return {
        "item": query,
        "aisle": aisle,
        "price": price,
        "url": product_url.split("?")[0],
        "note": None if aisle else "aisle not shown for this item/store",
    }


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", required=True, help="Walmart store ID, e.g. 3520")
    ap.add_argument("--items", required=True, type=Path, help="one search term per line")
    ap.add_argument("--out", default="aisles.json", type=Path)
    ap.add_argument("--headed", action="store_true")
    args = ap.parse_args()

    queries = [l.strip() for l in args.items.read_text().splitlines() if l.strip()]
    results = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=not args.headed)
        print(f"browser connected={browser.is_connected()} version={browser.version}")
        ctx = await browser.new_context(
            viewport={"width": 1280, "height": 900},
            locale="en-US",
        )
        page = await ctx.new_page()

        print(f"Setting store {args.store}...")
        await set_store(page, args.store)

        for i, q in enumerate(queries, 1):
            print(f"[{i}/{len(queries)}] {q}")
            try:
                r = await find_aisle(page, q, args.store)
            except Exception as e:
                r = {"item": q, "aisle": None, "note": f"error: {e}"}
            print(f"    -> aisle={r.get('aisle')} price={r.get('price')}")
            results.append(r)
            await human_pause(4, 9)

        await browser.close()

    args.out.write_text(json.dumps(results, indent=2))

    found = sum(1 for r in results if r.get("aisle"))
    print(f"\n{found}/{len(results)} items resolved -> {args.out}")

    by_aisle = {}
    for r in results:
        by_aisle.setdefault(r.get("aisle") or "unknown", []).append(r["item"])
    print("\nShopping order:")
    for aisle in sorted(by_aisle, key=lambda a: (a == "unknown", a)):
        print(f"  {aisle}: {', '.join(by_aisle[aisle])}")


if __name__ == "__main__":
    asyncio.run(main())