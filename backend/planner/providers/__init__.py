"""Adapters for third-party routing, weather and geocoding services.

Each adapter translates between one vendor's API and the domain model, and maps
vendor failures onto :mod:`planner.providers.errors`, so nothing outside this
package knows which vendors are in use.
"""
