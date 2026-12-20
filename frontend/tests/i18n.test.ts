import { describe, expect, it } from "vitest";

import deMessages from "@/messages/de.json";
import enMessages from "@/messages/en.json";
import { resolveLocaleFromSignals } from "@/shared/i18n/config";

function collectLeafKeys(obj: Record<string, unknown>, prefix = ""): string[] {
  const keys: string[] = [];
  for (const [key, value] of Object.entries(obj)) {
    const fullKey = prefix ? `${prefix}.${key}` : key;
    if (value && typeof value === "object" && !Array.isArray(value)) {
      keys.push(...collectLeafKeys(value as Record<string, unknown>, fullKey));
    } else {
      keys.push(fullKey);
    }
  }
  return keys.sort();
}

describe("UI localization catalogs (de / en)", () => {
  it("enforces exact key parity between de.json and en.json", () => {
    const deKeys = collectLeafKeys(deMessages);
    const enKeys = collectLeafKeys(enMessages);
    expect(enKeys).toEqual(deKeys);
  });

  it("uses AlfheimTask branding consistently without legacy mockup names", () => {
    expect(deMessages.common.appName).toBe("AlfheimTask");
    expect(enMessages.common.appName).toBe("AlfheimTask");
    expect(JSON.stringify(deMessages)).not.toContain("HausTakt");
    expect(JSON.stringify(enMessages)).not.toContain("HausTakt");
  });
});

describe("locale resolution without URL prefixes", () => {
  it("prioritizes NEXT_LOCALE cookie over Accept-Language and default", () => {
    expect(
      resolveLocaleFromSignals({
        cookieLocale: "en",
        acceptLanguage: "de-DE,de;q=0.9",
        defaultLocale: "de",
      }),
    ).toBe("en");
  });

  it("falls back to weighted Accept-Language when cookie is absent or invalid", () => {
    expect(
      resolveLocaleFromSignals({
        cookieLocale: "fr",
        acceptLanguage: "fr-FR;q=1.0, en-US;q=0.8, de-DE;q=0.5",
        defaultLocale: "de",
      }),
    ).toBe("en");
  });

  it("falls back to default locale when no signal matches", () => {
    expect(
      resolveLocaleFromSignals({
        cookieLocale: null,
        acceptLanguage: "es-ES,es;q=0.9",
        defaultLocale: "de",
      }),
    ).toBe("de");
  });
});
