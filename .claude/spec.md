# Spec — Weather-Aware Truck Routing

Source: `fs-assessment-spotter.pdf` (Spotter, Full Stack Developer assessment).

This spec separates **requirements** (taken from the PDF) from **decisions** (choices made here where the PDF is silent or ambiguous). Decisions are marked **[D]**. They can be changed, but the code and README should stay consistent with whatever is chosen.

> Guiding principle from the brief: **prioritize correctness and clarity over extra features.**

---

## 1. Goal

A **React + Django** web app that helps a truck driver pick the safest route based on **weather, load weight and travel time**.

## 2. Evaluation weights (drive priorities)

| Weight | Area | What it means for us |
|---|---|---|
| 40% | Routes, weather, risk and recommendation logic | Pure, well-tested backend logic; exact threshold handling |
| 40% | UI, map and heatmap smoothness and performance | GPU map rendering, slider that never refetches, no jank |
| 15% | Code quality | Clear modules, typed code, tests, no dead code |
| 5% | Documentation and walkthrough | README, architecture notes, Loom |

## 3. Deliverables

- GitHub repository
- Hosted application (public URL)
- 5–10 minute Loom walkthrough

---

## 4. Functional requirements

### 4.1 User inputs
| Input | Requirement | [D] Validation / details |
|---|---|---|
| Origin | Required | Free text with geocoding autocomplete; resolved to lat/lon |
| Destination | Required | Same as origin; must differ from origin |
| Departure date/time | Required | Local time with timezone; not in the past (5-minute grace); departure + trip duration must fall within the weather provider's forecast horizon |
| Load weight | Required | Pounds (lb), integer, 1 – 80,000 (US federal gross limit) |
| Sampling interval | "every 10 / 25 / 50 miles" | **[D]** User-selectable: 10, 25 or 50 miles; default **25** |

### 4.2 The app must
1. Generate **3 route options** using a routing API.
2. Sample weather **every 10 / 25 / 50 miles** along each route, using the truck's **estimated arrival time (ETA)** at each checkpoint.
3. Calculate weather risk using the **risk and load rules** (section 5).
4. **Recommend the best route**, weighing weather risk against travel time (section 6).
5. Show **all routes, checkpoints, risk levels, ETAs and route summaries on a map**.
6. Show a **weather heatmap along the trip corridor** with a **0–48 hour forecast slider**.

Third-party APIs may be used for routing, geocoding and weather. No routing engine needs to be built.

---

## 5. Risk rules

### 5.1 Risk levels
Ordered, with a numeric score used for averaging **[D]**:

| Level | Score |
|---|---|
| Low | 0 |
| Moderate | 1 |
| High | 2 |
| Severe | 3 |
| No Travel | 4 |

### 5.2 Weather thresholds (from the PDF)

| Condition | Low | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| Wind | <25 mph | 25–34 | 35–44 | 45–54 | ≥55 mph |
| Rain | <0.10 in/hr | 0.10–0.25 | 0.25–0.50 | 0.50–1.00 | >1.00 |
| Snow | <0.5 in/hr | 0.5–1.0 | 1.0–2.0 | 2.0–3.0 | >3.0 |

**[D] Exact boundaries.** The PDF's ranges share endpoints (for example, 0.25 appears in both Moderate and High) and wind uses whole numbers. Real values are decimals, so we use:

| Condition | Low | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| Wind (mph) | w < 25 | 25 ≤ w < 35 | 35 ≤ w < 45 | 45 ≤ w < 55 | w ≥ 55 |
| Rain (in/hr) | r < 0.10 | 0.10 ≤ r < 0.25 | 0.25 ≤ r < 0.50 | 0.50 ≤ r ≤ 1.00 | r > 1.00 |
| Snow (in/hr) | s < 0.5 | 0.5 ≤ s < 1.0 | 1.0 ≤ s < 2.0 | 2.0 ≤ s ≤ 3.0 | s > 3.0 |

Rule: a shared endpoint belongs to the **higher** level, except at the No Travel edge for rain and snow, where the PDF says strictly ">1.00" and ">3.0". So 1.00 in/hr of rain is Severe, not No Travel. Wind at exactly 55 is No Travel ("≥55").

**[D] Wind metric.** Use sustained wind speed at 10 m. Show gusts in the UI for information only. (Open question: should gusts drive the classification? See section 12.)

### 5.3 Load rules (from the PDF)
Applied to **wind** after the base classification:

