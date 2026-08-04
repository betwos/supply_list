"""Environment-driven configuration.

Settings come from the environment. Locally that environment is populated from
a `.env` file at the repo root (gitignored); on Render the dashboard injects
the real variables and no `.env` exists. Real environment variables always win
-- `load_dotenv` does not override what is already set -- so a key set in the
Render dashboard is never shadowed by a stale local file.

There is no database: every list lives in the browser's localStorage, so the
server is stateless and any number of instances can serve any request.
"""

import os
from pathlib import Path

# Optional dependency, so a bare `pip install flask serpapi` still runs -- it
# just won't read .env.
try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    def load_dotenv(*_args, **_kwargs):
        return False

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


class Config:
    # No baked-in default. A missing key surfaces as a clear error in the
    # search response instead of silently burning someone else's quota.
    SERPAPI_KEY = os.environ.get("SERPAPI_KEY", "")

    TOP_N = _int("TOP_N", 10)

    # Items are searched concurrently. Serially, a list of any real size would
    # sit past the proxy's 100s limit on Render.
    SEARCH_WORKERS = _int("SEARCH_WORKERS", 8)

    # The browser sends items in chunks so it can show progress and keep
    # partial results; this is the ceiling per chunk.
    MAX_ITEMS_PER_REQUEST = _int("MAX_ITEMS_PER_REQUEST", 25)

    # --- document extraction (upload + CLI) --------------------------------
    GEMINI_API_KEY = (os.environ.get("GEMINI_API_KEY")
                      or os.environ.get("GOOGLE_API_KEY", ""))
    # Empty means "let app/extract.py pick": model names get retired, so it
    # tries a list of candidates and keeps whichever answers. Set this only to
    # pin a specific model.
    EXTRACTOR_MODEL = os.environ.get("EXTRACTOR_MODEL", "")

    # Every upload costs a Gemini call, so bound both size and count. Flask
    # rejects anything over MAX_CONTENT_LENGTH before we read the body.
    MAX_UPLOAD_MB = _int("MAX_UPLOAD_MB", 10)
    MAX_UPLOAD_FILES = _int("MAX_UPLOAD_FILES", 5)

    JSON_SORT_KEYS = False

    @property
    def search_enabled(self) -> bool:
        return bool(self.SERPAPI_KEY)

    @property
    def extract_enabled(self) -> bool:
        return bool(self.GEMINI_API_KEY)

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_MB * 1024 * 1024


config = Config()
