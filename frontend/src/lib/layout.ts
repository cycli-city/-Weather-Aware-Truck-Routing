/**
 * Below this width the layout stacks (map, forecast bar, sidebar) and the
 * forecast bar no longer floats over the map. Keep in sync with the
 * `@media (max-width: 900px)` rules in App.module.css and ForecastBar.module.css.
 */
export const STACKED_LAYOUT_QUERY = "(max-width: 900px)";

export function isStackedLayout(): boolean {
  return window.matchMedia(STACKED_LAYOUT_QUERY).matches;
}
