# The suite built by Stage 3 and run: the round trip, the malformed files, then what each
# accessor answers (port.json, step "stage3"). Argument: the optimisation level, 2 without one. All run, whichever fails.
rc=0
bash steps/test.sh "$@" || rc=1
bash steps/malformed.sh "$@" || rc=1
bash steps/values.sh "$@" || rc=1
exit $rc
