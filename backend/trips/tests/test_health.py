from unittest.mock import patch

import pytest
from django.urls import reverse
from rest_framework.test import APIClient


@pytest.fixture
def client() -> APIClient:
    return APIClient()


@pytest.mark.django_db
def test_health_ok(client: APIClient) -> None:
    response = client.get(reverse("trips:health"))

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db": "ok", "cache": "ok"}


@pytest.mark.django_db
def test_health_reports_cache_failure(client: APIClient) -> None:
    with patch("trips.api.views.cache.set", side_effect=ConnectionError("redis down")):
        response = client.get(reverse("trips:health"))

    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "db": "ok", "cache": "error"}
