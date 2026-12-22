from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException


class DomainError(Exception):
    code: str
    message: str
    status: int

    def __init__(
        self, code: str | None = None, message: str | None = None, status: int | None = None
    ) -> None:
        self.code = code or self.code
        self.message = message or self.message
        self.status = status or self.status
        super().__init__(self.message)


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


def _domain_error(request: Request, exc: DomainError) -> JSONResponse:
    return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, exc.status)


def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # "input" and "ctx" are left out: they can hold NaN or exception objects (not JSON)
    details = [{key: error[key] for key in ("type", "loc", "msg")} for error in exc.errors()]
    location = ".".join(str(part) for part in details[0]["loc"])
    error = {
        "code": "validation_error",
        "message": f"{location}: {details[0]['msg']}",
        "details": details,
    }
    return JSONResponse({"error": error}, 422)


def _http_error(request: Request, exc: HTTPException) -> JSONResponse:
    # unknown route, wrong method, and any HTTPException (FastAPI's subclasses Starlette's)
    code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
    error = {"code": code, "message": exc.detail}
    return JSONResponse({"error": error}, exc.status_code, exc.headers)


def register_error_handlers(app: FastAPI) -> None:
    # Starlette types handlers as taking Exception, hence the ignores
    app.add_exception_handler(DomainError, _domain_error)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, _validation_error)  # type: ignore[arg-type]
    app.add_exception_handler(HTTPException, _http_error)  # type: ignore[arg-type]
