import { ApiError } from "./client";

/** Error codes that a second attempt can plausibly fix. */
const TRANSIENT_CODES: ReadonlySet<string> = new Set(["network_error", "upstream_unavailable"]);

/**
 * Query retry policy: one more attempt, only for transient failures. Rate
 * limits are never retried (the server already retried once and a burst only
 * burns more quota), and neither are client errors or decoding failures.
 */
export function retryTransientOnce(failureCount: number, error: unknown): boolean {
  return (
    failureCount < 1 &&
    error instanceof ApiError &&
    (TRANSIENT_CODES.has(error.code) || error.status === 502 || error.status === 504)
  );
}
