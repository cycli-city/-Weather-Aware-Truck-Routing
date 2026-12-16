# 0003: Risk rules and ranking

**Status:** accepted

## Context

The brief gives a table of thresholds for wind, rain and snow, three load
rules, and a ranking order: fewest Severe miles, fewest High miles, lowest
average risk, shortest time. The table leaves some boundaries ambiguous; for
example, 0.25 in/hr appears in both Moderate and High. The ranking also does
not mention No Travel.

## Decision

- **One rule engine** (`domain/risk.py`) holds the thresholds as data:
  `Threshold(level, value, inclusive)`. The API's `/rules` endpoint and the
  browser's legend and colours are derived from it.
- **Boundaries.** Rain and snow bands include their upper bound, matching the
  table's "0.10–0.25" for Moderate: 0.25 is Moderate, and 1.00 in/hr rain is
  Severe. Wind bands start at their lower bound: 35.0 mph is High. Every
  boundary has a test.
- **Load rules only escalate.** A checkpoint's level is the worst hazard
  level. The wind level is first raised by any applicable load rule: ≥ 55 mph
  → No Travel; 45–54 mph with more than 30,000 lb → No Travel; 35–44 mph with
  more than 40,000 lb → Severe.
- **Sustained wind** at 10 m drives the wind rule. Gusts are shown for context
  only.
- **Unknown is not Low.** A checkpoint without data counts as unknown miles. It
  never lowers a route's risk.
- **Ranking** compares, in order:
  1. No-Travel miles (added in front, since it dominates Severe);
  2. Severe miles;
  3. High miles;
  4. distance-weighted average risk (0–4);
  5. travel time including stops.

  Values are rounded before comparison (0.1 mi, 0.01, 1 min), so that noise
  never decides; remaining ties go to the route id.
- **Rationale** names the deciding criterion with both values. A slower winner
  is contrasted with the fastest route ("why not the fastest?"); otherwise with
  the runner-up.
- A **vectorized** twin of the rule engine scores heatmap grids. A Hypothesis
  property test asserts it equals the scalar engine for all inputs.

## Consequences

- The ranking matches the brief exactly whenever No Travel is absent, and
  behaves sensibly when it is present.
- Changing a threshold is a one-line data change. Tests, API, legend and
  heatmap follow automatically.
