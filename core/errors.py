"""Pure-Python domain errors for Sibox core modules (decoupled from FastAPI/HTTP)."""

from __future__ import annotations


class SiboxError(Exception):
    """Base domain error mapped to HTTP status codes by the transport layer."""

    status_code: int = 400

    def __init__(self, detail: str, *, status_code: int | None = None) -> None:
        self.detail = detail
        if status_code is not None:
            self.status_code = status_code
        super().__init__(detail)


class ValidationError(SiboxError):
    status_code = 400


class NotFoundError(SiboxError):
    status_code = 404


class ConflictError(SiboxError):
    status_code = 409
