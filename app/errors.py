from typing import Any

from pydantic import BaseModel


class DomainError(Exception):
    code: str
    message: str
    status: int
    headers: dict[str, str] | None = None


class AccountNotFound(DomainError):
    code, status, message = "account_not_found", 404, "Account not found"


class InsufficientFunds(DomainError):
    code, status, message = "insufficient_funds", 422, "Insufficient funds"


class SameAccount(DomainError):
    code, status = "same_account", 400
    message = "Source and destination accounts must differ"


class IdempotencyConflict(DomainError):
    code, status = "idempotency_key_conflict", 409
    message = "Idempotency-Key already used with a different request"


class IdempotencyKeyRequired(DomainError):
    code, status = "idempotency_key_required", 400
    message = "Idempotency-Key header is required"


class EmailTaken(DomainError):
    code, status, message = "email_taken", 409, "Email already registered"


class InvalidCredentials(DomainError):
    code, status, message = "invalid_credentials", 401, "Invalid email or password"


class InvalidToken(DomainError):
    code, status, message = "invalid_token", 401, "Invalid token"
    headers = {"WWW-Authenticate": "Bearer"}


class Forbidden(DomainError):
    code, status, message = "forbidden", 403, "Admin access required"


class InvalidPassword(DomainError):
    code, status, message = "invalid_password", 422, "Password must have 8 to 128 characters"


def error_body(code: str, message: str) -> dict[str, dict[str, str]]:
    return {"error": {"code": code, "message": message}}


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorOut(BaseModel):
    """Shape of every error response; validation_error also carries `details`."""

    error: ErrorDetail


def error_responses(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """For `responses=`: makes /docs show the real error body."""
    return {status: {"model": ErrorOut} for status in statuses}
