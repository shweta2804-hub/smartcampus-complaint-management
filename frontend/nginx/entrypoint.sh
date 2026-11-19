#!/usr/bin/env sh
# Entrypoint for the nginx-unprivileged frontend image.
#
# Renders default.conf.template into a writable location (/var/cache/nginx/)
# and starts nginx with `-c` pointing at the rendered file. This is required
# because the nginx-unprivileged user (uid 101) cannot write to /etc/nginx.
#
# Only ${API_UPSTREAM} and ${PORT} are substituted by envsubst; nginx
# variables ($host, $uri, $scheme, etc.) are protected by the envsubst allowlist.
#
# Local Docker Compose: API_UPSTREAM defaults to http://api:8000, PORT to 8080.
# Render: API_UPSTREAM is set to the backend public URL,
# and PORT is provided by Render's platform injection.
set -eu

TEMPLATE="/etc/nginx/templates/default.conf.template"
OUTPUT="/var/cache/nginx/nginx.conf"

# Ensure the writable output directory exists.
mkdir -p "$(dirname "$OUTPUT")"

# Set safe defaults for local Docker Compose (no env vars required).
# Export so envsubst (which reads environment variables) can see them.
export API_UPSTREAM="${API_UPSTREAM:-http://api:8000}"
export PORT="${PORT:-8080}"

# Substitute only the two template variables; leave nginx $vars untouched.
envsubst '${API_UPSTREAM} ${PORT}' < "$TEMPLATE" > "$OUTPUT"

# Start nginx with the rendered config.
exec nginx -g "daemon off;" -c "$OUTPUT"