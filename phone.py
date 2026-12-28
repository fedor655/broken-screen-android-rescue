#!/usr/bin/env python3
"""Телефон без экрана: клавиатура и касания по USB (AOA HID) + чтение файлов по MTP.
Запускать в WSL от root. Для HID отладка по USB не нужна; MTP отвечает после разблокировки.
Пароль вводит человек в команде unlock: он не печатается, не сохраняется и не пишется в журнал.

Восстановлено из переписки (функционально идентично удалённому оригиналу)."""
import ctypes as C
import fcntl
import getpass
import os
import struct
import sys
import time

VID = 0x2717          # Xiaomi
W, H = 1080, 2400     # экран Redmi Note 10S

lib = C.CDLL('libusb-1.0.so.0')


class DevDesc(C.Structure):
    _fields_ = [('bLength', C.c_uint8), ('bDescriptorType', C.c_uint8), ('bcdUSB', C.c_uint16),
                ('bDeviceClass', C.c_uint8), ('bDeviceSubClass', C.c_uint8), ('bDeviceProtocol', C.c_uint8),
                ('bMaxPacketSize0', C.c_uint8), ('idVendor', C.c_uint16), ('idProduct', C.c_uint16),
                ('bcdDevice', C.c_uint16), ('iManufacturer', C.c_uint8), ('iProduct', C.c_uint8),
                ('iSerialNumber', C.c_uint8), ('bNumConfigurations', C.c_uint8)]


lib.libusb_init.argtypes = [C.c_void_p]
lib.libusb_get_device_list.argtypes = [C.c_void_p, C.POINTER(C.POINTER(C.c_void_p))]
lib.libusb_get_device_list.restype = C.c_ssize_t
lib.libusb_get_device_descriptor.argtypes = [C.c_void_p, C.POINTER(DevDesc)]
lib.libusb_open.argtypes = [C.c_void_p, C.POINTER(C.c_void_p)]
lib.libusb_close.argtypes = [C.c_void_p]
lib.libusb_control_transfer.argtypes = [C.c_void_p, C.c_uint8, C.c_uint8, C.c_uint16, C.c_uint16,
                                        C.c_void_p, C.c_uint16, C.c_uint]
lib.libusb_bulk_transfer.argtypes = [C.c_void_p, C.c_ubyte, C.c_void_p, C.c_int, C.POINTER(C.c_int), C.c_uint]
lib.libusb_claim_interface.argtypes = [C.c_void_p, C.c_int]
lib.libusb_release_interface.argtypes = [C.c_void_p, C.c_int]
lib.libusb_clear_halt.argtypes = [C.c_void_p, C.c_ubyte]
lib.libusb_error_name.argtypes = [C.c_int]
lib.libusb_error_name.restype = C.c_char_p


class UsbError(Exception):
    def __init__(self, rc, what):
        self.rc = rc
        super().__init__(f'{what}: {lib.libusb_error_name(rc).decode()}')


# ---------- описания виртуальных устройств ввода ----------
KBD, CONS, SYSC, PEN = 1, 2, 3, 4
DESC = {
    KBD: bytes.fromhex(
        '05010906a101050719e029e71500250175019508810275089501810105081901'
        '2905750195059102750395019101050719002965150025657508950681 00c0'.replace(' ', '')),
    CONS: bytes.fromhex('050c0901a101150026ff0319002aff03751095018100c0'),
    SYSC: bytes.fromhex('05010980a1011981298315002501750195038102750595018101c0'),
    PEN: bytes.fromhex('050d0902a1010920a100094209321500250175019502810295068103'
                       '05010930093116000026ff7f751095028102c0c0'),
}
EMPTY = {KBD: bytes(8), CONS: bytes(2), SYSC: bytes(1), PEN: bytes(5)}

