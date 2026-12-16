import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, type RenderResult } from "@testing-library/react";
import type { ReactElement } from "react";
import { vi } from "vitest";

import { usePlannerStore } from "../state/store";
import { planFixture, rulesFixture } from "./fixtures";

const initialStore = usePlannerStore.getState();

/** Reset global UI state between tests. */
export function resetStore(): void {
  usePlannerStore.setState(initialStore, true);
}

export function renderWithQueries(ui: ReactElement): RenderResult {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

/** A non-200 stub response; any other value a responder returns is a 200 JSON body. */
export class StubResponse {
  constructor(
    readonly status: number,
    readonly body: unknown,
  ) {}
}

export const apiError = (status: number, code: string, message: string) =>
  new StubResponse(status, { error: { code, message } });

type Responder = (url: URL, init: RequestInit | undefined) => unknown;

function toUrl(input: RequestInfo | URL): URL {
  const href = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
  return new URL(href, "http://localhost");
}

type FetchSpy = ReturnType<typeof stubApi>;

/** Paths requested through a stubbed `fetch`, in order. */
export function requestedPaths(spy: FetchSpy): string[] {
  return spy.mock.calls.map(([input]) => toUrl(input).pathname);
}

/** The parsed JSON body of the first request to `path`. */
export function requestBody(spy: FetchSpy, path: string): unknown {
  const call = spy.mock.calls.find(([input]) => toUrl(input).pathname === path);
  const body = call?.[1]?.body;
  return typeof body === "string" ? (JSON.parse(body) as unknown) : undefined;
}

/** Stub `fetch` with JSON responses chosen by URL path; returns the spy. */
export function stubApi(overrides: Record<string, Responder> = {}) {
  const routes: Record<string, Responder> = {
    "/api/v1/rules": () => rulesFixture,
    "/api/v1/plan": () => planFixture,
    "/api/v1/geocode": (url) =>
      url.searchParams.get("q")?.toLowerCase().startsWith("den")
        ? {
            results: [
              {
                label: "Denver, CO",
                name: "Denver",
                region: "Colorado",
                country_code: "US",
                lat: 39.74,
                lon: -104.98,
              },
            ],
          }
        : { results: [] },
    ...overrides,
  };
  return vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
    const url = new URL(
      typeof input === "string" ? input : input instanceof URL ? input.href : input.url,
      "http://localhost",
    );
    const respond = routes[url.pathname];
    const result = respond ? respond(url, init) : apiError(404, "not_found", "Not found.");
    const { status, body } =
      result instanceof StubResponse ? result : { status: 200, body: result };
    return Promise.resolve(
      new Response(JSON.stringify(body), {
        status,
        headers: { "Content-Type": "application/json" },
      }),
    );
  });
}
