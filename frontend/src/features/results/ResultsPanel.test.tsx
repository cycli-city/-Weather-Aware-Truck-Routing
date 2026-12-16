import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { usePlannerStore } from "../../state/store";
import { planFixture } from "../../test/fixtures";
import { renderWithQueries, resetStore } from "../../test/render";
import { ResultsPanel } from "./ResultsPanel";

beforeEach(() => {
  usePlannerStore.getState().showPlan(planFixture);
});

afterEach(() => {
  resetStore();
});

describe("ResultsPanel", () => {
  it("leads with the recommendation and its reason", () => {
    renderWithQueries(<ResultsPanel plan={planFixture} onEdit={vi.fn()} />);

    const recommendation = screen.getByRole("region", { name: /Recommended: Route B/ });
    expect(recommendation).toHaveTextContent(planFixture.recommendation.rationale);
  });

  it("lists every route option and selects one on click", async () => {
    renderWithQueries(<ResultsPanel plan={planFixture} onEdit={vi.fn()} />);

    const options = within(screen.getByRole("region", { name: "Route options" })).getAllByRole(
      "button",
    );
    expect(options).toHaveLength(3);
    expect(options[1]).toHaveAttribute("aria-pressed", "true"); // B is recommended → selected
    expect(options[1]).toHaveTextContent("Recommended");

    await userEvent.click(options[0]!);
    expect(usePlannerStore.getState().selectedRouteId).toBe("A");
    expect(screen.getByRole("tab", { name: "Checkpoints · Route A" })).toBeVisible();
  });

  it("shows the decision matrix with the decisive criterion marked", async () => {
    renderWithQueries(<ResultsPanel plan={planFixture} onEdit={vi.fn()} />);

    const checkpointsTab = screen.getByRole("tab", { name: /Checkpoints/ });
    checkpointsTab.focus();
    await userEvent.keyboard("{ArrowRight}");

    expect(screen.getByRole("tab", { name: "How we decided" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    const table = screen.getByRole("table", { name: "How the recommended route was chosen" });
    const decisive = within(table).getByText("Decisive").closest("tr");
    expect(decisive).toHaveTextContent("No-Travel miles");
  });

  it("lists checkpoints with ETAs and the hours-of-service stops between them", () => {
    usePlannerStore.getState().selectRoute("A");
    renderWithQueries(<ResultsPanel plan={planFixture} onEdit={vi.fn()} />);

    const list = screen.getByRole("list", { name: "Checkpoints on route A" });
    expect(within(list).getAllByRole("button")).toHaveLength(
      planFixture.routes[0]!.checkpoints.length,
    );
    expect(within(list).getByText("30-minute break")).toBeVisible();
    expect(within(list).getAllByText("No Travel").length).toBeGreaterThan(0);
  });
});
