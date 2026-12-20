#!/usr/bin/env bash
# Full ablation: TLBF with fixed windows vs. adaptive TLBF, plus exact TTL
# and Stable Bloom Filter references, over scenarios S1-S7.
#
# Fixed windows are chosen a priori from the S1 delay distribution
# (exponential, mean 2 s): p90 ~ 4.6 s -> 5 s, p99 ~ 9.4 s -> 10 s,
# long = 60 s. Change them here, not after looking at the results.
# W = 20 s and 30 s complete the fixed-window frontier (coverage vs.
# memory), so the adaptive point is compared against intermediate windows.
#
# Requirements: make redis-start (TLBF), Go bridge built (boom_stable).
# Usage: bash scripts/run_ablation.sh [repetitions] [output_root]
set -euo pipefail

PY="${PYTHON_BIN:-.venv/bin/python}"
if [ ! -x "$PY" ]; then
    echo "ERROR: $PY not found. Run make setup first." >&2; exit 1
fi

REPS="${1:-10}"
ROOT="${2:-results/ablation}"
INPUT="data/raw/linearroad-small.dat"
SEED=42
ALG_SEED=1000
# Memory budget used by the adaptive controller in S5 (bytes).
S5_BUDGET=12000

run () {
    local scenario="$1" name="$2"; shift 2
    local out="$ROOT/$scenario/$name"
    if [ -d "$out" ] && [ -n "$(ls -A "$out" 2>/dev/null)" ]; then
        echo "skip $out (already exists)"; return
    fi
    "$PY" -m src.benchmark.repeated_runner \
        --input "$INPUT" --repetitions "$REPS" \
        --seed "$SEED" --algorithm-seed "$ALG_SEED" \
        --scenario "scenarios/$scenario.json" \
        --output-dir "$out" "$@"
}

for S in S1 S2 S3 S4 S5 S6 S7; do
    run "$S" tlbf-w5       --algorithm tlbf --window-seconds 5
    run "$S" tlbf-w10      --algorithm tlbf --window-seconds 10
    run "$S" tlbf-w20      --algorithm tlbf --window-seconds 20
    run "$S" tlbf-w30      --algorithm tlbf --window-seconds 30
    run "$S" tlbf-w60      --algorithm tlbf --window-seconds 60
    if [ "$S" = "S5" ]; then
        run "$S" tlbf-adaptive --algorithm tlbf_adaptive --memory-budget-bytes "$S5_BUDGET"
    else
        run "$S" tlbf-adaptive --algorithm tlbf_adaptive
    fi
    run "$S" exact-ttl-w10 --algorithm exact_ttl --window-seconds 10
    run "$S" boom-stable   --algorithm boom_stable
done

"$PY" -m scripts.plot_results --root "$ROOT"
