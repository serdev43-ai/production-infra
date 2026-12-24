#!/usr/bin/env bash
# Checks every configuration file with the program that will read it. Needs only Docker.
set -euo pipefail
cd "$(dirname "$0")/.."
image() { sed -n "s|^ *image: \($1:.*\)|\1|p" platform/compose.yml; }
in_image() {
  local name="$1" output
  shift
  output="$(docker run --rm --network none -v "$PWD/platform:/platform:ro" "$@" 2>&1)" || { echo "FAIL: $name: $output"; exit 1; }
  echo "OK: $name"
}

in_image "alert rules" -w /platform/prometheus --entrypoint promtool "$(image prom/prometheus)" test rules rules_test.yml
in_image "Prometheus" --entrypoint sh -v "$PWD/platform/prometheus:/etc/prometheus:ro" "$(image prom/prometheus)" -c 'promtool check config /etc/prometheus/prometheus.yml'
in_image "Alertmanager" --entrypoint sh -v "$PWD/platform/alertmanager:/etc/alertmanager:ro" -e TELEGRAM_BOT_TOKEN=1:x -e TELEGRAM_CHAT_ID=-100123 -e TELEGRAM_API=https://api.telegram.org -e HEARTBEAT_URL=https://example.test/ping "$(image prom/alertmanager)" \
  -c 'sed "s/^exec .*//" /etc/alertmanager/start.sh > /tmp/start.sh && sh /tmp/start.sh && amtool check-config /tmp/alertmanager.yml'
in_image "Loki" "$(image grafana/loki)" -config.file=/platform/loki/loki.yml -verify-config
in_image "Alloy" "$(image grafana/alloy)" validate /platform/alloy/config.alloy
in_image "Caddy for a real domain" -e DOMAIN=example.test -e SCHEME=https -e ACME_EMAIL=a@example.test -e PANEL_USER=a -e PANEL_PASSWORD_HASH="$(sed -n "s/^PANEL_PASSWORD_HASH='\(.*\)'/\1/p" platform/stand.env)" \
  "$(image caddy)" caddy validate --config /platform/caddy/Caddyfile

settings="$(mktemp)"
trap 'rm -f "$settings"' EXIT
for app in apps/*/; do
  name="$(basename "$app")"
  for file in data app; do
    # Any value will do for the required settings.
    (sed 's/=$/=x/' "$app/.env.example" 2> /dev/null || true) > "$settings"
    REGISTRY=r VERSION=v UPSTREAM=u PUBLIC_URL=p SECURE_COOKIE=true SCHEME=https DOMAIN=example.test \
      docker compose --env-file "$settings" -p check -f "$app/$file.yml" --profile '*' config --quiet
  done
  echo "OK: $name"
done
