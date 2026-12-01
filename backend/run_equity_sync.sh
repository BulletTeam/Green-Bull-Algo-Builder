#!/bin/sh
set -eu
cd "$(dirname "$0")"
export GB_HOME="${GB_HOME:-$HOME/greenbull-data}"
mkdir -p "$GB_HOME"
exec python equity_ingest.py "${1:-daily}" >> "$GB_HOME/equity-sync.log" 2>&1
