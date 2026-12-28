#!/bin/bash
# Windows + WSL + usbipd glue used by the author to:
#  - bounce the phone between WSL (control channel) and MTP "photo transfer" mode
#  - trigger on-device screenshots and pull them to the PC for "eyes"
# Source it:  . ./cycle.sh      Adjust U and paths for your setup.
U='/c/Program Files/usbipd-win/usbipd.exe'                 # path to usbipd.exe (Git Bash style)
D="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"          # this script's dir (WSL/Git-Bash path)

line() { "$U" list | grep ' 2717:' | tr -d '\r'; }         # 2717 = Xiaomi vendor id

wsl_run() { printf 'cd %s\n%s\n' "$D" "$1" | timeout "${2:-25}" wsl.exe -d Ubuntu -- bash -s 2>&1 | tr -d '\0'; }

to_linux() {   # wait until the phone is steadily attached to WSL
  local ok=0 l
  for i in $(seq 1 30); do
    l=$(line)
    case "$l" in
      *Shared*|*"Not shared"*|*Allowed*) ok=0; "$U" attach --wsl Ubuntu --busid 1-2 >/dev/null 2>&1 ;;
      *Attached*) ok=$((ok+1)); [ $ok -ge 3 ] && { echo "linux ok ($i)"; return 0; } ;;
      *) ok=0 ;;
    esac
    sleep 0.6
  done
  echo "linux: not ready: $l"; return 1
}

to_ptp() {     # pick "Photo transfer (PTP)" in the MIUI USB-mode popup (blind)
  wsl_run 'timeout 12 python3 phone.py keys sleep=2.4 tap=466,2028' 15
  for i in $(seq 1 12); do line | grep -qE 'ff1[08]' && { echo "ptp ok"; return 0; }; sleep 0.6; done
  echo "ptp: no change: $(line)"; return 1
}

fetch() { powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$(cygpath -w "$D")\\fetch.ps1" -Last "${1:-1}" | tr -d '\r'; }

act() {        # act "<keys and taps>" <N screenshots to pull>
  to_linux && wsl_run "timeout 40 python3 phone.py keys $1" 45
  "$U" detach --busid 1-2; sleep 1.2
  to_linux >/dev/null && to_ptp && fetch "$2"
  (to_linux >/dev/null 2>&1 &)
  python view.py "$2"
}

grab() {       # pull N new screenshots, retrying the USB-mode popup if needed
  local k
  for k in 1 2 3; do
    "$U" detach --busid 1-2 >/dev/null 2>&1; sleep 1.3
    to_linux >/dev/null && to_ptp && break
  done
  fetch "$1"
  (to_linux >/dev/null 2>&1 &)
  python view.py "$1"
}

photo_mode() { # leave the phone in Windows in photo-transfer mode
  local k
  for k in 1 2 3; do
    "$U" detach --busid 1-2 >/dev/null 2>&1; sleep 1.3
    to_linux >/dev/null && to_ptp && return 0
  done
  return 1
}
