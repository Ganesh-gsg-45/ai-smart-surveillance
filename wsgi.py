"""WSGI entry point for production cloud deployment (Gunicorn)."""

from app import app

__all__ = ["app"]
