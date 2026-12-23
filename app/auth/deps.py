from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.auth import service
from app.db import get_session
from app.errors import Forbidden, InvalidToken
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


def require_admin(user: Annotated[User, Depends(get_current_user)]) -> User:
    if user.role != "admin":  # the database role, not the token claim: demotion is immediate
        raise Forbidden()
    return user
