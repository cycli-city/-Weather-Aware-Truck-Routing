import { useRules } from "../../api/queries";
import { RISK_LEVELS, RISK_STYLES } from "../../lib/risk";
import { legendGradient, type HeatmapMode } from "../heatmap/ramps";
import styles from "./Legend.module.css";

const HAZARD_NAMES = { wind: "Sustained wind", rain: "Rain rate", snow: "Snowfall rate" } as const;

/** Key for the heatmap: risk levels, or a hazard scale with its risk thresholds marked. */
export function Legend({ mode }: { mode: HeatmapMode }) {
  const rules = useRules();

  if (mode === "risk") {
    return (
      <ul className={styles.levels} aria-label="Risk levels">
        {RISK_LEVELS.map((level) => (
          <li key={level} className={styles.level}>
            <span className={styles.swatch} style={{ background: RISK_STYLES[level].color }} />
            {RISK_STYLES[level].label}
          </li>
        ))}
      </ul>
    );
  }

  const rule = rules.data?.hazards.find((candidate) => candidate.hazard === mode);
  if (!rule) return null;
  const last = rule.thresholds[rule.thresholds.length - 1]?.value ?? 1;
  const max = last * 1.2;
  return (
    <div className={styles.scale}>
      <span className={styles.name}>
        {HAZARD_NAMES[mode]} ({rule.unit})
      </span>
      <div className={styles.gradient} style={{ background: legendGradient(rule, max) }}>
        {rule.thresholds.map((threshold) => (
          <span
            key={threshold.value}
            className={styles.threshold}
            style={{ left: `${(100 * threshold.value) / max}%` }}
            title={`${RISK_STYLES[threshold.level].label} from ${threshold.inclusive ? "" : "above "}${threshold.value} ${rule.unit}`}
          >
            {threshold.value}
          </span>
        ))}
      </div>
    </div>
  );
}
