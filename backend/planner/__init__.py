"""Weather-aware truck route planning.

Package layout (dependencies point inwards only):

* ``domain``    – pure, framework-free business logic (geometry, risk rules,
                  hours-of-service, checkpoints, recommendation, corridor grid).
* ``providers`` – adapters for third-party routing, weather and geocoding APIs.
* ``services``  – orchestration: caching, batching, fallbacks, trip planning.
* ``api``       – the HTTP boundary (validation, serialization, errors).
"""
