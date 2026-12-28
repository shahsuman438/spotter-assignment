"""Place search via the openrouteservice Pelias geocoder (api.heigit.org/pelias/v1)."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from typing import Protocol

import httpx
from django.core.cache import cache

from trips.errors import NotConfigured, UpstreamUnavailable
from trips.services.http import make_client, request

CACHE_TTL_S = 24 * 3600


@dataclass(frozen=True, slots=True)
class Place:
    label: str
    lat: float
    lon: float


class Geocoder(Protocol):
    def autocomplete(self, text: str) -> list[Place]: ...


class OrsGeocoder:
    def __init__(self, api_key: str, base_url: str, client: httpx.Client | None = None) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.client = client or make_client()

    def autocomplete(self, text: str) -> list[Place]:
        if not self.api_key:
            raise NotConfigured("ORS_API_KEY is not set on the server.")
        query = " ".join(text.split())
        key = "geo:v1:" + hashlib.sha1(query.lower().encode()).hexdigest()
        cached = cache.get(key)
        if cached is not None:
            return [Place(**p) for p in cached]

        response = request(
            self.client,
            "GET",
            f"{self.base_url}/pelias/v1/autocomplete",
            service="Geocoding service",
            params={"text": query, "boundary.country": "US", "size": 6},
            headers={"Authorization": self.api_key},
        )
        if response.status_code in (401, 403):
            raise NotConfigured("The geocoding API key was rejected.")
        if response.status_code != 200:
            raise UpstreamUnavailable("Geocoding failed. Please try again.")

        places = [
            Place(
                label=f["properties"]["label"],
                lat=f["geometry"]["coordinates"][1],
                lon=f["geometry"]["coordinates"][0],
            )
            for f in response.json().get("features", [])
            if f.get("geometry", {}).get("type") == "Point"
        ]
        cache.set(key, [asdict(p) for p in places], CACHE_TTL_S)
        return places
