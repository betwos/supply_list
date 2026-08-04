"""Walmart price lookup via SerpApi.

For each item: keep the cheapest in-stock offers (title, price, thumbnail,
product link) and classify the item into a store section using the
`product_type` the API already returns.

The SerpApi client is created lazily and cached at module scope, so gunicorn
workers build it once instead of per request.
"""

import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import serpapi

from .config import config
from .sections import classify_section

_client = None
_lock = threading.Lock()


class SearchUnavailable(RuntimeError):
    """Raised when the app has no SerpApi key to search with."""


def get_client():
    global _client
    if not config.search_enabled:
        raise SearchUnavailable(
            "SERPAPI_KEY is not set. Add it to your environment "
            "(.env locally, Environment settings on Render)."
        )
    if _client is None:
        with _lock:
            if _client is None:
                _client = serpapi.Client(api_key=config.SERPAPI_KEY)
    return _client


def _empty(item: str, error: str | None):
    section, order = classify_section(item)
    return {"item": item, "error": error, "products": [],
            "section": section, "section_order": order, "product_type": None}


def search_item(item: str) -> dict:
    """Query Walmart for one item, return the cheapest in-stock offers plus
    the store section the item routes to. Never raises -- a failed item comes
    back with `error` set so the rest of the list still renders."""
    try:
        res = get_client().search({"engine": "walmart", "query": item})
    except Exception as e:  # network / quota / bad key
        return _empty(item, str(e))

    offers = []
    types = []
    for r in res.get("organic_results", []):
        if r.get("out_of_stock"):
            continue
        offer = r.get("primary_offer") or {}
        price = offer.get("offer_price") or offer.get("min_price")
        if price is None:
            continue
        if r.get("product_type"):
            types.append(r["product_type"])
        offers.append({
            "title": r.get("title", "(untitled)"),
            "price": float(price),
            "url": r.get("product_page_url"),
            "thumbnail": r.get("thumbnail"),
            "seller": r.get("seller_name"),
            "rating": r.get("rating"),
            "reviews": r.get("reviews"),
            "product_type": r.get("product_type"),
        })

    offers.sort(key=lambda o: o["price"])

    # Route the item using the most common product_type across results (a more
    # stable signal than any single listing), falling back to the item name.
    common_type = Counter(types).most_common(1)[0][0] if types else ""
    section, order = classify_section(f"{item} {common_type}")

    return {
        "item": item,
        "error": None,
        "products": offers[:config.TOP_N],
        "section": section,
        "section_order": order,
        "product_type": common_type or None,
    }


def search_items(items: list[str]) -> list[dict]:
    """Search several items concurrently, preserving input order.

    These calls are network-bound, so threads are the right tool: 20 items
    finish in about the time one does, which keeps us inside the host's
    request timeout.
    """
    if not items:
        return []
    # Fail the whole request loudly when there is no key, rather than letting
    # search_item's catch-all turn a config problem into 25 identical
    # "not found" rows.
    if not config.search_enabled:
        raise SearchUnavailable(
            "SERPAPI_KEY is not set. Add it to your environment "
            "(.env locally, Environment settings on Render)."
        )
    workers = max(1, min(config.SEARCH_WORKERS, len(items)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(search_item, items))
