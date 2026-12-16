# 0004: The corridor heatmap

**Status:** accepted

## Context

The heatmap must show weather along the routes for every hour from 0 to 48,
follow a slider smoothly, and stay within the forecast API's quota. Three
naive approaches fail:

- **Image tiles of a global model** need a tile service: not free, not keyless.
- **A grid of points drawn as GeoJSON**, re-styled on every slider move, costs
  React and MapLibre work at 60 Hz.
- **Interpolating discrete risk levels** traces grid cells as blocks, and
  invents intermediate levels wherever a level jumps by two between cells.

## Decision

**Server: a compact, cacheable corridor forecast.**

- **The grid.** Cells come from a global Web-Mercator lattice, square on the
  map. The resolution adapts (0.05° to 2°) to keep at most 250 cells within
  30 mi of any route. A 3×3 morphological closing fills gaps of up to two
  cells between nearly parallel routes, which would otherwise be unsampled
  strips. Because the lattice is global, nearby trips reuse cached forecasts.
- **The frames.** 49 hourly frames, each holding three bytes per cell: wind
  (0.5 mph steps), rain (0.005 in/hr) and snow (0.02 in/hr), with 255 meaning
  missing. A 250-cell corridor is about 40 kB, and maps directly onto a GPU
  texture.
- **Risk lookup tables.** Each channel carries the risk level of every byte
  value, at the requested load. The rules are separable: load rules depend on
  wind alone, and the overall level is the maximum over hazards. So a cell's
  level is the maximum of its channels' lookups. A property test checks this
  against the full rule engine for every byte triple. The browser never
  re-implements the rules.

**Browser: a WebGL2 custom layer.**

- **Upload once.** All frames go into one `TEXTURE_2D_ARRAY` when the forecast
  arrives.
- **Refine first.** Before upload, the field is refined 4× with a separable
  monotone cubic (PCHIP). It passes through the data and never overshoots, so
  smoothing can neither invent nor erase a hazard. This removes the straight
  seams of bilinear filtering.
- **Classify per pixel.** The fragment shader interpolates the weather in
  space and time, then looks up the risk level of each channel. The level is
  the maximum, and bands are anti-aliased with `fwidth`. Contours bend with the
  weather and drift continuously as the slider moves, instead of cross-fading
  between hours.
- **Cheap scrubbing.** Moving the slider only changes three uniforms (two
  frame indices and a blend). The layer subscribes to the store directly, so
  React does not re-render.
- **GL hygiene.** GL state is touched only inside `render()`, because MapLibre
  caches it. The layer sits beneath the basemap's labels, and the corridor
  edge is a softened mask.

## Consequences

- One request per plan, about 40 kB, cached and shared across nearby trips.
- The heatmap is smooth and truthful to the data at grid points. Between grid
  points it shows an interpolation, as any weather map does.
- More code than a GeoJSON circle layer: about 300 lines of TypeScript and
  GLSL. The pure parts (decoding, refinement, lookups) are unit-tested, and the
  rendering is covered end to end.
