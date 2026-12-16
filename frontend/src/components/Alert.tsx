import clsx from "clsx";
import { AlertTriangle, Info, OctagonAlert } from "lucide-react";
import type { ReactNode } from "react";

import styles from "./Alert.module.css";

type Tone = "info" | "warning" | "error";

const ICONS = { info: Info, warning: AlertTriangle, error: OctagonAlert } as const;

export function Alert({
  tone = "info",
  title,
  children,
  action,
}: {
  tone?: Tone;
  title?: string;
  children: ReactNode;
  action?: ReactNode;
}) {
  const Icon = ICONS[tone];
  return (
    <div className={clsx(styles.alert, styles[tone])} role={tone === "error" ? "alert" : "status"}>
      <Icon size={16} className={styles.icon} aria-hidden="true" />
      <div className={styles.body}>
        {title ? <p className={styles.title}>{title}</p> : null}
        <div className={styles.message}>{children}</div>
        {action ? <div className={styles.action}>{action}</div> : null}
      </div>
    </div>
  );
}
