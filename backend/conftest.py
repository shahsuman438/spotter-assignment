import pytest
from django.core.cache import cache


@pytest.fixture(autouse=True)
def _locmem_cache(settings) -> None:
    """Tests never depend on a running Redis: use an in-memory cache, empty per test."""
    settings.CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "tests",
        }
    }
    cache.clear()
