# The reverse direction, through the rust and python routes (README, "Called from Rust and
# Python"): embed.cinch, in cinch-arrow.cinch's place for this run's tree, built on Stage 3 at --opt 2 as a wheel and installed into a fresh
# venv, and the Rust bench (bench/embed-rust) built by cargo against the cinch-arrow crate,
# whose build script runs the driver; then bench/embed.py times each against its own library
# in its own process (port.json, step "embed").
set -eo pipefail
. steps/env.sh
need_routes
cp embed.cinch cinch-arrow.cinch
stage3 --route python --opt 2 cinch-arrow.cinch 2>&1 | tail -5
V="$PORT_CACHE/embed-venv"
install_wheel cinch-arrow
(cd bench/embed-rust && CINCH_STAGE="$CINCH_STAGE3" CINCH_SHARED_CACHE="$CINCH_STAGE3_CACHE" PYO3_PYTHON=python3 \
  CARGO_TARGET_DIR="$PORT_CACHE/embed-rust" cargo build --frozen --release --quiet)
python3 -I bench/embed.py "$PORT_CACHE/embed" rust="$PORT_CACHE/embed-rust/release/embed" \
  python="$V/bin/python",-I,bench/embed-python.py
