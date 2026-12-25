# malformed.cinch built by Stage 3 (argument: the optimisation level, 2): malformed files, each refused for its reason, exit 0
# when all are (port.json, step "malformed"). 139 is a load outside the mapping.
. steps/env.sh
stage3 --opt "${1:-2}" malformed.cinch 2>&1 | tail -n 5; [ "${PIPESTATUS[0]}" = 0 ] || exit 9
"$PROGRAMS/malformed" 2>&1
rc=$?; echo "exit $rc"; exit $rc
