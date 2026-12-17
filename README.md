# Weather-Aware Truck Routing

Plan the safest truck route for a load, a departure time and the weather that
will actually be on the road when the truck gets there.

Enter an origin, a destination, a departure time and the load weight. The app
finds three route options, works out when the truck reaches every checkpoint
(10, 25 or 50 miles apart, hours-of-service breaks included), reads the
forecast for that place *at that time*, scores wind, rain and snow with
load-aware rules, and recommends the safest route with a plain-language reason.
A weather heatmap along the corridor, with a 0–48 hour forecast slider, shows
how conditions develop while each route's truck moves along the map.

![The planner: a recommendation, three route options and a winter storm on the corridor heatmap](docs/images/app.webp)

<sub>Screenshot of the end-to-end test fixtures: real routes through a
<em>synthetic</em> storm, so every risk level is visible.</sub>

**Live demo:** <https://weather-aware-truck-routing-xxs6.onrender.com> (free tier: the first request after a quiet period takes about 30 seconds to wake the server).

**Contents:**
[Features](#features) ·
[How it works](#how-it-works) ·
[Risk rules](#risk-rules) ·
[Recommendation](#choosing-the-recommendation) ·
[Architecture](#architecture) ·
[API](#api) ·
[Running locally](#running-locally) ·
[Testing and quality](#testing-and-quality) ·
[Deployment](#deployment) ·
[Assumptions and limitations](#assumptions-and-limitations) ·
[Design decisions](docs/adr/)

## Features

| The brief asks for | Where it is |
| --- | --- |
| Origin, destination, departure date/time, load weight | Trip form with place search (city, state or ZIP; or `lat, lon`), validated like the API |
| Three route options from a routing API | Valhalla truck routing with distinct alternatives; OSRM for long trips and as a fallback |
| Weather every 10/25/50 miles at the truck's ETA | Checkpoint ETAs include the speed governor and HOS stops; the forecast is interpolated to each ETA |
| Risk from the wind, rain and snow table plus load rules | One rule engine, its exact boundaries tested and property-tested |
| Recommend by Severe miles, High miles, average risk, travel time | Lexicographic ranking (No-Travel miles first), with a decision matrix and a rationale |
| Routes, checkpoints, risk levels, ETAs and summaries on a map | Risk-coloured routes, checkpoint popups, HOS stops, a moving truck per route, route cards |
| Weather heatmap with a 0–48 h forecast slider | WebGL heatmap of risk or of each hazard; slider, keyboard control and playback |

It also handles the unhappy paths. A slow or failing weather API degrades to
a time-only ranking with a notice. Rate limits are retried once, then
explained. Places that can't be routed, trips that are too long, and partial
forecasts each get a specific message rather than a generic failure.

## How it works

```mermaid
flowchart LR
    A[Origin, destination,<br/>departure, load] --> B[Route options<br/>Valhalla truck / OSRM]
    B --> C[Drive schedule<br/>65 mph governor + HOS]
    C --> D[Checkpoints<br/>every 10/25/50 mi + ETAs]
    D --> E[Forecast at each ETA<br/>Open-Meteo, batched + cached]
    E --> F[Risk per checkpoint<br/>wind/rain/snow + load rules]
    F --> G[Risk miles per route]
    G --> H[Ranking and rationale]
    B --> I[Corridor grid] --> J[49 hourly frames] --> K[WebGL heatmap]
```

1. **Routes.** Valhalla's truck costing (gross weight = 35,000 lb tare + load,
   capped at 80,000 lb; 13.5 ft high, 8.5 ft wide, 71 ft long) gives up to three
   routes. When it returns fewer *distinct* ones, detours through via points are
   tried, then the general road network (OSRM). A candidate counts only if it is
   at most 1.5× the fastest duration, shares less than 90% of its length with
   an accepted route, and backtracks over at most 3% of its length. Trips longer than Valhalla's public
   limit (1,490 km in a straight line) use OSRM, and the app says so.
2. **Schedule.** Router segment times are capped at 65 mph, a typical fleet
   governor. With hours-of-service on (the default), a 30-minute break follows
   8 h of driving and a 10-hour rest follows 11 h.
3. **Checkpoints.** Mileposts at 0, N, 2N, … plus the destination. Each one
   stands for the stretch of road closest to it, so checkpoint stretches add up
   exactly to the route length; that is what "Severe miles" measures.
4. **Weather at the ETA.** Forecast locations are snapped to a lattice, at
   most 250 per plan, fetched in batches and cached per location and UTC day.
   Wind and temperature are interpolated between hours. Rain, snow and gusts
   are read from the hour that contains the ETA, because Open-Meteo reports
   them as totals for the preceding hour.
5. **Risk and ranking.** See below.
6. **Heatmap.** The corridor within 30 mi of the routes is covered by up to
   250 Web-Mercator cells, with forecasts for 49 hourly frames encoded as bytes
   (about 40 kB). The browser refines the field with a monotone cubic, then
   classifies every pixel using the server's lookup tables. Risk contours are
   smooth, and they move continuously as the slider scrubs.

## Risk rules

| Condition | Low | Moderate | High | Severe | No Travel |
| --- | --- | --- | --- | --- | --- |
| Wind (sustained, mph) | < 25 | 25–34 | 35–44 | 45–54 | ≥ 55 |
| Rain (in/hr) | < 0.10 | 0.10–0.25 | > 0.25–0.50 | > 0.50–1.00 | > 1.00 |
| Snow (in/hr) | < 0.5 | 0.5–1.0 | > 1.0–2.0 | > 2.0–3.0 | > 3.0 |

Load rules apply on top of the table and can only raise a level:

* wind ≥ 55 mph → No Travel for any load;
* wind 45–54 mph and load > 30,000 lb → No Travel;
* wind 35–44 mph and load > 40,000 lb → Severe.

A checkpoint's level is the worst of its three hazards.

**Where the table is ambiguous:**

- **Shared boundaries.** The table lists both 0.25 as the top of Moderate and
  0.25–0.50 for High. Rain and snow bands therefore include their upper bound:
  0.25 in/hr is Moderate, and 1.00 in/hr is Severe. Wind bands are whole-mph
  ranges, so they read as ≥ the lower bound: 35.0 mph is High.
- **Which wind.** "Wind" means sustained wind at 10 m. Gusts are shown for
  context but don't change the level.
- **Missing data.** Checkpoints without a forecast count as *unknown*, never
  as Low.

All of this lives in one rule engine (`backend/planner/domain/risk.py`), served
to the browser by `GET /api/v1/rules`, so the legend and colours always match
the server.

## Choosing the recommendation

Routes are compared on these criteria, in order, and the first difference
decides:

1. **Fewest No-Travel miles.** This is added in front of the brief's list:
   driving through No Travel conditions is worse than any amount of Severe.
2. Fewest Severe miles.
3. Fewest High miles.
4. Lowest average risk (distance-weighted, Low = 0 … No Travel = 4).
5. Shortest travel time, including HOS stops.

Values are compared after rounding (0.1 mi, 0.01 risk, 1 minute), so that
noise never decides. The rationale names the deciding criterion. When the
winner is slower, it is contrasted with the *fastest* route ("Route B has fewer
Severe-risk miles than the faster Route A (0 mi vs 40 mi), for 12m more travel
time"). The "How we decided" tab shows every criterion for every route. If the
weather is unavailable, routes are ranked by travel time and the app says why.

## Architecture

```text
backend/                Django 5.2 + DRF, Python 3.12+, managed by uv
  planner/domain/       Pure logic, no I/O: geometry, risk rules, HOS schedule,
                        checkpoints, ranking, corridor grid, road names
  planner/providers/    Adapters for Valhalla, OSRM and Open-Meteo, plus a shared
                        HTTP client (timeouts, retries, 429 policy, timing logs)
  planner/services/     Orchestration: route finding, cached and batched
                        forecasts, trip planning, the corridor heatmap
  planner/api/          Serializers (request validation, response shape), views,
                        error envelope, request-ID middleware
  config/               12-factor settings, typed env parsing, security headers
  openapi.yaml          Generated OpenAPI 3.1 schema (checked for freshness in CI)
frontend/               React 19 + TypeScript (strict) + Vite
  src/api/              Typed client; types generated from openapi.yaml
  src/state/            Zustand store; the map reads high-frequency state directly
  src/features/planner  Trip form, place search (ARIA combobox), validation
  src/features/results  Recommendation, route cards, decision matrix, checkpoints
  src/features/map      MapLibre map, risk-coloured routes, markers, popups
  src/features/heatmap  Decoding, monotone refinement, WebGL2 layer, shaders
  src/features/forecast Slider, playback, timeline, legends
  e2e/                  Playwright tests and recorded API fixtures
docs/adr/               Architecture decision records
```

**Design choices that shape the code:**

- **Domain at the centre.** Rules and calculations are pure functions over
  immutable data. They don't depend on Django, HTTP or time, so they are tested
  exhaustively, including property-based tests with Hypothesis.
- **Ports and adapters.** Services depend on small protocols
  (`RoutingProvider`, `ForecastProvider`, `Cache`). Swapping a routing or
  weather vendor means adding one adapter.
- **One contract.** The OpenAPI schema is generated from the serializers and
  validated without warnings. The frontend's types are generated from it, and
  backend tests validate real responses against it.
- **Smooth map by construction.** The forecast slider never re-renders React.
  Trucks and the heatmap subscribe to the store and update imperatively, and
  the heatmap only changes shader uniforms while scrubbing.

## API

Interactive documentation is at `/api/docs/`, and the schema at `/api/schema/`
or in [backend/openapi.yaml](backend/openapi.yaml).

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/v1/plan` | Plan a trip: routes, checkpoints, risk, recommendation |
| `POST` | `/api/v1/corridor-forecast` | Heatmap frames for the given route geometries |
| `GET` | `/api/v1/geocode?q=` | Place search (US, Canada, Mexico); also accepts `lat, lon` |
| `GET` | `/api/v1/rules` | The risk rules and ranking criteria in effect |
| `GET` | `/api/v1/health` | Liveness check |

```bash
curl -s localhost:8000/api/v1/plan -H 'Content-Type: application/json' -d '{
  "origin": {"query": "Denver, CO"},
  "destination": {"query": "Salt Lake City, UT"},
  "departure_time": "2026-12-17T15:00:00Z",
  "load_weight_lb": 42000,
  "checkpoint_interval_mi": 25
}'
```

Departures can be up to 7 days ahead, so the whole trip stays within the
forecast horizon. `hos_breaks` defaults to `true`.

Errors share one envelope, `{"error": {"code", "message", "details"}}`:

| Status | Codes |
| --- | --- |
| 400 | `invalid_request`, with field details |
| 422 | `route_not_found`, `location_not_routable`, `location_not_found`, `trip_too_long`, `invalid_trip` |
| 429 | `rate_limited` (per-IP limits), with `Retry-After` |
| 502 | `upstream_error` |
| 503 | `upstream_unavailable`; `upstream_rate_limited`, with `Retry-After` |

Every response carries an `X-Request-ID`, which also appears in the logs.

## Running locally

Prerequisites: Python 3.12+ with [uv](https://docs.astral.sh/uv/), and Node.js
22+. All upstream APIs are free and need no keys.

```bash
make install     # uv sync --frozen && npm ci
make dev         # API on :8000, app on http://127.0.0.1:5173
```

Or run the production image with Redis as a shared cache:

```bash
export DJANGO_SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(50))')"
docker compose up --build    # http://localhost:8000
```

Run `make` with no target to list the other tasks. Configuration is read from
environment variables, all of them documented in [.env.example](.env.example).

## Testing and quality

```bash
make lint    # ruff, mypy --strict, Prettier, ESLint (type-aware + a11y), tsc
make test    # pytest (337 tests, 96% branch coverage) and Vitest (106 tests)
make e2e     # Playwright: 8 scenarios against the production build
```

- **Domain.** Every threshold boundary and load rule is tested. Hypothesis
  property tests check that risk is monotone in each hazard, that the
  vectorized and scalar rule engines agree, that the heatmap lookups reproduce
  the full rule evaluation, that checkpoint stretches tile the route, and that
  the HOS schedule and corridor closing are well behaved.
- **Providers.** Parsers are tested against recorded responses. The HTTP
  client is tested for timeouts, retries and the 429 policy. Upstream failures
  reach users as plain-language messages that name the affected service.
- **API.** Every endpoint, error and throttle is tested, and every response is
  validated against the OpenAPI schema.
- **Frontend.** Pure modules (formatting, motion along a route, heatmap
  decoding and refinement, timeline layout) have unit tests. Components are
  tested with Testing Library.
- **End to end.** Playwright runs the real production build in Chromium with
  the API answered from recorded fixtures: planning, the slider moving the
  trucks, heatmap layers, popups, the decision matrix, validation and errors,
  the phone layout, and an axe accessibility scan of each state.

CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs all of this,
checks that the OpenAPI schema and generated types are up to date, audits
dependencies (`pip-audit`, `npm audit`), and builds and smoke-tests the
container. Dependabot keeps dependencies current.

## Deployment

The [Dockerfile](Dockerfile) builds the frontend and serves it from the same
gunicorn process as the API, so there is one origin with no CORS. The runtime
image:

- runs as a non-root user and has a health check;
- serves fingerprinted assets pre-compressed, with immutable caching;
- sends a strict Content-Security-Policy and other security headers.

**Render.** [render.yaml](render.yaml) is a Blueprint (New → Blueprint →
select this repository). It generates the secret key, enables HTTPS redirects
and HSTS, and health-checks `/api/v1/health`. Any Docker host works the same
way: set `DJANGO_SECRET_KEY`, and set `DJANGO_ALLOWED_HOSTS` (Render's host
name is added automatically).

**Production notes:**

- **Weather quota.** Open-Meteo's free tier is limited per IP address. On
  shared hosting, neighbours can use up that quota. Setting `OPEN_METEO_API_KEY`
  (a commercial key) removes the problem; until then, quota errors degrade
  gracefully.
- **Scaling.** For several instances, set `CACHE_BACKEND=redis` so they share
  cached routes and forecasts, and set `NUM_PROXIES` correctly so per-IP rate
  limits see the real client address.

## Assumptions and limitations

- **Load weight** is the cargo weight, as the brief's load rules imply. The
  truck's gross weight for routing adds a 35,000 lb tare, capped at the
  80,000 lb federal limit.
- **Hours of service** are simplified: the 8-hour break and the 11-hour
  driving limit are modelled. The 14-hour window, sleeper-berth splits and
  weekly limits are not, and stops ignore where parking is available.
- **Wind direction is not considered.** The rules use speed only; the
  crosswind component would be the natural next step for high-profile trailers.
- **Public demo servers** (Valhalla, OSRM, Open-Meteo) have no SLA. OSRM uses a
  car profile without truck restrictions; when it is used, a notice tells the
  driver.
- **Heatmap horizon.** The heatmap covers 48 hours from departure, as the brief
  specifies. Checkpoint forecasts cover the whole trip, up to 7 days out.
- **Software rendering.** The map is WebGL. Under software rendering, as in
  headless CI, playback measured about 10–15 fps, most of it spent redrawing
  the basemap itself.

## Credits

Map data © [OpenStreetMap](https://www.openstreetmap.org/copyright)
contributors. Routing: [Valhalla](https://github.com/valhalla/valhalla) (FOSSGIS
public server) and [OSRM](https://project-osrm.org/). Weather and geocoding:
[Open-Meteo](https://open-meteo.com/) (CC BY 4.0). Basemap:
[OpenFreeMap](https://openfreemap.org/) and OpenMapTiles.
