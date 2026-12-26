# Instructions per slot of the column sum, int64 and each narrow width, counted by callgrind
# (port.json, step "callgrind"): bench.cinch built by Stage 3 at --opt 2; for each width
# bench/run-bench.py writes its file (4 columns of 8 batches of 999,999 slots, every tenth null),
# then bench.cinch runs under callgrind in the `sum` mode (column-sum, the bulk kernel) and the
# `scan` mode (the same file mapped and its table read, no values touched). A width's count is
# sum less scan over the slots, over the mapped file and then over a copy in memory (sum-memory-*), so mapping and reading the table are not counted. Prints one
# `hotpath PATH UNIT CALLS IR` line per width, or `refused` with the build's first error when
# this Stage 3 does not build bench.cinch. A profiling script reads these lines.
set -eo pipefail
refused() {  # LOG: the build's first refusal, its place and the first clause of its reason
  local line
  line=$(grep -m1 -E '^[A-Za-z0-9_./-]+:[0-9]+:[0-9]+: ' "$1" || grep -m1 -iE 'refused|failed|error:' "$1" || tail -n 1 "$1")
  echo "refused $(printf '%s' "$line" | sed 's/ because .*//; s/ (discharge.*//' | cut -c1-160)"
}
. steps/env.sh
OUT="$PORT_CACHE/hotpaths-${CINCH_STAGE3_NAME:-up}"
rm -rf "$OUT" && mkdir -p "$OUT"
if ! CINCH_SHARED_CACHE="$CINCH_STAGE3_CACHE" "$CINCH_PROJECT" --stage "$CINCH_STAGE3" --root . \
     --out "$OUT" --opt 2 bench.cinch > "$OUT/build.log" 2>&1; then
  refused "$OUT/build.log"
  exit 0
fi
ir() {  # MODE FILE [memory]: the run's instruction count
  valgrind --tool=callgrind --callgrind-out-file="$OUT/cg" "$OUT/bench" "$@" > "$OUT/vg" 2>&1 \
    || { echo "bench $1 $2 failed:" >&2; tail -n 3 "$OUT/vg" >&2; return 1; }
  sed -n 's/.*I *refs: *//p' "$OUT/vg" | tr -d ,
}
SLOTS=$(( 8 * 999999 * 4 ))
trap 'rm -f "$OUT/bench.arrow"' EXIT
for kind in int64 int8 uint16 int32; do
  python3 -I bench/run-bench.py --write "$OUT/bench.arrow" "$kind"
  echo "hotpath sum-memory-$kind slot $SLOTS $(( $(ir sum "$OUT/bench.arrow" memory) - $(ir scan "$OUT/bench.arrow" memory) ))"
  echo "hotpath sum-$kind slot $SLOTS $(( $(ir sum "$OUT/bench.arrow") - $(ir scan "$OUT/bench.arrow") ))"
done
