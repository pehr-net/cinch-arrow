# cinch check on the programs that between them import every module, on the seed (port.json,
# step "check").
. steps/env.sh
rc=0
for m in $MODULES; do echo "== $m"; "$CINCH" check "$m" 2>&1 || rc=1; done
exit $rc
