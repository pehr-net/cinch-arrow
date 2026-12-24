# arrow-testing's gold files through the integration driver (conformance/run-gold.py): the
# driver built on the seed, linked with the codecs, or with `stage3` as the first argument
# built by Stage 3 at --opt 2 (port.json, steps "gold" and "gold-stage3"). Then, seed only, the
# optimisation level if one is given; the rest go to run-gold.py, with `--arrow-rs` building
# conformance/arrow-rs's checker and handing run-gold.py its path.
set -eo pipefail
. steps/env.sh
build_codecs
compiler=${1:-seed}; shift || true
opt=
if [ "$compiler" = seed ] && [[ "${1:-}" =~ ^[0-3]$ ]]; then opt=$1; shift; fi
extra=()
for a in "$@"; do
  if [ "$a" = --arrow-rs ]; then
    CARGO_TARGET_DIR="$PORT_CACHE/arrow-rs" cargo build --frozen --release --quiet --manifest-path conformance/arrow-rs/Cargo.toml
    extra+=(--arrow-rs "$PORT_CACHE/arrow-rs/release/cinch-arrow-arrow-rs-check")
  else
    extra+=("$a")
  fi
done
if [ "$compiler" = stage3 ]; then
  stage3 --opt 2 --link "$CODECS_LIB" --link "-Wl,-rpath,$CODECS_TARGET/release" json-integration-test.cinch 2>&1 | tail -5
  driver="$PROGRAMS/json-integration-test"
else
  mkdir -p "$SEED_OUT"
  "$CINCH" build json-integration-test.cinch ${opt:+--opt-level "$opt"} --native-object "$CODECS_LIB" \
    -o "$SEED_OUT/json-integration-test" 2>&1
  driver="$SEED_OUT/json-integration-test"
fi
LD_LIBRARY_PATH="$CODECS_TARGET/release" python3 -I conformance/run-gold.py "${extra[@]}" "$ARROW_TESTING" "$driver" 2>&1
