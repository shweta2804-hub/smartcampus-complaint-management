# SmartCampus frontend — React + Vite + TypeScript.
# Stage 1: build the SPA. Stage 2: serve the static bundle with the
# UNPRIVILEGED nginx variant (Phase 16 hardening — container runs as uid 101,
# listens on 8080) and proxy /api to the backend service (nginx/default.conf).
FROM node:20-alpine AS build
WORKDIR /app
COPY package.json package-lock.json* ./
RUN npm ci --no-audit --no-fund || npm install --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx/default.conf /etc/nginx/conf.d/default.conf
EXPOSE 8080
CMD ["nginx", "-g", "daemon off;"]