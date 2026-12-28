#!/usr/bin/env python3
"""Reliably copy photos/videos off an Android phone over ADB (read-only).

Each file is streamed straight to disk and verified by size; re-running skips
files that are already present with the correct size, so an interrupted copy
can simply be restarted.

Usage:
    python3 copy_adb.py [DEST]

DEST defaults to the PULL_DEST environment variable, or ./pulled.
Needs a working libusb ADB link (see adbc.py) with debugging authorized.
"""
import os, re, shlex, sys, time
import adbc
from phone import UsbError

DEST = sys.argv[1] if len(sys.argv) > 1 else os.environ.get('PULL_DEST', './pulled')
SRC = ['DCIM', 'Pictures', 'Movies', 'Download']
# skip caches / trash / hidden app dirs (adjust for your device)
SKIP = re.compile(r'(^|/)(\.thumbnails|\.globalTrash|\.deleteRecord|\.tmfs|\.android|\.miuigallery\d+)(/|$)')
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'copy_adb_log.txt')
t0 = time.time()
stat = {'ok': 0, 'have': 0, 'bad': 0, 'bytes': 0}


def say(t):
    line = time.strftime('%H:%M:%S ') + t
    print(line, flush=True)
    open(LOG, 'a', encoding='utf-8').write(line + '\n')


def status(where):
    mins = (time.time() - t0) / 60
    open(LOG + '.status', 'w', encoding='utf-8').write(
        f'copied {stat["ok"]}, already had {stat["have"]}, failed {stat["bad"]}, '
        f'{stat["bytes"]/1024**3:.2f} GB in {mins:.1f} min; now: {where}')


def connect():
    a = adbc.Adb()
    if not a.connect(adbc.ACCEPT):
        raise SystemExit('debugging not authorized')
    return a


def manifest(a):
    r = a.run('find ' + ' '.join('/sdcard/' + s for s in SRC) +
              " -type f -exec stat -c '%s|%n' {} + 2>/dev/null").decode('utf-8', 'replace')
    want = {}
    for ln in r.splitlines():
        if '|' in ln:
            size, path = ln.split('|', 1)
            rel = path.replace('/sdcard/', '', 1)
            if not SKIP.search('/' + rel):
                want[rel] = int(size)
    return want


def main():
    a = connect()
    want = manifest(a)
    say(f'on phone: {len(want)} files, {sum(want.values())/1024**3:.2f} GB -> {DEST}')
    os.makedirs(DEST, exist_ok=True)
    for rel, sz in sorted(want.items()):
        out = os.path.join(DEST, *rel.split('/'))
        if os.path.exists(out) and os.path.getsize(out) == sz:
            stat['have'] += 1; continue
        os.makedirs(os.path.dirname(out), exist_ok=True)
        tmp = out + '.part'
        for attempt in (1, 2):
            try:
                with open(tmp, 'wb') as f:
                    a.stream('exec:cat ' + shlex.quote('/sdcard/' + rel), f, idle=120000)
                break
            except UsbError as e:
                say(f'retry {rel}: {e}')
                try:
                    a2 = connect(); a.__dict__.update(a2.__dict__)
                except Exception as e2:
                    say(f'link lost: {e2}'); status('STOPPED: link lost'); return 5
        got = os.path.getsize(tmp) if os.path.exists(tmp) else -1
        if got == sz:
            os.replace(tmp, out); stat['ok'] += 1; stat['bytes'] += sz
        else:
            stat['bad'] += 1; say(f'size mismatch {rel}: {got} vs {sz}')
        if (stat['ok'] + stat['have']) % 25 == 0:
            status(rel)
    miss = [rel for rel in want if not os.path.exists(os.path.join(DEST, *rel.split('/')))]
    say(f'DONE: copied {stat["ok"]}, already had {stat["have"]}, failed {stat["bad"]}, '
        f'missing {len(miss)}; total on phone {len(want)}')
    status('DONE')
    if miss or stat['bad']:
        open(os.path.join(DEST, '_check.txt'), 'w', encoding='utf-8').write('\n'.join(miss))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as e:
        say(f'failed: {type(e).__name__}: {e}'); sys.exit(1)
