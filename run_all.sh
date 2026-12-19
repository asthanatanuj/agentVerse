#!/usr/bin/env bash
# Starts all three agents; Ctrl-C stops them.
set -e
cd "$(dirname "$0")"
[ -f .env ] && { set -a; . ./.env; set +a; }
pids=()
for m in earningsiq submitready judgeiq; do
  python -m agents.$m.agent & pids+=($!)
done
trap 'kill "${pids[@]}" 2>/dev/null' EXIT INT TERM
wait
