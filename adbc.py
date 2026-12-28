#!/usr/bin/env python3
"""Маленький клиент adb поверх libusb: рядом работает виртуальная клавиатура, системный adb не нужен.
Ключ свой, временный (в WSL, /root/.redmi_adb); личный ключ adb пользователя не читается.

Восстановлено из переписки (функционально идентично удалённому оригиналу)."""
import base64, os, struct, subprocess, sys, time
import phone as ph
from phone import Phone, UsbError, do_keys

CNXN, AUTH, OPEN, OKAY, WRTE, CLSE = 0x4e584e43, 0x48545541, 0x4e45504f, 0x59414b4f, 0x45545257, 0x45534c43
KDIR = '/root/.redmi_adb'
KEY = KDIR + '/key.pem'
ACCEPT = ['tap=756,2214']           # «ОК» в окне «Разрешить отладку?», если ключ ещё не запомнен


def ensure_key():
    if not os.path.exists(KEY):
        os.makedirs(KDIR, mode=0o700, exist_ok=True)
        subprocess.run(['openssl', 'genrsa', '-out', KEY, '2048'], check=True, capture_output=True)
        os.chmod(KEY, 0o600)
    out = subprocess.run(['openssl', 'rsa', '-in', KEY, '-noout', '-modulus'], check=True, capture_output=True).stdout
    n = int(out.decode().strip().split('=')[1], 16)
    r32 = 1 << 32
    n0inv = r32 - pow(n % r32, -1, r32)
    rr = pow(1 << 2048, 2, n)
    blob = struct.pack('<II', 64, n0inv) + n.to_bytes(256, 'little') + rr.to_bytes(256, 'little') + struct.pack('<I', 65537)
    return base64.b64encode(blob) + b' redmi-rescue@wsl'


def sign(token):
    r = subprocess.run(['openssl', 'pkeyutl', '-sign', '-inkey', KEY, '-pkeyopt', 'digest:sha1',
                        '-pkeyopt', 'rsa_padding_mode:pkcs1'], input=token, capture_output=True, check=True)
    return r.stdout


class Adb:
    def __init__(self):
        self.pub = ensure_key()
        self.p = Phone()
        itf = next((i for i in self.p.interfaces() if i['cls'] == (255, 66, 1)), None)
        if not itf:
            raise SystemExit(f'adb у телефона нет, режим {self.p.pid:04x}')
        self.ein = next(e for e, _ in itf['eps'] if e & 0x80)
        self.eout = next(e for e, _ in itf['eps'] if not e & 0x80)
        rc = ph.lib.libusb_claim_interface(self.p.h, itf['num'])
        if rc:
            raise UsbError(rc, 'adb занят')
        self.buf = b''
        self.lid = 0

    def send(self, cmd, a0, a1, data=b''):
        self.p.bulk(self.eout, struct.pack('<6I', cmd, a0, a1, len(data), sum(data) & 0xffffffff, cmd ^ 0xffffffff))
        if data:
            self.p.bulk(self.eout, data, timeout=8000)
            if len(data) % 512 == 0:
                self.p.bulk(self.eout, b'')

    def recv(self, timeout=5000):
        while True:
            while len(self.buf) < 24:
                self.buf += self.p.bulk(self.ein, size=512, timeout=timeout)
            cmd, a0, a1, n, _, magic = struct.unpack('<6I', self.buf[:24])
            if cmd ^ 0xffffffff != magic:          # остаток чужого сообщения
                self.buf = b''
                continue
            parts, have = [self.buf[24:]], len(self.buf) - 24
            while have < n:                        # тело читаем ровно по объявленной длине
                part = self.p.bulk(self.ein, size=min(n - have, 1 << 14), timeout=timeout)
                parts.append(part)
                have += len(part)
            data = b''.join(parts)
            data, self.buf = data[:n], data[n:]
            return cmd, a0, a1, data

    def connect(self, answers=(), pubkey=None, each=4.0):
        """answers: наборы клавиш и касаний, которыми по очереди отвечаем на вопрос телефона."""
        try:
            while True:
                self.p.bulk(self.ein, size=1 << 14, timeout=150)
        except UsbError:
            pass
        self.send(CNXN, 0x01000001, 1 << 20, b'host::\0')
        signed = asked = False
        answers = list(answers)
        end = time.time() + 6
        while True:
            try:
                cmd, a0, a1, data = self.recv(700)
            except UsbError:
                if time.time() < end:
                    continue
                if asked and answers:
                    a = answers.pop(0)
                    print('отвечаю:', a, flush=True)
                    do_keys(self.p, a.split())
                    end = time.time() + each
                    continue
                return None
            if cmd == CNXN:
                self.maxdata = min(a1, 1 << 20)
                return data.split(b';')[0].decode('ascii', 'replace')
            if cmd == AUTH and a0 == 1:
                if not signed and pubkey is None:
                    self.send(AUTH, 2, 0, sign(data))
                    signed = True
                elif not asked:
                    self.send(AUTH, 3, 0, (pubkey or self.pub) + b'\0')
                    asked = True
                    end = time.time() + 2.2

    def stream(self, service, sink, idle=30000):
        self.lid += 1
        lid = self.lid
        self.send(OPEN, lid, 0, service.encode() + b'\0')
        rid = None
        while True:
            cmd, a0, a1, data = self.recv(idle)
            if a1 != lid:
                if cmd == WRTE:
                    self.send(CLSE, a1, a0)
                continue
            if cmd == OKAY:
                rid = a0
            elif cmd == WRTE:
                rid = a0
                sink.write(data)
                self.send(OKAY, lid, rid)
            elif cmd == CLSE:
                self.send(CLSE, lid, a0)
                return

    def run(self, command):
        import io
        b = io.BytesIO()
        self.stream('exec:' + command, b)
        return b.getvalue()


def main():
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == 'pair':                       # pair <файл открытого ключа или -> <ответ> <ответ> ...
        pub = None if args[0] == '-' else open(args[0], 'rb').read().strip()
        a = Adb()
        a.p.register()
        time.sleep(2)
        do_keys(a.p, ['BACK', 'sleep=0.4', 'HOME'])
        time.sleep(0.8)
        who = a.connect(args[1:], pub)
        print('РАЗРЕШЕНО:' if who else 'НЕ РАЗРЕШЕНО', who or '')
        if who:
            print(a.run('getprop ro.product.model; getprop ro.build.version.release; '
                        'dumpsys power | grep -E "mWakefulness=|mStayOn="').decode('utf-8', 'replace'))
        sys.exit(0 if who else 4)
    a = Adb()
    if not a.connect(ACCEPT):
        raise SystemExit('телефон не разрешил adb')
    if cmd == 'sh':
        sys.stdout.buffer.write(a.run(' '.join(args)))
    elif cmd == 'out':                      # out <файл> <команда>
        with open(args[0], 'wb') as f:
            a.stream('exec:' + ' '.join(args[1:]), f)
        print(os.path.getsize(args[0]), 'байт')


if __name__ == '__main__':
    try:
        main()
    except UsbError as e:
        raise SystemExit(f'Ошибка USB: {e}')
