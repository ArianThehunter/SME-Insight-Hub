# ── Build stage ───────────────────────────────────────────────
FROM node:24-alpine AS builder

WORKDIR /app

COPY package.json package-lock.json .npmrc ./
RUN npm ci --ignore-scripts

COPY . .
RUN ADAPTER=node npm run build

# ── Runtime stage ─────────────────────────────────────────────
FROM node:24-alpine

# Apply security updates newer than the base image. The server never installs packages, and
# npm brings vulnerable dependencies of its own, so remove it.
RUN apk upgrade --no-cache \
    && rm -rf /usr/local/lib/node_modules /usr/local/bin/npm /usr/local/bin/npx /opt/yarn* /usr/local/bin/yarn*

WORKDIR /app
ENV NODE_ENV=production PORT=5173

# The build bundles everything the server imports, so node_modules is not needed
COPY --from=builder /app/package.json ./
COPY --from=builder /app/build ./build

USER node

EXPOSE 5173

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
    CMD ["wget", "-q", "--spider", "http://127.0.0.1:5173/login"]

# PUBLIC_API_URL is read at startup: the API address as seen from the user's browser
CMD ["node", "build"]
