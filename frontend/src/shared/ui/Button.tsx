import type { ButtonHTMLAttributes, ReactNode } from "react";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";
export type ButtonSize = "md" | "lg" | "icon";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  children: ReactNode;
}

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary:
    "bg-primary text-on-primary hover:opacity-90 active:scale-[0.98] disabled:bg-surface-container-high disabled:text-on-surface-variant disabled:opacity-50",
  secondary:
    "bg-surface-container-high text-on-surface border border-outline-variant hover:border-outline hover:bg-surface-container-highest disabled:opacity-50",
  ghost:
    "bg-transparent text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface disabled:opacity-50",
  danger:
    "bg-error-container text-on-error-container border border-error/40 hover:opacity-90 disabled:opacity-50",
};

const SIZE_CLASSES: Record<ButtonSize, string> = {
  md: "min-h-[44px] lg:min-h-[48px] px-4 py-2 text-[15px] font-semibold",
  lg: "min-h-[48px] lg:min-h-[56px] px-5 lg:px-6 py-2.5 text-[15px] font-semibold",
  icon: "w-[44px] h-[44px] lg:w-[56px] lg:h-[56px] p-0",
};

export function Button({
  variant = "primary",
  size = "lg",
  className = "",
  type = "button",
  children,
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      className={[
        "inline-flex items-center justify-center gap-2 rounded-[14px] font-body leading-5 tracking-[0.1px] cursor-pointer disabled:cursor-not-allowed transition-colors duration-150 ease-out focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary",
        VARIANT_CLASSES[variant],
        SIZE_CLASSES[size],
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
