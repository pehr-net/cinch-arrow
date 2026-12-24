# cinch-arrow against arrow-rs and pyarrow in one Stage 3 process (README, "Speed"):
# compare.cinch built at --opt 2 with both routes and the manifest routes/crates, then
# bench/compare.py, which sums each bench file with every library and writes the run's record
# to PORT_OUT for the driver to bring back into bench/results/ (port.json, step "compare").
# Arguments go to compare.py: `--launches N` and `--rounds N` make a shorter trial.
set -eo pipefail
. steps/env.sh
need_routes
stage3 --route imports --crates routes/crates --opt 2 compare.cinch 2>&1 | tail -5
python3 -I bench/compare.py "$PROGRAMS/compare" "$PORT_CACHE/compare" --record "$PORT_OUT/record.json" \
  --machine "$PORT_MACHINE" ${PORT_HOST:+--host "$PORT_HOST"} --compiler-tree "$CINCH_STAGE3_TREE" \
  --patches "$CINCH_PATCHES" --port-commit "$PORT_COMMIT" $(source_args) --opt 2 --lto thin "$@"
