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
  config.py       all settings; loads .env, real env vars win
  routes.py       /  /healthz  /api/config  /api/search
  search.py       SerpApi Walmart lookup, run concurrently
  sections.py     item -> store section routing
  templates/index.html
  static/app.js   the whole UI (localStorage-backed)
  static/styles.css
wsgi.py           gunicorn entry point (Render)
supply.py         local dev server
render.yaml       Render blueprint
extractor.py      document → item list (local CLI)
```

Local-only CLI helpers, not part of the deployed app: `extractor.py` (below)
and `school_supply.py` (Playwright aisle lookup). Install both with
`pip install -r requirements-tools.txt`.

## Configuration and secrets

All keys and tunables come from the environment. Locally that's a `.env` file
at the repo root, loaded automatically at startup:

```bash
cp .env.example .env          # then fill in your keys
```

`.env` is gitignored and must stay that way. `.env.example` **is** committed,
so it only ever holds empty placeholders. On Render there is no `.env` — set
the variables in the dashboard. Real environment variables take precedence
over `.env`, so a deployed key is never shadowed by a stale local file.

| Variable | Needed by | Default | Purpose |
| --- | --- | --- | --- |
| `SERPAPI_KEY` | web app | — | Price search |
| `GEMINI_API_KEY` | `extractor.py` | — | Reading supply-list documents (local only) |
| `TOP_N` | web app | `10` | Offers kept per item |
| `SEARCH_WORKERS` | web app | `8` | Concurrent SerpApi calls per request |
| `MAX_ITEMS_PER_REQUEST` | web app | `25` | Items per `/api/search` call |
| `STATIC_MAX_AGE` | web app | `0` | Static asset cache seconds |
| `EXTRACTOR_MODEL` | `extractor.py` | `gemini-2.5-flash` | Gemini model |
| `PORT` / `HOST` | dev server | `5000` / `127.0.0.1` | Local bind |

## Run locally

```bash
pip install -r requirements.txt
cp .env.example .env          # then put your SerpApi key in it
python supply.py              # http://127.0.0.1:5000
```

Without `SERPAPI_KEY` the app still runs — you can build and check off lists,
and a banner explains that price search is off.

## Extract a list from a document

`extractor.py` turns a school's supply list into item names and quantities,
using Gemini's native document and vision support — no OCR step.

```bash
pip install -r requirements-tools.txt
python extractor.py "Grade 3 Supply List.pdf"
python extractor.py page1.jpg page2.jpg     # pages of one list
python extractor.py list.pdf --grade "3rd"  # one grade out of a multi-grade sheet
```

Accepts PDF, PNG, JPEG, WEBP, HEIC/HEIF, GIF, BMP, TIFF, and plain
text/markdown/CSV. Files over ~18 MB go through the Files API automatically.
Passing several files treats them as pages of a single list and de-duplicates
across them.

Writes `items.txt` (paste straight into a list in the web app — quantities come
through as the `x4` suffix the textarea parses) and `supplies.json` (structured,
with the original line for each item).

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

Pushing to `main` triggers a redeploy automatically (Render's auto-deploy is on
by default for blueprint services). Environment variables set in the dashboard
survive deploys — you only enter them once.

## Endpoints

- `GET /` — the app
- `GET /healthz` — health check
- `GET /api/config` — whether search is configured, chunk size
- `POST /api/search` — `{"items": ["pencils", "glue sticks"]}` → offers + section per item
