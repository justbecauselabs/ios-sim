#!/bin/bash
# Reserves simulators from the Mac's pool, so that no two agents ever drive the same one.
#
#   sim-pool.sh reserve [iphone|ipad]   print a simulator that is yours until you free it (the same one if you hold one)
#   sim-pool.sh free [UDID]             shut it down and give it back; without a UDID, every one you hold
#   sim-pool.sh list                    show each one, its state and who holds it
#
# reserve takes a free simulator, or one whose holder's checkout is gone, or one its holder has not used for
# IOS_SIM_LEASE_MINUTES (default 30). Otherwise it waits up to IOS_SIM_WAIT seconds (default 1200), then exits 75. It
# never hands out a simulator that is booted without a reservation: someone outside the pool is using it.
#
# The pool is IOS_SIM_HOME/shared-simulators when a person wrote that file, one "<UDID> <iphone|ipad> <name>" per line,
# and then no simulator is ever created. Without the file, reserve creates up to IOS_SIM_POOL_SIZE (default 2) of each
# kind as they are needed, and keeps them.
set -euo pipefail
source "$(cd "$(dirname "$0")" && pwd)/common.sh"
usage() { echo "usage: ${0##*/} reserve [iphone|ipad] | free [UDID] | list" >&2; exit 2; }
field() { printf '%s\n' "$rows" | awk -F'\t' -v id="$1" -v n="$2" '$1 == id { print $n }'; }
read_rows() { rows="$(simulator_rows)" || { echo "Could not read the simulator list." >&2; exit 75; }; }

# Records the reservation, then prints the simulator. The caller holds the pool slot.
give() {
    mkdir -p "$SIM_RESERVED"
    printf '%s\n' "$owner" > "$SIM_RESERVED/$1"
    touch_simulator "$1"
    echo "$1"
}

# Prints a simulator of kind $1 for this owner, or fails when there is none now. The caller holds the pool slot.
pick() {
    local ids id state holder count=0 busy device
    # Entries whose simulator was deleted are skipped.
    ids="$(pool_rows | awk -v kind="$1" '$2 == kind { print $1 }')"
    for id in $ids; do
        [[ -n "$(field "$id" 2)" ]] || continue
        count=$((count + 1))
        [[ "$(sim_holder "$id")" != "$owner" ]] || { give "$id"; return 0; }
    done
    for id in $ids; do
        state="$(field "$id" 2)"
        [[ -n "$state" && -z "$(sim_holder "$id")" ]] || continue
        if [[ "$state" != Shutdown ]]; then
            # Booted with a reservation left by a checkout that is gone; without one, it is not ours to take.
            [[ -f "$SIM_RESERVED/$id" ]] || continue
            xcrun simctl shutdown "$id" 6>&- || continue
        fi
        give "$id"; return 0
    done
    if [[ ! -f "$IOS_SIM_HOME/shared-simulators" ]] && (( count < ${IOS_SIM_POOL_SIZE:-2} )); then
        if [[ "$1" == ipad ]]; then device="${IOS_SIM_IPAD:-iPad Pro 13-inch (M5)}"; else device="${IOS_SIM_IPHONE:-iPhone 17}"; fi
        id="$(xcrun simctl create "Pool $1 $((count + 1))" "$device" 6>&-)" || return 2
        [[ "$id" =~ $UDID_PATTERN ]] || { echo "simctl create returned an invalid UDID: $id" >&2; return 2; }
        printf '%s %s %s\n' "$id" "$1" "Pool $1 $((count + 1))" >> "$IOS_SIM_HOME/pool"
        give "$id"; return 0
    fi
    busy="$(busy_simulators)" || true
    for id in $ids; do
        [[ -n "$(field "$id" 2)" && -n "$(sim_holder "$id")" ]] || continue
        sim_idle "$id" "$(field "$id" 4)" "${IOS_SIM_LEASE_MINUTES:-30}" "$busy" || continue
        [[ "$(field "$id" 2)" == Shutdown ]] || xcrun simctl shutdown "$id" 6>&- || continue
        echo "Took over $(field "$id" 3) ($id), which was $(describe_holder "$id") and unused." >&2
        give "$id"; return 0
    done
    return 1
}

list() {
    local id kind name
    read_rows
    pool_rows | while read -r id kind name; do
        printf '%s  %-6s  %-8s  %s  (%s)\n' "$id" "$kind" "$(field "$id" 2 | grep . || echo missing)" "$name" "$(describe_holder "$id")"
    done
}

reserve() {
    local kind="$1" deadline next_note=0 status udid
    owner="$(sim_owner)" || exit 1
    deadline=$(( $(date +%s) + ${IOS_SIM_WAIT:-1200} ))
    while :; do
        SLOT_LABEL="sim-pool.sh reserve" take_slot 6 pool 60 || exit 75
        read_rows
        status=0
        udid="$(pick "$kind")" || status=$?
        drop_slot 6
        case $status in
            0) echo "$udid"; return 0 ;;
            2) echo "Could not create a simulator for the pool." >&2; exit 1 ;;
        esac
        if ! pool_rows | awk -v kind="$kind" '$2 == kind { found = 1 } END { exit !found }'; then
            echo "The pool in $IOS_SIM_HOME/shared-simulators has no $kind. Ask the user to add one; do not create it." >&2
            exit 1
        fi
        if (( $(date +%s) >= deadline )); then
            { echo "No $kind came free. The pool:"; list; echo "Do other work and try again later."; } >&2
            exit 75
        fi
        if (( $(date +%s) >= next_note )); then
            { echo "Waiting for a free $kind. The pool:"; list; } >&2
            next_note=$(( $(date +%s) + 60 ))
        fi
        sleep 5
    done
}

free() {
    local id failed=0
    owner="$(sim_owner)" || exit 1
    take_slot 6 pool 60 || exit 75
    if [[ -n "$1" && "$(sim_holder "$1")" != "$owner" ]]; then
        echo "$1 is $(describe_holder "$1"), not by you." >&2
        exit 1
    fi
    for id in ${1:-$(ls "$SIM_RESERVED" 2> /dev/null)}; do
        [[ "$id" =~ $UDID_PATTERN && "$(sim_holder "$id")" == "$owner" ]] || continue
        xcrun simctl shutdown "$id" 2> /dev/null 6>&- || true
        read_rows
        # Still booted means still using memory: keep the reservation rather than strand it.
        if [[ "$(field "$id" 2)" =~ ^Boot ]]; then echo "Could not shut $id down; it is still yours." >&2; failed=1; continue; fi
        rm -f "${SIM_RESERVED:?}/${id:?}"
        echo "Freed $id." >&2
    done
    return $failed
}

case "${1:-}" in
    reserve)
        [[ $# -le 2 && "${2:-iphone}" =~ ^(iphone|ipad)$ ]] || usage
        reserve "${2:-iphone}"
        ;;
    free) [[ $# -le 2 ]] || usage; free "${2:-}" ;;
    list) [[ $# -eq 1 ]] || usage; list ;;
    *) usage ;;
esac