| Wind | Load | Result |
|---|---|---|
| ≥ 55 mph | any | No Travel |
| 45–54 mph | > 30,000 lb | No Travel |
| 35–44 mph | > 40,000 lb | Severe |

- **[D]** Load rules only ever **raise** a level, never lower it.
- **[D]** The weight comparisons are strict: 30,000 lb exactly does **not** trigger the 45–54 rule, and 40,000 lb exactly does **not** trigger the 35–44 rule.
- **[D]** "45–54" means 45 ≤ w < 55 and "35–44" means 35 ≤ w < 45, matching 5.2.

### 5.4 Checkpoint risk
**[D]** `checkpoint_level = max(wind_level_after_load_rules, rain_level, snow_level)`

Store each factor's level and the deciding factor(s) so the UI can explain *why*, for example "High: wind 38 mph with a 42,000 lb load raised to Severe".

---

## 6. Route recommendation

### 6.1 Ranking order (from the PDF)
Prefer, in order:
1. Fewest **Severe** miles
2. Fewest **High** miles
3. Lowest **average risk**
4. Shortest **travel time**

**[D] No Travel.** The PDF's list doesn't mention No Travel. We rank by **fewest No Travel miles first**, then the PDF order. A route with any No Travel miles is shown with a clear "No Travel segment" warning. If **every** route has No Travel miles, the least-bad one is still ranked first, and the UI says that no route is safe to travel.

Sort key (lexicographic, ascending):
```
(no_travel_miles, severe_miles, high_miles, avg_risk_score, duration_seconds)
```

**[D] Tie handling.** Miles are rounded to 0.1 mi and the average risk to 2 decimals before comparing, so tiny floating-point differences don't decide the order.

### 6.2 Mile attribution **[D]**
Each checkpoint stands for the stretch of road closest to it: half the gap to the previous checkpoint plus half the gap to the next. The origin covers only the stretch after it, and the destination only the stretch before it. The covered stretches add up exactly to the route length.

- `level_miles[L]` = sum of the stretch lengths whose checkpoint is level L
- `avg_risk_score` = Σ(score × stretch miles) / total miles

### 6.3 Explanation
The response includes a human-readable `recommendation_reason`, for example: *"Route B: 0 Severe miles (A: 50, C: 25); fewest High miles."*

---

## 7. Checkpoint sampling and ETAs

1. Take the route geometry (polyline) and the provider's per-segment durations.
2. Place checkpoints at mile 0, then every N miles (N = 10 / 25 / 50), plus the destination. If the last regular checkpoint is less than N/2 from the destination, don't add an extra one: the destination is already a checkpoint.
3. Compute each checkpoint's position by interpolating along the polyline (great-circle / haversine distance).
4. **ETA** = departure time + time to reach that distance. Interpolate within the route's per-step or per-segment durations so traffic- and speed-aware timing is kept. **[D]** Don't assume a constant speed.
5. Weather at a checkpoint = the forecast **at its ETA**. **[D]** Use the hourly forecast value for the hour nearest the ETA.
6. **[D]** Rest stops / HOS breaks are not modelled. ETA is pure driving time from the routing API. Say so in the README.

---

## 8. Heatmap and forecast slider

- **Corridor:** **[D]** A grid of points covering a buffer (about 30 mi) around the union of all 3 routes. Spacing adapts to trip length (multiples of 0.1°, longitude widened by 1/cos(lat) so cells are roughly square). *As built:* capped at **300 points**, not 1,500. Open-Meteo's free tier allows about 600 locations a minute, and one plan plus its heatmap has to fit in that.
- **Forecast window:** 48 hourly frames (0–48 h). **[D]** Hour 0 = the departure time, rounded down to the hour. (See section 12; this could instead be "now".)
- **Value shown:** **[D]** The risk level per grid point per hour, worked out exactly like a checkpoint (section 5.4, load rules applied for the entered weight). A toggle shows the raw layer instead: wind, rain or snow.
- **Data flow:** Fetch the whole grid × 48 h **once** per trip. Encode it compactly (for example, `points[]` + `values[hour][pointIndex]` as small ints / a typed array). The slider changes only the **frame index** on the client and **never refetches**.
- **Smoothness:**
  - Render with a GPU layer (MapLibre `heatmap` layer or deck.gl `HeatmapLayer`).
  - Update the slider through `requestAnimationFrame`; don't re-render React on every input event.
  - Optional play/pause button that animates through the hours.
  - Show the truck's estimated position on the active route at the slider time. This links the slider to the checkpoint ETAs.
