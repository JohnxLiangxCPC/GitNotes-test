#!/usr/bin/env bash
set -euo pipefail
export PROBE_ID=$(uuidgen | tr -d '-')
test "${#PROBE_ID}" = 32
kind=$1
if [ "$kind" = macos ]; then
  os=macos
  command=("$PWD/target/debug/credential-probe")
else
  test "$kind" = iPhone || test "$kind" = iPad
  test -x "$SIM_PROBE/Probe"
  os=ios
  export SIMCTL_CHILD_PROBE_ID=$PROBE_ID
  xcrun simctl list devices available -j > "$RUNNER_TEMP/devices.json"
  udid=$(python3 - "$kind" "$RUNNER_TEMP/devices.json" <<'PY'
import json,sys
with open(sys.argv[2]) as source:
    items = json.load(source)["devices"].items()
choices = [(tuple(map(int, runtime.split("iOS-")[1].split("-"))), device)
           for runtime, devices in items if ".iOS-" in runtime for device in devices
           if device["name"].startswith(sys.argv[1]) and device["state"] == "Shutdown"]
version, device = max(choices, key=lambda pair: pair[0])
print(device["name"], version, file=sys.stderr)
print(device["udid"])
PY
)
  trap 'xcrun simctl shutdown "$udid"' EXIT
  xcrun simctl bootstatus "$udid" -b
  python3 -I launch.py "$udid" "$SIM_PROBE"
  exit 0
fi
run_phase() {
  "${command[@]}" "$1" | tee "$RUNNER_TEMP/$kind.log" || return 1
  grep -Fx "passed $os $1" "$RUNNER_TEMP/$kind.log" >/dev/null
}
run_phase empty
result=0
for phase in store rotate remove verify empty; do
  run_phase "$phase" || { result=1; break; }
done
run_phase cleanup
run_phase empty
exit "$result"
