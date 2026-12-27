#!/usr/bin/env bash
# Run this isolated Rust test harness against the simulator runtime, not macOS.
set -euo pipefail
case "$(uname -m)" in
  arm64) target=aarch64-apple-ios-sim ;;
  x86_64) target=x86_64-apple-ios ;;
  *) exit 1 ;;
esac
rustup target add "$target"
binary=$(cargo test --locked --lib --no-run --target "$target" --message-format=json |
  python3 -c 'import sys,json
paths=[r["executable"] for r in map(json.loads,sys.stdin) if r.get("reason")=="compiler-artifact" and r.get("executable") and r["profile"]["test"]]
assert len(paths)==1,paths
print(paths[0])')
test -x "$binary"
xcrun vtool -show-build "$binary" | tee "$RUNNER_TEMP/target.txt"
grep -E 'platform +IOSSIMULATOR' "$RUNNER_TEMP/target.txt"
xcrun simctl list devices available -j > "$RUNNER_TEMP/available.json"
for kind in iPhone iPad; do
  udid=$(python3 - "$kind" "$RUNNER_TEMP/available.json" <<'PY'
import json,sys
devices=json.load(open(sys.argv[2]))["devices"]
candidates=[(tuple(map(int,k.split("iOS-")[1].split("-"))),d) for k,ds in devices.items()
            if ".iOS-" in k for d in ds if d["name"].startswith(sys.argv[1]) and d["state"]=="Shutdown"]
version,device=max(candidates,key=lambda entry: entry[0])
print(device["name"],version,file=sys.stderr)
print(device["udid"])
PY
)
  echo "Booting $kind"
  xcrun simctl bootstatus "$udid" -b
  xcrun simctl spawn "$udid" "$binary" --test-threads=1 | tee "$RUNNER_TEMP/$kind.log"
  grep -q 'test result: ok. 31 passed; 0 failed; 2 ignored;' "$RUNNER_TEMP/$kind.log"
  python3 restart.py "$binary" --simulator "$udid"
  xcrun simctl shutdown "$udid"
done
