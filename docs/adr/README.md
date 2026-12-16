# Architecture decision records

Short records of the decisions that shape this codebase: the context, the
choice, and what it costs. Newest last.

| # | Decision |
| --- | --- |
| [0001](0001-routing-engines-and-alternatives.md) | Truck routing with Valhalla, OSRM for long trips and as a fallback; how three distinct routes are found |
| [0002](0002-weather-at-the-trucks-eta.md) | Sampling the forecast where and when the truck will be: schedule, checkpoints, interpolation, quota |
| [0003](0003-risk-rules-and-ranking.md) | Reading the risk table exactly, and ranking routes lexicographically with No-Travel miles first |
| [0004](0004-corridor-heatmap.md) | A compact byte-encoded corridor forecast, classified per pixel in WebGL |
| [0005](0005-resilience-and-quotas.md) | Failing gracefully: retries, the 429 policy, degraded rankings and user-facing notices |
