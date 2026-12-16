import clsx from "clsx";
import { BedDouble, Coffee, Flag, Truck } from "lucide-react";
import { Marker, type PositionAnchor } from "maplibre-gl";
import { useEffect, useMemo, type ReactNode } from "react";
import { createPortal } from "react-dom";

import { buildMotion, truckPositionAt, type RouteMotion } from "../../lib/motion";
import { usePlannerStore, useSelectedRoute } from "../../state/store";
import { useMap } from "./mapContext";
import styles from "./Markers.module.css";

/**
 * A static MapLibre marker whose content is rendered by React through a portal,
 * so markers share the app's components and icons. `useMemo` only allocates a
 * detached element; the marker itself is created and attached in an effect,
 * keeping render pure (StrictMode runs render-phase code twice).
 */
function PortalMarker({
  lngLat: [lng, lat],
  anchor = "center",
  children,
}: {
  lngLat: [number, number];
  anchor?: PositionAnchor;
  children: ReactNode;
}) {
  const map = useMap();
  const element = useMemo(() => document.createElement("div"), []);
  useEffect(() => {
    const marker = new Marker({ element, anchor }).setLngLat([lng, lat]).addTo(map);
    return () => {
      marker.remove();
    };
  }, [map, element, anchor, lng, lat]);
  return createPortal(children, element);
}

/** Origin and destination pins. */
export function EndpointMarkers() {
  const inputs = usePlannerStore((state) => state.plan?.inputs);
  if (!inputs) return null;
  return (
    <>
      <PortalMarker lngLat={[inputs.origin.lon, inputs.origin.lat]}>
        <span
          className={styles.origin}
          role="img"
          aria-label={`Origin: ${inputs.origin.label}`}
          title={inputs.origin.label}
        />
      </PortalMarker>
      <PortalMarker lngLat={[inputs.destination.lon, inputs.destination.lat]} anchor="bottom">
        <span
          className={styles.destination}
          role="img"
          aria-label={`Destination: ${inputs.destination.label}`}
          title={inputs.destination.label}
        >
          <Flag size={14} aria-hidden="true" />
        </span>
      </PortalMarker>
    </>
  );
}

const STOP_NAME = { break: "30-minute break", rest: "10-hour rest" } as const;

/** Hours-of-service stops on the selected route. */
export function StopMarkers() {
  const route = useSelectedRoute();
  if (!route) return null;
  return (
    <>
      {route.stops.map((stop) => (
        <PortalMarker key={stop.starts_at} lngLat={[stop.lon, stop.lat]}>
          <span
            className={styles.stop}
            role="img"
            aria-label={STOP_NAME[stop.kind]}
            title={STOP_NAME[stop.kind]}
          >
            {stop.kind === "rest" ? (
              <BedDouble size={12} aria-hidden="true" />
            ) : (
              <Coffee size={12} aria-hidden="true" />
            )}
          </span>
        </PortalMarker>
      ))}
    </>
  );
}

/** Each route's truck at the forecast slider's time. */
export function TruckMarkers() {
  const plan = usePlannerStore((state) => state.plan);
  const selectedId = usePlannerStore((state) => state.selectedRouteId);
  const motions = useMemo(
    () => plan?.routes.map((route) => ({ id: route.id, motion: buildMotion(route) })) ?? [],
    [plan],
  );
  return (
    <>
      {motions.map(({ id, motion }) => (
        <TruckMarker key={id} routeId={id} motion={motion} selected={id === selectedId} />
      ))}
    </>
  );
}

const TRUCK_STATE_CLASS = {
  waiting: styles.waiting ?? "waiting",
  driving: styles.driving ?? "driving",
  stopped: styles.stopped ?? "stopped",
  arrived: styles.arrived ?? "arrived",
} as const;
const SELECTED_MARKER_CLASS = styles.selectedMarker ?? "selected-marker";

function TruckMarker({
  routeId,
  motion,
  selected,
}: {
  routeId: string;
  motion: RouteMotion;
  selected: boolean;
}) {
  const map = useMap();
  const element = useMemo(() => document.createElement("div"), []);

  // Positions follow the slider imperatively: scrubbing never re-renders React.
  useEffect(() => {
    // Sub-pixel placement keeps slow-moving trucks gliding instead of stepping.
    const marker = new Marker({ element, subpixelPositioning: true }).setLngLat(
      motion.coordinates[0] ?? [0, 0],
    );
    if (selected) marker.addClassName(SELECTED_MARKER_CLASS);
    marker.addTo(map);
    let stateClass: string | null = null;
    const place = (hour: number) => {
      const position = truckPositionAt(motion, hour * 3600);
      marker.setLngLat(position.lngLat);
      const next = TRUCK_STATE_CLASS[position.state];
      if (next !== stateClass) {
        if (stateClass) marker.removeClassName(stateClass);
        marker.addClassName(next);
        stateClass = next;
      }
    };
    place(usePlannerStore.getState().forecastHour);
    const unsubscribe = usePlannerStore.subscribe((state) => state.forecastHour, place);
    return () => {
      unsubscribe();
      marker.remove();
    };
  }, [map, element, motion, selected]);

  return createPortal(
    <span
      className={clsx(styles.truck, selected && styles.selectedTruck)}
      role="img"
      aria-label={`Route ${routeId} truck`}
    >
      <Truck size={selected ? 14 : 12} aria-hidden="true" />
      <span className={styles.truckLabel}>{routeId}</span>
    </span>,
    element,
  );
}
