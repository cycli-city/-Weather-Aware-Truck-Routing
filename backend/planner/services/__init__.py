"""Application services: orchestration of providers and domain logic.

Services own the cross-cutting concerns that the pure domain must not: caching,
batching to respect upstream quotas, concurrency, fallbacks between providers,
and the notices that explain degraded results to the user.
"""
