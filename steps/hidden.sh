# That no module but arrow/view can build, widen or take apart a slice of mapped memory
# (port.json, step "hidden"). Stage 3 must refuse each program in proofs/hidden with the words its
# `-- refused:` line gives, then build the same program in a copy of the tree with the one edit its
# `-- allowed by: FILE SED` line makes: the constructor exported, or the function's type [IO]. So
# neither a misspelt name nor any other fault explains a refusal, and a renamed one fails here.
. steps/env.sh
rc=0; log="$PORT_CACHE/hidden.log"; open="$PORT_CACHE/hidden-tree"
wrong() { echo "WRONG $1"; tail -n 5 "$log"; rc=1; }
for f in proofs/hidden/*.cinch; do
  want=$(sed -n 's/^-- refused: //p' "$f"); allow=$(sed -n 's/^-- allowed by: //p' "$f")
  file=${allow%% *}; edit=${allow#* }
  [ -n "$want" ] && [ -n "$allow" ] || { : > "$log"; wrong "$f: no refused or allowed line"; continue; }
  if stage3 --opt 2 "$f" > "$log" 2>&1; then wrong "$f: built"; continue; fi
  grep -qF -- "$want" "$log" || { wrong "$f: not refused with: $want"; continue; }
  rm -rf "$open"; mkdir -p "$open/proofs"; cp -r arrow "$open/"; cp -r proofs/hidden "$open/proofs/"
  sed -i "$edit" "$open/$file"
  cmp -s "$file" "$open/$file" && { : > "$log"; wrong "$f: its edit changes nothing in $file"; continue; }
  if (cd "$open" && stage3 --opt 2 "$f") > "$log" 2>&1; then echo "ok    $f: refused: $want"
  else wrong "$f: refused even when allowed"; fi
done
rm -rf "$open"; exit $rc
