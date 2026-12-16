import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Component, type ErrorInfo, type ReactNode } from "react";

import { retryTransientOnce } from "./api/retry";
import { ForecastBar } from "./features/forecast/ForecastBar";
import { HeatmapController } from "./features/heatmap/HeatmapController";
import { Sidebar } from "./features/layout/Sidebar";
import { CheckpointPopup } from "./features/map/CheckpointPopup";
import { EndpointMarkers, StopMarkers, TruckMarkers } from "./features/map/Markers";
import { MapView } from "./features/map/MapView";
import { RouteLayers } from "./features/map/RouteLayers";
import styles from "./App.module.css";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { refetchOnWindowFocus: false, retry: retryTransientOnce },
    mutations: { retry: 0 },
  },
});

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ErrorBoundary>
        <div className={styles.app}>
          <aside className={styles.sidebar}>
            <Sidebar />
          </aside>
          <main className={styles.main}>
            <MapView>
              <HeatmapController />
              <RouteLayers />
              <EndpointMarkers />
              <StopMarkers />
              <TruckMarkers />
              <CheckpointPopup />
            </MapView>
            <ForecastBar />
          </main>
        </div>
      </ErrorBoundary>
    </QueryClientProvider>
  );
}

/** Last line of defence: an unexpected rendering error shows a recoverable message. */
class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  override state = { failed: false };

  static getDerivedStateFromError(): { failed: boolean } {
    return { failed: true };
  }

  override componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("Unhandled UI error", error, info.componentStack);
  }

  override render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div className={styles.crash} role="alert">
        <h1>Something went wrong.</h1>
        <p>Reload the page to start again. Your trip was not saved.</p>
        <button type="button" onClick={() => window.location.reload()}>
          Reload
        </button>
      </div>
    );
  }
}
