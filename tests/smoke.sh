#!/bin/bash
# Runs the ios-sim helpers against a real simulator, with their state in a temporary folder. Creates one simulator and
# deletes it at the end. With simulators already booted, set IOS_SIM_CAP to one more than that, or it waits for room.
set -euo pipefail
S="$(cd "$(dirname "$0")/../skills/ios-sim/scripts" && pwd)"
work="$(mktemp -d)"
export IOS_SIM_HOME="$work/state" IOS_SIM_CONFIG=/dev/null SIM_BUNDLE=com.apple.Preferences
udid=""
trap '[[ -z "$udid" ]] || { xcrun simctl shutdown "$udid" 2> /dev/null; xcrun simctl delete "$udid"; }; rm -rf "${work:?}"' EXIT
step() { echo "== $*"; }

git init -q "$work/repo"
cd "$work/repo"
export SIM_OUT="${SIM_OUT:-$work/shots}"

step "tools"; bash -c 'source "$1/common.sh"; for tool in jq axe simslim xcbeautify; do need_tool "$tool" || exit; done' _ "$S"
step "add"; udid="$("$S/sim-pool.sh" add iphone --keep health)"
"$S/sim-pool.sh" list | grep "$udid.*keeps health"
code=0; IOS_SIM_POOL_SIZE=1 IOS_SIM_OWNER=other "$S/sim-pool.sh" add || code=$?
[[ $code == 1 ]]
step "reserve"
[[ "$("$S/sim-pool.sh" reserve)" == "$udid" ]]
step "boot"; [[ "$("$S/sim-boot.sh" "$udid")" == "$udid" ]]
step "slimmed"; bash -c 'source "$1/common.sh"; is_slim "$2"' _ "$S" "$udid"
step "launch"; "$S/sim-ui.sh" launch_app
"$S/sim-ui.sh" tap_label General
"$S/sim-ui.sh" app_alive
"$S/sim-ui.sh" shot general
if "$S/sim-ui.sh" tap_id no-such-element; then echo "tapping a missing element passed" >&2; exit 1; fi
step "themes"; "$S/sim-ui.sh" appearance dark; "$S/sim-ui.sh" shot dark; "$S/sim-ui.sh" appearance light
step "keyboard tool"; "$S/sim-ui.sh" soft_keyboard on; "$S/sim-ui.sh" soft_keyboard off
step "slots"
bash -c 'source "$1/common.sh"; take_slot 8 simulator-boot 0; touch "$2/held"; sleep 15' _ "$S" "$work" &
until [[ -f "$work/held" ]]; do sleep 0.2; done
code=0; bash -c 'source "$1/common.sh"; take_slot 8 simulator-boot 1' _ "$S" || code=$?
[[ $code == 75 ]]
wait
step "build"; "$S/xcb.sh" -version
code=0; "$S/xcb.sh" -derivedDataPath /tmp/outside build || code=$?
[[ $code == 64 ]]
state() { xcrun simctl list -j devices | jq -r --arg id "$udid" '.devices[][] | select(.udid == $id).state'; }
step "another agent is refused"
code=0; IOS_SIM_OWNER=other "$S/sim-boot.sh" "$udid" || code=$?
[[ $code == 1 ]]
step "sweep"; IOS_SIM_IDLE_MINUTES=0 "$S/sim-sweep.sh"
[[ "$(state)" == Shutdown ]]
step "free"; "$S/sim-boot.sh" "$udid"; "$S/sim-ui.sh" sim_done
[[ "$(state)" == Shutdown ]]
[[ "$(IOS_SIM_OWNER=other "$S/sim-pool.sh" reserve)" == "$udid" ]]
step "delete"
code=0; "$S/sim-pool.sh" delete "$udid" || code=$?
[[ $code == 1 && "$(state)" == Shutdown ]]
[[ "$(IOS_SIM_LEASE_MINUTES=0 "$S/sim-pool.sh" reserve "$udid")" == "$udid" ]]
"$S/sim-pool.sh" delete "$udid"
[[ -z "$(state)" ]]
udid=""
echo "smoke: OK"
