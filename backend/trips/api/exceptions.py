"""Uniform error responses: ``{"error": {"code", "message", "field"?}}`` (spec section 10)."""

from __future__ import annotations

from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from trips.errors import TripError


def _first_error(detail, path: str = "") -> tuple[str | None, str]:
    """Flatten DRF's nested validation errors to (field path, first message)."""
    if isinstance(detail, dict):
        for key, value in detail.items():
            sub = key if key != "non_field_errors" else ""
            return _first_error(value, f"{path}.{sub}" if path and sub else (sub or path))
    if isinstance(detail, list) and detail:
        return _first_error(detail[0], path)
    return (path or None), str(detail)


def exception_handler(exc, context):
    if isinstance(exc, TripError):
        body = {"code": exc.code, "message": exc.message}
        if exc.field:
            body["field"] = exc.field
        return Response({"error": body}, status=exc.status)

    response = drf_exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, exceptions.ValidationError):
        field, message = _first_error(exc.detail)
        body = {"code": "validation_error", "message": message}
        if field:
            body["field"] = field
    elif isinstance(exc, exceptions.Throttled):
        body = {"code": "rate_limited", "message": "Too many requests. Please wait a moment."}
    elif response.status_code == status.HTTP_404_NOT_FOUND:
        body = {"code": "not_found", "message": "Not found."}
    else:
        body = {"code": getattr(exc, "default_code", "error"), "message": str(exc.detail)}
    response.data = {"error": body}
    return response
