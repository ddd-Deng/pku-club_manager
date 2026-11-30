"""Serve a built Vue application and the existing API from one origin."""

import os
from pathlib import Path

from fastapi import FastAPI
from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles

from app.main import create_app


class WebsiteFiles(StaticFiles):
    async def get_response(self, path, scope):
        path = path.replace("\\", "/")
        # Missing API endpoints and assets must never return the SPA's HTML.
        if any(part.startswith(".") for part in Path(path).parts) or path.split("/", 1)[0] in {
            "api",
            "docs",
            "redoc",
            "openapi.json",
        }:
            raise HTTPException(404)
        try:
            response = await super().get_response(path, scope)
        except HTTPException as exc:
            if exc.status_code != 404 or Path(path).suffix or path.startswith("assets/"):
                raise
            response = await super().get_response("index.html", scope)
        response.headers["Cache-Control"] = (
            "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response


def create_website(frontend_dir: Path | None = None, **app_options) -> FastAPI:
    frontend_dir = frontend_dir or Path(os.environ["FRONTEND_DIST"])
    if not (frontend_dir / "index.html").is_file():
        raise RuntimeError("FRONTEND_DIST must contain the built frontend index.html")
    app = create_app(**app_options)
    app.mount("/", WebsiteFiles(directory=frontend_dir, html=True), name="website")
    return app
