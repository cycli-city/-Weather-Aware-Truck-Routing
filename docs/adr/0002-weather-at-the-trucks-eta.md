# 0002: Weather at the truck's ETA

**Status:** accepted

## Context

A forecast is only relevant where and when the truck will be. A 9-hour drive
meets weather from 9 different hours. Driver rules (hours of service, speed
governors) shift arrival times by hours on long trips. Open-Meteo, the free
forecast API, charges one call per location, with per-minute, hourly and daily
limits shared per IP address.

## Decision

- **Schedule first.** Router segment times are capped at 65 mph, a typical
  fleet governor. With HOS on, a 30-minute break follows 8 hours of driving and
  a 10-hour rest follows 11 hours. Stops are placed by distance, and a stop
  delays everything strictly beyond its location. The same timeline gives both
  checkpoint ETAs and the truck's position under the forecast slider, so the
  map and the list agree.
- **Checkpoints.** Mileposts at 0, N, 2N, … plus the destination. A milepost
  within 1 m of the destination merges with it; otherwise none is dropped. Each
  checkpoint represents the stretch of road between the midpoints to its
  neighbours, so stretches add up exactly to the route length (property-tested).
- **Interpolation at the ETA.** Wind speed and temperature are instantaneous,
  so they are interpolated linearly between hours. Rain, snow, gusts and the
  weather code are hourly aggregates for the preceding hour, so they are read
  from the hour that contains the ETA.
- **Quota budgeting.** Checkpoint coordinates are snapped to the finest
  lattice (0.01° to 0.5°) that keeps a plan at or under 250 distinct forecast
  locations. Snapping costs at most a few kilometres of precision on a
  forecast model that is itself 3–25 km.
- **Batching and caching.** Locations are fetched in batches of 100, two
  batches at a time. Results are cached per location and UTC day for 30
  minutes, so overlapping routes and repeated plans reuse forecasts.

## Consequences

- Risk reflects the weather the truck will actually meet, including on trips
  longer than a day.
- A typical plan costs 60–250 forecast locations. Repeated or nearby plans are
  mostly cache hits.
- The schedule is deliberately simplified: no 14-hour window, sleeper-berth
  splits or weekly limits. It is good enough to place the truck in the right
  forecast hour, not to plan compliance.