KEYS = {'ENTER': 0x28, 'ESC': 0x29, 'BKSP': 0x2a, 'TAB': 0x2b, 'SPACE': 0x2c, 'PRTSC': 0x46, 'INS': 0x49,
        'HOME_KEY': 0x4a, 'PGUP': 0x4b, 'DEL': 0x4c, 'END': 0x4d, 'PGDN': 0x4e,
        'RIGHT': 0x4f, 'LEFT': 0x50, 'DOWN': 0x51, 'UP': 0x52, 'MENU': 0x65, 'NONE': 0}
KEYS.update({chr(ord('A') + i): 4 + i for i in range(26)})
KEYS.update({str(i): 0x1d + i for i in range(1, 10)})
KEYS['0'] = 0x27
KEYS.update({f'F{i}': 0x39 + i for i in range(1, 13)})
MODS = {'CTRL': 1, 'SHIFT': 2, 'ALT': 4, 'META': 8}
CONSUMER = {'RECENTS': 0x1a2, 'HOME': 0x223, 'BACK': 0x224, 'VOLUP': 0xe9, 'VOLDOWN': 0xea,
            'MUTE': 0xe2, 'SEARCH': 0x221}
SYSTEM = {'POWER': 1, 'SLEEP': 2, 'WAKE': 4}

CHARS = {c: (0, 4 + i) for i, c in enumerate('abcdefghijklmnopqrstuvwxyz')}
CHARS.update({c: (2, 4 + i) for i, c in enumerate('ABCDEFGHIJKLMNOPQRSTUVWXYZ')})
CHARS.update({c: (0, 0x1e + i) for i, c in enumerate('1234567890')})
CHARS.update({c: (2, 0x1e + i) for i, c in enumerate('!@#$%^&*()')})
for i, (a, b) in enumerate([('-', '_'), ('=', '+'), ('[', '{'), (']', '}'), ('\\', '|'), (None, None),
                            (';', ':'), ("'", '"'), ('`', '~'), (',', '<'), ('.', '>'), ('/', '?')]):
    if a:
        CHARS[a], CHARS[b] = (0, 0x2d + i), (2, 0x2d + i)
CHARS[' '] = (0, 0x2c)


def input_lock():
    """Чтобы «держать экран» и набор клавиш не перебивали друг друга."""
    f = open('/run/phone_input.lock', 'w')
    fcntl.flock(f, fcntl.LOCK_EX)
    return f


