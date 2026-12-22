from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth import service
from app.auth.schemas import LoginIn, RegisterIn, TokenOut, UserOut
from app.db import get_session
from app.errors import error_responses
from app.models import User

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register", status_code=201, response_model=UserOut, responses=error_responses(409, 422)
)
def register(body: RegisterIn, session: Annotated[Session, Depends(get_session)]) -> User:
    user = service.register(session, body.email, body.password)
    session.commit()
    return user


@router.post("/login", response_model=TokenOut, responses=error_responses(401, 422))
def login(body: LoginIn, session: Annotated[Session, Depends(get_session)]) -> TokenOut:
    token = service.authenticate(session, body.email, body.password)
    return TokenOut(access_token=token, expires_in=service.TOKEN_TTL_SECONDS)
