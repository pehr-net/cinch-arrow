# main.cinch built by Stage 3 at --opt 2: the round trip, exit 0 when it held (port.json, step
# "test"). Argument: another optimisation level.
. steps/env.sh
stage3 --opt "${1:-2}" main.cinch 2>&1 | tail -n 5; [ "${PIPESTATUS[0]}" = 0 ] || exit 9
"$PROGRAMS/main" 2>&1
rc=$?; echo "exit $rc"; exit $rc
