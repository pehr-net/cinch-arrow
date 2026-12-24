# arrow-testing at its pinned commit (whole, never a filtered clone), and the crates each
# lockfile names (codecs/, competitors/, the routes' manifest, the embed bench's, arrow-rs's
# conformance check), running none
# of them (port.json, step "fetch", in the fetch sandbox).
set -e
. steps/env.sh
if [ ! -e "$ARROW_TESTING/.fetched" ]; then
  rm -rf "$ARROW_TESTING"
  git clone --quiet --no-checkout "$TESTING_REPO" "$ARROW_TESTING"
  git -c safe.directory='*' -C "$ARROW_TESTING" checkout --quiet "$TESTING_COMMIT"
  touch "$ARROW_TESTING/.fetched"
fi
git -c safe.directory='*' -C "$ARROW_TESTING" log -1 --format='arrow-testing %H %cs'
for m in codecs competitors routes/crates bench/embed-rust conformance/arrow-rs; do
  cargo fetch --locked --quiet --manifest-path "$m/Cargo.toml" && echo "fetched $m"
done
