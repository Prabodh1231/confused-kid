"""Confused Kid web app: the JSON API and the HTML frontend in one server.

Run:  python web.py         then open http://127.0.0.1:8000

CK_HOST and CK_PORT (or PORT) change where it listens. For a public deployment, also set
CK_SYLLABUS_STORAGE=session so visitors can't see each other's syllabi.
"""

from __future__ import annotations

import uvicorn

from confused_kid.config import project_env
from confused_kid.server import create_app

app = create_app()


def main() -> None:
    env = project_env()
    host = env.get("CK_HOST") or "127.0.0.1"
    port = int(env.get("CK_PORT") or env.get("PORT") or 8000)
    print(f"Confused Kid is running at http://{'127.0.0.1' if host == '0.0.0.0' else host}:{port}")
    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
