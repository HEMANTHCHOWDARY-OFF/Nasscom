"""Entrypoint for running the Cadence adaptive learning platform."""

from __future__ import annotations

from backend import create_app

app = create_app()

if __name__ == "__main__":
    cfg = app.extensions["cadence"]["config"]
    app.run(
        host=cfg.host,
        port=cfg.port,
        debug=not cfg.is_production,
    )
