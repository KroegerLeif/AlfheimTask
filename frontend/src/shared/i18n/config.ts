import { getDefaultLocale, isSupportedLocale, type SupportedLocale } from "@/shared/config/env";

export const LOCALE_COOKIE_NAME = "NEXT_LOCALE";

/**
 * Resolve UI locale strictly from cookie -> Accept-Language -> NEXT_PUBLIC_DEFAULT_LOCALE.
 * Keeps URLs prefix-free so Wall Tablet bookmarks and reverse-proxy basePath stay stable.
 */
export function resolveLocaleFromSignals(options: {
  cookieLocale?: string | null;
  acceptLanguage?: string | null;
  defaultLocale?: SupportedLocale;
}): SupportedLocale {
  const fallback = options.defaultLocale ?? getDefaultLocale();

  const cookieCandidate = options.cookieLocale?.trim().toLowerCase();
  if (isSupportedLocale(cookieCandidate)) {
    return cookieCandidate;
  }

  const acceptHeader = options.acceptLanguage ?? "";
  if (acceptHeader.trim()) {
    const preferred = acceptHeader
      .split(",")
      .map((entry) => {
        const [langPart, ...params] = entry.trim().split(";");
        const primary = (langPart ?? "").trim().toLowerCase().split("-")[0] ?? "";
        const qParam = params.find((p) => p.trim().startsWith("q="));
        const quality = qParam ? Number.parseFloat(qParam.trim().slice(2)) : 1.0;
        return {
          primary,
          quality: Number.isFinite(quality) ? quality : 0,
        };
      })
      .sort((a, b) => b.quality - a.quality);

    for (const item of preferred) {
      if (item.quality > 0 && isSupportedLocale(item.primary)) {
        return item.primary;
      }
    }
  }

  return fallback;
}
