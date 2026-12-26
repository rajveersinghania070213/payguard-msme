"""Domain errors mapped to HTTP status codes by the FastAPI exception handlers."""
from __future__ import annotations


class BadRequestError(ValueError):
    """Invalid input for the requested operation → HTTP 400."""


class NotFoundError(LookupError):
    """Requested resource does not exist → HTTP 404."""


class ConflictError(Exception):
    """Operation not allowed in the resource's current state (e.g. draft already sent) → HTTP 409."""


__all__ = ["BadRequestError", "NotFoundError", "ConflictError"]
