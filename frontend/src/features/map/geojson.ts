import type { Feature, FeatureCollection, LineString, Point } from "geojson";

import type { PlanResponse, Route } from "../../api/types";
import { lastIndexAtOrBefore, type RouteMotion } from "../../lib/motion";

const METERS_PER_MILE = 1609.344;

export interface RouteProperties {
  readonly id: string;
}

export interface RiskSegmentProperties {
  readonly level: string;
}

export interface CheckpointProperties {
  readonly index: number;
  readonly level: string;
}

export function routeLines(
  plan: PlanResponse,
  motions: ReadonlyMap<string, RouteMotion>,
): FeatureCollection<LineString, RouteProperties> {
  return {
    type: "FeatureCollection",
    features: plan.routes.map((route) => ({
      type: "Feature",
      properties: { id: route.id },
      geometry: {
        type: "LineString",
        coordinates: [...(motions.get(route.id)?.coordinates ?? [])],
      },
    })),
  };
}

/** The part of a path between two distances, with interpolated end points. */
export function slicePath(motion: RouteMotion, fromM: number, toM: number): [number, number][] {
  const { coordinates, distanceM } = motion;
  const at = (distance: number): [number, number] => {
    const i = Math.max(0, lastIndexAtOrBefore(distanceM, distance));
    const a = coordinates[i];
    const b = coordinates[i + 1] ?? a;
    if (!a || !b) return [0, 0];
    const d0 = distanceM[i] ?? 0;
    const d1 = distanceM[i + 1] ?? d0;
    const t = d1 > d0 ? (distance - d0) / (d1 - d0) : 0;
    return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
  };
  const inner: [number, number][] = [];
  for (let i = 0; i < coordinates.length; i++) {
    const d = distanceM[i] ?? 0;
    const point = coordinates[i];
    if (point && d > fromM && d < toM) inner.push(point);
  }
  return [at(fromM), ...inner, at(toM)];
}

/** The selected route split into the spans each checkpoint represents, coloured by risk. */
export function riskSegments(
  route: Route,
  motion: RouteMotion,
): FeatureCollection<LineString, RiskSegmentProperties> {
  return {
    type: "FeatureCollection",
    features: route.checkpoints.map((checkpoint): Feature<LineString, RiskSegmentProperties> => ({
      type: "Feature",
      properties: { level: checkpoint.risk?.level ?? "unknown" },
      geometry: {
        type: "LineString",
        coordinates: slicePath(
          motion,
          checkpoint.span_start_mi * METERS_PER_MILE,
          checkpoint.span_end_mi * METERS_PER_MILE,
        ),
      },
    })),
  };
}

export function checkpointPoints(route: Route): FeatureCollection<Point, CheckpointProperties> {
  return {
    type: "FeatureCollection",
    features: route.checkpoints.map((checkpoint) => ({
      type: "Feature",
      id: checkpoint.index,
      properties: { index: checkpoint.index, level: checkpoint.risk?.level ?? "unknown" },
      geometry: { type: "Point", coordinates: [checkpoint.lon, checkpoint.lat] },
    })),
  };
}

export function planBounds(
  motions: ReadonlyMap<string, RouteMotion>,
): [[number, number], [number, number]] | null {
  let west = Infinity;
  let south = Infinity;
  let east = -Infinity;
  let north = -Infinity;
  for (const motion of motions.values()) {
    for (const [lon, lat] of motion.coordinates) {
      west = Math.min(west, lon);
      east = Math.max(east, lon);
      south = Math.min(south, lat);
      north = Math.max(north, lat);
    }
  }
  return Number.isFinite(west)
    ? [
        [west, south],
        [east, north],
      ]
    : null;
}
