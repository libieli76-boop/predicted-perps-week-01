#!/bin/bash
# Protection: keep watch.py alive, restart within seconds if it dies.
cd "$(dirname "$0")" || exit 1
set -a; . ./.env; set +a
export COMMIT8=44b0f93a
while true; do
  echo "$(date -u +%FT%T) supervisor starting watch.py" >> watch.log
  .venv/bin/python watch.py >> watch.log 2>&1
  echo "$(date -u +%FT%T) supervisor watch.py exited code=$?, restart in 5s" >> watch.log
  sleep 5
done
