"""Wire concrete provider adapters from settings. Tests patch these factories."""

from __future__ import annotations

from django.conf import settings

from trips.services.geocoding import Geocoder, OrsGeocoder
from trips.services.routing import OrsRouter, Router
from trips.services.weather import OpenMeteoWeather, WeatherProvider


def get_geocoder() -> Geocoder:
    return OrsGeocoder(api_key=settings.ORS_API_KEY, base_url=settings.ORS_BASE_URL)


def get_router() -> Router:
    return OrsRouter(api_key=settings.ORS_API_KEY, base_url=settings.ORS_BASE_URL)


def get_weather() -> WeatherProvider:
    return OpenMeteoWeather(base_url=settings.OPEN_METEO_BASE_URL)
