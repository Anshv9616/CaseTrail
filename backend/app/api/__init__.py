"""FastAPI entry point for Uvicorn."""

from app.api.routes import app, create_app

__all__ = [
    "app",
    "create_app",
]
