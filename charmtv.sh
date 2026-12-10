#!/bin/sh
# Thin curl wrapper over the charmtv localhost API (127.0.0.1:8100).
# Usage: charmtv.sh health|status|apps|screenshot
#        charmtv.sh scan [host ...]
#        charmtv.sh pair-start <identifier-or-host>
#        charmtv.sh pair-finish <pin>     (PIN comes from the TV screen)
#        charmtv.sh cmd <path> [json]     e.g. cmd /power/on
#                                        e.g. cmd /remote '{"key":"select"}'
#                                        e.g. cmd /text '{"text":"Dune","mode":"set"}'
#                                        e.g. cmd /apps/launch '{"bundle_id":"..."}'
#                                        e.g. cmd /volume/set '{"level":40}'
set -eu
BASE="http://127.0.0.1:8100"
case "${1:-}" in
  health) curl -s "$BASE/health" ;;
  status) curl -s "$BASE/status" ;;
  apps)   curl -s "$BASE/apps" ;;
  screenshot) curl -s "$BASE/screenshot" ;;
  scan)
    shift
    if [ "$#" -gt 0 ]; then
      hosts=$(printf '"%s",' "$@" | sed 's/,$//')
      curl -s -X POST "$BASE/scan" -H 'Content-Type: application/json' -d "{\"hosts\":[$hosts]}"
    else
      curl -s -X POST "$BASE/scan" -H 'Content-Type: application/json' -d '{}'
    fi ;;
  pair-start)  curl -s -X POST "$BASE/pair/start"  -H 'Content-Type: application/json' -d "{\"identifier\":\"$2\"}" ;;
  pair-finish) curl -s -X POST "$BASE/pair/finish" -H 'Content-Type: application/json' -d "{\"pin\":\"$2\"}" ;;
  pair-cancel) curl -s -X POST "$BASE/pair/cancel" ;;
  cmd)
    path="$2"; body="${3:-}"
    if [ -n "$body" ]; then
      curl -s -X POST "$BASE$path" -H 'Content-Type: application/json' -d "$body"
    else
      curl -s -X POST "$BASE$path"
    fi ;;
  *) echo "see header of this script for usage" >&2; exit 2 ;;
esac
echo
