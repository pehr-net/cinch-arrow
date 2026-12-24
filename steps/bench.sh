# The timing run against pyarrow on the seed (bench/run-bench.py), about two minutes; it writes
# a 250 MiB file under PORT_CACHE and removes it (port.json, step "bench"). Argument: the
# optimisation level (2).
set -eo pipefail
. steps/env.sh
mkdir -p "$SEED_OUT" "$PORT_CACHE/bench"
"$CINCH" build bench.cinch --opt-level "${1:-2}" -o "$SEED_OUT/bench" 2>&1
LAB_MODES="plain mask word std" python3 -I bench/run-bench.py "$SEED_OUT/bench" "$PORT_CACHE/bench" 2>&1
