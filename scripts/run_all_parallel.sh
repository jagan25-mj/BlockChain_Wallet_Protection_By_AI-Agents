#!/usr/bin/env bash
# Runs every config in its own process (one CPU each), then merges the summaries.
# The 'none' run also writes the guard training data.
set -euo pipefail
cd "$(dirname "$0")/.."
CONFIGS="none kw pol chain pol+chain pol+ref pol+ref+price pol+chain+ref+price pol+chain+ref+price+parsed"
rm -f results/summary_*.json results/decisions_*.jsonl
for c in $CONFIGS; do
  extra="--no-export"; [ "$c" = "none" ] && extra=""
  python3 run_benchmark.py --configs "$c" --summary "summary_${c}.json" $extra > "results/log_${c}.txt" 2>&1 &
done
wait
python3 scripts/merge_summaries.py
