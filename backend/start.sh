#!/bin/sh
set -eu

start_display() {
  target_display="$1"
  Xvfb "$target_display" -screen 0 1280x800x24 -nolisten tcp &
  display_pid=$!
  attempt=0
  until xdpyinfo -display "$target_display" >/dev/null 2>&1; do
    kill -0 "$display_pid"
    attempt=$((attempt + 1))
    test "$attempt" -lt 50
    sleep 0.1
  done
}

start_display "$DISPLAY"
start_display "$PRIVATE_DISPLAY"
x11vnc -display "$PRIVATE_DISPLAY" -rfbport 5900 -listen 127.0.0.1 -localhost \
  -forever -shared -nopw -nosel -quiet &
websockify 127.0.0.1:6080 127.0.0.1:5900 &
x11vnc -display "$DISPLAY" -rfbport 5901 -listen 127.0.0.1 -localhost \
  -forever -shared -nopw -nosel -viewonly -quiet &
websockify 127.0.0.1:6081 127.0.0.1:5901 &
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-access-log
