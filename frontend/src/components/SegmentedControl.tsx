import clsx from "clsx";
import { useId } from "react";

import styles from "./SegmentedControl.module.css";

interface Option<T extends string | number> {
  readonly value: T;
  readonly label: string;
}

interface SegmentedControlProps<T extends string | number> {
  legend: string;
  options: readonly Option<T>[];
  value: T;
  onChange: (value: T) => void;
  hideLegend?: boolean;
  size?: "sm" | "md";
}

/** A radio group styled as segmented buttons (native inputs: full keyboard support). */
export function SegmentedControl<T extends string | number>({
  legend,
  options,
  value,
  onChange,
  hideLegend = false,
  size = "md",
}: SegmentedControlProps<T>) {
  const name = useId();
  return (
    <fieldset className={styles.fieldset}>
      <legend className={hideLegend ? "visually-hidden" : styles.legend}>{legend}</legend>
      <div className={clsx(styles.track, styles[size])}>
        {options.map((option) => (
          <label key={String(option.value)} className={styles.option}>
            <input
              type="radio"
              name={name}
              className="visually-hidden"
              checked={option.value === value}
              onChange={() => onChange(option.value)}
            />
            <span className={styles.face}>{option.label}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
