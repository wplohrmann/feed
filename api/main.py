from __future__ import annotations

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .auth import require_auth
from .config import get_settings
from .routes import actions as actions_routes
from .routes import items as items_routes
from .routes import sessions as sessions_routes


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="feed", version="0.1.0")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health")
    def health(_: str = Depends(require_auth)) -> dict:
        return {"status": "ok"}

    @app.get("/api/health")
    def api_health(_: str = Depends(require_auth)) -> dict:
        return {"status": "ok"}

    app.include_router(items_routes.router)
    app.include_router(actions_routes.router)
    app.include_router(sessions_routes.router)

    return app


app = create_app()
