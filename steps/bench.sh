# The timing run against pyarrow, built by Stage 3 (bench/run-bench.py), about two minutes; it writes
# a 250 MiB file under PORT_CACHE and removes it (port.json, step "bench"). Argument: the
# optimisation level (2).
set -eo pipefail
. steps/env.sh
mkdir -p "$PORT_CACHE/bench"
stage3 --opt "${1:-2}" bench.cinch 2>&1
LAB_MODES="plain mask word std" python3 -I bench/run-bench.py "$PROGRAMS/bench" "$PORT_CACHE/bench" 2>&1
