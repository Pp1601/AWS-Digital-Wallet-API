from typing import Annotated

from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_session
from app.logging import request_id_middleware, setup_logging


def health(session: Annotated[Session, Depends(get_session)]) -> dict[str, str]:
    session.execute(text("SELECT 1"))
    return {"status": "ok", "db": "ok"}


def create_app() -> FastAPI:
    setup_logging(settings.log_level)
    app = FastAPI(title="Digital Wallet API")
    app.middleware("http")(request_id_middleware)
    app.get("/health")(health)
    return app
