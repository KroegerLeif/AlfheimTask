"use client";

import { useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { CheckCircle2, Globe, LayoutDashboard, Workflow } from "lucide-react";

import type { SystemStatusSnapshot } from "@/shared/api/status";
import { getPublicBasePath, withBasePath } from "@/shared/config/routing";
import { LOCALE_COOKIE_NAME } from "@/shared/i18n/config";
import { StatusBadge } from "@/shared/ui/Chip";

export interface AppShellProps {
  householdSlug: string;
  children: ReactNode;
}

const STATUS_POLL_MS = 60_000;

export function AppShell({ householdSlug, children }: AppShellProps) {
  const tCommon = useTranslations("common");
  const tNav = useTranslations("nav");
  const locale = useLocale();
  const pathname = usePathname();
  const router = useRouter();
  const [status, setStatus] = useState<SystemStatusSnapshot["state"] | "checking">("checking");

  useEffect(() => {
    let active = true;

    async function checkStatus() {
      try {
        const res = await fetch(withBasePath("/api/status"), { cache: "no-store" });
        if (!res.ok) {
          if (active) setStatus("offline");
          return;
        }
        const data = (await res.json()) as SystemStatusSnapshot;
        if (active) setStatus(data.state);
      } catch {
        if (active) setStatus("offline");
      }
    }

    void checkStatus();
    const intervalId = window.setInterval(() => {
      void checkStatus();
    }, STATUS_POLL_MS);

    return () => {
      active = false;
      window.clearInterval(intervalId);
    };
  }, []);

  const nextLocale = locale === "de" ? "en" : "de";

  function handleLocaleSwitch() {
    const cookiePath = getPublicBasePath() || "/";
    document.cookie = `${LOCALE_COOKIE_NAME}=${nextLocale}; path=${cookiePath}; max-age=31536000; samesite=lax`;
    router.refresh();
  }

  const normalizedPath = pathname || "/";
  const isAutomations = normalizedPath.endsWith("/automations");
  const isBoard = !isAutomations;

  const statusTone =
    status === "online"
      ? "primary"
      : status === "degraded"
        ? "secondary"
        : status === "offline"
          ? "error"
          : "neutral";

  const statusLabel =
    status === "online"
      ? tCommon("statusOnline")
      : status === "degraded"
        ? tCommon("statusDegraded")
        : status === "offline"
          ? tCommon("statusOffline")
          : tCommon("statusChecking");

  return (
    <div className="min-h-screen flex flex-col bg-surface text-on-surface pb-20 lg:pb-0">
      <header className="sticky top-0 z-30 border-b border-outline-variant bg-surface/95 backdrop-blur-sm">
        <div className="mx-auto max-w-[1440px] px-4 lg:px-6 min-h-[64px] lg:min-h-[76px] flex items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0">
            <Link
              href="/"
              className="inline-flex items-center gap-2.5 rounded-[14px] py-1 pr-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
            >
              <span className="inline-flex items-center justify-center w-9 h-9 lg:w-11 lg:h-11 rounded-[12px] bg-primary text-on-primary shrink-0">
                <CheckCircle2 className="w-5 h-5 lg:w-6 lg:h-6" aria-hidden="true" />
              </span>
              <span className="font-headline text-[22px] lg:text-[26px] font-bold tracking-[-0.25px] text-on-surface truncate">
                {tCommon("appName")}
              </span>
            </Link>

            <StatusBadge tone="neutral" className="hidden md:inline-flex">
              {tCommon("householdBadge", { slug: householdSlug })}
            </StatusBadge>
          </div>

          <nav
            aria-label={tNav("primaryNavigation")}
            className="hidden lg:flex items-center gap-2"
          >
            <Link
              href="/"
              className={[
                "inline-flex items-center gap-2 min-h-[48px] px-4 rounded-[14px] font-body text-[15px] font-semibold transition-colors duration-150 ease-out focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary",
                isBoard
                  ? "bg-primary text-on-primary"
                  : "bg-surface-container-high text-on-surface border border-outline-variant hover:border-outline",
              ].join(" ")}
            >
              <LayoutDashboard className="w-5 h-5" aria-hidden="true" />
              <span>{tNav("board")}</span>
            </Link>
            <Link
              href="/automations"
              className={[
                "inline-flex items-center gap-2 min-h-[48px] px-4 rounded-[14px] font-body text-[15px] font-semibold transition-colors duration-150 ease-out focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary",
                isAutomations
                  ? "bg-primary text-on-primary"
                  : "bg-surface-container-high text-on-surface border border-outline-variant hover:border-outline",
              ].join(" ")}
            >
              <Workflow className="w-5 h-5" aria-hidden="true" />
              <span>{tNav("automations")}</span>
            </Link>
          </nav>

          <div className="flex items-center gap-2 lg:gap-3 shrink-0">
            <StatusBadge tone={statusTone} className="hidden sm:inline-flex">
              <span
                className="w-2 h-2 rounded-full bg-current"
                aria-hidden="true"
              />
              {statusLabel}
            </StatusBadge>

            <button
              type="button"
              onClick={handleLocaleSwitch}
              aria-label={
                nextLocale === "en"
                  ? tCommon("switchToEnglish")
                  : tCommon("switchToGerman")
              }
              className="inline-flex items-center justify-center gap-1.5 min-h-[44px] lg:min-h-[48px] px-3.5 rounded-[14px] bg-surface-container-high text-on-surface border border-outline-variant hover:border-outline font-mono text-[13px] font-medium uppercase cursor-pointer transition-colors duration-150 ease-out focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary"
            >
              <Globe className="w-4 h-4 text-on-surface-variant" aria-hidden="true" />
              <span>{locale.toUpperCase()}</span>
            </button>
          </div>
        </div>
      </header>

      <main className="flex-1 mx-auto w-full max-w-[1440px] px-4 py-4 lg:px-6 lg:py-6">
        {children}
      </main>

      <nav
        aria-label={tNav("mobileNavigation")}
        className="lg:hidden fixed bottom-0 inset-x-0 z-30 border-t border-outline-variant bg-surface-container-low/95 backdrop-blur-sm px-4 py-2"
      >
        <div className="grid grid-cols-2 gap-2 max-w-md mx-auto">
          <Link
            href="/"
            className={[
              "inline-flex items-center justify-center gap-2 min-h-[48px] rounded-[14px] font-body text-[14px] font-semibold transition-colors duration-150 ease-out",
              isBoard
                ? "bg-primary text-on-primary"
                : "bg-surface-container text-on-surface border border-outline-variant",
            ].join(" ")}
          >
            <LayoutDashboard className="w-5 h-5" aria-hidden="true" />
            <span>{tNav("board")}</span>
          </Link>
          <Link
            href="/automations"
            className={[
              "inline-flex items-center justify-center gap-2 min-h-[48px] rounded-[14px] font-body text-[14px] font-semibold transition-colors duration-150 ease-out",
              isAutomations
                ? "bg-primary text-on-primary"
                : "bg-surface-container text-on-surface border border-outline-variant",
            ].join(" ")}
          >
            <Workflow className="w-5 h-5" aria-hidden="true" />
            <span>{tNav("automations")}</span>
          </Link>
        </div>
      </nav>
    </div>
  );
}
