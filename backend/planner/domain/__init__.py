"""Pure business logic: no Django, no I/O, deterministic and fully unit-tested.

Conventions used throughout the domain:

* Distances are metres, durations are seconds, instants are UTC-aware
  ``datetime`` objects. Names carry their unit (``distance_m``, ``drive_s``).
* Weather quantities use the units in which the risk rules are written
  (``wind_mph``, ``rain_in_hr``, ``snow_in_hr``), so rules read like the spec.
"""