class Phone:
    def __init__(self):
        self.h = None
        self.pid = None
        self.mtp = None
        self.tid = 0
        lib.libusb_init(None)
        lst = C.POINTER(C.c_void_p)()
        n = lib.libusb_get_device_list(None, C.byref(lst))
        for i in range(max(n, 0)):
            d = DevDesc()
            if lib.libusb_get_device_descriptor(lst[i], C.byref(d)) == 0 and d.idVendor == VID:
                h = C.c_void_p()
                rc = lib.libusb_open(lst[i], C.byref(h))
                if rc:
                    raise UsbError(rc, 'не открыть телефон')
                self.h, self.pid = h, d.idProduct
                return
        raise SystemExit('Телефон в Linux не виден (Xiaomi, 2717).')

    # ---- управляющие запросы ----
    def ctrl(self, rtype, req, value, index, data=b'', size=0, timeout=1500):
        length = size or len(data)
        buf = (C.c_ubyte * max(1, length))()
        if data:
            C.memmove(buf, data, len(data))
        rc = lib.libusb_control_transfer(self.h, rtype, req, value, index, buf, length, timeout)
        if rc < 0:
            raise UsbError(rc, f'запрос {req}')
        return bytes(buf[:rc])

    def aoa_version(self):
        return struct.unpack('<H', self.ctrl(0xC0, 51, 0, 0, size=2))[0]

    def interfaces(self):
        raw = self.ctrl(0x80, 6, 0x0200, 0, size=1024)
        out, cur, i = [], None, 0
        while i + 1 < len(raw) and raw[i]:
            if raw[i + 1] == 4:
                cur = {'num': raw[i + 2], 'cls': tuple(raw[i + 5:i + 8]), 'eps': []}
                out.append(cur)
            elif raw[i + 1] == 5 and cur is not None:
                cur['eps'].append((raw[i + 2], raw[i + 3] & 3))
            i += raw[i]
        return out

    # ---- HID ----
    def register(self, force=False):
        with open('/run/phone_hid.lock', 'w') as lock:      # чтобы два процесса не создавали устройства разом
            fcntl.flock(lock, fcntl.LOCK_EX)
            return self._register(force)

    def _register(self, force):
        fresh = False
        for hid, desc in DESC.items():
            if not force:
                try:
                    self.ctrl(0x40, 57, hid, 0, EMPTY[hid])
                    continue
                except UsbError:
                    pass
            try:
                self.ctrl(0x40, 55, hid, 0)
            except UsbError:
                pass
            self.ctrl(0x40, 54, hid, len(desc))
            self.ctrl(0x40, 56, hid, 0, desc)
            fresh = True
        if fresh:
            time.sleep(1.2)      # Android замечает новое устройство не сразу
        return fresh

    def send(self, hid, report):
        self.ctrl(0x40, 57, hid, 0, report)

    def key(self, code, mods=0, hold=0.05):
        self.send(KBD, bytes([mods, 0, code, 0, 0, 0, 0, 0]))
        time.sleep(hold)
        self.send(KBD, bytes(8))
        time.sleep(0.06)

    def consumer(self, code, hold=0.06):
        self.send(CONS, struct.pack('<H', code))
        time.sleep(hold)
        self.send(CONS, bytes(2))
        time.sleep(0.06)

    def system(self, bit, hold=0.08):
        self.send(SYSC, bytes([bit]))
        time.sleep(hold)
        self.send(SYSC, bytes(1))
        time.sleep(0.06)

    def pen(self, state, x, y):
        self.send(PEN, struct.pack('<BHH', state, min(32767, max(0, int(x * 32767 / W))),
                                   min(32767, max(0, int(y * 32767 / H)))))

    def tap(self, x, y, hold=0.07):
        self.pen(2, x, y)
        time.sleep(0.02)
        self.pen(3, x, y)
        time.sleep(hold)
        self.pen(2, x, y)
        self.pen(0, x, y)

    def swipe(self, x1, y1, x2, y2, ms=300):
        steps = max(8, ms // 12)
        self.pen(2, x1, y1)
        self.pen(3, x1, y1)
        for s in range(1, steps + 1):
            self.pen(3, x1 + (x2 - x1) * s / steps, y1 + (y2 - y1) * s / steps)
            time.sleep(ms / 1000 / steps)
        self.pen(2, x2, y2)
        self.pen(0, x2, y2)

    # ---- MTP ----
    def mtp_claim(self):
        if self.mtp:
            return
        for itf in self.interfaces():
            bulk = [e for e, t in itf['eps'] if t == 2]
            if itf['cls'][0] in (6, 255) and len(bulk) == 2 and itf['cls'] != (255, 66, 1):
                rc = lib.libusb_claim_interface(self.h, itf['num'])
                if rc:
                    raise UsbError(rc, 'MTP занят')
                self.mtp = {'num': itf['num'], 'in': next(e for e in bulk if e & 0x80),
                            'out': next(e for e in bulk if not e & 0x80)}
                return
        raise SystemExit('MTP у телефона сейчас нет.')

    def bulk(self, ep, data=None, size=0, timeout=3000):
        buf = (C.c_ubyte * (len(data) if data is not None else size))()
        if data is not None:
            C.memmove(buf, data, len(data))
        got = C.c_int(0)
        rc = lib.libusb_bulk_transfer(self.h, ep, buf, len(buf), C.byref(got), timeout)
        if rc and not (rc == -7 and got.value and data is None):     # -7: время вышло, но часть данных пришла
            raise UsbError(rc, 'передача по USB')
        return bytes(buf)[:got.value] if data is None else got.value

    def mtp_drain(self):
        """Выбрасывает запоздавшие ответы на старые запросы."""
        n = 0
        while n < 200:
            try:
                self.bulk(self.mtp['in'], size=1 << 16, timeout=250)
                n += 1
            except UsbError:
                break
        return n

    def mtp_cmd(self, code, *params, timeout=3000, sink=None):
        if not self.mtp:
            self.mtp_claim()
            self.mtp_drain()
            self.tid = int(time.time() * 10) & 0x3FFFFFFF     # свои номера, чтобы не спутать с чужими ответами
        self.tid += 1
        tid = 0 if code == 0x1002 else self.tid
        pkt = struct.pack('<IHHI', 12 + 4 * len(params), 1, code, tid) + struct.pack(f'<{len(params)}I', *params)
        self.bulk(self.mtp['out'], pkt, timeout=timeout)
        data = b''
        while True:
            first = self.bulk(self.mtp['in'], size=1 << 16, timeout=timeout)
            if len(first) < 12:
                continue
            length, typ, rcode, rtid = struct.unpack_from('<IHHI', first)
            mine = rtid == tid and (typ == 3 or rcode == code)
            if typ == 2:
                out = sink if (sink and mine) else None
                chunks, have = [], len(first) - 12
                (out.write if out else chunks.append)(first[12:])
                while have < length - 12:
                    part = self.bulk(self.mtp['in'], size=1 << 20, timeout=20000)
                    have += len(part)
                    (out.write if out else chunks.append)(part)
                if mine:
                    data = b''.join(chunks)
                timeout = max(timeout, 20000) if mine else timeout
            elif typ == 3 and mine:
                return rcode, data

    def mtp_alive(self, timeout=1500):
        """Отвечает ли служба файлов. До первой разблокировки после включения она молчит."""
        try:
            rc, data = self.mtp_cmd(0x1001, timeout=timeout)
            return rc == 0x2001
        except UsbError:
            return False

    def mtp_open(self):
        rc, _ = self.mtp_cmd(0x1002, 1)
        if rc not in (0x2001, 0x201E):
            raise SystemExit(f'MTP: сеанс не открылся (0x{rc:04x})')

    def storages(self):
        rc, data = self.mtp_cmd(0x1004)
        n = struct.unpack_from('<I', data)[0] if len(data) >= 4 else 0
        return list(struct.unpack_from(f'<{n}I', data, 4)) if n else []


def u16str(data, off):
    n = data[off]
    return data[off + 1:off + 1 + 2 * n].decode('utf-16le', 'replace').rstrip('\0'), off + 1 + 2 * n


def objinfo(p, handle):
    rc, d = p.mtp_cmd(0x1008, handle)
    if rc != 0x2001:
        return None
    name, off = u16str(d, 52)
    _, off = u16str(d, off)
    mod, _ = u16str(d, off)
    return {'h': handle, 'name': name, 'dir': struct.unpack_from('<H', d, 4)[0] == 0x3001,
            'size': struct.unpack_from('<I', d, 8)[0], 'mod': mod}


def handles(p, storage, parent):
    rc, d = p.mtp_cmd(0x1007, storage, 0, parent, timeout=20000)
    n = struct.unpack_from('<I', d)[0] if rc == 0x2001 and len(d) >= 4 else 0
    return list(struct.unpack_from(f'<{n}I', d, 4)) if n else []


def ls(p, storage, parent=0xFFFFFFFF):
    rc, d = p.mtp_cmd(0x1007, storage, 0, parent, timeout=15000)
    n = struct.unpack_from('<I', d)[0] if len(d) >= 4 else 0
    return [o for o in (objinfo(p, h) for h in struct.unpack_from(f'<{n}I', d, 4)) if o] if n else []


def find_dir(p, storage, path):
    parent = 0xFFFFFFFF
    for part in path.strip('/').split('/'):
        parent = next((o['h'] for o in ls(p, storage, parent)
                       if o['dir'] and o['name'].lower() == part.lower()), None)
        if parent is None:
            return None
    return parent


def open_storage(p):
    p.mtp_open()
    st = p.storages()
    if not st:
        raise SystemExit('Память телефона пока закрыта.')
    return st[0]


def shot(p, out):
    """Снимок экрана клавишей PrintScreen и копия файла на компьютер."""
    s = open_storage(p)
    paths = ('DCIM/Screenshots', 'Pictures/Screenshots')
    before = {}
    for path in paths:
        d = find_dir(p, s, path)
        if d:
            before[path] = (d, set(handles(p, s, d)))
    p.register()
    p.key(KEYS['PRTSC'])
    for _ in range(24):
        time.sleep(0.4)
        for path in paths:
            if path not in before:
                d = find_dir(p, s, path)
                if not d:
                    continue
                before[path] = (d, set())
            d, old = before[path]
            new = [h for h in handles(p, s, d) if h not in old]
            if new:
                time.sleep(0.9)
                info = objinfo(p, new[-1])
                with open(out, 'wb') as f:
                    p.mtp_cmd(0x1009, new[-1], timeout=20000, sink=f)
                print(f"снимок {info['name']}, {os.path.getsize(out)} байт")
                return
    raise SystemExit('Снимок экрана на телефоне не появился.')


def _do_keys(p, words):
    for w in words:
        parts = w.upper().split('+')
        if w.startswith('sleep='):
            time.sleep(float(w[6:]))
        elif w == 'CHORD':                       # громкость вниз + питание = снимок экрана
            p.send(CONS, struct.pack('<H', CONSUMER['VOLDOWN']))
            time.sleep(0.03)
            p.send(SYSC, bytes([SYSTEM['POWER']]))
            time.sleep(1.0)
            p.send(SYSC, bytes(1))
            p.send(CONS, bytes(2))
        elif w.startswith('tap='):
            p.tap(*map(float, w[4:].split(',')))
            time.sleep(0.3)
        elif w.startswith('swipe='):
            v = list(map(float, w[6:].split(',')))
            p.swipe(*v[:4], ms=int(v[4]) if len(v) > 4 else 300)
            time.sleep(0.4)
        elif parts[0] in CONSUMER and len(parts) == 1:
            p.consumer(CONSUMER[parts[0]])
        elif parts[0] in SYSTEM and len(parts) == 1:
            p.system(SYSTEM[parts[0]])
        else:
            p.key(KEYS[parts[-1]] if parts[-1] not in MODS else 0, sum(MODS[m] for m in parts if m in MODS))
            time.sleep(0.12)


def do_keys(p, words):
    with input_lock():
        _do_keys(p, words)


def probe(p):
    print(f'телефон: 2717:{p.pid:04x}, AOA версии {p.aoa_version()} (клавиатура по USB нужна версия 2)')
    for i in p.interfaces():
        print(f"  интерфейс {i['num']}: класс {i['cls']}, точки {[hex(e) for e, _ in i['eps']]}")
    alive = p.mtp_alive()
    print('служба файлов MTP:', 'отвечает' if alive else 'молчит (похоже, не разблокирован после включения)')
    if alive:
        p.mtp_open()
        print('хранилища:', [hex(s) for s in p.storages()] or 'не показаны (режим «только зарядка» или блокировка)')


RESULT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'unlock_result.txt')


