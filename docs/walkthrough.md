# Walkthrough script (Loom, about 8 minutes)

A suggested order for the recorded walkthrough. Use the hosted app, or run
`make dev`. Times are cumulative.

## 0:00 · The problem (30 s)

- A driver has a load, a departure time and a destination. The fastest route
  is not always the safe one, and the weather that matters is the weather
  *when the truck gets there*.
- The app compares three routes on exactly that, and explains its choice.

## 0:30 · Plan a trip (90 s)

1. Pick **Chicago → Denver** from the examples, or type a city or ZIP. Point
   out the combobox: keyboard-friendly, and validated before submit.
2. Set a departure and a load. Mention the load rules: heavy trailers are
   more sensitive to wind, so the same wind can be Severe for 42,000 lb and
   only High for 20,000 lb.
3. Show the result:
   - the **recommendation** and its one-sentence reason;
   - the **three route cards**, each with distance, travel time, arrival, HOS
     stops, risk by distance and average risk.

## 2:00 · Why this route (60 s)

- Open **How we decided**. The criteria run in order: No-Travel miles, Severe
  miles, High miles, average risk, then travel time. The first difference
  decides, and it is highlighted.
- Explain the one addition to the brief, No-Travel miles first: otherwise a
  route through No Travel conditions could beat one with a few Severe miles.

## 3:00 · The map and the slider (2 min)

1. Hover the checkpoints in the list: the popup shows ETA, wind (with gusts),
   rain, snow and temperature at that time. Severe or No-Travel values are
   highlighted, and the popup notes when a load rule applied.
2. Drag the **forecast slider**: every route's truck moves to where it will be
   at that hour, including breaks and rests. Press **Play**.
3. Switch the heatmap between **Risk**, **Wind**, **Rain** and **Snow**.
   - The risk layer is classified per pixel from the interpolated weather, so
     contours are smooth and move with the slider.
   - The legend's thresholds come from the server's rules.
4. Optionally, load the Denver → Salt Lake City fixture (`make e2e`, or the
   README screenshot) to show a storm crossing I-80.

## 5:00 · How it's built (2 min)

1. **Backend layers:**
   - `domain` holds pure rules and geometry, with no I/O;
   - `providers` are adapters for Valhalla, OSRM and Open-Meteo;
   - `services` orchestrate the work;
   - `api` validates input and shapes responses.
2. **Weather at the ETA:**
   - the 65 mph governor plus HOS rules give the schedule;
   - checkpoints tile the route, so risk miles are exact;
   - the forecast is interpolated to each ETA.
3. **Staying within free quotas:** lattice snapping (at most 250 locations),
   batching, caching per location and day, and graceful degradation (show
   the notice).
4. **Heatmap:** a 40 kB byte-encoded corridor forecast, a WebGL2 texture
   array, monotone cubic refinement, and per-pixel lookup tables from the
   server. Scrubbing never re-renders React.

## 7:00 · Quality (45 s)

- About 440 automated tests:
  - backend property tests on the rules;
  - every API response validated against the OpenAPI schema;
  - Playwright end-to-end tests against the production build, including an
    accessibility scan;
  - CI with strict typing, linting, dependency audits and a container smoke
    test.
- The architecture decision records in `docs/adr` explain the trade-offs.

## 7:45 · Wrap-up (15 s)

- Limitations and next steps, from the README:
  - crosswind direction;
  - full HOS rules;
  - a self-hosted truck router for very long trips;
  - a paid weather key in production.
