"""Domain-level service exceptions mapped to HTTP errors at the API boundary."""

from __future__ import annotations


class ServiceError(Exception):
    """Base error for application service failures."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class NotFoundError(ServiceError):
    """Requested resource does not exist (HTTP 404)."""


class ConflictError(ServiceError):
    """Operation conflicts with existing state (HTTP 409)."""


class BadRequestError(ServiceError):
    """Malformed or disallowed request input (HTTP 400)."""


class InvalidInputError(ServiceError):
    """Semantically invalid input payload (HTTP 422)."""


class ServiceUnavailableError(ServiceError):
    """Dependent runtime resource (e.g. ML models) is unavailable (HTTP 503)."""
