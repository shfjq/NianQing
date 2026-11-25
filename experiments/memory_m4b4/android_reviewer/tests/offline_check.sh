#!/usr/bin/env bash
# Fresh virtual device only. Never clears an existing app or its drafts.
set -euo pipefail
serial=${1:?Specify a fresh emulator serial}
test_apk=${2:?Specify the separately built instrumentation APK}
out=${3:?Specify a new temporary directory for synthetic results}
[[ "$serial" =~ ^emulator-[0-9]+$ ]]
[[ -f "$test_apk" && ! -e "$out" ]]
mkdir "$out"
root=$(cd "$(dirname "$0")/.." && pwd)
adb_device() { adb -s "$serial" "$@"; }
ready() {
    for ((i=0; i<240; i++)); do
        if [[ $(adb_device get-state 2>/dev/null) = device ]] &&
           [[ $(adb_device shell getprop sys.boot_completed | tr -d '\r') = 1 ]] &&
           adb_device shell service check connectivity | grep -q ': found'; then return; fi
        sleep 3
    done
    return 1
}
offline() {
    adb_device shell cmd connectivity airplane-mode enable
    adb_device shell svc wifi disable
    adb_device shell settings put global mobile_data 0
    if adb_device shell service check phone | grep -q ': found'; then adb_device shell svc data disable; fi
    adb_device shell settings get global airplane_mode_on | tr -d '\r' | grep -x 1
    adb_device shell settings get global mobile_data | tr -d '\r' | grep -x 0
    for ((i=0; i<30; i++)); do
        adb_device shell dumpsys connectivity > "$out/network-$1.txt"
        adb_device shell cmd wifi status > "$out/wifi-$1.txt"
        if grep -Eiq 'Active default network: (none|null)' "$out/network-$1.txt" &&
           grep -iq 'Wifi is disabled' "$out/wifi-$1.txt"; then return; fi
        sleep 1
    done
    return 1
}
run_mode() {
    adb_device shell am instrument -w -e mode "$1" org.nianqing.reviewer.test/.TrialInstrumentation > "$out/${2:-$1}.txt"
    grep -F "result=PASS $1" "$out/${2:-$1}.txt"
}
ready
[[ $(adb_device shell getprop ro.kernel.qemu | tr -d '\r') = 1 ]]
offline install
adb_device shell pm list packages org.nianqing.reviewer > "$out/before-install.txt"
[[ ! -s "$out/before-install.txt" ]]
adb_device install "$root/release/NianQing-Memory-Reviewer-1.0.0-test2.apk"
adb_device install "$test_apk"
adb_device shell wm dismiss-keyguard
run_mode routes
run_mode partial
adb_device shell am force-stop org.nianqing.reviewer
run_mode recover after-force-stop
adb_device shell cat /proc/sys/kernel/random/boot_id > "$out/first-boot"
adb_device reboot
ready
offline resumed
adb_device shell cat /proc/sys/kernel/random/boot_id > "$out/second-boot"
if cmp -s "$out/first-boot" "$out/second-boot"; then exit 1; fi
adb_device shell wm dismiss-keyguard
run_mode recover after-reboot
run_mode complete
run_mode share
adb_device exec-out run-as org.nianqing.reviewer.test cat files/received.zip > "$out/result.zip"
(cd "$root/../../.." && python -m experiments.memory_m4b4.android_reviewer.verify_result "$out/result.zip")
