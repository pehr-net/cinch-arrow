# arrow-testing's gold files through the integration driver (conformance/run-gold.py), the driver
# built by Stage 3 at --opt 2 and linked with the codecs (port.json, step "conformance"). Arguments go to
# run-gold.py, with `--arrow-rs` building conformance/arrow-rs's checker and handing it the path.
set -eo pipefail
. steps/env.sh
build_codecs
extra=()
for a in "$@"; do
  if [ "$a" = --arrow-rs ]; then
    CARGO_TARGET_DIR="$PORT_CACHE/arrow-rs" cargo build --frozen --release --quiet --manifest-path conformance/arrow-rs/Cargo.toml
    extra+=(--arrow-rs "$PORT_CACHE/arrow-rs/release/cinch-arrow-arrow-rs-check")
  else
    extra+=("$a")
  fi
done
stage3 --opt 2 --link "$CODECS_LIB" --link "-Wl,-rpath,$CODECS_TARGET/release" json-integration-test.cinch 2>&1 | tail -5
driver="$PROGRAMS/json-integration-test"
LD_LIBRARY_PATH="$CODECS_TARGET/release" python3 -I conformance/run-gold.py --result "$PORT_OUT/result.json" "${extra[@]}" "$ARROW_TESTING" "$driver" 2>&1
