"""Write the OpenAPI document that the frontend's API types are generated from.

ARCHITECTURE §9.1 ("Contract"): the frontend types come from this document, and CI
fails when the committed copy differs from what the backend generates.

Paths are written relative to the API prefix, which becomes the document's server
URL, so the SPA calls `/auth/login` against its configured `VITE_API_BASE_URL`.

Usage: `python -m app.openapi ../frontend/openapi.json`.
"""

import json
import sys
from pathlib import Path
from typing import Any

from fastapi import FastAPI

from app.core.routing import API_PREFIX
from app.main import create_app

# The committed copy the frontend generates its types from (`pnpm api:generate`).
FRONTEND_COPY = Path(__file__).resolve().parents[2] / "frontend" / "openapi.json"


def document(app: FastAPI) -> dict[str, Any]:
    """The application's OpenAPI document, with paths relative to `API_PREFIX`."""
    spec = app.openapi()
    paths: dict[str, Any] = {}
    for path, item in spec["paths"].items():
        if not path.startswith(f"{API_PREFIX}/"):
            raise RuntimeError(f"route outside {API_PREFIX}: {path}")
        paths[path.removeprefix(API_PREFIX)] = item
    return {**spec, "servers": [{"url": API_PREFIX}], "paths": paths}


def render(app: FastAPI) -> str:
    """The document as indented JSON with a trailing newline, as committed."""
    return json.dumps(document(app), indent=2, ensure_ascii=False) + "\n"


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: python -m app.openapi <path>")
    Path(sys.argv[1]).write_text(render(create_app()), encoding="utf-8")


if __name__ == "__main__":
    main()
