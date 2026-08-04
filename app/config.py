"""Environment-driven configuration.

Everything the app needs comes from environment variables, so the same code
runs unchanged on a laptop and on Render. Import is cheap -- no filesystem or
network work here, which keeps startup fast on a cold free-tier dyno.

There is no database: every list lives in the browser's localStorage, so the
server is stateless and any number of instances can serve any request.
"""

import os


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
