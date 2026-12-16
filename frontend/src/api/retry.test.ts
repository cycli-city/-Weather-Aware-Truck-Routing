import { describe, expect, it } from "vitest";

import { ApiError } from "./client";
import { retryTransientOnce } from "./retry";

const error = (status: number, code: string) => new ApiError("failed", { status, code });

describe("retryTransientOnce", () => {
  it.each([
    [error(0, "network_error")],
    [error(503, "upstream_unavailable")],
    [error(502, "upstream_error")],
    [error(504, "http_error")],
  ])("retries a transient failure once: %o", (failure) => {
    expect(retryTransientOnce(0, failure)).toBe(true);
    expect(retryTransientOnce(1, failure)).toBe(false);
  });

  it.each([
    [error(503, "upstream_rate_limited")],
    [error(429, "rate_limited")],
    [error(400, "invalid_request")],
    [error(422, "route_not_found")],
    [new Error("Unexpected heatmap channels")],
  ])("never retries what a retry cannot fix: %o", (failure) => {
    expect(retryTransientOnce(0, failure)).toBe(false);
  });
});
