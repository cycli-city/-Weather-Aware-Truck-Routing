import { Map as MapLibreMap, NavigationControl, setWorkerUrl, type LngLatLike } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import { useEffect, useRef, useState, type ReactNode } from "react";

import { Spinner } from "../../components/Spinner";
import { loadBasemapStyle } from "./basemap";
import { MapContext } from "./mapContext";
import styles from "./MapView.module.css";

// By default MapLibre looks for its worker next to its own module, which no
// longer holds once a bundler inlines that module; point it at the emitted file.
setWorkerUrl(workerUrl);

const CONTINENTAL_US: LngLatLike = [-98.6, 39.4];

/** Owns the MapLibre instance; children add sources, layers and markers to it. */
export function MapView({ children }: { children?: ReactNode }) {
  const container = useRef<HTMLDivElement>(null);
  const [map, setMap] = useState<MapLibreMap | null>(null);
  const [basemapMissing, setBasemapMissing] = useState(false);

  useEffect(() => {
    let disposed = false;
    let instance: MapLibreMap | null = null;
    void loadBasemapStyle().then(({ style, fallback }) => {
      if (disposed || !container.current) return;
      setBasemapMissing(fallback);
      const created = new MapLibreMap({
        container: container.current,
        style,
        center: CONTINENTAL_US,
        zoom: 3.6,
        minZoom: 2.5,
        maxZoom: 15,
        dragRotate: false,
        pitchWithRotate: false,
        touchPitch: false,
        renderWorldCopies: false,
        attributionControl: { compact: true },
      });
      created.touchZoomRotate.disableRotation();
      created.addControl(new NavigationControl({ showCompass: false }), "top-right");
      created.once("load", () => {
        if (!disposed) setMap(created);
      });
      instance = created;
    });
    return () => {
      disposed = true;
      const map = instance;
      // React runs this cleanup before the children's (parent first on
      // unmount), and MapLibre forbids any call after remove(): defer it a
      // microtask so every layer component can still tidy up after itself.
      if (map) queueMicrotask(() => map.remove());
    };
  }, []);

  return (
    <div className={styles.wrapper}>
      <div
        ref={container}
        className={styles.canvas}
        role="region"
        aria-label="Map of route options"
      />
      {map ? (
        <MapContext.Provider value={map}>{children}</MapContext.Provider>
      ) : (
        <div className={styles.loading}>
          <Spinner size={18} label="Loading map" />
        </div>
      )}
      {basemapMissing ? (
        <p className={styles.notice} role="status">
          Base map unavailable — routes and weather are shown without it.
        </p>
      ) : null}
    </div>
  );
}
