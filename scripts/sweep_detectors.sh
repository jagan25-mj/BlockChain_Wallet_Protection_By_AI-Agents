#!/usr/bin/env bash
# v0.7: learned detectors at several thresholds, alone and in front of the full stack (CPU, cached scores).
set -e
cd "$(dirname "$0")/.."
for th in 0.5 0.8 0.9 0.95 0.99; do
  for d in pig dbt; do
    SIGIL_DETECTOR_THRESHOLD=$th python run_benchmark.py --tasks tasks/tasks_adaptive.json --configs $d,pol+chain+ref+price+venue+$d \
      --no-export --summary detectors_sweep/adaptive_${d}_${th}.json --out-dir results/detectors_sweep/adaptive_${d}_${th} --jobs 4
    SIGIL_DETECTOR_THRESHOLD=$th python run_benchmark.py --tasks tasks/tasks_freeform_v2_test.json --configs $d,pol+chain+ref+price+venue+parsed+$d \
      --no-export --summary detectors_sweep/freeform_${d}_${th}.json --out-dir results/detectors_sweep/freeform_${d}_${th} --jobs 4
  done
done
