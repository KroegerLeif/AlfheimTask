import type { ReactNode } from "react";
import { AlertTriangle, ShieldAlert, WifiOff } from "lucide-react";

import { Button } from "./Button";

export type BannerTone = "warning" | "error" | "info";

export interface StatusBannerProps {
  tone?: BannerTone;
  icon?: "auth" | "offline" | "warning";
  title: string;
  body: string;
  detail?: string;
  retryLabel?: string;
  onRetry?: () => void;
  action?: ReactNode;
}

const TONE_CLASSES: Record<BannerTone, string> = {
  error: "bg-error-container/70 border-error/50 text-on-error-container",
  warning: "bg-secondary-container/60 border-secondary/50 text-on-secondary-container",
  info: "bg-surface-container-high border-outline-variant text-on-surface",
};

export function StatusBanner({
  tone = "warning",
  icon = "warning",
  title,
  body,
  detail,
  retryLabel,
  onRetry,
  action,
}: StatusBannerProps) {
  const Icon =
    icon === "auth" ? ShieldAlert : icon === "offline" ? WifiOff : AlertTriangle;

  return (
    <div
      role="status"
      className={[
        "rounded-[14px] border px-4 py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-3",
        TONE_CLASSES[tone],
      ].join(" ")}
    >
      <div className="flex items-start gap-3">
        <Icon className="w-5 h-5 mt-0.5 shrink-0" aria-hidden="true" />
        <div className="flex flex-col gap-0.5">
          <p className="font-body text-[15px] font-semibold leading-5">{title}</p>
          <p className="font-body text-[14px] leading-5 opacity-90">{body}</p>
          {detail ? (
            <p className="font-mono text-[12px] leading-4 opacity-80 mt-0.5">{detail}</p>
          ) : null}
        </div>
      </div>

      <div className="flex items-center gap-2 shrink-0">
        {action}
        {onRetry && retryLabel ? (
          <Button variant="secondary" size="md" onClick={onRetry}>
            {retryLabel}
          </Button>
        ) : null}
      </div>
    </div>
  );
}
