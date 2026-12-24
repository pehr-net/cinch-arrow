# codecs/' tests, then its release build, offline (port.json, step "codecs").
set -e
. steps/env.sh
CARGO_TARGET_DIR="$CODECS_TARGET" cargo test --frozen --quiet --manifest-path codecs/Cargo.toml 2>&1
build_codecs
ls -l "$CODECS_LIB"