- The heatmap loads separately from the routes, so the routes appear first.

---

## 9. Architecture **[D]**

### 9.1 Stack
| Layer | Choice | Why |
|---|---|---|
| Frontend | React + TypeScript + Vite | Required React; TS for correctness |
| Map | MapLibre GL JS (via `react-map-gl`) + optional deck.gl | WebGL rendering, native heatmap layer, free tiles |
| Data fetching | TanStack Query | Caching, loading and error states |
| Backend | Django + Django REST Framework | Required Django |
| HTTP client | `httpx` (async-capable) | Concurrent weather batch calls |
| Cache | Django cache (Redis in prod, locmem in dev) | Weather and routing responses |
| Tests | pytest (backend), Vitest + React Testing Library (frontend) | |

### 9.2 Third-party APIs (pick and confirm during implementation)
| Need | Primary | Notes |
|---|---|---|
| Weather | **Open-Meteo** forecast API | Free, no key. Hourly `wind_speed_10m`, `wind_gusts_10m`, `rain`, `snowfall`; unit options `mph` / `inch`; many coordinates per request; 16-day horizon. **Check** snowfall units and the per-request location limit. |
| Routing | Must return **3 alternatives** | Options: OpenRouteService (`driving-hgv` truck profile, `alternative_routes`; **check** its distance limit for alternatives), Mapbox Directions (`alternatives=true`, max 3 routes total), GraphHopper, HERE (truck routing + alternatives). Choose by: 3 alternatives on long US trips, free tier, truck profile. |
| Geocoding | Same provider as routing if available; else Nominatim (follow its 1 req/s and User-Agent policy) | Autocomplete is debounced and proxied through the backend so keys stay server-side |

**Chosen (as built):**
- **Routing and geocoding: OpenRouteService.** It uses the `driving-hgv` profile and Pelias autocomplete limited to the US. `api.openrouteservice.org` was retired on 2026-11-24, so the endpoints are now `https://api.heigit.org/openrouteservice/v2/directions/driving-hgv/geojson` and `https://api.heigit.org/pelias/v1/autocomplete`. The same key works.
- **ORS `alternative_routes` only works for routes under 100 km** (error 2004). Most truck trips are longer, so the via-point fallback below is the **main** way alternatives are made:
  - Offsets of ±15% and then ±30% are tried.
  - `radiuses: -1` lets a via-point snap to the nearest road.
  - Any candidate more than 1.6× the main route's duration is dropped.
- **Weather: Open-Meteo.**
  - `precipitation_unit=inch` also converts `snowfall` to inches. The spike checked this: 0.11 in = 0.28 cm.
  - A multi-location request returns a list. Requests go in chunks of 100 locations, 4 in parallel.
  - Distinct cells per request are capped at 250. A longer trip moves to a coarser cell (0.2°, 0.3°, …) and the response carries a warning saying so.
- **Risk colors:** the status palette, with marker size growing with level as a second cue. Text labels are always shown too. A color-vision-deficiency check showed Low (green) and Severe (red) are too close for deuteranopia without the size cue. The heatmap uses a single-hue blue sequential ramp, so it doesn't compete with the risk colors.

**Fallback if the provider returns fewer than 3 routes:** **[D]** Make the missing alternatives by routing through a via-point offset to the side of the main route's midpoint (for example ±15% of the straight-line distance). Drop near-duplicates (>90% of geometry shared). Label these routes "generated alternative". If 3 distinct routes still can't be found, return what exists and say so in the UI.

### 9.3 Backend layout
```
backend/
  config/                 # Django settings, urls, wsgi
  trips/
    api/                  # DRF views, serializers, urls
    services/
      geocoding.py        # provider adapter
      routing.py          # provider adapter + alternative fallback
      weather.py          # Open-Meteo client, batching, caching
      sampling.py         # checkpoints along polyline + ETA interpolation
      risk.py             # PURE: thresholds, load rules, checkpoint level
      recommendation.py   # PURE: mile attribution, aggregates, ranking
      heatmap.py          # corridor grid + frame encoding
    domain.py             # dataclasses / enums (RiskLevel, Checkpoint, RouteSummary)
    tests/
```
- `risk.py` and `recommendation.py` are **pure functions** with no I/O, fully unit-tested at every threshold boundary.
- Provider adapters sit behind small interfaces, so a provider can be swapped or mocked in tests.

