"""Unit constants and conversions (exact definitions where they exist)."""

from __future__ import annotations

from typing import Final

METERS_PER_MILE: Final = 1609.344
METERS_PER_KILOMETER: Final = 1000.0
SECONDS_PER_MINUTE: Final = 60
SECONDS_PER_HOUR: Final = 3600
KILOGRAMS_PER_POUND: Final = 0.45359237
METERS_PER_SECOND_PER_MPH: Final = 0.44704
MILLIMETERS_PER_INCH: Final = 25.4
CENTIMETERS_PER_INCH: Final = 2.54
KMH_PER_MPH: Final = 1.609344
KNOTS_PER_MPH: Final = 0.868976241900648


def miles_to_meters(miles: float) -> float:
    return miles * METERS_PER_MILE


def meters_to_miles(meters: float) -> float:
    return meters / METERS_PER_MILE


def pounds_to_metric_tons(pounds: float) -> float:
    return pounds * KILOGRAMS_PER_POUND / 1000.0


def mph_to_meters_per_second(mph: float) -> float:
    return mph * METERS_PER_SECOND_PER_MPH


def fahrenheit_from_celsius(celsius: float) -> float:
    return celsius * 9.0 / 5.0 + 32.0
