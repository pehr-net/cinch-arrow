# values.cinch built by Stage 3 (argument: the optimisation level, 2): what each accessor answers
# for a value, a null and a slot it cannot read, exit 0 when all are right (port.json, step "values").
. steps/env.sh
stage3 --opt "${1:-2}" values.cinch 2>&1 | tail -n 5; [ "${PIPESTATUS[0]}" = 0 ] || exit 9
"$PROGRAMS/values" 2>&1
rc=$?; echo "exit $rc"; exit $rc
