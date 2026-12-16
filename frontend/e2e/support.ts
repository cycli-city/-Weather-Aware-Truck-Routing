import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

import type { Page } from "@playwright/test";

const fixture = (name: string): unknown =>
  JSON.parse(readFileSync(fileURLToPath(new URL(`./fixtures/${name}`, import.meta.url)), "utf8"));

export const plan = fixture("plan.json") as {
  recommendation: { route_id: string; rationale: string };
  routes: { id: string; label: string; checkpoints: unknown[] }[];
};

/**
 * Serve the API from fixtures exported by `manage.py export_demo_fixtures`
 * (real routes, synthetic storm) and block basemap tiles, which exercises the
 * app's no-basemap fallback and keeps the tests hermetic.
 */
export async function mockApi(
  page: Page,
  overrides: { plan?: { status: number; body: unknown } } = {},
): Promise<void> {
  await page.route("https://tiles.openfreemap.org/**", (route) => route.abort());
  await page.route("**/api/v1/rules", (route) => route.fulfill({ json: fixture("rules.json") }));
  await page.route("**/api/v1/geocode?*", (route) => {
    const query = new URL(route.request().url()).searchParams.get("q")?.toLowerCase() ?? "";
    const name = query.startsWith("den")
      ? "geocode-denver.json"
      : query.startsWith("salt")
        ? "geocode-salt-lake-city.json"
        : null;
    return route.fulfill({ json: name ? fixture(name) : { results: [] } });
  });
  await page.route("**/api/v1/plan", (route) =>
    overrides.plan
      ? route.fulfill({ status: overrides.plan.status, json: overrides.plan.body })
      : route.fulfill({ json: fixture("plan.json") }),
  );
  await page.route("**/api/v1/corridor-forecast", (route) =>
    route.fulfill({ json: fixture("corridor-forecast.json") }),
  );
}

/** Collects console errors and uncaught exceptions during a test. */
export function watchErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error" && !message.text().includes("ERR_FAILED")) {
      errors.push(message.text()); // ERR_FAILED: the deliberately blocked basemap
    }
  });
  return errors;
}
