# Implementation Plan — Weather-Aware Truck Routing

## Context
The Spotter Full Stack assessment asks for a React + Django app that compares 3 truck routes using the weather the truck will meet at each checkpoint. The app scores each route with risk and load-weight rules, recommends one, and shows a corridor weather heatmap with a 0–48 h slider. Requirements and decisions are in [.claude/spec.md](d:/projects/spotter assignment/.claude/spec.md). The repository is currently empty (it holds only the PDF and the spec).

Grading weights decide where effort goes: 40% logic correctness, 40% map and heatmap smoothness, 15% code quality, 5% documentation.

**Confirmed choices:**
- **Routing:** OpenRouteService (`driving-hgv` profile), with the spec's via-point fallback when it returns fewer than 3 alternatives
- **Weather:** Open-Meteo
- **Data stores:** Postgres + Redis
- **Python tooling:** pip with `requirements.txt` and `requirements-dev.txt`, plus ruff and pytest
- **Frontend:** Vite, React and TypeScript, with MapLibre (via `react-map-gl`) and TanStack Query

---

## Phase 1 — Boilerplate: React TS + Django + Docker Compose

### Target tree
```
spotter-assignment/
  .claude/spec.md
  .env.example                 # ORS_API_KEY, DJANGO_SECRET_KEY, POSTGRES_*, REDIS_URL, CORS_ALLOWED_ORIGINS, VITE_API_BASE_URL
  .gitignore  .editorconfig  .gitattributes (LF endings, needed on Windows)
  docker-compose.yml           # dev stack
  README.md                    # quick start (expanded in Phase 7)
  .github/workflows/ci.yml     # lint + test for backend and frontend
  backend/
    Dockerfile                 # python:3.12-slim, non-root user
    entrypoint.sh              # wait for db -> migrate -> exec "$@"
    requirements.txt           # Django 5.x, djangorestframework, django-cors-headers, django-environ,
                               # psycopg[binary], django-redis, httpx, gunicorn, whitenoise
    requirements-dev.txt       # -r requirements.txt + pytest, pytest-django, respx, ruff, factory-boy
    pyproject.toml             # ruff + pytest config only (no packaging)
    manage.py
    config/
      settings.py              # one env-driven settings file (django-environ); DEBUG, DB, cache, CORS, DRF defaults, logging
      urls.py                  # /admin, /api/ -> trips.api.urls
      wsgi.py  asgi.py
    trips/
      apps.py  models.py (empty for now)  admin.py
      api/urls.py  api/views.py   # GET /api/health/ -> {status, db, cache}
      services/__init__.py        # empty package; filled in Phases 2–3
      domain.py                   # placeholder
      tests/test_health.py
    conftest.py
  frontend/
    Dockerfile                 # multi-stage: `dev` (vite --host), `build`, `prod` (nginx serving dist)
    nginx.conf                 # SPA fallback for the prod image
    package.json               # react, react-dom, @tanstack/react-query, maplibre-gl, react-map-gl
                               # dev: vite, typescript, vitest, @testing-library/react, jsdom, eslint, prettier
    tsconfig.json  vite.config.ts (proxy /api -> http://backend:8000; watch.usePolling for Docker on Windows)
    index.html
    src/
      main.tsx  App.tsx        # QueryClientProvider + a layout shell
      api/client.ts            # fetch wrapper, base URL from VITE_API_BASE_URL, typed errors
      components/MapView/MapView.tsx   # full-screen MapLibre map (free OSM/MapTiler-free style) proving tiles render
      components/HealthBadge.tsx       # calls /api/health to prove the stack is wired up
      styles/
      App.test.tsx
```

### docker-compose.yml (dev)
| Service | Image / build | Notes |
|---|---|---|
| `db` | `postgres:16-alpine` | named volume; healthcheck `pg_isready` |
| `redis` | `redis:7-alpine` | healthcheck `redis-cli ping` |
| `backend` | `./backend` | bind-mount code; `runserver 0.0.0.0:8000`; `depends_on` db/redis `service_healthy`; env from `.env` |
| `frontend` | `./frontend` target `dev` | bind-mount `src`; anonymous volume for `node_modules`; port 5173 |

### Done when
- `docker compose up --build` starts all 4 containers with healthy status
- http://localhost:5173 shows the map and a green health badge
- `docker compose exec backend pytest` and `docker compose exec frontend npm test` pass
- `ruff check` and `eslint` pass
- CI is green

---

## Phase 2 — Core domain logic (pure, fully tested) — the 40% logic score
All of this is in `backend/trips/` with **no I/O**, so it runs fast and the tests decide correctness.

