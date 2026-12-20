import type { Metadata } from "next";
import type { ReactNode } from "react";
import { GeistSans } from "geist/font/sans";
import { GeistMono } from "geist/font/mono";
import { NextIntlClientProvider } from "next-intl";
import { getLocale, getMessages } from "next-intl/server";

import { getServerRuntimeEnv } from "@/shared/config/env";
import { AppShell } from "@/shared/layout/AppShell";
import "./globals.css";

export const metadata: Metadata = {
  title: "AlfheimTask",
  description: "Household chore board for wall tablets, mobile, and Home Assistant.",
};

export default async function RootLayout({ children }: { children: ReactNode }) {
  const locale = await getLocale();
  const messages = await getMessages();
  const env = getServerRuntimeEnv();

  return (
    <html
      lang={locale}
      className={`dark ${GeistSans.variable} ${GeistMono.variable}`}
      suppressHydrationWarning
    >
      <body className="font-body antialiased bg-surface text-on-surface">
        <NextIntlClientProvider locale={locale} messages={messages}>
          <AppShell householdSlug={env.householdSlug}>{children}</AppShell>
        </NextIntlClientProvider>
      </body>
    </html>
  );
}
