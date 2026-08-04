"""HTTP routes.

The server is stateless: it renders one page and proxies searches. All list
data lives in the browser's localStorage, which is why this deploys to any
host with no database attached.
"""

from flask import Blueprint, jsonify, render_template, request

from .config import config
from .search import SearchUnavailable, search_items

bp = Blueprint("main", __name__)


@bp.get("/")
def index():
    return render_template("index.html")


@bp.get("/healthz")
def healthz():
    """Render health checks hit this; it must not touch the network."""
    return jsonify({"ok": True, "search_configured": config.search_enabled})


@bp.get("/api/config")
def api_config():
    """What the front end needs to know before it lets you search."""
    return jsonify({
        "searchConfigured": config.search_enabled,
        "maxItemsPerRequest": config.MAX_ITEMS_PER_REQUEST,
        "storage": "localStorage",
    })


@bp.post("/api/search")
def api_search():
    data = request.get_json(silent=True) or {}
    raw = data.get("items")
    if not isinstance(raw, list):
        return jsonify({"error": "Expected {\"items\": [...]}"}), 400

    items = [s.strip() for s in raw if isinstance(s, str) and s.strip()]
    if len(items) > config.MAX_ITEMS_PER_REQUEST:
        return jsonify({
            "error": f"Too many items in one request "
                     f"(max {config.MAX_ITEMS_PER_REQUEST}). Send them in chunks."
        }), 413

    try:
        results = search_items(items)
    except SearchUnavailable as e:
        return jsonify({"error": str(e)}), 503

    return jsonify({"results": results})
