import uuid
from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.errors import EmailTaken, InvalidCredentials, InvalidToken
from app.models import User

TOKEN_TTL_SECONDS = 1800

hasher = PasswordHash.recommended()
# verified when the email is unknown, so response time does not reveal which emails exist
_DUMMY_HASH = hasher.hash("dummy password")


def _normalize(email: str) -> str:
    return email.strip().lower()


def register(session: Session, email: str, password: str) -> User:
    user = User(email=_normalize(email), password_hash=hasher.hash(password))
    session.add(user)
    try:
        session.flush()
    except IntegrityError as exc:  # uq_users_email: also covers concurrent registrations
        raise EmailTaken() from exc
    return user


def authenticate(session: Session, email: str, password: str) -> str:
    user = session.scalar(select(User).where(User.email == _normalize(email)))
    valid = hasher.verify(password, user.password_hash if user else _DUMMY_HASH)
    if user is None or not valid:
        raise InvalidCredentials()
    now = datetime.now(UTC)
    claims = {
        "sub": str(user.id),
        "role": user.role,
        "iat": now,
        "exp": now + timedelta(seconds=TOKEN_TTL_SECONDS),
    }
    return jwt.encode(claims, settings.jwt_secret, algorithm="HS256")


def get_token_user(session: Session, token: str) -> User:
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=["HS256"],
            options={"require": ["sub", "iat", "exp"]},
        )
        user_id = uuid.UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError) as exc:
        raise InvalidToken() from exc
    user = session.get(User, user_id)
    if user is None:
        raise InvalidToken()
    return user
