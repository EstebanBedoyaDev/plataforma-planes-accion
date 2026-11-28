# Imagen web: la app construida (Vite) servida por Caddy, que además hace de proxy de /api y pone HTTPS.
# Contexto: la raíz del repo (ver .dockerignore). Multi-arquitectura (arm64 en la VM, amd64 en CI).
FROM node:22-bookworm-slim AS build
WORKDIR /web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY apps/web/ ./
# vite.config.ts lee las cabeceras de seguridad (para vite preview); en el build no se usan, pero el archivo existe
COPY infra/caddy/security-headers.caddy /infra/caddy/security-headers.caddy
RUN npm run build

FROM caddy:2.11-alpine
COPY infra/caddy/Caddyfile /etc/caddy/Caddyfile
COPY infra/caddy/security-headers.caddy /etc/caddy/security-headers.caddy
COPY --from=build /web/dist /srv
