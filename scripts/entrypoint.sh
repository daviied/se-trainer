#!/bin/sh
# Make the data volume writable for the app user, then drop root.
set -e
mkdir -p /data/claude
chown -R app:app /data
exec setpriv --reuid=app --regid=app --init-groups "$@"
