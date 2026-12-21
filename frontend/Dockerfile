# syntax=docker/dockerfile:1.7
# Build context must be the repository root (matching .github/workflows/release.yml and compose.yaml).

FROM node:22-alpine AS builder

RUN apk add --no-cache libc6-compat

ENV NEXT_TELEMETRY_DISABLED=1

WORKDIR /app

# Corepack honors packageManager in frontend/package.json without duplicating patch versions.
RUN corepack enable

COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile

COPY frontend/ ./

# Guarantee /app/public exists for the standalone runtime stage even before static assets are added.
RUN mkdir -p public

# Next.js evaluates basePath and client-exposed NEXT_PUBLIC_* values during next build.
ARG NEXT_PUBLIC_BASE_PATH=""
ARG NEXT_PUBLIC_BASE_URL=""
ARG NEXT_PUBLIC_DEFAULT_LOCALE="de"

ENV NEXT_PUBLIC_BASE_PATH=${NEXT_PUBLIC_BASE_PATH} \
    NEXT_PUBLIC_BASE_URL=${NEXT_PUBLIC_BASE_URL} \
    NEXT_PUBLIC_DEFAULT_LOCALE=${NEXT_PUBLIC_DEFAULT_LOCALE}

RUN pnpm run build


FROM node:22-alpine AS runtime

RUN apk add --no-cache tzdata \
    && addgroup --system --gid 10001 nodejs \
    && adduser --system --uid 10001 --ingroup nodejs nextjs

WORKDIR /app

# Preserve build-time basePath so the container healthcheck probes the matching route prefix.
ARG NEXT_PUBLIC_BASE_PATH=""

ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    HOSTNAME=0.0.0.0 \
    PORT=3000 \
    NEXT_PUBLIC_BASE_PATH=${NEXT_PUBLIC_BASE_PATH}

COPY --from=builder --chown=nextjs:nodejs /app/public ./public
COPY --from=builder --chown=nextjs:nodejs /app/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /app/.next/static ./.next/static

USER nextjs

EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD node -e "const bp=(process.env.NEXT_PUBLIC_BASE_PATH||'').trim().replace(/\/+$/,''); const prefix=bp && bp !== '/' ? (bp.startsWith('/') ? bp : '/'+bp) : ''; fetch('http://127.0.0.1:'+(process.env.PORT||'3000')+prefix+'/api/status').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"

CMD ["node", "server.js"]