- **`domain.py`:** `RiskLevel` IntEnum (LOW=0 … NO_TRAVEL=4); frozen dataclasses `LatLon`, `WeatherSample`, `Checkpoint`, `RouteCandidate`, `RouteSummary`, `RankedRoute`.
- **`services/risk.py`:**
  - `classify_wind`, `classify_rain`, `classify_snow`, using the exact boundary table in spec 5.2 (a half-open interval table, not chained ifs)
  - `apply_load_rules(wind_mph, wind_level, load_lb)`, which only ever raises the level (spec 5.3)
  - `assess(weather, load_lb) -> CheckpointRisk` (per-factor levels, final level, the load rule applied, a reason string)
- **`services/sampling.py`:**
  - `cumulative_distances(polyline)` (haversine, miles)
  - `place_checkpoints(polyline, interval_mi)` (mile 0, every N, destination; skip the extra point if it would be under N/2 from the destination)
  - `interpolate_eta(departure, step_durations, distance_mi)` — uses ORS step `way_points` + `duration`, never a constant speed
- **`services/recommendation.py`:**
  - `attribute_miles(checkpoints)` (centered stretches that add up to the route length)
  - `summarize(route)` → per-level miles + distance-weighted average score
  - `rank(routes)` with the key `(no_travel, severe, high, round(avg,2), duration)`; miles rounded to 0.1
  - `explain(ranked)` → `recommendation_reason`
- **Tests:** table-driven boundary tests (spec section 14); a test for each ranking criterion where all earlier criteria tie; mile attribution adds up to the total; ETA interpolation checked on a synthetic polyline.

---

## Phase 3 — External provider adapters
Each adapter sits behind a small `Protocol`, so tests use fakes and `respx` mocks, never the network.

- **`services/http.py`:** a shared `httpx.Client` / `AsyncClient` factory with 10 s timeouts and 1 retry with backoff.
- **`services/geocoding.py`:** ORS `/geocode/autocomplete` (country focus US); returns `[{label, lat, lon}]`; cached in Redis for 1 day.
- **`services/routing.py`:**
  - ORS `POST /v2/directions/driving-hgv/geojson` with:
    - `alternative_routes: {target_count: 3, share_factor: 0.6, weight_factor: 1.6}`
    - `instructions: true` (steps carry durations)
    - `units: mi`
    - optionally `options.profile_params.restrictions.weight` = load in tonnes
  - **First task:** a spike script that calls ORS for a long US trip (e.g. Chicago→Denver) to confirm whether alternatives come back at that distance. The fallback is built either way.
  - **Fallback:** for each missing route, route origin→via→destination with the via point offset ±15% of the straight-line distance, perpendicular to the midpoint. Drop near-duplicates (>90% overlap of sampled points). Set `is_generated_alternative=True`.
  - Normalizes everything to `RouteCandidate(geometry, distance_mi, duration_s, steps)`.
- **`services/weather.py`:**
  - Open-Meteo `/v1/forecast` with `hourly=wind_speed_10m,wind_gusts_10m,rain,snowfall`, `wind_speed_unit=mph`, `precipitation_unit=inch`, `timezone=UTC`, many coordinates per call (chunked to stay under the per-request limit), chunks fetched concurrently with `AsyncClient` + `asyncio.gather`
  - Coordinates rounded to 0.1° and de-duplicated across all 3 routes; Redis cache key `wx:{lat}:{lon}:{model_run_hour}` (TTL 1 h)
  - `sample_at(lat, lon, eta)` returns the nearest-hour values
  - **Check** in the spike: snowfall units with `precipitation_unit=inch`, and the location limit per request
  - Outside the forecast horizon → `outside_forecast_horizon` error; a failed chunk → affected checkpoints marked `unknown` + warning

---

## Phase 4 — Orchestration, persistence and API
- **Model `Trip`** (Postgres):
  - `id` (UUID), the inputs (origin/destination JSON, departure, load_lb, interval_mi)
  - `result` (JSONField), `created_at`
  - Lets the heatmap endpoint and shared links reuse a plan without recomputing it.
- **`services/planner.py`:** `plan_trip(inputs) -> TripPlan`. Steps: routes → checkpoints + ETAs → batched weather → `risk.assess` → `recommendation.rank` → saved `Trip`.
- **`services/heatmap.py`:**
  - corridor grid from a ~30 mi buffer around the union of routes; adaptive spacing, ≤1,500 points
  - 48 hourly frames from departure hour
  - per-point risk (load rules applied), plus wind / rain / snow layers
  - encoded as base64 `Uint8Array`, shape hours × points
  - cached per trip in Redis
