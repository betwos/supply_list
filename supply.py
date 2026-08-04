"""Local dev server.

The app itself now lives in the `app/` package (see app/__init__.py). This is
kept so the documented command still works:

    pip install -r requirements.txt
    export SERPAPI_KEY=...        # PowerShell: $env:SERPAPI_KEY="..."
    python supply.py              # then open http://127.0.0.1:5000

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
