"""WSGI entry point for gunicorn (Render, Railway, Fly, any PaaS).

    gunicorn wsgi:app
"""

from app import create_app

app = create_app()
