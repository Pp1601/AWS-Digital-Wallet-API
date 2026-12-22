from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.auth import service
from app.db import get_session
from app.errors import InvalidToken
from app.models import User

# auto_error=False: a missing token must be our 401, not FastAPI's default error
_bearer = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    session: Annotated[Session, Depends(get_session)],
) -> User:
    if credentials is None:
        raise InvalidToken()
    return service.get_token_user(session, credentials.credentials)
