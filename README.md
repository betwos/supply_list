# School Supply Finder

Paste a school supply list, get the cheapest Walmart offers for each item and a
section-by-section walking route through the store, then tick items off as you shop.

**No database.** Every list — items, quantities, checked state, fetched prices —
lives in your browser's `localStorage`. The server only proxies price searches,
so it is completely stateless and deploys with zero storage setup.

> Lists are per-browser: they don't sync between your laptop and your phone, and
> clearing site data clears them.

## Layout

```
app/
  __init__.py     app factory (create_app)
  config.py       all settings, read from environment variables
  routes.py       /  /healthz  /api/config  /api/search
  search.py       SerpApi Walmart lookup, run concurrently
  sections.py     item -> store section routing
  templates/index.html
  static/app.js   the whole UI (localStorage-backed)
  static/styles.css
wsgi.py           gunicorn entry point (Render)
supply.py         local dev server
render.yaml       Render blueprint
```

Local-only CLI helpers, not part of the deployed app:
`pdf_extractor.py` (PDF supply list → `items.txt`, via Gemini) and
`school_supply.py` (Playwright aisle lookup). Install them with
`pip install -r requirements-tools.txt`.

## Run locally

```bash
pip install -r requirements.txt
cp .env.example .env          # then put your SerpApi key in it
export SERPAPI_KEY=...        # PowerShell: $env:SERPAPI_KEY="..."
python supply.py              # http://127.0.0.1:5000
```

Without `SERPAPI_KEY` the app still runs — you can build and check off lists,
and a banner explains that price search is off.

## Deploy to Render

1. Push this repo to GitHub.
2. Render → **New → Blueprint**, point it at the repo. `render.yaml` sets the
   build command, the `gunicorn wsgi:app` start command, and the `/healthz`
   health check.
3. Add `SERPAPI_KEY` under **Environment** (it's marked `sync: false`, so Render
   prompts for it rather than reading it from the file).

No disk, no database, and free-tier instances can sleep or restart without
losing anything — the data is in the browser. First request after a sleep takes
~30s to wake.

Setting it up by hand instead of via the blueprint — Render → **New → Web
Service**:

- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn wsgi:app --workers 2 --threads 8 --timeout 120 --bind 0.0.0.0:$PORT`
- Health check path: `/healthz`

The threads matter: each request fans out to SerpApi concurrently and spends
its time waiting on the network.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `SERPAPI_KEY` | — | Required for price search |
| `TOP_N` | `10` | Offers kept per item |
| `SEARCH_WORKERS` | `8` | Concurrent SerpApi calls per request |
| `MAX_ITEMS_PER_REQUEST` | `25` | Items per `/api/search` call |
| `STATIC_MAX_AGE` | `0` | Static asset cache seconds |
| `PORT` / `HOST` | `5000` / `127.0.0.1` | Local dev server |

## Endpoints

- `GET /` — the app
- `GET /healthz` — health check
- `GET /api/config` — whether search is configured, chunk size
- `POST /api/search` — `{"items": ["pencils", "glue sticks"]}` → offers + section per item
