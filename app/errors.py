class DomainError(Exception):
    code: str
    message: str
    status: int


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


def error_body(code: str, message: str) -> dict[str, dict[str, str]]:
    return {"error": {"code": code, "message": message}}
