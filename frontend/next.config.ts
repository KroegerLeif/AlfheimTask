import type { NextConfig } from "next";
import createNextIntlPlugin from "next-intl/plugin";

function normalizeBasePath(rawValue: string | undefined): string {
  const trimmed = (rawValue ?? "").trim();
  if (!trimmed || trimmed === "/") {
    return "";
  }
  const withLeadingSlash = trimmed.startsWith("/") ? trimmed : `/${trimmed}`;
  return withLeadingSlash.replace(/\/+$/, "");
}

const basePath = normalizeBasePath(process.env.NEXT_PUBLIC_BASE_PATH);

const withNextIntl = createNextIntlPlugin("./src/shared/i18n/request.ts");

const nextConfig: NextConfig = {
  reactStrictMode: true,
  output: "standalone",
  trailingSlash: false,
  ...(basePath ? { basePath } : {}),
};

export default withNextIntl(nextConfig);