### 9.4 Frontend layout
```
frontend/src/
  api/            # typed client + response types
  components/
    TripForm/     # origin, destination, departure, load, interval
    RouteList/    # summary cards, recommended badge, per-level miles
    MapView/      # routes, checkpoint markers + popups, heatmap layer
    ForecastSlider/
    Legend/
  hooks/          # useTripPlan, useHeatmap, useAnimationFrameSlider
  lib/            # risk colors, formatting (mph, in/hr, mi, time zones)
```

---

## 10. API contract **[D]**

### `GET /api/geocode?q=<text>`
→ `[{ label, lat, lon }]`

### `POST /api/trips/plan`
Request:
```json
{
  "origin": { "lat": 41.88, "lon": -87.63, "label": "Chicago, IL" },
  "destination": { "lat": 39.74, "lon": -104.99, "label": "Denver, CO" },
  "departure_time": "2026-12-17T08:00:00-06:00",
  "load_weight_lb": 42000,
  "sample_interval_mi": 25
}
```
Response:
```json
{
  "trip_id": "uuid",
  "recommended_route_id": "B",
  "recommendation_reason": "string",
  "routes": [
    {
      "id": "A",
      "label": "Via I-80",
      "is_generated_alternative": false,
      "geometry": "encoded polyline or GeoJSON LineString",
      "distance_mi": 1003.4,
      "duration_s": 54000,
      "arrival_time": "ISO-8601",
      "summary": {
        "level_miles": { "low": 800, "moderate": 128, "high": 50, "severe": 25, "no_travel": 0 },
        "avg_risk_score": 0.31,
        "max_level": "severe",
        "rank": 2
      },
      "checkpoints": [
        {
          "index": 0,
          "mile": 0,
          "lat": 41.88, "lon": -87.63,
          "eta": "ISO-8601",
          "weather": { "wind_mph": 12, "gust_mph": 20, "rain_in_hr": 0.0, "snow_in_hr": 0.0, "forecast_hour": "ISO-8601" },
          "levels": { "wind": "low", "rain": "low", "snow": "low" },
          "load_rule_applied": null,
          "level": "low",
          "reason": "string"
        }
      ]
    }
  ],
  "warnings": ["string"]
}
```

### `GET /api/trips/{trip_id}/heatmap/`
*As built:* all four metrics come in one response, so switching metric needs no request. There are 49 frames (hours 0–48 inclusive).
```json
{
  "start_hour": "ISO-8601 (departure rounded down to the UTC hour)",
  "hours": 48,
  "spacing_deg": 0.4,
  "points": [[lon, lat], ...],
  "missing_value": 255,
  "metrics": {
    "risk": { "unit": "level", "per_unit": 1, "display_max": 4, "data": "base64 Uint8, (hours+1) × points, row-major" },
    "wind": { "unit": "mph", "per_unit": 1, "display_max": 60, "data": "..." },
    "rain": { "unit": "in/hr", "per_unit": 100, "display_max": 1.0, "data": "..." },
    "snow": { "unit": "in/hr", "per_unit": 50, "display_max": 3.0, "data": "..." }
  },
  "partial": false
}
```
Value = byte / `per_unit`. The response is cached in Redis for 1 hour unless it is `partial`.
(A trip's inputs are cached server-side under `trip_id` so the heatmap call doesn't resend them.)

### Errors
Consistent `{ "error": { "code", "message", "field"? } }` with codes such as `validation_error`, `geocode_not_found`, `no_route`, `outside_forecast_horizon`, `upstream_unavailable`.

---

## 11. UI requirements

- **Layout:** Form + route cards on the left panel; map fills the rest; slider docked at the bottom of the map.
- **Routes on map:** All 3 drawn. Recommended route on top, thicker, labelled. Clicking a card or a line selects and highlights that route.
- **Checkpoints:** Circle markers colored by risk level. Popup shows mile, ETA (local time), wind/gust, rain, snow, level, and the reason (including any load rule).
- **Route summary cards:** distance, duration, arrival time, miles per risk level (stacked bar), average risk, "Recommended" badge, No Travel warning.
- **Risk colors:** One consistent, color-blind-safe scale used for markers, bars, legend and heatmap. Level names are always shown as text too, never color alone.
- **Legend:** risk levels and heatmap scale.
- **States:** loading (routes, then heatmap), empty, and errors with useful messages.
- **Responsive:** usable on a laptop and a tablet. Mobile is nice-to-have.
- **Performance targets:** slider scrubbing at about 60 fps; checkpoint layers rendered as a single GeoJSON source, not one React component per marker.

