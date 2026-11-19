# SmartCampus frontend — React + Vite + TypeScript.
# Stage 1: build the SPA. Stage 2: serve the static bundle with the
# UNPRIVILEGED nginx variant (Phase 16 hardening — container runs as uid 101,
# listens on ${PORT:-8080}) and proxies /api to the backend service.
#
# The entrypoint renders nginx/default.conf.template into a writable location
# (/var/cache/nginx/nginx.conf) because the nginx-unprivileged user cannot
# write to /etc/nginx. Local Docker Compose behavior is preserved: when
# API_UPSTREAM and PORT are unset, the defaults http://api:8000 and 8080 apply.
FROM node:20-alpine AS build
WORKDIR /app
COPY package.json package-lock.json* ./
RUN npm ci --no-audit --no-fund || npm install --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine
# envsubst is used by entrypoint.sh to render the nginx config template.
# apk add and chmod require root; the base image runs as uid 101 (nginx),
# so switch to root for those, then back to nginx for the container runtime.
USER root
RUN apk add --no-cache gettext
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY nginx/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh
USER nginx

EXPOSE 8080
ENTRYPOINT ["entrypoint.sh"]
CMD []