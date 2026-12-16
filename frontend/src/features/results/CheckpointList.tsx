import clsx from "clsx";
import { BedDouble, Coffee } from "lucide-react";
import { memo, useEffect, useRef } from "react";

import type { Checkpoint, Route, Stop } from "../../api/types";
import { RiskBadge } from "../../components/RiskBadge";
import { formatClock, formatMileNumber, formatOffset } from "../../lib/format";
import { usePrefersReducedMotion } from "../../lib/hooks";
import { RISK_STYLES } from "../../lib/risk";
import { usePlannerStore } from "../../state/store";
import styles from "./CheckpointList.module.css";

type Item =
  | { kind: "checkpoint"; distanceMi: number; checkpoint: Checkpoint }
  | { kind: "stop"; distanceMi: number; stop: Stop };

/** The selected route's checkpoints in driving order, with HOS stops interleaved. */
export function CheckpointList({ route }: { route: Route }) {
  const items: Item[] = [
    ...route.checkpoints.map((checkpoint) => ({
      kind: "checkpoint" as const,
      distanceMi: checkpoint.distance_mi,
      checkpoint,
    })),
    ...route.stops.map((stop) => ({ kind: "stop" as const, distanceMi: stop.distance_mi, stop })),
  ].sort((a, b) => a.distanceMi - b.distanceMi || (a.kind === "stop" ? 1 : -1));

  return (
    <ol className={styles.list} aria-label={`Checkpoints on route ${route.id}`}>
      {items.map((item) =>
        item.kind === "checkpoint" ? (
          <CheckpointRow
            key={`c${item.checkpoint.index}`}
            routeId={route.id}
            checkpoint={item.checkpoint}
            departure={route.departure_time}
          />
        ) : (
          <StopRow key={`s${item.stop.starts_at}`} stop={item.stop} />
        ),
      )}
    </ol>
  );
}

const CheckpointRow = memo(function CheckpointRow({
  routeId,
  checkpoint,
  departure,
}: {
  routeId: string;
  checkpoint: Checkpoint;
  departure: string;
}) {
  const isActive = usePlannerStore(
    (state) =>
      state.activeCheckpoint?.routeId === routeId &&
      state.activeCheckpoint.index === checkpoint.index,
  );
  const isHovered = usePlannerStore(
    (state) =>
      state.hoveredCheckpoint?.routeId === routeId &&
      state.hoveredCheckpoint.index === checkpoint.index,
  );
  const activate = usePlannerStore((state) => state.activateCheckpoint);
  const hover = usePlannerStore((state) => state.hoverCheckpoint);
  const reducedMotion = usePrefersReducedMotion();
  const ref = useRef<HTMLLIElement>(null);

  useEffect(() => {
    if (isActive)
      ref.current?.scrollIntoView({
        block: "nearest",
        behavior: reducedMotion ? "auto" : "smooth",
      });
  }, [isActive, reducedMotion]);

  const offsetS = (Date.parse(checkpoint.eta) - Date.parse(departure)) / 1000;
  const checkpointRef = { routeId, index: checkpoint.index };
  return (
    <li
      ref={ref}
      className={clsx(styles.row, isActive && styles.active, isHovered && styles.hovered)}
    >
      <button
        type="button"
        className={styles.button}
        aria-current={isActive || undefined}
        onClick={() => activate(checkpointRef)}
        onMouseEnter={() => hover(checkpointRef)}
        onMouseLeave={() => hover(null)}
        onFocus={() => hover(checkpointRef)}
        onBlur={() => hover(null)}
      >
        <span className={styles.line}>
          <span className={styles.place}>
            <span className={styles.mile}>Mile {formatMileNumber(checkpoint.distance_mi)}</span>
            {checkpoint.road ? <span className={styles.road}>{checkpoint.road}</span> : null}
          </span>
          <RiskBadge level={checkpoint.risk?.level} size="sm" />
        </span>
        <span className={styles.line}>
          <span className={clsx(styles.eta, "tabular")}>
            {formatClock(checkpoint.eta)}{" "}
            <span className={styles.offset}>{formatOffset(offsetS)}</span>
          </span>
        </span>
        <Conditions checkpoint={checkpoint} />
      </button>
    </li>
  );
});

function Conditions({ checkpoint }: { checkpoint: Checkpoint }) {
  const { weather, risk } = checkpoint;
  if (!weather) return <span className={styles.conditions}>No forecast for this time.</span>;
  const driver = (hazard: "wind" | "rain" | "snow") =>
    risk?.drivers.includes(hazard)
      ? { color: RISK_STYLES[risk.level].ink, fontWeight: 650 }
      : undefined;
  return (
    <span className={clsx(styles.conditions, "tabular")}>
      <span style={driver("wind")}>
        Wind {weather.wind_mph.toFixed(0)} mph
        {weather.gust_mph !== null ? ` (gusts ${weather.gust_mph.toFixed(0)})` : ""}
        {risk?.wind.escalated_by_load ? " · load rule" : ""}
      </span>
      <span style={driver("rain")}>Rain {weather.rain_in_hr.toFixed(2)} in/hr</span>
      <span style={driver("snow")}>Snow {weather.snow_in_hr.toFixed(2)} in/hr</span>
      {weather.temperature_f !== null ? <span>{weather.temperature_f.toFixed(0)}°F</span> : null}
      {weather.description ? <span>{weather.description}</span> : null}
    </span>
  );
}

function StopRow({ stop }: { stop: Stop }) {
  const isRest = stop.kind === "rest";
  const Icon = isRest ? BedDouble : Coffee;
  return (
    <li className={styles.stop}>
      <Icon size={14} aria-hidden="true" />
      <span>
        <strong>{isRest ? "10-hour rest" : "30-minute break"}</strong> at mile{" "}
        {formatMileNumber(stop.distance_mi)} ·{" "}
        <span className="tabular">
          {formatClock(stop.starts_at)} – {formatClock(stop.ends_at)}
        </span>
      </span>
    </li>
  );
}
