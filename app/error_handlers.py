from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.errors import DomainError, error_body


def _domain_error(request: Request, exc: DomainError) -> JSONResponse:
    return JSONResponse(error_body(exc.code, exc.message), exc.status, exc.headers)


def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # "input" and "ctx" are left out: they can hold NaN or exception objects (not JSON)
    details = [{key: error[key] for key in ("type", "loc", "msg")} for error in exc.errors()]
    location = ".".join(str(part) for part in details[0]["loc"])
    body = error_body("validation_error", f"{location}: {details[0]['msg']}")
    return JSONResponse({"error": {**body["error"], "details": details}}, 422)


def _http_error(request: Request, exc: HTTPException) -> JSONResponse:
    # unknown route, wrong method, and any HTTPException (FastAPI's subclasses Starlette's)
    code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
    return JSONResponse(error_body(code, exc.detail), exc.status_code, exc.headers)


def register_error_handlers(app: FastAPI) -> None:
    # Starlette types handlers as taking Exception, hence the ignores
    app.add_exception_handler(DomainError, _domain_error)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, _validation_error)  # type: ignore[arg-type]
    app.add_exception_handler(HTTPException, _http_error)  # type: ignore[arg-type]
