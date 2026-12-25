# Malformed files read by cinch-arrow (Stage 3 at --opt 2), arrow-rs and pyarrow, side by side
# (conformance/malformed.py; port.json, step "malformed-compare").
set -eo pipefail
. steps/env.sh
build_codecs
CARGO_TARGET_DIR="$PORT_CACHE/arrow-rs" cargo build --frozen --release --quiet --manifest-path conformance/arrow-rs/Cargo.toml
stage3 --opt 2 malformed.cinch 2>&1 | tail -n 3
stage3 --opt 2 --link "$CODECS_LIB" --link "-Wl,-rpath,$CODECS_TARGET/release" read-file.cinch 2>&1 | tail -n 3
CASES="$PORT_CACHE/malformed"; rm -rf "$CASES"; mkdir -p "$CASES"
"$PROGRAMS/malformed" "$CASES" > "$CASES/names"
LD_LIBRARY_PATH="$CODECS_TARGET/release" python3 -I conformance/malformed.py \
  "$PROGRAMS/read-file" "$PORT_CACHE/arrow-rs/release/cinch-arrow-arrow-rs-check" "$CASES"
