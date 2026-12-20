import type { ButtonHTMLAttributes, ReactNode } from "react";

export interface FilterChipProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  selected?: boolean;
  children: ReactNode;
}

export function FilterChip({
  selected = false,
  className = "",
  type = "button",
  children,
  ...rest
}: FilterChipProps) {
  return (
    <button
      type={type}
      aria-pressed={selected}
      className={[
        "inline-flex items-center justify-center gap-2 min-h-[44px] px-4 py-2 rounded-full font-body text-[15px] font-semibold leading-5 tracking-[0.1px] cursor-pointer transition-colors duration-150 ease-out focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary whitespace-nowrap",
        selected
          ? "bg-primary text-on-primary"
          : "bg-surface-container-high text-on-surface border border-outline-variant hover:border-outline",
        className,
      ]
        .filter(Boolean)
        .join(" ")}
      {...rest}
    >
      {children}
    </button>
  );
}

export type BadgeTone = "neutral" | "primary" | "secondary" | "error" | "tertiary";

const BADGE_TONES: Record<BadgeTone, string> = {
  neutral: "bg-surface-container-high text-on-surface-variant border border-outline-variant",
  primary: "bg-primary-container text-on-primary-container",
  secondary: "bg-secondary-container text-on-secondary-container",
  error: "bg-error-container text-on-error-container",
  tertiary: "bg-surface-container-highest text-tertiary",
};

export interface StatusBadgeProps {
  tone?: BadgeTone;
  mono?: boolean;
  className?: string;
  children: ReactNode;
}

export function StatusBadge({
  tone = "neutral",
  mono = true,
  className = "",
  children,
}: StatusBadgeProps) {
  return (
    <span
      className={[
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[12px] font-medium leading-4",
        mono ? "font-mono tabular-nums" : "font-body",
        BADGE_TONES[tone],
        className,
      ]
        .filter(Boolean)
        .join(" ")}
    >
      {children}
    </span>
  );
}
