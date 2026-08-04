"""School-supply price finder.

An app factory so every entry point builds the app the same way: `wsgi.py`
for gunicorn on Render, and `supply.py` for `python supply.py` locally.
"""

import os

from flask import Flask

from .config import config


def create_app() -> Flask:
    app = Flask(__name__)
    app.config.from_object(config)

    # Fingerprinted-enough caching: the page is tiny, the assets rarely change,
    # and a stale app.js after a deploy is worse than an extra request.
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = int(
        os.environ.get("STATIC_MAX_AGE", "0")
    )

    from .routes import bp
    app.register_blueprint(bp)
    return app
