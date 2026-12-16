import { describe, expect, it } from "vitest";

import { planFixture } from "../test/fixtures";
import {
  buildMotion,
  checkpointLocator,
  lastIndexAtOrBefore,
  riskTimeline,
  truckPositionAt,
  type RouteMotion,
} from "./motion";

const motion: RouteMotion = {
  coordinates: [
    [0, 0],
    [1, 0],
    [1, 0],
    [2, 0],
  ],
  distanceM: Float64Array.from([0, 100, 100, 200]),
  elapsedS: Float64Array.from([0, 10, 70, 80]), // a 60-second stop at x = 1
};

describe("lastIndexAtOrBefore", () => {
  it("binary-searches an ascending array", () => {
    expect(lastIndexAtOrBefore([0, 10, 70, 80], -1)).toBe(-1);
    expect(lastIndexAtOrBefore([0, 10, 70, 80], 10)).toBe(1);
    expect(lastIndexAtOrBefore([0, 10, 70, 80], 69.9)).toBe(1);
    expect(lastIndexAtOrBefore([0, 10, 70, 80], 999)).toBe(3);
  });
});

describe("truckPositionAt", () => {
  it("waits at the origin before departure and holds at the destination after arrival", () => {
    expect(truckPositionAt(motion, -5)).toMatchObject({ lngLat: [0, 0], state: "waiting" });
    expect(truckPositionAt(motion, 500)).toMatchObject({ lngLat: [2, 0], state: "arrived" });
  });

  it("interpolates while driving", () => {
    expect(truckPositionAt(motion, 5)).toMatchObject({
      lngLat: [0.5, 0],
      distanceM: 50,
      state: "driving",
    });
  });

  it("stays put during a stop", () => {
    expect(truckPositionAt(motion, 40)).toMatchObject({ lngLat: [1, 0], state: "stopped" });
  });
});

describe("with a real plan", () => {
  const route = planFixture.routes[0]!;

  it("reaches every checkpoint at its ETA", () => {
    const routeMotion = buildMotion(route);
    for (const checkpoint of route.checkpoints) {
      const position = truckPositionAt(routeMotion, checkpoint.elapsed_s);
      expect(Math.abs(position.distanceM / 1609.344 - checkpoint.distance_mi)).toBeLessThan(0.05);
    }
  });

  it("locates the checkpoint representing a distance", () => {
    const locate = checkpointLocator(route.checkpoints);
    expect(locate(0)?.index).toBe(0);
    expect(locate(route.distance_mi)?.index).toBe(route.checkpoints.length - 1);
  });

  it("builds a contiguous risk timeline including HOS stops", () => {
    const segments = riskTimeline(route, buildMotion(route));
    expect(segments[0]?.startS).toBe(0);
    segments.slice(1).forEach((segment, i) => {
      expect(segment.startS).toBe(segments[i]?.endS);
    });
    expect(segments.some((segment) => segment.kind === "stopped")).toBe(route.stops.length > 0);
    expect(new Set(segments.map((segment) => segment.level))).toContain("no_travel");
  });
});
