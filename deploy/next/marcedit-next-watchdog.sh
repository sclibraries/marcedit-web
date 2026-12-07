#!/bin/sh

HEALTH_URL='http://127.0.0.1:8503/marcedit-next/api/v1/health'
attempt=1

while [ "$attempt" -le 3 ]; do
    http_code=$(curl -q -sS -o /dev/null -m 10 --noproxy '*' -w '%{http_code}' "$HEALTH_URL")
    curl_status=$?

    if [ "$curl_status" -eq 0 ] && [ "$http_code" = 200 ]; then
        exit 0
    fi

    if [ "$attempt" -lt 3 ]; then
        sleep 10
    fi
    attempt=$((attempt + 1))
done

printf 'marcedit-next health check failed (last HTTP code: %s)\n' "$http_code" >&2
systemctl try-restart marcedit-next.service
