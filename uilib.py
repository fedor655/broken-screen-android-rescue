"""Чтение экрана телефона через adb/uiautomator. Восстановлено из переписки."""
import adbc, re, time, html
a = adbc.Adb()
assert a.connect(adbc.ACCEPT), 'adb не разрешён'
r = lambda c: a.run(c).decode('utf-8', 'replace')


def top():
    t = r('dumpsys activity activities | grep -m1 -E "topResumedActivity"')
    m = re.search(r'u\d+ (\S+)', t)
    return m.group(1).rstrip('}') if m else t.strip()


def dump(show=True, keep=None):
    r('uiautomator dump /data/local/tmp/ui.xml >/dev/null 2>&1')
    x = r('cat /data/local/tmp/ui.xml 2>/dev/null; rm -f /data/local/tmp/ui.xml')
    if keep:
        open(keep, 'w', encoding='utf-8').write(x)
    out = []
    for m in re.finditer(r'<node [^>]*>', x):
        n = m.group(0)
        g = lambda k: html.unescape((re.search(r'\b' + k + r'="([^"]*)"', n) or [None, ''])[1])
        b = list(map(int, re.findall(r'\d+', g('bounds')))) or [0, 0, 0, 0]
        out.append({'cls': g('class').split('.')[-1], 'id': g('resource-id').split('/')[-1], 'text': g('text'),
                    'desc': g('content-desc'), 'pwd': g('password'), 'click': g('clickable') == 'true', 'b': b, 'pkg': g('package')})
    if show:
        for n in out:
            if n['text'] or n['desc'] or 'Pattern' in n['cls'] or 'EditText' in n['cls'] or 'Lock' in n['cls']:
                print(f"  {n['cls']:16} {n['id']:24} text={n['text'][:70]!r} desc={n['desc'][:50]!r} pwd={n['pwd']} {n['b']}")
        print('  nodes:', len(out))
    return out
