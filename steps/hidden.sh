# That no module but arrow/view can build, widen or take apart a slice of mapped memory
# (port.json, step "hidden"): proofs/hidden/built.cinch, which uses what arrow/view exports, builds
# and exits 0, and each other program there is refused by Stage 3 with the words its
# `-- refused:` line gives. A refusal in other words fails, so a typing mistake cannot pass.
. steps/env.sh
rc=0; log="$PORT_CACHE/hidden.log"
grep -q '^  | Mapped ' arrow/view.cinch || { echo "arrow/view declares no constructor Mapped, which these programs name"; rc=1; }
for f in proofs/hidden/*.cinch; do
  n=$(basename "$f" .cinch); want=$(sed -n 's/^-- refused: //p' "$f")
  stage3 --opt 2 "$f" > "$log" 2>&1; built=$?
  if [ "$n" = built ]; then
    { [ $built = 0 ] && "$PROGRAMS/built"; } && echo "ok    $n" || { echo "WRONG $n: must build and exit 0"; tail -n 5 "$log"; rc=1; }
  elif [ $built != 0 ] && [ -n "$want" ] && grep -qF -- "$want" "$log"; then echo "ok    $n: refused: $want"
  else echo "WRONG $n: not refused with: $want"; tail -n 5 "$log"; rc=1; fi
done
exit $rc
