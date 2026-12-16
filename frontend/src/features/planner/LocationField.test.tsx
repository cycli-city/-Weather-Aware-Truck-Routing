import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { renderWithQueries, stubApi } from "../../test/render";
import { LocationField } from "./LocationField";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("LocationField (ARIA combobox)", () => {
  it("suggests places and selects one with the keyboard", async () => {
    stubApi();
    const onChange = vi.fn();
    renderWithQueries(<LocationField label="From" value={null} onChange={onChange} />);

    const input = screen.getByRole("combobox", { name: "From" });
    await userEvent.type(input, "Denv");
    const option = await screen.findByRole("option", { name: /Denver/ });
    expect(input).toHaveAttribute("aria-expanded", "true");

    await userEvent.keyboard("{ArrowDown}");
    expect(input).toHaveAttribute("aria-activedescendant", option.id);
    await userEvent.keyboard("{Enter}");

    expect(onChange).toHaveBeenLastCalledWith({ label: "Denver, CO", lat: 39.74, lon: -104.98 });
  });

  it("says so when nothing matches", async () => {
    stubApi();
    renderWithQueries(<LocationField label="To" value={null} onChange={vi.fn()} />);

    await userEvent.type(screen.getByRole("combobox", { name: "To" }), "Atlantis");

    expect(await screen.findByText(/No matching places/)).toBeVisible();
  });

  it("links its error message for assistive technology", () => {
    renderWithQueries(
      <LocationField label="To" value={null} onChange={vi.fn()} error="Choose a destination." />,
    );
    const input = screen.getByRole("combobox", { name: "To" });
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(input).toHaveAccessibleDescription("Choose a destination.");
  });
});
