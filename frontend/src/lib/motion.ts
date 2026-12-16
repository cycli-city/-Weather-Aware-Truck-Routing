import type { Checkpoint, RiskLevel, Route } from "../api/types";
import { decodePolyline } from "./polyline";

const METERS_PER_MILE = 1609.344;

/** A route's geometry with distance and time-since-departure at every vertex. */
export interface RouteMotion {
  readonly coordinates: readonly [number, number][];
  readonly distanceM: Float64Array;
  readonly elapsedS: Float64Array;
}

export type TruckState = "waiting" | "driving" | "stopped" | "arrived";

export interface TruckPosition {
  readonly lngLat: [number, number];
  readonly distanceM: number;
  readonly state: TruckState;
}

export function buildMotion(route: Route): RouteMotion {
  const coordinates = decodePolyline(route.path.polyline6);
  const { distance_m: distance, elapsed_s: elapsed } = route.path;
  if (coordinates.length !== distance.length || distance.length !== elapsed.length) {
    throw new Error(`Route ${route.id}: path arrays have inconsistent lengths.`);
  }
  return {
    coordinates,
    distanceM: Float64Array.from(distance),
    elapsedS: Float64Array.from(elapsed),
  };
}

/** Index of the last element `<= value` in an ascending array (-1 if none). */
export function lastIndexAtOrBefore(values: ArrayLike<number>, value: number): number {
  let low = 0;
  let high = values.length - 1;
  let found = -1;
  while (low <= high) {
    const middle = (low + high) >> 1;
    if ((values[middle] ?? Infinity) <= value) {
      found = middle;
      low = middle + 1;
    } else {
      high = middle - 1;
    }
  }
  return found;
}

/**
 * Where the truck is `elapsedS` seconds after departure. Stops are encoded as
 * two vertices at the same distance, so the truck holds still during them.
 */
export function truckPositionAt(motion: RouteMotion, elapsedS: number): TruckPosition {
  const { coordinates, distanceM, elapsedS: times } = motion;
  const last = coordinates.length - 1;
  const first = coordinates[0];
  const end = coordinates[last];
  if (!first || !end) throw new Error("Empty route motion.");
  if (elapsedS <= 0) return { lngLat: first, distanceM: 0, state: "waiting" };
  if (elapsedS >= (times[last] ?? 0)) {
    return { lngLat: end, distanceM: distanceM[last] ?? 0, state: "arrived" };
  }

  const i = Math.max(0, lastIndexAtOrBefore(times, elapsedS));
  const a = coordinates[i] ?? first;
  const b = coordinates[i + 1] ?? end;
  const d0 = distanceM[i] ?? 0;
  const d1 = distanceM[i + 1] ?? d0;
  if (d1 === d0) return { lngLat: a, distanceM: d0, state: "stopped" };

  const t0 = times[i] ?? 0;
  const t1 = times[i + 1] ?? t0;
  const fraction = t1 > t0 ? (elapsedS - t0) / (t1 - t0) : 0;
  return {
    lngLat: [a[0] + (b[0] - a[0]) * fraction, a[1] + (b[1] - a[1]) * fraction],
    distanceM: d0 + (d1 - d0) * fraction,
    state: "driving",
  };
}

/** Finds the checkpoint whose represented span contains a distance (index built once). */
export function checkpointLocator(
  checkpoints: readonly Checkpoint[],
): (distanceMi: number) => Checkpoint | undefined {
  const starts = Float64Array.from(checkpoints, (checkpoint) => checkpoint.span_start_mi);
  return (distanceMi) => checkpoints[Math.max(0, lastIndexAtOrBefore(starts, distanceMi))];
}

export interface TimelineSegment {
  readonly startS: number;
  readonly endS: number;
  readonly kind: "risk" | "stopped";
  readonly level: RiskLevel | null;
}

/**
 * The selected route's risk as a function of time since departure: what the
 * driver experiences hour by hour. Used to paint the forecast timeline.
 */
export function riskTimeline(route: Route, motion: RouteMotion, stepS = 300): TimelineSegment[] {
  const total = motion.elapsedS[motion.elapsedS.length - 1] ?? 0;
  const checkpointAt = checkpointLocator(route.checkpoints);
  const segments: TimelineSegment[] = [];
  for (let start = 0; start < total; start += stepS) {
    const sampleAt = Math.min(start + stepS / 2, total);
    const position = truckPositionAt(motion, sampleAt);
    const checkpoint = checkpointAt(position.distanceM / METERS_PER_MILE);
    const kind = position.state === "stopped" ? "stopped" : "risk";
    const level = kind === "risk" ? (checkpoint?.risk?.level ?? null) : null;
    const previous = segments[segments.length - 1];
    const end = Math.min(start + stepS, total);
    if (previous?.kind === kind && previous.level === level) {
      segments[segments.length - 1] = { ...previous, endS: end };
    } else {
      segments.push({ startS: start, endS: end, kind, level });
    }
  }
  return segments;
}
