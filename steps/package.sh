# cinch-arrow as a PyPI project and a crate, each used as its ecosystem's user would: no network,
# and for the crate no Cinch compiler in the environment (README, "Packages"). check.arrow is
# written by the machine's pyarrow: two integer columns, one slot null, so the sum is
# 1+2+3+10 = 16 (port.json, step "package"). Working state in PORT_CACHE/publish, replaced by
# the next run; its venv and cargo targets removed when the checks pass.
set -eo pipefail
. steps/env.sh
P="$PORT_CACHE/publish"
rm -rf "$P" && mkdir -p "$P"
stage3 --opt 2 --make-pypi "$P/pypi" --make-cargo "$P/cargo" cinch-arrow.cinch
python3 -I -c 'import sys, pyarrow as pa
t = pa.table({"a": pa.array([1, 2, 3], pa.int64()), "b": pa.array([10, None, 0], pa.int32())})
with pa.ipc.new_file(sys.argv[1], t.schema) as w: w.write_table(t)' "$P/check.arrow"
echo "== pypi: the project"
(cd "$P/pypi" && find . -type f | sort | xargs ls -l)
python3 -m venv "$P/venv"
"$P/venv/bin/python" -m pip install --quiet --no-index --find-links "$P/pypi/dist" cinch-arrow
(cd "$P" && "$P/venv/bin/python" -I -c 'import sys, importlib.metadata as m, cinch_arrow
d = m.distribution("cinch-arrow")
print(d.read_text("WHEEL").strip())
print("Name:", d.metadata["Name"], d.version, "License-Expression:", d.metadata["License-Expression"])
total = cinch_arrow.sum(sys.argv[1])
print("cinch_arrow.sum(check.arrow) =", total)
sys.exit(total != 16)' "$P/check.arrow")
echo "pypi: installed offline into a fresh venv and called: right sum"
echo "== cargo: the workspace"
(cd "$P/cargo" && find . -type f | sort | xargs ls -l)
# --no-verify: cargo verifies a crate whose dependency is another of the workspace through a
# temporary registry, and offline that fails inside cargo ("no hash listed for cinch-exports");
# the consumer below builds both crates from the packed files instead, and links and runs them.
(cd "$P/cargo" && CARGO_TARGET_DIR="$P/cargo-target" cargo package --workspace --offline --no-verify)
mkdir -p "$P/crate-files" "$P/crates" && mv "$P"/cargo-target/package/*.crate "$P/crate-files/"
ls -l "$P/crate-files"
for c in "$P"/crate-files/*.crate; do
  python3 -I -c 'import os, sys; n = os.path.getsize(sys.argv[1]); sys.exit(f"{sys.argv[1]}: {n} bytes, over the 10 MiB crates.io takes" if n > 10 << 20 else 0)' "$c"
  python3 -I -m tarfile -e "$c" "$P/crates"   # the sandbox refuses tar's own extraction
done
cp -r bench/publish-consumer "$P/consumer"
(cd "$P/consumer" && env -u CINCH_PROJECT -u CINCH_STAGE CARGO_TARGET_DIR="$P/consumer-target" \
  cargo build --offline --release --quiet \
  --config "patch.crates-io.cinch-arrow.path='$(ls -d "$P"/crates/cinch-arrow-*)'" \
  --config "patch.crates-io.cinch-exports.path='$(ls -d "$P"/crates/cinch-exports-*)'")
"$P/consumer-target/release/cinch-publish-consumer" "$P/check.arrow" 16
echo "cargo: packaged, built from the .crate files offline without Cinch, and called: right sum"
rm -rf "$P/venv" "$P/cargo-target" "$P/consumer-target"
