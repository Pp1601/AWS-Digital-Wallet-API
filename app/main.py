from typing import Annotated

from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.accounts.router import router as accounts_router
from app.admin.router import router as admin_router
from app.auth.router import router as auth_router
from app.config import settings
from app.db import get_session
from app.error_handlers import register_error_handlers
from app.logging import request_id_middleware, setup_logging
from app.transfers.router import router as transfers_router


def health(session: Annotated[Session, Depends(get_session)]) -> dict[str, str]:
    session.execute(text("SELECT 1"))
    return {"status": "ok", "db": "ok"}


def create_app() -> FastAPI:
    setup_logging(settings.log_level)
    app = FastAPI(title="Digital Wallet API")
    app.middleware("http")(request_id_middleware)
    register_error_handlers(app)
    app.get("/health")(health)
    app.include_router(auth_router)
    app.include_router(accounts_router)
    app.include_router(transfers_router)
    app.include_router(admin_router)
    return app
