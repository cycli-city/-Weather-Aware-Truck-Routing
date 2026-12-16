# 0005: Resilience, quotas and degraded results

**Status:** accepted

## Context

Every answer depends on public services that can be slow, down or rate
limited. Open-Meteo's free tier is limited per IP address. On shared hosting,
neighbours share that IP. It was observed, from this project's own shared egress
IP, that one of three simultaneous requests was refused as "daily limit
exceeded" while the other two succeeded: the service's nodes count quota
independently.

## Decision

- **One HTTP client** for all upstreams, with:
  - pooled connections and explicit timeouts (20 s);
  - a generic `User-Agent` that carries no personal data;
  - timing logs carrying the request id.
- **Retries.**
  - Transport errors and 502/503/504 are retried with jittered exponential
    backoff, because they are usually transient. Every upstream call is
    idempotent.
  - A 429 is retried exactly once, after a one-second pause.
  - If limiting persists, `UpstreamRateLimitedError` carries the provider's
    retry delay up to the API, which returns 503 with `Retry-After`.
- **Degrade instead of failing.**
  - If weather is unavailable, the plan still returns routes ranked by travel
    time, with a notice saying why and when to retry ("Try again in a
    minute.").
  - **All or nothing.** If any forecast batch of a plan fails, the plan is
    ranked by travel time, even when other batches succeeded. Partial data
    would bias the ranking: a route could look safest only because its
    dangerous stretch happened to fall in the missing batch.
  - Partial forecasts are flagged, and so are trips where every route crosses
    No Travel conditions.
  - Routing falls back to the other engine (ADR 0001).
- **Typed errors.** Failures map to a stable `{"error": {code, message,
  details}}` envelope with precise codes (`route_not_found`, `trip_too_long`,
  `upstream_rate_limited`, …). The UI shows each one in plain language, and
  unexpected errors are logged with the request id.
- **Protecting the quota:**
  - plans are budgeted (at most 250 forecast locations, ADR 0002);
  - responses are cached (forecasts 30 min, routes 6 h, geocoding 24 h);
  - forecast batches run two at a time;
  - inbound requests are throttled per IP (plans 60/h, heatmaps 60/h,
    geocoding 900/h).
- **Paid key.** An `OPEN_METEO_API_KEY` switches to the commercial endpoint
  without code changes.

## Consequences

- An outage of the weather service makes the app less useful, not broken.
- Users see accurate, actionable messages instead of generic failures.
- In-process caches are per worker. Multi-instance deployments should use
  `CACHE_BACKEND=redis`, so caches and rate limits are shared.
