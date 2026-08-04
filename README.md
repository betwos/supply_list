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
  routes.py       /  /healthz  /api/config  /api/search  /api/extract
  search.py       SerpApi Walmart lookup, run concurrently
  extract.py      document → items + quantities, via Gemini
  sections.py     item -> store section routing
  templates/index.html
  static/app.js   the whole UI (localStorage-backed)
  static/styles.css
wsgi.py           gunicorn entry point (Render)
supply.py         local dev server
render.yaml       Render blueprint
extractor.py      CLI front end for app/extract.py
```

`school_supply.py` (Playwright aisle lookup) is a local-only experiment, not
part of the deployed app; it needs `pip install -r requirements-tools.txt`.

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
| `GEMINI_API_KEY` | upload + CLI | — | Reading supply-list documents |
| `MAX_UPLOAD_MB` | web app | `10` | Upload size ceiling |
| `MAX_UPLOAD_FILES` | web app | `5` | Documents per upload |
| `TOP_N` | web app | `10` | Offers kept per item |
| `SEARCH_WORKERS` | web app | `8` | Concurrent SerpApi calls per request |
| `MAX_ITEMS_PER_REQUEST` | web app | `25` | Items per `/api/search` call |
| `STATIC_MAX_AGE` | web app | `0` | Static asset cache seconds |
| `EXTRACTOR_MODEL` | upload + CLI | auto | Pin a Gemini model (see below) |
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

Gemini reads the school's supply list — a PDF, a scan, a phone photo of the
sheet — and turns it into item names and quantities. No OCR step. Accepts PDF,
PNG, JPEG, WEBP, HEIC/HEIF, GIF, BMP, TIFF, and plain text/markdown/CSV.

**In the app.** Open a list and drop the document on the upload panel (or click
*choose a file*). The extracted items appear in the "one item per line" box,
quantities included, where you can correct anything it misread before pressing
*Save & find supplies*. Uploading onto a list you've already typed into appends
rather than replaces, and duplicates are dropped.

Several files in one upload are treated as pages of a single list. The panel
only appears when `GEMINI_API_KEY` is set. Files are held in memory, sent to
Gemini, and discarded — nothing is written to disk. Defaults: 10 MB and 5 files
per upload (`MAX_UPLOAD_MB`, `MAX_UPLOAD_FILES`).

**From the terminal.** `extractor.py` does the same thing via the same code:

```bash
python extractor.py "Grade 3 Supply List.pdf"
python extractor.py page1.jpg page2.jpg     # pages of one list
python extractor.py list.pdf --grade "3rd"  # one grade out of a multi-grade sheet
```

It writes `items.txt` (paste into a list — quantities come through as the `x4`
suffix the textarea parses) and `supplies.json` (structured, with the original
line for each item).

**Which model.** Google retires model names — `gemini-2.5-flash` now 404s for
new keys with "no longer available to new users". So no single name is pinned:
the app tries `gemini-flash-latest`, then older fallbacks, and remembers
whichever answers. A 404 rolls to the next candidate instead of failing your
upload. To pin one, set `EXTRACTOR_MODEL`; to see what your key can use:

```bash
python extractor.py --list-models
```

> Anyone who can reach your deployed URL can spend your Gemini quota by
> uploading. Keep the URL private, or put the service behind Render's access
> controls, if that matters to you.

## Deploy to Render

1. Push this repo to GitHub.
2. Render → **New → Blueprint**, point it at the repo. `render.yaml` sets the
   build command, the `gunicorn wsgi:app` start command, and the `/healthz`
   health check.
3. Add `SERPAPI_KEY` and `GEMINI_API_KEY` under **Environment** (both are
   marked `sync: false`, so Render prompts for them rather than reading them
   from the file). Either can be left unset — the corresponding feature just
   turns itself off.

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
- `GET /api/config` — which features are configured, limits
- `POST /api/search` — `{"items": ["pencils", "glue sticks"]}` → offers + section per item
- `POST /api/extract` — multipart `files=` (repeatable), optional `grade=` →
  `{items: [{item, quantity, raw}], text, count}`
