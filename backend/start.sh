#!/bin/sh
set -eu

Xvfb "$DISPLAY" -screen 0 1280x800x24 -nolisten tcp &
display_pid=$!
attempt=0
until xdpyinfo -display "$DISPLAY" >/dev/null 2>&1; do
  kill -0 "$display_pid"
  attempt=$((attempt + 1))
  test "$attempt" -lt 50
  sleep 0.1
done

x11vnc -display "$DISPLAY" -rfbport 5900 -listen 127.0.0.1 -localhost \
  -forever -shared -nopw -nosel -quiet &
websockify 127.0.0.1:6080 127.0.0.1:5900 &
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-access-log