def wait_alive(p, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if p.mtp_alive(1200):
            return True
        print('.', end='', flush=True)
        time.sleep(1)
    return False


def unlock(p):
    def done(state, text):
        with open(RESULT, 'w', encoding='utf-8') as f:
            f.write(state)               # только итог, без пароля
        print('\n' + text)

    print('\nRedmi Note 10S: ввод пароля без экрана')
    print('Пароль не показывается, не сохраняется и Claude его не видит.\n')
    if p.mtp_alive():
        return done('ALREADY', 'Телефон уже разблокировали после включения. Вернитесь в чат.')
    pw = getpass.getpass('Введите пароль телефона и нажмите Enter: ')
    if not pw:
        return done('CANCEL', 'Пусто, ничего не отправлено.')
    if any(c not in CHARS for c in pw):
        return done('CHARS', 'В пароле есть буквы не из английской раскладки. Ничего не отправлено, напишите об этом в чат.')
    p.register()

    def way_space():
        p.key(KEYS['SPACE'])
        time.sleep(1.0)
        p.swipe(60, 1900, 60, 500, 280)

    def way_swipe():
        p.swipe(540, 1900, 540, 500, 280)

    for n, way in enumerate((way_space, way_swipe), 1):      # не больше двух попыток: блокировка идёт после пяти
        print(f'Попытка {n}: бужу телефон и набираю пароль', end='', flush=True)
        p.system(SYSTEM['SLEEP'])
        time.sleep(1.5)
        p.system(SYSTEM['WAKE'])
        time.sleep(1.5)
        way()
        time.sleep(1.2)
        for c in pw:
            mods, code = CHARS[c]
            p.key(code, mods)
        time.sleep(0.8)
        p.key(KEYS['ENTER'])
        if wait_alive(p, 40):
            pw = None
            return done('OK', 'ГОТОВО: телефон разблокирован. Вернитесь в чат, дальше я сам.')
        print()
    pw = None
    done('FAIL', 'Подтверждения нет. Больше не вводите пароль, вернитесь в чат: сначала разберёмся, что помешало.')


def keepalive():
    """Не даёт экрану погаснуть: раз в 7 секунд нажимает Ctrl. После переподключения начинает заново."""
    try:
        p = Phone()
        p.register()
        print(time.strftime('%H:%M:%S'), f'держу экран включённым, режим {p.pid:04x}', flush=True)
        while True:
            with input_lock():
                p.key(0, MODS['CTRL'], 0.03)
            time.sleep(7)
    except (UsbError, SystemExit) as e:
        print(time.strftime('%H:%M:%S'), 'нет связи:', e, flush=True)
        time.sleep(1)
        os.execv(sys.executable, [sys.executable] + sys.argv)


def main():
    cmd, args = (sys.argv[1] if len(sys.argv) > 1 else 'probe'), sys.argv[2:]
    if cmd == 'keepalive':
        keepalive()
    p = Phone()
    if cmd == 'probe':
        probe(p)
    elif cmd == 'register':
        print('устройства ввода:', 'созданы' if p.register('force' in args) else 'уже есть')
    elif cmd == 'battery':
        p.mtp_open()
        rc, d = p.mtp_cmd(0x1015, 0x5001)
        print('заряд:', f'{d[0]} %' if rc == 0x2001 and d else f'не сообщает (0x{rc:04x})')
    elif cmd == 'shot':
        shot(p, args[0])
    elif cmd == 'ls':
        s = open_storage(p)
        d = find_dir(p, s, args[0]) if args else 0xFFFFFFFF
        for o in ls(p, s, d) if d else []:
            print(('[папка] ' if o['dir'] else f"{o['size']:>11} ") + o['name'], o['mod'])
    elif cmd == 'unlock':
        unlock(p)
    elif cmd == 'keys':
        p.register()
        do_keys(p, args)
        print('ok')
    elif cmd == 'tap':
        p.register()
        p.tap(float(args[0]), float(args[1]))
        print('ok')
    elif cmd == 'swipe':
        p.register()
        p.swipe(*map(float, args[:4]), ms=int(args[4]) if len(args) > 4 else 300)
        print('ok')
    else:
        raise SystemExit('неизвестная команда')


if __name__ == '__main__':
    try:
        main()
    except UsbError as e:
        raise SystemExit(f'Ошибка USB: {e}')
