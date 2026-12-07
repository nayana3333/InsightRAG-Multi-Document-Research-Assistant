#!/bin/sh
# Render (and most hosts) mount persistent disks as root. Fix ownership once,
# then drop privileges so the application itself never runs as root.
set -e

DATA_DIR="${DATA_DIR:-/var/data}"
mkdir -p "$DATA_DIR"

if [ "$(id -u)" = "0" ]; then
  if [ "$(stat -c %u "$DATA_DIR")" != "$(id -u app)" ]; then
    chown -R app:app "$DATA_DIR"
  fi
  exec setpriv --reuid=app --regid=app --init-groups "$@"
fi

exec "$@"
