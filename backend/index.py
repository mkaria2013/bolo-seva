"""Vercel entry point: the same FastAPI app as the Docker image, as one Python function.

Docker (docker compose up) stays the main way to run Bolo Seva. This file lets
the backend also run on Vercel, behind the public demo link.

- Sessions go to /tmp, the only writable place on Vercel. They live as long
  as the function instance; a long idle pause can start a fresh instance.
- The app's startup (form packs, engine, provider router) runs here at import,
  so it does not depend on the platform calling the ASGI lifespan.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("SESSION_DB_PATH", "/tmp/bolo-seva-sessions.db")

# app.main builds the app when it is imported; use that one, so startup runs once.
from app.main import app  # noqa: E402

# Enter the lifespan once, now. If the platform also runs it, startup simply
# repeats with the same session file, so nothing is lost.
_lifespan = app.router.lifespan_context(app)
asyncio.run(_lifespan.__aenter__())
