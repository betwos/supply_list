"""Local dev server.

The app itself now lives in the `app/` package (see app/__init__.py). This is
kept so the documented command still works:

    pip install -r requirements.txt
    cp .env.example .env          # then put SERPAPI_KEY in it
    python supply.py              # then open http://127.0.0.1:5000

Keys are read from .env (see app/config.py); a real environment variable
overrides it.

In production the entry point is `wsgi.py` (gunicorn on Render).
"""

import os

from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(
        debug=os.environ.get("FLASK_DEBUG", "1") == "1",
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "5000")),
    )
