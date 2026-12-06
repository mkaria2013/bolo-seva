#!/usr/bin/env bash
# Bolo Seva on a fresh Ubuntu server (22.04 or 24.04), as root:
#
#   bash deploy/server-setup.sh              # address from the server's IP, through sslip.io
#   bash deploy/server-setup.sh example.org  # your own domain, already pointing at this server
#
# Run it from the repository folder. Put your keys in .env first (see .env.example);
# with no .env the app still runs, keyless. Safe to run again after a `git pull`.
set -euo pipefail

cd "$(dirname "$0")/.."

if ! command -v docker >/dev/null 2>&1; then
  curl -fsSL https://get.docker.com | sh
fi

host="${1:-}"
if [ -z "$host" ]; then
  ip="$(curl -fsS4 https://api.ipify.org)"
  host="${ip//./-}.sslip.io"
fi

touch .env
chmod 600 .env
set_value() { # set_value NAME VALUE: replace the line, or add it
  if grep -q "^$1=" .env; then sed -i "s|^$1=.*|$1=$2|" .env; else printf '%s=%s\n' "$1" "$2" >> .env; fi
}
set_value SITE_HOST "$host"
set_value PUBLIC_BASE_URL "https://$host"

docker compose -f docker-compose.yml -f docker-compose.server.yml up -d --build

echo
echo "Bolo Seva is starting at https://$host"
echo "The first certificate takes up to a minute."
