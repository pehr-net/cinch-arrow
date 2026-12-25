# compute/'s verbs (verbs.cinch, built by Stage 3) against arrow-rs and pyarrow, over the same
# files (conformance/compute/judge.py; port.json, step "compute"). Arguments go to judge.py.
set -eo pipefail
. steps/env.sh
CARGO_TARGET_DIR="$PORT_CACHE/arrow-rs" cargo build --frozen --release --quiet --manifest-path conformance/arrow-rs/Cargo.toml
stage3 --opt 2 verbs.cinch 2>&1 | tail -n 40
CASES="$PORT_CACHE/compute"; rm -rf "$CASES"; mkdir -p "$CASES"
python3 -I conformance/compute/judge.py --result "$PORT_OUT/result.json" "$@" \
  "$PROGRAMS/verbs" "$PORT_CACHE/arrow-rs/release/verbs" "$CASES"
