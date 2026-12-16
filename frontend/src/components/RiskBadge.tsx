import clsx from "clsx";

import type { RiskLevel } from "../api/types";
import { RISK_STYLES } from "../lib/risk";
import styles from "./RiskBadge.module.css";

export function RiskBadge({
  level,
  size = "md",
  prefix,
}: {
  level: RiskLevel | null | undefined;
  size?: "sm" | "md";
  prefix?: string;
}) {
  const label = level ? RISK_STYLES[level].label : "No data";
  return (
    <span className={clsx(styles.badge, styles[size])} data-level={level ?? "unknown"}>
      <span className={styles.dot} aria-hidden="true" />
      {prefix ? `${prefix} ${label}` : label}
    </span>
  );
}
