# cinch run main.cinch on the seed: the round trip, exit 0 when it held (port.json, step "test").
# Argument: the optimisation level (cinch's own default, 0, when absent).
. steps/env.sh
"$CINCH" run main.cinch ${1:+--opt-level "$1"} 2>&1
rc=$?; echo "exit $rc"; exit $rc
