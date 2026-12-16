import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { mockApi, plan, watchErrors } from "./support";

async function planExampleTrip(page: Page): Promise<void> {
  await page.goto("/");
  await page.getByRole("button", { name: "Denver → Salt Lake City" }).click();
  await expect(page.getByRole("heading", { name: /Recommended: Route B/ })).toBeVisible();
}

test.beforeEach(async ({ page }) => {
  await mockApi(page);
});

test("plans a trip: recommendation, three route options, map and timeline", async ({ page }) => {
  const errors = watchErrors(page);
  await planExampleTrip(page);

  await expect(page.getByText(plan.recommendation.rationale)).toBeVisible();
  const options = page
    .getByRole("region", { name: "Route options", exact: true })
    .getByRole("button");
  await expect(options).toHaveCount(3);
  await expect(options.nth(1)).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("region", { name: "Map of route options" })).toBeVisible();
  await expect(page.getByText("Base map unavailable")).toBeVisible(); // tiles blocked on purpose
  for (const id of ["A", "B", "C"]) {
    await expect(page.getByRole("img", { name: `Route ${id} truck` })).toBeVisible();
  }
  await expect(page.getByRole("slider", { name: "Forecast hour after departure" })).toHaveValue(
    "0",
  );
  expect(errors).toEqual([]);
});

test("the forecast slider moves time, and the trucks with it", async ({ page }) => {
  await planExampleTrip(page);
  const truck = page.getByRole("img", { name: "Route B truck" });
  const before = await truck.boundingBox();

  const slider = page.getByRole("slider", { name: "Forecast hour after departure" });
  await slider.focus();
  for (let hour = 0; hour < 6; hour++) await page.keyboard.press("ArrowRight");

  await expect(slider).toHaveValue("6");
  await expect(page.getByText("+6h 00m after departure")).toBeVisible();
  const after = await truck.boundingBox();
  expect(after?.x).not.toBe(before?.x);
});

test("heatmap layers switch between risk and each hazard", async ({ page }) => {
  await planExampleTrip(page);
  const layers = page.getByRole("group", { name: "Heatmap layer" });

  await layers.getByText("Wind").click();
  await expect(page.getByText("Sustained wind (mph)")).toBeVisible();
  await layers.getByText("Snow").click();
  await expect(page.getByText("Snowfall rate (in/hr)")).toBeVisible();
  await layers.getByText("Risk").click();
  await expect(page.getByRole("list", { name: "Risk levels" })).toBeVisible();
});

test("hovering a checkpoint shows its forecast on the map", async ({ page }) => {
  await planExampleTrip(page);
  await page
    .getByRole("region", { name: "Route options", exact: true })
    .getByRole("button", { name: /^Route A/ })
    .click();

  const rows = page.getByRole("list", { name: "Checkpoints on route A" }).getByRole("button");
  await expect(rows).toHaveCount(plan.routes[0]!.checkpoints.length);
  await rows.nth(8).hover();

  const popup = page.locator(".maplibregl-popup");
  await expect(popup).toContainText("ETA");
  await expect(popup).toContainText("Wind");
});

test("the decision matrix explains the ranking", async ({ page }) => {
  await planExampleTrip(page);
  await page.getByRole("tab", { name: "How we decided" }).click();

  const table = page.getByRole("table", { name: "How the recommended route was chosen" });
  await expect(table.getByRole("row", { name: /No-Travel miles.*Decisive/ })).toBeVisible();
});

test("place search, validation and API errors are communicated", async ({ page }) => {
  await mockApi(page, {
    plan: {
      status: 422,
      body: {
        error: { code: "route_not_found", message: "No truck route connects these locations." },
      },
    },
  });
  await page.goto("/");

  await page.getByRole("button", { name: "Plan routes" }).click();
  await expect(page.getByText("Choose a starting point from the suggestions.")).toBeVisible();

  await page.getByRole("combobox", { name: "From" }).fill("Den");
  await page.getByRole("option", { name: /Denver/ }).click();
  await page.getByRole("combobox", { name: "To" }).fill("Salt");
  await page.getByRole("option", { name: /Salt Lake City/ }).click();
  await page.getByRole("button", { name: "Plan routes" }).click();

  await expect(page.getByRole("alert")).toContainText("No truck route connects these locations.");
});

test("on a phone, the layout stacks without horizontal scrolling", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await planExampleTrip(page);

  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBe(0);
  const map = await page.getByRole("region", { name: "Map of route options" }).boundingBox();
  const bar = await page.getByRole("region", { name: "Forecast timeline" }).boundingBox();
  expect(bar!.y).toBeGreaterThanOrEqual(map!.y + map!.height - 1); // below, not over, the map
  const layers = page.getByRole("group", { name: "Heatmap layer" });
  await layers.scrollIntoViewIfNeeded();
  await expect(layers).toBeInViewport({ ratio: 1 }); // whole, not clipped at the edge
});

test("has no serious accessibility violations in any state", async ({ page }) => {
  const scan = async (state: string) => {
    const { violations } = await new AxeBuilder({ page })
      .exclude(".maplibregl-canvas") // WebGL pixels, not DOM content
      .analyze();
    return violations
      .filter((violation) => ["serious", "critical"].includes(violation.impact ?? ""))
      .flatMap((violation) =>
        violation.nodes.map((node) => `${state}: ${violation.id} at ${node.target.join(" ")}`),
      );
  };

  await page.goto("/");
  await page.getByRole("button", { name: "Plan routes" }).click(); // shows validation errors
  const found = await scan("form");
  await page.getByRole("button", { name: "Denver → Salt Lake City" }).click();
  await expect(page.getByRole("heading", { name: /Recommended: Route B/ })).toBeVisible();
  found.push(...(await scan("results")));
  await page.getByRole("tab", { name: "How we decided" }).click();
  found.push(...(await scan("decision")));

  expect(found).toEqual([]);
});
