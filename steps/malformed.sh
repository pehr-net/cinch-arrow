# cinch run malformed.cinch on the seed: malformed files, each refused for its reason, exit 0
# when all are (port.json, step "malformed"). 139 is a load outside the mapping.
. steps/env.sh
"$CINCH" run malformed.cinch 2>&1
rc=$?; echo "exit $rc"; exit $rc
