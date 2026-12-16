# 0001: Routing engines and finding three distinct routes

**Status:** accepted

## Context

The brief asks for three route options from a routing API, for a truck. Free,
keyless routing services differ:

- **Valhalla** (FOSSGIS public server) has a real truck costing model: weight,
  height, width, length and hazmat, plus OSM truck restrictions. It returns at
  most two alternates, sometimes none. Its public instance rejects trips longer
  than 1,500 km in a straight line (error 154).
- **OSRM** (project demo server) is fast and has no distance limit, but only
  offers a car profile, so it ignores truck restrictions.

Alternatives that differ by a few hundred metres are not real options, and
neither are detours that double back on themselves.

## Decision

1. **Truck first.** Use Valhalla's `truck` costing whenever the straight-line
   distance is under 1,490 km. The truck is described by gross weight (35,000
   lb tare + load, capped at 80,000 lb) and standard dimensions (13.5 × 8.5 ×
   71 ft). Valhalla's `top_speed` is not used: it changes which roads are
   chosen, not just ETAs. The 65 mph governor is applied to the schedule
   instead (ADR 0002).
2. **Fill up to three distinct routes, in stages, stopping as soon as there
   are three:**
   1. the engine's own alternates;
   2. detours through a via point beside the fastest route. The via point is
      offset 18% of the trip length (15–160 km), at 50%, 35% or 65% of the
      way, and marked `through` with a `primary` minimum road class. Two are
      tried at a time;
   3. the other engine's route.
3. **Acceptance rule.** A candidate is accepted when all of these hold:
   - its driving time is at most 1.5× the fastest;
   - it shares less than 90% of its length with every accepted route (points within
     200 m count as shared);
   - it backtracks over at most 3% of its length.
4. **Fallbacks are visible.** OSRM routes long trips, and stands in when
   Valhalla is unavailable. A notice tells the driver whenever routes come
   from the general road network, or when fewer than three distinct routes
   exist.
5. **Routes are cached** for 6 hours. The key is engine, coordinates, via
   point and weight in 1,000 lb buckets; routes do not depend on departure.

## Consequences

- Most trips get real truck routes, and the app never presents near-duplicates
  as choices.
- A detour costs one more upstream call per via point. That is bounded (at most
  six) and cached.
- Long-haul trips (over about 1,500 km) are routed for cars, which the UI says
  plainly. A self-hosted Valhalla would remove the limit; only configuration
  changes (`VALHALLA_URL`, `VALHALLA_MAX_DISTANCE_KM`).
