# DA Registry — Staff Portal UI image.
#
# The upstream staff-ui source is pinned in ui/staff-ui/deps.json. This image
# materializes that source and applies the empty DA override layer, so future
# DA UI additions have the standard OpenG2P extension point without editing
# generated files or the platform UI image.
FROM node:20-alpine@sha256:fb4cd12c85ee03686f6af5362a0b0d56d50c58a04632e6c0fb8363f609372293 AS builder

RUN apk add --no-cache git bash

WORKDIR /open/da-registry/ui/staff-ui

COPY ui/staff-ui/package.json ui/staff-ui/.npmrc ui/staff-ui/deps.json ./
COPY ui/staff-ui/scripts ./scripts
COPY ui/staff-ui/overrides ./overrides
COPY ui/staff-ui/tests ./tests
COPY ui/staff-ui/vitest.config.mts ./vitest.config.mts

ENV NEXT_TELEMETRY_DISABLED=1
RUN npm install
RUN npm run test:client
# The sample files of the bulk uploads (Import from file -> Download sample file,
# overrides/src/oan/sampleFiles.ts), served from /import-templates/. Copied after
# npm install has materialized .app/, before the build copies .app/public.
COPY import-templates/DA_Import_Template.xlsx ./.app/public/import-templates/
COPY import-templates/Staff_Import_Template.xlsx ./.app/public/import-templates/
RUN npm run build \
 && mkdir -p /out \
 && cp -a .app/.next/standalone/. /out/ \
 && cp -a .app/public /out/public \
 && mkdir -p /out/.next \
 && cp -a .app/.next/static /out/.next/static

FROM node:20-alpine@sha256:fb4cd12c85ee03686f6af5362a0b0d56d50c58a04632e6c0fb8363f609372293 AS runner
WORKDIR /app

ENV NODE_ENV=production
ENV PORT=3000
ENV HOSTNAME=0.0.0.0
ENV NEXT_TELEMETRY_DISABLED=1

RUN addgroup --system --gid 1001 nodejs \
    && adduser --system --uid 1001 nextjs

COPY --from=builder --chown=nextjs:nodejs /out ./

USER nextjs
EXPOSE 3000
CMD ["node", "server.js"]
