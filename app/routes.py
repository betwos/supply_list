"""HTTP routes.

The server is stateless: it renders one page, proxies price searches, and
turns an uploaded document into a list of items. All list data lives in the
browser's localStorage, which is why this deploys to any host with no database
attached. Uploaded files are read into memory, sent to Gemini, and dropped --
nothing is written to disk.
"""

from flask import Blueprint, jsonify, render_template, request

from .config import config
from .extract import (ExtractError, ExtractUnavailable, SUPPORTED,
                      extract_documents, to_lines)
from .search import SearchUnavailable, search_items

bp = Blueprint("main", __name__)


@bp.get("/")
def index():
    return render_template("index.html")


@bp.get("/healthz")
def healthz():
    """Render health checks hit this; it must not touch the network."""
    return jsonify({
        "ok": True,
        "search_configured": config.search_enabled,
        "extract_configured": config.extract_enabled,
    })


@bp.get("/api/config")
def api_config():
    """What the front end needs to know before it offers search or upload."""
    return jsonify({
        "searchConfigured": config.search_enabled,
        "extractConfigured": config.extract_enabled,
        "maxItemsPerRequest": config.MAX_ITEMS_PER_REQUEST,
        "maxUploadMB": config.MAX_UPLOAD_MB,
        "maxUploadFiles": config.MAX_UPLOAD_FILES,
        "supportedTypes": SUPPORTED,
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


@bp.post("/api/extract")
def api_extract():
    """Read supply-list documents and return items, quantities, and the text
    to drop straight into the item textarea."""
    files = [f for f in request.files.getlist("files") if f and f.filename]
    if not files:
        return jsonify({"error": "No file uploaded."}), 400
    if len(files) > config.MAX_UPLOAD_FILES:
        return jsonify({
            "error": f"Too many files (max {config.MAX_UPLOAD_FILES} per upload)."
        }), 413

    docs = []
    for f in files:
        data = f.read()
        if not data:
            return jsonify({"error": f"{f.filename} is empty."}), 400
        docs.append((data, f.filename))

    try:
        items = extract_documents(docs, grade=request.form.get("grade") or None)
    except ExtractUnavailable as e:
        return jsonify({"error": str(e)}), 503
    except ExtractError as e:
        # Includes unsupported file types and upstream API failures; both are
        # the caller's problem to see, not a server fault.
        return jsonify({"error": str(e)}), 400

    return jsonify({
        "items": [it.model_dump() for it in items],
        "text": to_lines(items),
        "count": len(items),
    })


@bp.app_errorhandler(413)
def too_large(_e):
    """Flask aborts oversized uploads before the view runs; answer in JSON so
    the front end can show the message instead of an HTML error page."""
    return jsonify({
        "error": f"Upload is too large (max {config.MAX_UPLOAD_MB} MB)."
    }), 413
