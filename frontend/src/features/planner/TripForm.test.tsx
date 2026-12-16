import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { usePlannerStore } from "../../state/store";
import { planFixture } from "../../test/fixtures";
import {
  apiError,
  renderWithQueries,
  requestBody,
  requestedPaths,
  resetStore,
  stubApi,
} from "../../test/render";
import { TripForm } from "./TripForm";

afterEach(() => {
  vi.restoreAllMocks();
  resetStore();
});

describe("TripForm", () => {
  it("explains what is missing instead of submitting an incomplete trip", async () => {
    const fetch = stubApi();
    renderWithQueries(<TripForm />);

    await userEvent.click(screen.getByRole("button", { name: "Plan routes" }));

    expect(screen.getByText("Choose a starting point from the suggestions.")).toBeVisible();
    expect(screen.getByText("Choose a destination from the suggestions.")).toBeVisible();
    expect(requestedPaths(fetch)).not.toContain("/api/v1/plan");
  });

  it("plans an example trip and publishes the plan", async () => {
    const fetch = stubApi();
    renderWithQueries(<TripForm />);

    await userEvent.click(screen.getByRole("button", { name: "Denver → Salt Lake City" }));

    await waitFor(() => expect(usePlannerStore.getState().plan).toEqual(planFixture));
    expect(requestBody(fetch, "/api/v1/plan")).toMatchObject({
      origin: { label: "Denver, CO" },
      destination: { label: "Salt Lake City, UT" },
      load_weight_lb: 42000,
      checkpoint_interval_mi: 25,
      hos_breaks: true,
    });
    expect(usePlannerStore.getState().selectedRouteId).toBe(planFixture.recommendation.route_id);
  });

  it("explains the load rules that apply to the entered weight", async () => {
    stubApi();
    renderWithQueries(<TripForm />);

    expect(await screen.findByText(/35–44 mph winds count as Severe/)).toBeVisible();
    const load = screen.getByLabelText("Load weight");
    await userEvent.clear(load);
    await userEvent.type(load, "20000");
    expect(screen.getByText(/Standard wind limits apply/)).toBeVisible();
  });

  it("shows the server's message when planning fails", async () => {
    stubApi({
      "/api/v1/plan": () =>
        apiError(422, "route_not_found", "No truck route connects these locations."),
    });
    renderWithQueries(<TripForm />);

    await userEvent.click(screen.getByRole("button", { name: "Denver → Salt Lake City" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No truck route connects these locations.",
    );
  });
});