- **DRF (`trips/api/`):**
  - serializers that check the spec 4.1 rules
  - views: `GET /api/geocode`, `POST /api/trips/plan`, `GET /api/trips/{id}`, `GET /api/trips/{id}/heatmap?metric=`
  - an exception handler that produces the uniform `{error:{code,message,field}}` shape
  - `ScopedRateThrottle` on plan and geocode
- **Tests:** serializer validation; `/plan` end to end with all providers faked; heatmap encoding shape and round-trip.

---

## Phase 5 — Frontend features — the 40% UI score
- **`api/`:**
  - types that mirror the API contract (spec section 10)
  - `usePlanTrip` (mutation), `useTrip`, `useHeatmap` (loads after the routes), `useGeocode` (debounced 300 ms)
- **`TripForm/`:**
  - origin and destination comboboxes with autocomplete
  - departure `datetime-local` + time zone label
  - load (lb); interval segmented control 10 / 25 / 50
  - client-side checks that mirror the server's
- **`RouteList/`:**
  - one card per route: distance, duration, arrival, stacked bar of miles per risk level, average risk
  - "Recommended" badge, No Travel warning
  - the reason text
  - clicking a card selects the route
- **`MapView/`:**
  - one GeoJSON source for all routes (data-driven width and color; selected or recommended route on top)
  - one source for all checkpoints (a circle layer colored by level, not one React marker per point)
  - popups with mile, ETA (local time), wind/gust, rain, snow, level, reason
  - fits the map to the routes' bounds
- **Heatmap:**
  - MapLibre `heatmap` layer, fed with point features whose `value` property is swapped per frame
  - decode the base64 data once into a `Uint8Array`
  - on slider change, `source.setData()` reuses the prebuilt feature array, updating only `value`, inside `requestAnimationFrame` (no React re-render per tick)
  - metric toggle: risk / wind / rain / snow
- **`ForecastSlider/`:** 0–48 h, play/pause animation, a label with the absolute time; moves a truck marker to its interpolated position on the selected route at that time.
- **`Legend/`:** a color-blind-safe 5-level scale (shared `lib/risk.ts`), always shown with text labels.
- **States:** skeletons while routes load and then while the heatmap loads; error toasts that map the backend error codes.
- **Tests:** Vitest for form validation, route cards and the slider. The slider test checks that a frame change makes no network call.

---

## Phase 6 — Hardening and performance pass
- Profile slider scrubbing in Chrome Performance for a steady ~60 fps. If `setData` is slow, switch to deck.gl `HeatmapLayer` with `updateTriggers`.
- Simplify route geometry for display (Douglas-Peucker on the server, about 0.0005°) while keeping full geometry for sampling.
- Test the backend with a 2,000-mile trip at a 10 mi interval (~600 checkpoints): batch size, cache hits, total latency under ~5 s with a warm cache.
- Accessibility: keyboard-usable slider and cards, ARIA labels, contrast.
- Run ruff and eslint with no warnings.

---

## Phase 7 — Deployment and documentation
- **Prod images:**
  - backend runs `gunicorn config.wsgi` with whitenoise
  - frontend is `nginx` serving `dist`
  - `docker-compose.prod.yml` for running it locally
- **Hosting:**
  - backend, Postgres and Redis (Key Value) on Render via `render.yaml`
  - frontend on Vercel (`VITE_API_BASE_URL`); `CORS_ALLOWED_ORIGINS` and `CSRF_TRUSTED_ORIGINS` set to the frontend domain
- **README:**
  - live URL, Loom link, screenshot or GIF
  - quick start, env vars
  - architecture diagram and data flow
  - the risk and ranking rules **with every [D] decision from the spec**
  - APIs and their limits; known limitations (no rest stops / HOS, nearest-hour forecast, generated alternatives)
- Update `.claude/spec.md` section 9.2 to record ORS as the chosen provider.
- Loom (5–10 min): demo → logic walkthrough (`risk.py`, `recommendation.py`, tests) → heatmap performance → trade-offs.

---

## Verification (end to end)
1. `docker compose up --build` → all services healthy; `curl localhost:8000/api/health/` returns `{"status":"ok","db":"ok","cache":"ok"}`.
2. `docker compose exec backend pytest` (boundary, ranking, sampling, API tests) and `docker compose exec frontend npm test` pass; CI green.
3. Manual: plan Chicago, IL → Denver, CO, 42,000 lb, 25 mi.
   - 3 routes are drawn, one marked Recommended with a reason
   - checkpoint popups show ETAs in order and weather for those times
   - a checkpoint with wind 35–44 mph shows Severe with the load rule noted
4. Change the load to 30,000 lb and re-plan → load-rule escalations vanish where they should.
5. Drag the slider 0→48 and press Play: the heatmap updates smoothly; the Network tab shows no requests while scrubbing.
6. Check the hosted URL works the same as local.
