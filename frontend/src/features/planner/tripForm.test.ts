import { describe, expect, it } from "vitest";

import { rulesFixture } from "../../test/fixtures";
import {
  defaultTripForm,
  loadRuleHint,
  toPlanRequest,
  validateTripForm,
  type TripFormValues,
} from "./tripForm";

const NOW = new Date(2026, 11, 16, 9, 7); // local time
const DENVER = { label: "Denver, CO", lat: 39.74, lon: -104.98 };
const SLC = { label: "Salt Lake City, UT", lat: 40.76, lon: -111.89 };

const valid = (overrides: Partial<TripFormValues> = {}): TripFormValues => ({
  ...defaultTripForm(NOW),
  origin: DENVER,
  destination: SLC,
  ...overrides,
});

describe("defaultTripForm", () => {
  it("defaults departure to the next quarter hour and sensible trip options", () => {
    const form = defaultTripForm(NOW);
    expect(form.departureLocal).toBe("2026-12-16T09:15");
    expect(form.intervalMi).toBe(25);
    expect(form.hosBreaks).toBe(true);
  });
});

describe("validateTripForm", () => {
  it("accepts a complete trip", () => {
    expect(validateTripForm(valid(), NOW)).toEqual({});
  });

  it.each([
    [{ origin: null }, "origin"],
    [{ destination: DENVER }, "destination"], // same place
    [{ departureLocal: "2026-12-16T07:00" }, "departureLocal"], // > 1 h in the past
    [{ departureLocal: "2026-12-30T09:00" }, "departureLocal"], // beyond forecasts
    [{ departureLocal: "not a date" }, "departureLocal"],
    [{ loadLb: "" }, "loadLb"],
    [{ loadLb: "-5" }, "loadLb"],
    [{ loadLb: "90000" }, "loadLb"],
  ] as const)("flags %o on %s", (overrides, field) => {
    expect(validateTripForm(valid(overrides), NOW)).toHaveProperty(field);
  });
});

describe("toPlanRequest", () => {
  it("sends coordinates, a UTC instant and numbers", () => {
    const request = toPlanRequest(valid({ loadLb: "42000", intervalMi: 10, hosBreaks: false }));
    expect(request).toEqual({
      origin: { lat: 39.74, lon: -104.98, label: "Denver, CO" },
      destination: { lat: 40.76, lon: -111.89, label: "Salt Lake City, UT" },
      departure_time: new Date(2026, 11, 16, 9, 15).toISOString(),
      load_weight_lb: 42000,
      checkpoint_interval_mi: 10,
      hos_breaks: false,
    });
  });
});

describe("loadRuleHint", () => {
  it("explains which load rules apply, from the server's rules", () => {
    expect(loadRuleHint(rulesFixture, 20_000)).toBe(
      "Standard wind limits apply (stricter limits start above 30,000 lb).",
    );
    expect(loadRuleHint(rulesFixture, 35_000)).toBe(
      "At this weight, 45–54 mph winds count as No Travel.",
    );
    expect(loadRuleHint(rulesFixture, 42_000)).toBe(
      "At this weight, 35–44 mph winds count as Severe and 45–54 mph winds count as No Travel.",
    );
  });

  it("degrades gracefully before the rules load", () => {
    expect(loadRuleHint(undefined, 42_000)).toBe("Heavier loads face stricter wind limits.");
  });
});