---

## 12. Open questions (defaults chosen; confirm if possible)

| # | Question | Default chosen |
|---|---|---|
| 1 | Is "10 / 25 / 50 miles" a user option or one fixed value? | User option, default 25 |
| 2 | Slider hour 0: now, or departure time? | Departure time |
| 3 | Should wind gusts drive the classification? | No, sustained wind only; gusts displayed |
| 4 | How should No Travel rank against Severe? | No Travel miles ranked first |
| 5 | Shared range endpoints | Belong to the higher level (see 5.2) |
| 6 | Weight at exactly 30,000 / 40,000 lb | Doesn't trigger the rule (strict ">") |

---

## 13. Non-functional requirements

- **Secrets:** API keys only in backend env vars. `.env.example` committed; real `.env` never committed.
- **Caching:** Weather is cached by (0.1° cell, UTC date) for 1 hour; the cells of a coarsened request are still on the 0.1° lattice, so cache entries are shared. Geocoding is cached for 24 hours and heatmaps for 1 hour. *As built:* routing is **not** cached. A warm-cache plan takes about 2.6 s (Chicago→Denver) to 3.6 s (LA→Atlanta at 10 mi), and nearly all of that is ORS.
- **Upstream calls:** batched and concurrent, with timeouts (about 10 s) and one retry with backoff. Partial weather failure → that checkpoint is marked "unknown" and a warning is returned, rather than failing the whole request.
- **Rate limiting:** basic per-IP throttle on `/plan` and `/geocode` (DRF throttling).
- **Time zones:** all times are UTC ISO-8601 on the wire; the frontend shows them in the user's local zone, labelled.
- **Units:** imperial throughout (mi, mph, in/hr, lb), matching the brief.

## 14. Testing

- **risk.py:** a table-driven test for every boundary value in 5.2 and 5.3 (for example wind 24.9/25/34.9/35/44.9/45/54.9/55; rain 0.0999/0.10/0.25/0.50/1.00/1.0001; snow 0.49/0.5/1.0/2.0/3.0/3.01; weights 30,000/30,001/40,000/40,001).
- **recommendation.py:** mile attribution adds up to the route length; each ranking criterion decides a case where the earlier ones tie; No Travel handling.
- **sampling.py:** checkpoint spacing; destination included; ETA interpolation against a synthetic polyline with known durations.
- **API:** serializer validation; full `/plan` with mocked providers (no real network in tests).
- **Frontend:** form validation; route card rendering; slider changes the frame without network calls.

## 15. Deployment **[D]**

- Backend: Render / Railway / Fly.io (gunicorn, Postgres not required unless trips are stored; Redis optional).
- Frontend: Vercel / Netlify, with `VITE_API_BASE_URL` pointing at the backend; CORS restricted to the frontend origin.
- `docker-compose.yml` for local development.
- *As built:*
  - `render.yaml` is a Blueprint with the API (Docker, gunicorn on `$PORT`), Postgres (`DATABASE_URL`), Key Value (Redis) and a static frontend.
  - `frontend/vercel.json` is there for anyone who would rather host the frontend on Vercel.
  - `docker-compose.prod.yml` runs the same split setup locally (nginx on :8080 calling the API on :8001 across origins).

## 16. Documentation

README contains:
- Live URL, Loom link, and a screenshot or GIF
- Setup (local and Docker), env vars
- Architecture diagram and data flow (input → routes → checkpoints/ETAs → weather → risk → ranking → UI)
- The risk and ranking rules as implemented, **including every [D] decision and assumption** from this spec
- APIs used and their limits
- Known limitations (no HOS/rest stops, forecast resolution, alternative-route fallback)

## 17. Acceptance checklist

- [x] User can enter origin, destination, departure date/time, load weight (and interval)
- [x] 3 routes generated (or a clear message if fewer exist)
- [x] Checkpoints every 10/25/50 mi, each with an ETA and the forecast at that ETA
- [x] Risk levels match the thresholds and load rules exactly (tests prove the boundaries)
- [x] Recommendation follows: No Travel → Severe miles → High miles → avg risk → travel time
- [x] Map shows all routes, checkpoints, risk levels, ETAs and summaries
- [x] Corridor heatmap with a smooth 0–48 h slider (no refetch while scrubbing)
- [ ] Hosted app reachable; GitHub repo public or shared; Loom recorded (5–10 min)
- [x] README documents the setup, the decisions and the limitations
