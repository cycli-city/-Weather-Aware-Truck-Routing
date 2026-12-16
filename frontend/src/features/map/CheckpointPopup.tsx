import { Popup } from "maplibre-gl";
import { useEffect, useMemo } from "react";
import { createPortal } from "react-dom";

import type { Checkpoint } from "../../api/types";
import { RiskBadge } from "../../components/RiskBadge";
import { formatClock, formatMileNumber, formatOffset } from "../../lib/format";
import { RISK_STYLES } from "../../lib/risk";
import { findRoute, usePlannerStore } from "../../state/store";
import styles from "./CheckpointPopup.module.css";
import { useMap } from "./mapContext";

/** Details of the hovered (or last clicked) checkpoint, anchored to it on the map. */
export function CheckpointPopup() {
  const map = useMap();
  const ref = usePlannerStore((state) => state.hoveredCheckpoint ?? state.activeCheckpoint);
  const route = usePlannerStore((state) => findRoute(state.plan, ref?.routeId ?? null));
  const checkpoint = ref && route ? route.checkpoints[ref.index] : undefined;

  // Render-phase code must stay pure (StrictMode runs it twice): `useMemo` only
  // allocates; the popup is created, filled and attached in the effect.
  const element = useMemo(() => document.createElement("div"), []);
  const lng = checkpoint?.lon;
  const lat = checkpoint?.lat;

  useEffect(() => {
    if (lng === undefined || lat === undefined) return;
    const popup = new Popup({
      closeButton: false,
      closeOnClick: false,
      offset: 14,
      maxWidth: "300px",
      className: styles.popup ?? "",
    })
      .setDOMContent(element)
      .setLngLat([lng, lat])
      .addTo(map);
    return () => {
      popup.remove();
    };
  }, [map, element, lng, lat]);

  if (!checkpoint || !route) return null;
  return createPortal(
    <PopupContent checkpoint={checkpoint} departure={route.departure_time} />,
    element,
  );
}

function PopupContent({ checkpoint, departure }: { checkpoint: Checkpoint; departure: string }) {
  const { weather, risk } = checkpoint;
  const offsetS = (Date.parse(checkpoint.eta) - Date.parse(departure)) / 1000;
  return (
    <div className={styles.content}>
      <div className={styles.header}>
        <span className={styles.title}>
          Mile {formatMileNumber(checkpoint.distance_mi)}
          {checkpoint.road ? <span className={styles.road}> · {checkpoint.road}</span> : null}
        </span>
        <RiskBadge level={risk?.level} size="sm" />
      </div>
      <p className={styles.eta}>
        ETA {formatClock(checkpoint.eta)}{" "}
        <span className={styles.muted}>({formatOffset(offsetS)})</span>
      </p>
      {weather ? (
        <dl className={styles.grid}>
          <dt>Wind</dt>
          <dd>
            {weather.wind_mph.toFixed(0)} mph
            {weather.gust_mph !== null ? `, gusts ${weather.gust_mph.toFixed(0)}` : ""}
          </dd>
          <dt>Rain</dt>
          <dd>{weather.rain_in_hr.toFixed(2)} in/hr</dd>
          <dt>Snow</dt>
          <dd>{weather.snow_in_hr.toFixed(2)} in/hr</dd>
          {weather.temperature_f !== null ? (
            <>
              <dt>Temp</dt>
              <dd>
                {weather.temperature_f.toFixed(0)}°F
                {weather.description ? ` · ${weather.description}` : ""}
              </dd>
            </>
          ) : null}
        </dl>
      ) : (
        <p className={styles.muted}>No forecast covers this time.</p>
      )}
      {risk?.wind.escalated_by_load ? (
        <p className={styles.note}>
          Load rule applied: this wind alone would be {RISK_STYLES[risk.wind.table_level].label}.
        </p>
      ) : null}
    </div>
  );
}
