import type { RiskProfile } from "../../api/types";
import { formatMiles } from "../../lib/format";
import { RISK_LEVELS, RISK_STYLES, UNKNOWN_RISK_COLOR } from "../../lib/risk";
import styles from "./RiskBar.module.css";

/** Stacked bar of the miles a route spends in each risk level. */
export function RiskBar({ risk }: { risk: RiskProfile }) {
  const parts = [
    ...RISK_LEVELS.map((level) => ({
      key: level,
      label: RISK_STYLES[level].label,
      miles: risk.miles_by_level[level],
      color: RISK_STYLES[level].color,
    })),
    { key: "unknown", label: "No forecast", miles: risk.unknown_miles, color: UNKNOWN_RISK_COLOR },
  ].filter((part) => part.miles > 0);
  const total = parts.reduce((sum, part) => sum + part.miles, 0);
  const summary = parts.map((part) => `${part.label} ${formatMiles(part.miles)}`).join(", ");

  return (
    <div className={styles.bar} role="img" aria-label={`Risk by distance: ${summary}`}>
      {parts.map((part) => (
        <span
          key={part.key}
          className={styles.segment}
          style={{ flexGrow: part.miles / total, background: part.color }}
          title={`${part.label}: ${formatMiles(part.miles)}`}
        />
      ))}
    </div>
  );
}
