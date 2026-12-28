# Weather-Aware Truck Routing

A React + Django app that helps a truck driver choose the safest of 3 routes. For each route it checks the forecast at every checkpoint for the time the truck will **actually be there**, applies the load-weight rules, ranks the routes and explains the recommendation. It also shows a corridor weather heatmap with a smooth 0–48 h forecast slider.

- **Live app:** _TBD (see [Deploy](#deploy))_
- **Loom walkthrough:** _TBD_
- **Spec and decisions:** [.claude/spec.md](.claude/spec.md)

![Three routes from Chicago to Denver with risk-colored checkpoints, a pinned checkpoint popup, the wind heatmap and the forecast slider](docs/screenshot.png)

## Contents

- [What it does](#what-it-does)
- [Quick start](#quick-start)
- [Architecture](#architecture)
- [Risk rules](#risk-rules)
- [Route recommendation](#route-recommendation)
- [Checkpoints and ETAs](#checkpoints-and-etas)
- [Heatmap and forecast slider](#heatmap-and-forecast-slider)
- [API](#api)
- [Third-party APIs and their limits](#third-party-apis-and-their-limits)
- [Testing and quality](#testing-and-quality)
- [Deploy](#deploy)
- [Known limitations](#known-limitations)
- [Project layout](#project-layout)

## What it does

1. **Input:**
   - Origin and destination, with US autocomplete
   - Departure date and time
   - Load weight in lb
   - Weather check interval: every 10, 25 or 50 mi
2. **Three truck routes** from OpenRouteService's `driving-hgv` profile. Missing alternatives are generated (see [Known limitations](#known-limitations)).
3. **Checkpoints** at the chosen interval. Each has an ETA from the router's own step durations (no constant-speed assumption) and the hourly forecast for that ETA.
4. **Risk per checkpoint:**
   - Wind, rain and snow are each classified against the brief's thresholds.
   - Load rules raise the wind level for heavy trucks.
   - The checkpoint level is the worst factor, with a plain-language reason.
5. **Ranking:** routes are ordered by No Travel miles, then Severe miles, High miles, average risk and travel time. A sentence explains which criterion decided it.
6. **Map:**
   - All routes, with the selected one on top.
   - Checkpoints colored and sized by risk. Hover a checkpoint for details; click to pin the popup.
   - Route cards with a miles-per-level bar.
   - Corridor heatmap (risk, wind, rain or snow) with a 0–48 h slider and play button.
   - A truck marker that shows where the truck is at the slider time.
7. **Shareable:** every plan is saved, and the URL `?trip=<id>` reopens it with its inputs.

## Quick start

Needs Docker and a free [OpenRouteService key](https://openrouteservice.org/dev/#/signup).

```bash
cp .env.example .env          # then set ORS_API_KEY
docker compose up --build
```

| URL | What |
|---|---|
| http://localhost:5173 | App (Vite dev server; `/api` is proxied to Django) |
| http://localhost:8000/api/health/ | `{"status":"ok","db":"ok","cache":"ok"}` |

Click **Use example** (Chicago → Denver) and then **Plan routes**.

Compose publishes Postgres and Redis on host ports **15432** and **16379**, so they don't clash with local installs.

**Production-like run:** `docker compose -f docker-compose.prod.yml up --build` runs gunicorn and an nginx-served build as separate origins: http://localhost:8080 calls the API at http://localhost:8001. This is the same cross-origin setup as the hosted version.

**Checks:**

```bash
docker compose exec backend pytest            # 128 tests
docker compose exec backend ruff check .
docker compose exec frontend npm test         # 25 tests
docker compose exec frontend npm run lint     # also: typecheck, format:check, build
```

<details>
<summary>Running without Docker</summary>

```bash
docker compose up db redis                    # or use your own Postgres 16 / Redis 7

cd backend
python -m venv .venv && . .venv/bin/activate  # Windows Git Bash: . .venv/Scripts/activate
pip install -r requirements-dev.txt
POSTGRES_HOST=localhost POSTGRES_PORT=15432 REDIS_URL=redis://localhost:16379/0 python manage.py runserver

cd frontend
npm install
VITE_PROXY_TARGET=http://localhost:8000 npm run dev
```
</details>

### Environment variables

All variables are listed in [.env.example](.env.example).

| Variable | Purpose |
|---|---|
| `ORS_API_KEY` | OpenRouteService key (required) |
| `ORS_BASE_URL` | Default `https://api.heigit.org` (the old `api.openrouteservice.org` returns 410) |
| `DATABASE_URL` or `POSTGRES_*` | Postgres; `DATABASE_URL` wins when set |
| `REDIS_URL` | Cache for weather, geocoding and heatmaps |
| `DJANGO_DEBUG`, `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS` | Standard Django; production hardening turns on when `DEBUG` is off |
| `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS` | The frontend's origin in production |
| `THROTTLE_PLAN` / `THROTTLE_GEOCODE` / `THROTTLE_HEATMAP` | Per-IP limits (default 15 / 60 / 15 per minute) that protect the free API quotas |
| `VITE_API_BASE_URL` | API origin baked into the frontend build; empty means same origin |
| `VITE_MAP_STYLE_URL` | Optional MapLibre style; the default is OpenFreeMap Positron (no key) |

## Architecture

```mermaid
flowchart LR
  subgraph Browser["Browser: React 19 + TypeScript"]
    Form[TripForm] -->|POST /api/trips/plan/| Q[TanStack Query]
    Q --> Cards[RouteList]
    Q --> Map["MapView (MapLibre GL)"]
    Q -->|GET heatmap once| Decode[Decode to Uint8Array]
    Slider[ForecastSlider] -->|hour store, rAF| HM[Heatmap layer setData]
    Decode --> HM
  end
  subgraph Django["Django + DRF"]
    API[views + serializers] --> Planner[planner.plan_trip]
    Planner --> Routing[routing: ORS + generated alternatives]
    Planner --> Sampling[sampling: checkpoints + ETAs]
    Planner --> Weather[weather: Open-Meteo batched]
    Planner --> Risk[risk.assess]
    Planner --> Rank[recommendation.rank]
    API --> Heat[heatmap.build_heatmap]
    Heat --> Weather
  end
  Q <--> API
  Routing <--> ORS[(OpenRouteService)]
  Weather <--> OM[(Open-Meteo)]
  Weather <--> Redis[(Redis cache)]
  API <--> PG[(Postgres: Trip)]
```

**Data flow for one plan:**

1. **Validate:**
   - load 1–80,000 lb
   - interval 10, 25 or 50 mi
   - departure no more than 5 min in the past, and inside the forecast horizon
   - origin and destination at least 1 mi apart
2. **Route:** ORS returns up to 3 candidates, each with geometry and per-step durations.
3. **Sample:** checkpoints are placed every N mi. Each one's ETA is interpolated along the steps.
4. **Check the horizon:** if the last ETA falls after the forecast horizon, the request fails with `outside_forecast_horizon`.
5. **Fetch weather:** one batched Open-Meteo lookup for the distinct grid cells of all checkpoints on all routes.
6. **Assess:** each checkpoint gets its forecast for the hour nearest its ETA, then `risk.assess`.
7. **Rank:** `summarize` gives miles per level and average risk for each route, then `rank` orders them and writes the reason.
8. **Save and return:** the plan is saved as a `Trip` (JSON) and returned with HTTP 201. The client then fetches `/heatmap/`, which reuses the saved trip.

The domain logic (`risk.py`, `sampling.py`, `recommendation.py`) is pure Python with no I/O. Provider adapters sit behind small `Protocol`s, so tests use fakes and `respx` mocks and never touch the network.

## Risk rules

All the rules are in [`backend/trips/services/risk.py`](backend/trips/services/risk.py). Every boundary below has a table-driven test in [`test_risk.py`](backend/trips/tests/test_risk.py).

| Level | Score | Wind (mph) | Rain (in/hr) | Snow (in/hr) |
|---|---|---|---|---|
| Low | 0 | w < 25 | r < 0.10 | s < 0.5 |
| Moderate | 1 | 25 ≤ w < 35 | 0.10 ≤ r < 0.25 | 0.5 ≤ s < 1.0 |
| High | 2 | 35 ≤ w < 45 | 0.25 ≤ r < 0.50 | 1.0 ≤ s < 2.0 |
| Severe | 3 | 45 ≤ w < 55 | 0.50 ≤ r ≤ 1.00 | 2.0 ≤ s ≤ 3.0 |
| No Travel | 4 | w ≥ 55 | r > 1.00 | s > 3.0 |

**Load rules** apply to wind only:

| Wind | Load | Result |
|---|---|---|
| 45–54 mph | > 30,000 lb | No Travel |
| 35–44 mph | > 40,000 lb | Severe |

**Checkpoint level** = max(wind after load rules, rain, snow).

Decisions where the brief was ambiguous:

- **Shared range endpoints.** The brief's ranges overlap (0.25 is in both Moderate and High). A shared endpoint belongs to the **higher** level. The exception is the No Travel edge, where the brief says strictly "> 1.00" and "> 3.0": rain of exactly 1.00 and snow of exactly 3.0 are Severe. Wind of exactly 55 is No Travel ("≥ 55").
- **Weight comparisons are strict.** Exactly 30,000 lb does not trigger the 45–54 rule, and exactly 40,000 lb does not trigger the 35–44 rule.
- **Load rules only raise a level,** never lower it.
- **Sustained wind at 10 m drives the level.** Gusts are shown but don't classify.
- **Precipitation** is Open-Meteo's hourly total for the preceding hour, which is already an in/hr rate. Snowfall is requested in inches.
- **Reasons** name the factor that decided the level, for example *"Severe: wind 38 mph (High, raised by load rule: wind 35–44 mph with load over 40,000 lb → Severe)."*

## Route recommendation

[`recommendation.py`](backend/trips/services/recommendation.py) compares routes on this key, lowest first:

```
(No Travel miles, Severe miles, High miles, average risk score, travel time)
```

- **No Travel first.** The brief's order (Severe → High → average → time) doesn't mention No Travel, so it is placed ahead of Severe. Routes with No Travel miles get a ⛔ warning. If every route has some, the least-bad one is still ranked first and a warning says no route is safe.
- **Mile attribution.** Each checkpoint covers the road closest to it: half the gap to each neighbor. The origin and destination cover only the inner half. These stretches add up exactly to the route length. The average risk is the distance-weighted mean score.
- **Ties.** Miles are rounded to 0.1 and the average to 2 decimals before comparing, so floating-point noise never decides the order.
- **Explanation.** The reason names the first criterion that separated the winner from the runner-up, for example *"Via I-80 & I-88 has the shortest travel time (19h 07m vs 22h 24m for Via US-20 & US-81), with earlier criteria tied."*
- **Unknown weather.** A checkpoint whose forecast failed counts as `unknown_miles`. It is left out of the level totals and the average, and a warning is returned.

## Checkpoints and ETAs

[`sampling.py`](backend/trips/services/sampling.py):

- Checkpoints go at mile 0, every N miles, and at the destination. If the last regular checkpoint is within N/2 of the destination, it is dropped, because the destination already covers that stretch.
- Distances are haversine.
- **ETA** = departure + time to that distance. Time is interpolated inside ORS's per-step durations, which add up exactly to the route duration, so slow city stretches and fast interstates are timed correctly.
- **Forecast** = the hourly value for the hour nearest the ETA (UTC).
- Rest stops and HOS breaks are not modeled; the ETA is pure driving time.

## Heatmap and forecast slider

[`heatmap.py`](backend/trips/services/heatmap.py) builds the data on the server. [`HeatmapController.tsx`](frontend/src/components/MapView/HeatmapController.tsx) renders it on the client.

- **Corridor grid.**
  - Points within about 30 mi of any route.
  - Spacing is a multiple of 0.1°, widened in longitude by 1/cos(lat) so cells are roughly square.
  - At most 300 points.
- **Frames.** 49 hourly frames (hours 0–48). Hour 0 is the departure time rounded down to the UTC hour.
- **Four metrics in one response.**
  - Risk uses the same rules as checkpoints, load rules included.
  - Wind, rain and snow are the raw values.
  - Each metric is a base64 `Uint8Array` laid out row-major by hour, with 255 meaning missing.
  - A long trip's payload is about 75–110 KB.
- **No refetching while scrubbing.**
  - The client decodes the data once.
  - Moving the slider writes the hour to a tiny external store.
  - A `requestAnimationFrame` callback refills one reused `Float32Array` of weights and calls `GeoJSONSource.setData`.
  - React doesn't re-render on each tick, and the browser's Network tab stays empty.
  - Measured in headless Edge with software WebGL: about 8 ms of script per frame, 0 requests over a 0→48 scrub.
- **Truck marker.** It moves along the selected route to where the truck is at the slider time. Its position is interpolated from the route's `vertex_offsets_s`, the same timing as the checkpoint ETAs.
- **Colors.**
  - Risk levels use the status palette: green, amber, orange, red and black. Marker **size** grows with level as a second cue, and labels are always shown.
  - The heatmap uses one blue sequential ramp (light to dark), so it never competes with the risk colors.
- **Lazy-loaded map.** MapLibre (about 1 MB) loads in its own chunk, so the form is usable straight away. The main bundle is 275 KB (86 KB gzipped).

## API

All errors share one shape: `{"error": {"code": "...", "message": "...", "field": "origin.lat"}}`. Codes:

| Code | Status |
|---|---|
| `validation_error` | 400 |
| `geocode_not_found` | 404 |
| `not_found` | 404 |
| `no_route` | 422 |
| `outside_forecast_horizon` | 422 |
| `upstream_unavailable` | 502 |
| `not_configured` | 503 |
| `rate_limited` | 429 |

| Endpoint | Description |
|---|---|
| `GET /api/health/` | Database and cache status |
| `GET /api/geocode/?q=chicago` | Up to 6 US places `[{label, lat, lon}]`, cached for 24 h |
| `POST /api/trips/plan/` | Body: `{origin:{label,lat,lon}, destination, departure_time, load_weight_lb, sample_interval_mi}`. Returns 201 with the plan. |
| `GET /api/trips/<id>/` | A saved plan |
| `GET /api/trips/<id>/heatmap/` | The corridor heatmap, cached for 1 h |

The plan response has these top-level fields:

```
trip_id, recommended_route_id, recommendation_reason, warnings[],
departure_time, load_weight_lb, sample_interval_mi, origin, destination
```

`routes[]` holds one object per route:

| Field | Contents |
|---|---|
| `id` | `A`, `B` or `C` |
| `label` | e.g. "Via I-80 & I-88" |
| `is_generated_alternative` | true when built from a via-point |
| `distance_mi`, `duration_s`, `arrival_time` | Route totals |
| `geometry`, `vertex_offsets_s` | Simplified for display, with matching time offsets |
| `summary` | `{rank, level_miles, unknown_miles, avg_risk_score, max_level}` |
| `checkpoints[]` | See below |

Each checkpoint has:

| Field | Contents |
|---|---|
| `index`, `mile`, `lat`, `lon`, `eta` | Position and arrival time |
| `weather` | `{wind_mph, gust_mph, rain_in_hr, snow_in_hr, forecast_hour}` |
| `levels` | `{wind, rain, snow}` |
| `level`, `load_rule_applied`, `reason` | Final level and why |

All times are UTC ISO-8601. The UI shows them in the browser's time zone, labeled.

## Third-party APIs and their limits

| API | Used for | Notes |
|---|---|---|
| **OpenRouteService** (HeiGIT) | Truck routing (`driving-hgv`), geocoding (Pelias autocomplete, US only) | Free key: 2,000 directions a day, 40 a minute. Moved from `api.openrouteservice.org` to `api.heigit.org` on 2026-11-24. **`alternative_routes` only works for routes under 100 km**, so longer trips use generated alternatives. |
| **Open-Meteo** | Hourly wind, gusts, rain and snowfall | No key. 16-day horizon. Free tier allows about 600 locations a minute; the budget is managed as described below. |
| **OpenFreeMap** | Positron vector basemap | No key |

How weather lookups are kept within the limits:

- **Grid and cache.** Points snap to a 0.1° grid (about 7 mi), so nearby checkpoints, the three routes and the heatmap share forecasts. Each cell's forecast is cached for each UTC day for 1 hour.
- **Batching.** Requests go in chunks of 100 locations, 4 at a time. Each call has a 15 s timeout and one retry on transport errors, 429 or 5xx.
- **Partial failure.** A failed chunk marks its checkpoints unknown and the plan carries on. Only a total failure returns `upstream_unavailable`.
- **Rate-limit budget.** One plan uses at most 250 distinct cells and one heatmap at most 300 points. Longer trips use coarser cells, 0.2° and up, and the response warns about it. For example, LA → Atlanta at 10 mi spacing has 699 checkpoints on a 0.5° grid.

Measured on the dev stack:

| Trip | Cold plan | Warm plan | Heatmap |
|---|---|---|---|
| Chicago → Denver, 25 mi | 3.8 s | 2.6 s | 1.7 s first time, 0.28 s cached |
| LA → Atlanta, 10 mi | 4.8 s | 3.6 s | 1.6 s first time, 0.23 s cached |

Most of the warm time is ORS routing, which is not cached.

## Testing and quality

- **Backend: 128 pytest tests.**
  - Every risk boundary and load-rule edge.
  - Mile attribution adds up to the route length.
  - Each ranking criterion decides a case where the earlier ones tie.
  - Checkpoint spacing and ETA interpolation.
  - ORS parsing, alternatives fallback, dedupe and labels (respx).
  - Open-Meteo batching, caching, partial failure and grid coarsening (respx).
  - Heatmap encoding.
  - The API end to end with faked providers.
- **Frontend: 25 Vitest + Testing Library tests.**
  - Form validation.
  - Route cards and risk bar.
  - Slider and metric controls; a frame change makes no network call.
  - Heatmap decoding and truck-position interpolation.
  - App shell, and a shared-link reload.
- **Tooling:**
  - Backend: ruff for lint and format.
  - Frontend: oxlint, Prettier and `tsc -b` type checking.
  - **CI** ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs all of these, plus a migrations check and production image builds.

## Deploy

[`render.yaml`](render.yaml) is a Render Blueprint with four parts: the API (Docker and gunicorn), free Postgres, free Key Value (Redis) and a static site for the frontend.

1. Push the repo to GitHub. In Render, choose **New → Blueprint** and pick the repo.
2. Fill in the values the blueprint asks for:

   | Value | Set to |
   |---|---|
   | `ORS_API_KEY` | Your OpenRouteService key |
   | `VITE_API_BASE_URL` | `https://spotter-api.onrender.com` (the API's URL) |
   | `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS` | `https://spotter-web.onrender.com` (the frontend's URL) |

   `DJANGO_SECRET_KEY` is generated, and `DATABASE_URL` and `REDIS_URL` are wired up automatically. `RENDER_EXTERNAL_HOSTNAME` is added to `ALLOWED_HOSTS`.
3. Once both are live, open the frontend URL and plan a trip.

**Frontend on Vercel instead:** import the repo with root directory `frontend` ([vercel.json](frontend/vercel.json) sets the build). Set `VITE_API_BASE_URL` to the API's URL, and add the Vercel domain to the API's `CORS_ALLOWED_ORIGINS`.

On the free plans, the API sleeps after about 15 minutes idle, so the first request takes about a minute, and the free Postgres expires after 30 days.

## Known limitations

- **Alternatives are partly generated.** ORS only returns alternatives for routes under 100 km. For longer trips, the 2nd and 3rd routes come from via-points to the side of the main route's midpoint, and are marked "generated alternative".
  - Offsets of ±15% and then ±30% of the straight-line distance are tried.
  - Candidates more than 1.6× the main route's duration are dropped.
  - Near-duplicates (more than 90% shared) are dropped.
  - If fewer than 3 distinct routes exist, the UI says so.
- **No hours-of-service or rest stops.** ETAs are continuous driving time, so long trips arrive earlier than a real truck would.
- **Forecast resolution.**
  - The nearest hourly value is used, on a 0.1° grid, or coarser for very long trips.
  - Point forecasts are not road-weather observations.
  - The forecast horizon is 16 days, and a trip must end within it.
- **The heatmap is an approximation.** It is a MapLibre density heatmap over grid points, with radius matched to grid spacing. It shows the shape of the risk, not exact cell values; checkpoint popups show the exact values.
- **The truck's weight isn't sent to the router.** The `driving-hgv` profile is used, but weight and height restrictions are not set. Risk rules are the only place the load is used.
- **Routing isn't cached.** Re-planning the same trip calls ORS again.
- **Open-Meteo's free tier is shared** per server IP. Several long trips in the same minute can still hit 429. The affected checkpoints come back "unknown" with a warning, and the heatmap is not cached so it can be retried.

## Project layout

```
backend/
  config/                 settings (env-driven), urls, wsgi
  trips/
    domain.py             RiskLevel, Checkpoint, RouteCandidate, RouteSummary, ...
    services/
      risk.py             thresholds, load rules, checkpoint assessment
      sampling.py         checkpoints, haversine, ETA interpolation
      recommendation.py   mile attribution, summaries, ranking + reason
      routing.py          ORS client, generated alternatives, dedupe, labels
      weather.py          Open-Meteo batching, caching, adaptive grid
      heatmap.py          corridor grid, 49-hour multi-metric frames
      geocoding.py        ORS Pelias autocomplete
      planner.py          orchestration -> plan payload
    api/                  DRF serializers, views, uniform errors, throttles
    models.py             Trip (inputs + result JSON)
    tests/                pytest (+ fakes.py)
frontend/src/
  api/                    typed fetch client, TanStack Query hooks
  components/
    TripForm/             form, ARIA combobox autocomplete, validation
    RouteList/            route cards, risk bar
    MapView/              MapLibre map, layers, heatmap controller, popup, truck
    ForecastSlider/       0–48 h slider, play/pause, metric switch
    Legend/
  lib/                    risk palette, heatmap decode, track interpolation, store
docker-compose.yml        dev: db, redis, backend (runserver), frontend (Vite)
docker-compose.prod.yml   prod-like: gunicorn API + nginx SPA on separate origins
render.yaml               Render Blueprint
```
