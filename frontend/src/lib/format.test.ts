import { describe, expect, it } from "vitest";

import {
  formatDuration,
  formatMileNumber,
  formatMiles,
  formatOffset,
  formatPounds,
} from "./format";

describe("formatDuration", () => {
  it.each([
    [0, "0m"],
    [59 * 60, "59m"],
    [3600, "1h 00m"],
    [50_430, "14h 01m"], // 840.5 minutes round half up, matching the backend
    [-30, "0m"],
  ])("%d s → %s", (seconds, expected) => {
    expect(formatDuration(seconds)).toBe(expected);
  });
});

describe("distances and weights", () => {
  it("uses whole miles from 100 up and one decimal below", () => {
    expect(formatMiles(1004.4)).toBe("1,004 mi");
    expect(formatMiles(12.34)).toBe("12.3 mi");
    expect(formatMileNumber(0)).toBe("0");
  });

  it("formats pounds with separators", () => {
    expect(formatPounds(42000)).toBe("42,000 lb");
  });

  it("signs offsets", () => {
    expect(formatOffset(5 * 3600 + 20 * 60)).toBe("+5h 20m");
    expect(formatOffset(-600)).toBe("−10m");
  });
});
