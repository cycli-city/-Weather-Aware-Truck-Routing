import { describe, expect, it } from "vitest";

import { buildMotion, type RouteMotion } from "../../lib/motion";
import { planFixture } from "../../test/fixtures";
import { checkpointPoints, planBounds, riskSegments, routeLines, slicePath } from "./geojson";

const line: RouteMotion = {
  coordinates: [
    [0, 0],
    [10, 0],
    [20, 0],
  ],
  distanceM: Float64Array.from([0, 1000, 2000]),
  elapsedS: Float64Array.from([0, 60, 120]),
};

describe("slicePath", () => {
  it("interpolates both ends and keeps interior vertices", () => {
    expect(slicePath(line, 500, 1500)).toEqual([
      [5, 0],
      [10, 0],
      [15, 0],
    ]);
  });
});

describe("plan features", () => {
  const motions = new Map(planFixture.routes.map((route) => [route.id, buildMotion(route)]));
  const route = planFixture.routes[0]!;

  it("has one line per route", () => {
    expect(routeLines(planFixture, motions).features.map((f) => f.properties.id)).toEqual([
      "A",
      "B",
      "C",
    ]);
  });

  it("colours one segment per checkpoint, joined end to end", () => {
    const segments = riskSegments(route, motions.get(route.id)!).features;
    expect(segments).toHaveLength(route.checkpoints.length);
    segments.slice(1).forEach((segment, i) => {
      const previous = segments[i]!.geometry.coordinates;
      expect(segment.geometry.coordinates[0]).toEqual(previous[previous.length - 1]);
    });
  });

  it("uses checkpoint indices as feature ids (for hover state)", () => {
    const points = checkpointPoints(route).features;
    expect(points.map((point) => point.id)).toEqual(route.checkpoints.map((cp) => cp.index));
  });

  it("bounds every route", () => {
    const [[west, south], [east, north]] = planBounds(motions)!;
    expect(west).toBeLessThan(-111);
    expect(east).toBeGreaterThan(-105.1);
    expect(south).toBeLessThan(north);
  });
});
