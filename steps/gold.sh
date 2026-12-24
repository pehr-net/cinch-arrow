# arrow-testing's gold files through the integration driver (conformance/run-gold.py): the
# driver built on the seed, linked with the codecs, or with `stage3` as the first argument
# built by Stage 3 at --opt 2 (port.json, steps "gold" and "gold-stage3"). Second argument,
# seed only: the optimisation level.
set -eo pipefail
. steps/env.sh
build_codecs
if [ "${1:-seed}" = stage3 ]; then
  stage3 --opt 2 --link "$CODECS_LIB" --link "-Wl,-rpath,$CODECS_TARGET/release" json-integration-test.cinch 2>&1 | tail -5
  driver="$PROGRAMS/json-integration-test"
else
  mkdir -p "$SEED_OUT"
  "$CINCH" build json-integration-test.cinch ${2:+--opt-level "$2"} --native-object "$CODECS_LIB" \
    -o "$SEED_OUT/json-integration-test" 2>&1
  driver="$SEED_OUT/json-integration-test"
fi
LD_LIBRARY_PATH="$CODECS_TARGET/release" python3 -I conformance/run-gold.py "$ARROW_TESTING" "$driver" 2>&1
