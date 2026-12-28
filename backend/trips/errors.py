"""Domain errors. The API layer turns these into ``{"error": {code, message, field}}``."""

from __future__ import annotations


class TripError(Exception):
    code = "trip_error"
    status = 400

    def __init__(self, message: str, *, field: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.field = field


class GeocodeNotFound(TripError):
    code = "geocode_not_found"
    status = 404


class NoRoute(TripError):
    code = "no_route"
    status = 422


class OutsideForecastHorizon(TripError):
    code = "outside_forecast_horizon"
    status = 422


class TripNotFound(TripError):
    code = "not_found"
    status = 404


class UpstreamUnavailable(TripError):
    code = "upstream_unavailable"
    status = 502


class NotConfigured(TripError):
    code = "not_configured"
    status = 503
