import clsx from "clsx";
import { Network } from "lucide-react";

import type { Route } from "../../api/types";
import { RiskBadge } from "../../components/RiskBadge";
import { formatClock, formatDuration, formatMiles } from "../../lib/format";
import { usePlannerStore } from "../../state/store";
import styles from "./RouteCard.module.css";
import { RiskBar } from "./RiskBar";

export function RouteCard({ route, selected }: { route: Route; selected: boolean }) {
  const selectRoute = usePlannerStore((state) => state.selectRoute);
  const hoverRoute = usePlannerStore((state) => state.hoverRoute);
  const stopTime = route.travel_time_s - route.drive_time_s;

  return (
    <button
      type="button"
      className={clsx(styles.card, selected && styles.selected)}
      aria-pressed={selected}
      onClick={() => selectRoute(route.id)}
      onMouseEnter={() => hoverRoute(route.id)}
      onMouseLeave={() => hoverRoute(null)}
      onFocus={() => hoverRoute(route.id)}
      onBlur={() => hoverRoute(null)}
    >
      <span className={styles.header}>
        <span className={styles.letter} aria-hidden="true">
          {route.id}
        </span>
        <span className={styles.title}>
          <span className={styles.name}>
            <span className="visually-hidden">Route {route.id}, </span>
            {route.label}
          </span>
          <span className={styles.meta}>
            {formatMiles(route.distance_mi)} · {formatDuration(route.travel_time_s)}
          </span>
        </span>
        {route.recommended ? <span className={styles.recommended}>Recommended</span> : null}
      </span>

      <span className={styles.arrival}>
        Arrives <strong className="tabular">{formatClock(route.arrival_time)}</strong>
        {stopTime > 0 ? (
          <span className={styles.subtle}> · includes {formatDuration(stopTime)} of HOS stops</span>
        ) : null}
      </span>

      {route.risk ? (
        <>
          <RiskBar risk={route.risk} />
          <span className={styles.footer}>
            <RiskBadge level={route.risk.max_level} prefix="Worst:" size="sm" />
            <span className={clsx(styles.subtle, "tabular")}>
              Avg risk {route.risk.average_score?.toFixed(2) ?? "–"} / 4
            </span>
            {route.vehicle_profile === "car" ? (
              <span
                className={styles.network}
                title="Computed on the general road network; check truck restrictions."
              >
                <Network size={12} aria-hidden="true" /> Road network
              </span>
            ) : null}
          </span>
        </>
      ) : (
        <span className={styles.subtle}>Weather unavailable for this route.</span>
      )}
    </button>
  );
}
