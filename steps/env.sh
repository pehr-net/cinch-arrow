# Sourced by every step: where arrow-testing, the codecs and the programs live in the places the
# runner gives (PORT_SRC, PORT_CACHE), and the build lines the steps share.
export LANG=C.UTF-8
# Arrow's gold integration files (apache/arrow-testing), at the commit upstream.json pins (entry
# "arrow-testing", with its licence), read here so the pin is written once.
read -r TESTING_REPO TESTING_COMMIT < <(python3 -I -c '
import json; u = json.load(open("upstream.json"))["upstreams"]["arrow-testing"]; print(u["repo"], u["commit"])')
ARROW_TESTING="$PORT_SRC/arrow-testing"
# codecs/ (compression and the JSON reader the integration driver links), built as a shared
# library: a Cinch program's runtime is itself a Rust static library, and two in one link both
# define Rust's allocator. The driver finds it at run time through its rpath.
CODECS_TARGET="$PORT_CACHE/codecs"
CODECS_LIB="$CODECS_TARGET/release/libcinch_arrow_codecs.so"
# Programs: the seed's under PORT_CACHE/seed, Stage 3's under PORT_CACHE/programs.
SEED_OUT="$PORT_CACHE/seed"
PROGRAMS="$PORT_CACHE/programs"
# The programs that between them import every module: cinch finds a module's imports beside
# its entry file, so a module is checked through a program that imports it.
MODULES="main.cinch malformed.cinch read-file.cinch json-integration-test.cinch bench.cinch"

# Build ENTRY with Stage 3 into PROGRAMS, cinch-project's arguments before it (--opt, --link,
# --route, --crates, --run).
stage3() {
  CINCH_SHARED_CACHE="$CINCH_STAGE3_CACHE" "$CINCH_PROJECT" --stage "$CINCH_STAGE3" --root . \
    --out "$PROGRAMS" "$@"
}

# The codecs' shared library, built offline from the crates `fetch` downloaded.
build_codecs() {
  CARGO_TARGET_DIR="$CODECS_TARGET" cargo build --frozen --release --quiet --manifest-path codecs/Cargo.toml
}

# The routes' sources, shipped from cinch-bindings as project/ (port.json, sources).
need_routes() {
  [ -d project/route ] || { echo "no route sources under project/ (port.json, sources)" >&2; exit 1; }
}

# --source NAME=COMMIT for each source the driver shipped besides the port, for a record.
source_args() {
  python3 -I -c 'import json, os; print(" ".join(f"--source {n}={c}" for n, c in json.loads(os.environ.get("PORT_SOURCES") or "{}").items()))'
}

# The wheel NAME the driver wrote under PROGRAMS/wheels, installed into a fresh venv V beside
# the system's packages: pip where the machine has it (apt's python3-venv), else unpacked with
# Python's zipfile, which the run says.
install_wheel() {
  rm -rf "$V"
  if python3 -c 'import ensurepip' 2>/dev/null; then
    python3 -m venv --system-site-packages "$V"
    "$V/bin/python" -m pip install --quiet --no-index --find-links "$PROGRAMS/wheels" "$1"
  else
    python3 -m venv --system-site-packages --without-pip "$V"
    SITE=$("$V/bin/python" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')
    echo "no pip on this machine (python3-venv): the $1 wheel is unpacked into $SITE instead"
    python3 -m zipfile -e "$PROGRAMS/wheels/$(echo "$1" | tr - _)-0.0.0-py3-none-"*.whl "$SITE"
  fi
}
