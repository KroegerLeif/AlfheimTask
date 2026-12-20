import type { HTMLAttributes, ReactNode } from "react";

export type CardTone = "low" | "default" | "high";

export interface CardProps extends HTMLAttributes<HTMLElement> {
  tone?: CardTone;
  interactive?: boolean;
  children: ReactNode;
}

const TONE_CLASSES: Record<CardTone, string> = {
  low: "bg-surface-container-low",
  default: "bg-surface-container",
  high: "bg-surface-container-high",
};

export function Card({
  tone = "default",
  interactive = false,
  className = "",
  children,
  ...rest
}: CardProps) {
  return (
    <article
      className={[
        "rounded-[20px] border border-outline-variant p-4 lg:p-5",
        TONE_CLASSES[tone],
        interactive
          ? "transition-colors duration-150 ease-out hover:border-primary/70"
          : "",
        className,
      ]
        .filter(Boolean)
        .join(" ")}
      {...rest}
    >
      {children}
    </article>
  );
}
