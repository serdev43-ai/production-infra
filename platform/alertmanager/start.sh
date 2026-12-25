#!/bin/sh
# Puts the settings into the configuration. Without Telegram alerts stay visible in Grafana.
set -eu
umask 077
receiver=nobody
[ -n "$TELEGRAM_BOT_TOKEN" ] && receiver=telegram
printf %s "$TELEGRAM_BOT_TOKEN" > /tmp/token
printf %s "${HEARTBEAT_URL:-http://127.0.0.1:9/}" > /tmp/heartbeat
sed -e "s|@RECEIVER@|$receiver|" -e "s|@CHAT@|${TELEGRAM_CHAT_ID:-1}|" -e "s|@API@|$TELEGRAM_API|" \
    -e "s|@HEARTBEAT_TO@|$([ -n "${HEARTBEAT_URL:-}" ] && echo heartbeat || echo nobody)|" \
    /etc/alertmanager/alertmanager.yml > /tmp/alertmanager.yml
exec /bin/alertmanager --config.file=/tmp/alertmanager.yml --storage.path=/alertmanager --cluster.listen-address=
