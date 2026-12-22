"use client";

import { useEffect, type ReactNode } from "react";
import { X } from "lucide-react";

import { Button } from "./Button";

export interface ModalProps {
  open: boolean;
  title: string;
  description?: string;
  closeLabel: string;
  onClose: () => void;
  footer?: ReactNode;
  children: ReactNode;
}

export function Modal({
  open,
  title,
  description,
  closeLabel,
  onClose,
  footer,
  children,
}: ModalProps) {
  useEffect(() => {
    if (!open) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, onClose]);

  if (!open) {
    return null;
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-surface-container-lowest/80 p-0 sm:p-4"
      role="presentation"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className="w-full max-w-2xl max-h-[92vh] overflow-y-auto rounded-t-[20px] sm:rounded-[20px] bg-surface-container-low border border-outline-variant p-5 lg:p-6 flex flex-col gap-5"
      >
        <header className="flex items-start justify-between gap-4">
          <div className="flex flex-col gap-1">
            <h2 className="font-headline text-[22px] lg:text-[28px] font-semibold leading-tight tracking-[-0.25px] text-on-surface">
              {title}
            </h2>
            {description ? (
              <p className="text-[14px] leading-5 text-on-surface-variant">{description}</p>
            ) : null}
          </div>
          <Button
            variant="secondary"
            size="icon"
            aria-label={closeLabel}
            onClick={onClose}
            className="shrink-0 w-[48px] h-[48px]"
          >
            <X className="w-5 h-5" aria-hidden="true" />
          </Button>
        </header>

        <div className="flex flex-col gap-4">{children}</div>

        {footer ? (
          <footer className="flex flex-wrap items-center justify-end gap-3 pt-4 border-t border-outline-variant">
            {footer}
          </footer>
        ) : null}
      </div>
    </div>
  );
}
