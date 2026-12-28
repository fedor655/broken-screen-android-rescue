#!/usr/bin/env python3
"""Draw an Android lock pattern with the virtual USB pen, on a MIUI App-Lock screen.

You must pass the pattern yourself as a digit sequence over the 3x3 grid
numbered like a phone keypad:

    1 2 3
    4 5 6
    7 8 9

Example (an 'L' shape):  python3 notes_pattern.py 14789

This only replays a pattern the device owner already knows; it does not guess.
Lock screens limit the number of attempts, so only enter a verified sequence.
Tuned for MIUI App Lock on com.miui.notes at 1080x2400 — re-read the lockPattern
bounds from uiautomator and adjust for other devices/screens.
"""
import re, sys, time
import adbc
import phone as ph

if len(sys.argv) < 2 or not sys.argv[1].isdigit():
    raise SystemExit('usage: notes_pattern.py <sequence>   e.g. 14789')
SEQ = [int(c) for c in sys.argv[1]]
APP = sys.argv[2] if len(sys.argv) > 2 else 'com.miui.notes/.ui.NotesListActivity'

a = adbc.Adb()
assert a.connect(adbc.ACCEPT), 'debugging not authorized'
r = lambda c: a.run(c).decode('utf-8', 'replace')


def top():
    m = re.search(r'u\d+ (\S+)', r('dumpsys activity activities | grep -m1 topResumedActivity'))
    return m.group(1).rstrip('}') if m else ''


def dump():
    return r('uiautomator dump /data/local/tmp/ui.xml >/dev/null 2>&1; cat /data/local/tmp/ui.xml; rm -f /data/local/tmp/ui.xml')


def node_center(x, label):
    m = re.search(r'text="' + re.escape(label) + r'"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', x)
    if not m:
        return None
    b = list(map(int, m.groups()))
    return ((b[0]+b[2])//2, (b[1]+b[3])//2)


def grid_bounds(x):
    m = re.search(r'lockPattern"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', x)
    return tuple(map(int, m.groups())) if m else None


pkg = APP.split('/')[0]
if pkg not in top():
    r('input keyevent 3'); time.sleep(0.5)
    r(f'am start -n {APP}'); time.sleep(2.8)
t = top()
if 'applicationlock' not in t.lower() and 'ConfirmAccess' not in t and pkg in t:
    print('already unlocked'); sys.exit(0)
if 'applicationlock' not in t.lower() and 'ConfirmAccess' not in t:
    print('NOLOCK', t); sys.exit(4)

a.p.register()
x = dump()
if grid_bounds(x) is None:                       # switch from fingerprint prompt to the pattern grid
    btn = node_center(x, 'Use password') or node_center(x, 'Использовать пароль')
    if btn:
        ph.do_keys(a.p, [f'tap={btn[0]},{btn[1]}']); time.sleep(1.6)
        x = dump()
bx = grid_bounds(x)
if bx is None:
    print('pattern grid not found; texts:', re.findall(r'text="([^"]+)"', x)[:8]); sys.exit(5)

cx = [bx[0] + (bx[2]-bx[0]) * k / 6 for k in (1, 3, 5)]
cy = [bx[1] + (bx[3]-bx[1]) * k / 6 for k in (1, 3, 5)]
dot = lambda n: (cx[(n-1) % 3], cy[(n-1)//3])
pts = [dot(n) for n in SEQ]
print('drawing', SEQ, 'in', bx)

with ph.input_lock():
    def hold(x, y, sec):
        end = time.time() + sec
        while time.time() < end:
            a.p.pen(3, x, y); time.sleep(0.03)
    hold(*pts[0], 0.5)
    for (ax, ay), (bxp, byp) in zip(pts, pts[1:]):
        steps = max(14, int(((bxp-ax)**2 + (byp-ay)**2) ** 0.5 / 22))
        for st in range(1, steps + 1):
            a.p.pen(3, ax + (bxp-ax)*st/steps, ay + (byp-ay)*st/steps)
            time.sleep(0.03)
        hold(bxp, byp, 0.35)
    time.sleep(0.2)
    a.p.pen(0, *pts[-1])
time.sleep(2.2)

t = top()
if pkg in t and 'applicationlock' not in t.lower() and 'ConfirmAccess' not in t:
    print('OK: unlocked ->', t)
else:
    print('WRONG, screen:', t)
