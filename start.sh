#!/usr/bin/env sh
# Open a project in the editor:  ./start.sh [project folder]
cd "$(dirname "$0")" && exec python3 -m xsheet serve "${1:-examples/milk-tea}"
