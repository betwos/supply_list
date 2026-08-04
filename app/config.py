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

    JSON_SORT_KEYS = False

    @property
    def search_enabled(self) -> bool:
        return bool(self.SERPAPI_KEY)


config = Config()
