"""Encoded-polyline codec (Google's algorithm with configurable precision).

Valhalla returns "polyline6" (1e-6 degree precision) and OSRM is asked for the
same format, so both adapters share this decoder. The API also ships route
geometry to the browser as polyline6: roughly 5x smaller than JSON arrays.
"""

from __future__ import annotations

from collections.abc import Iterable

_CHUNK_BITS = 5
_CHUNK_MASK = 0x1F
_CONTINUATION_BIT = 0x20
_ASCII_OFFSET = 63


def encode(points: Iterable[tuple[float, float]], precision: int = 6) -> str:
    """Encode ``(lat, lon)`` pairs into a polyline string."""
    factor = 10**precision
    chunks: list[str] = []
    previous_lat = previous_lon = 0
    for lat, lon in points:
        scaled_lat = round(lat * factor)
        scaled_lon = round(lon * factor)
        _append_value(scaled_lat - previous_lat, chunks)
        _append_value(scaled_lon - previous_lon, chunks)
        previous_lat, previous_lon = scaled_lat, scaled_lon
    return "".join(chunks)


def decode(encoded: str, precision: int = 6) -> list[tuple[float, float]]:
    """Decode a polyline string into ``(lat, lon)`` pairs.

    Raises:
        ValueError: if the string is truncated or contains invalid characters.
    """
    factor = 10**precision
    points: list[tuple[float, float]] = []
    index = lat = lon = 0
    length = len(encoded)
    while index < length:
        delta_lat, index = _read_value(encoded, index)
        if index >= length:
            raise ValueError("Truncated polyline: latitude without longitude.")
        delta_lon, index = _read_value(encoded, index)
        lat += delta_lat
        lon += delta_lon
        points.append((lat / factor, lon / factor))
    return points


def _append_value(value: int, chunks: list[str]) -> None:
    remaining = ~(value << 1) if value < 0 else value << 1
    while remaining >= _CONTINUATION_BIT:
        chunks.append(chr((_CONTINUATION_BIT | (remaining & _CHUNK_MASK)) + _ASCII_OFFSET))
        remaining >>= _CHUNK_BITS
    chunks.append(chr(remaining + _ASCII_OFFSET))


def _read_value(encoded: str, index: int) -> tuple[int, int]:
    result = shift = 0
    while True:
        if index >= len(encoded):
            raise ValueError("Truncated polyline: unterminated value.")
        chunk = ord(encoded[index]) - _ASCII_OFFSET
        if not 0 <= chunk < 64:
            raise ValueError(f"Invalid polyline character at position {index}.")
        index += 1
        result |= (chunk & _CHUNK_MASK) << shift
        shift += _CHUNK_BITS
        if chunk < _CONTINUATION_BIT:
            break
    value = ~(result >> 1) if result & 1 else result >> 1
    return value, index
