import { describe, expect, it } from "vitest";

import type { Route } from "../../api/types";
import { planFixture } from "../../test/fixtures";
import { groupArrivals, tickMarks } from "./timeline";

const route = (id: string, hours: number): Route => ({
  ...planFixture.routes[0]!,
  id,
  travel_time_s: hours * 3600,
});

describe("groupArrivals", () => {
  const routes = [route("C", 9.02), route("A", 8.85), route("B", 8.95), route("D", 20)];

  it("orders arrivals and merges those whose flags would overlap", () => {
    const groups = groupArrivals(routes, 950); // 22 px ≈ 1.1 h on a 950 px track
    expect(groups.map((group) => group.routes.map((r) => r.id))).toEqual([["A", "B", "C"], ["D"]]);
    expect(groups[0]!.hours).toBeCloseTo(8.85);
  });

  it("keeps arrivals apart when the track is wide enough", () => {
    const groups = groupArrivals(routes, 20_000);
    expect(groups.map((group) => group.routes.map((r) => r.id))).toEqual([
      ["A"],
      ["B"],
      ["C"],
      ["D"],
    ]);
  });

  it("leaves out arrivals beyond the forecast window", () => {
    expect(groupArrivals([route("A", 49)], 950)).toEqual([]);
  });
});

describe("tickMarks", () => {
  // Thu 2026-12-17 08:00 local time: labels are local, whatever the machine's zone.
  const departure = new Date(2026, 11, 17, 8).getTime();

  it("uses 6-hour ticks when there is room, naming the day at each midnight crossing", () => {
    const ticks = tickMarks(departure, 950);
    expect(ticks).toHaveLength(9);
    expect(ticks.map((tick) => tick.label)).toEqual([
      "Thu 8 AM",
      "2 PM",
      "8 PM",
      "Fri 2 AM",
      "8 AM",
      "2 PM",
      "8 PM",
      "Sat 2 AM",
      "8 AM",
    ]);
  });

  it("thins out on narrow tracks so labels do not collide", () => {
    expect(tickMarks(departure, 400).map((tick) => tick.hours)).toEqual([0, 12, 24, 36, 48]);
    expect(tickMarks(departure, 200).map((tick) => tick.label)).toEqual([
      "Thu 8 AM",
      "Fri 8 AM",
      "Sat 8 AM",
    ]);
  });
});
