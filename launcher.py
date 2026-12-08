import base64, ctypes, os, re, shutil, subprocess, sys, tempfile, threading, time, zipfile
from datetime import datetime
from pathlib import Path
from PySide6.QtCore import Qt, QObject, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QFrame, QVBoxLayout, QHBoxLayout, QGridLayout,
                               QPushButton, QPlainTextEdit, QFileDialog, QLabel, QStackedWidget, QScrollArea,
                               QProgressBar, QDialog, QFormLayout, QComboBox, QDialogButtonBox, QInputDialog,
                               QMessageBox, QMenu, QToolButton)

BASE = Path(getattr(sys, '_MEIPASS', Path(__file__).parent))
ROOT = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'OpenAndroidEmulator'
SDK, AVD, LOGS = ROOT / 'sdk', ROOT / 'avd', ROOT / 'logs'
EMU = SDK / 'emulator' / 'emulator.exe'
ADB = SDK / 'platform-tools' / 'adb.exe'
AVDMGR = SDK / 'cmdline-tools' / 'latest' / 'bin' / 'avdmanager.bat'
IMAGE = 'system-images;android-35;google_apis_playstore;x86_64'
NOWIN = 0x08000000  # CREATE_NO_WINDOW
ENV = {**os.environ, 'ANDROID_SDK_ROOT': str(SDK), 'ANDROID_HOME': str(SDK), 'ANDROID_AVD_HOME': str(AVD)}

RES = {  # label -> (width, height, dpi)
    'Phone 1080x2400 - 420 dpi': (1080, 2400, 420),
    'Phone 720x1600 - 320 dpi (light)': (720, 1600, 320),
    'Tablet 1600x2560 - 320 dpi': (1600, 2560, 320),
    'Landscape 1920x1080 - 280 dpi': (1920, 1080, 280),
}
GPU = {'Host GPU (fast, recommended)': 'host', 'Software (slow, safest)': 'swiftshader_indirect'}

QSS = """
* { font-family: 'Segoe UI'; font-size: 13px; color: #E6EDF3; }
QMainWindow, QDialog, #page { background: #0F1419; }
#side { background: #131A22; border-right: 1px solid #222C38; }
#brand { font-size: 15px; font-weight: 600; padding: 4px 6px 14px 6px; }
#nav { text-align: left; padding: 10px 14px; border: none; border-radius: 8px; color: #8B98A8; background: transparent; }
#nav:hover { background: #1A232E; color: #E6EDF3; }
#nav:checked { background: #1F2B38; color: #2DD4A7; }
#h1 { font-size: 20px; font-weight: 600; }
#muted { color: #8B98A8; }
#card, #panel { background: #171F29; border: 1px solid #25303D; border-radius: 12px; }
#card[sel="true"] { border: 1px solid #2DD4A7; }
QPushButton { background: #1F2B38; border: 1px solid #2A3745; border-radius: 8px; padding: 7px 14px; }
QPushButton:hover { background: #26354A; }
QPushButton:disabled { color: #566271; background: #161E27; border-color: #202A35; }
QPushButton#primary { background: #2DD4A7; color: #07251C; border: none; font-weight: 600; }
QPushButton#primary:hover { background: #4BE0B7; }
QPushButton#danger { color: #F85149; }
QToolButton { background: #1F2B38; border: 1px solid #2A3745; border-radius: 8px; padding: 6px 10px; }
QToolButton::menu-indicator { image: none; }
QPlainTextEdit { background: #0B0F14; border: 1px solid #222C38; border-radius: 8px; font-family: Consolas; font-size: 12px; }
QComboBox { background: #1F2B38; border: 1px solid #2A3745; border-radius: 8px; padding: 6px 10px; }
QComboBox QAbstractItemView { background: #1F2B38; selection-background-color: #26354A; }
QProgressBar { background: #0F1419; border: none; border-radius: 3px; max-height: 6px; }
QProgressBar::chunk { background: #2DD4A7; border-radius: 3px; }
QScrollArea { border: none; background: transparent; }
QMenu { background: #1F2B38; border: 1px solid #2A3745; padding: 4px; }
QMenu::item { padding: 6px 18px; border-radius: 6px; }
QMenu::item:selected { background: #26354A; }
"""


class MEM(ctypes.Structure):
    _fields_ = [('l', ctypes.c_ulong), ('load', ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in 'tot avail tp ap tv av x'.split()]


def mem_mb():
    m = MEM()
    m.l = ctypes.sizeof(m)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.tot >> 20, m.avail >> 20


def free_gb():
    return shutil.disk_usage(ROOT.anchor or 'C:\\').free >> 30


def run(cmd, timeout=60, **kw):
    return subprocess.run([str(c) for c in cmd], capture_output=True, env=ENV, creationflags=NOWIN, timeout=timeout, **kw)


def adb(serial, *a, timeout=60):
    return run([ADB, '-s', serial, *a], timeout).stdout.decode(errors='replace').strip()


def instances():
    return sorted(p.stem for p in AVD.glob('*.ini'))


def webcams():
    """PC cameras the emulator can use: [(webcamN, 'HP HD Camera'), ...]"""
    try:
        out = run([EMU, '-webcam-list'], 20).stdout.decode(errors='replace')
    except Exception:
        return []
    return [(m.group(2), m.group(1)) for m in re.finditer(r"Camera '([^']+)' can be specified by label as '(webcam\d+)'", out)]


HELLO = r"""
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Security.Credentials.UI.UserConsentVerifier,Windows.Security.Credentials.UI,ContentType=WindowsRuntime]
$m=([System.WindowsRuntimeSystemExtensions].GetMethods()|Where-Object{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0]
$t=$m.MakeGenericMethod([Windows.Security.Credentials.UI.UserConsentVerificationResult]).Invoke($null,@([Windows.Security.Credentials.UI.UserConsentVerifier]::RequestVerificationAsync('Open Android Emulator: confirm with your fingerprint')))
$t.Wait(); [string]$t.Result
"""


def windows_hello():
    """Windows Hello prompt (uses the PC fingerprint reader). Returns 'Verified' or the failure reason."""
    enc = base64.b64encode(HELLO.encode('utf-16le')).decode()
    r = run(['powershell', '-NoProfile', '-NonInteractive', '-EncodedCommand', enc], 120)
    lines = r.stdout.decode(errors='replace').strip().splitlines()
    return lines[-1] if lines else 'NoResponse'


def cfg_path(n):
    return AVD / f'{n}.avd' / 'config.ini'


def read_cfg(n):
    d = {}
    try:
        for l in cfg_path(n).read_text(errors='replace').splitlines():
            if '=' in l:
                k, v = l.split('=', 1)
                d[k.strip()] = v.strip()
    except OSError:
        pass
    return d


def write_cfg(n, upd):
    p = cfg_path(n)
    out = [l for l in p.read_text(errors='replace').splitlines() if l.split('=')[0].strip() not in upd]
    p.write_text('\n'.join(out + [f'{k}={v}' for k, v in upd.items()]) + '\n')


def bg(fn, *a):
    threading.Thread(target=fn, args=a, daemon=True).start()


class Bus(QObject):
    log = Signal(str)
    state = Signal(object)   # {avd_name: (serial, booted)}
    refresh = Signal()


bus = Bus()
procs, ports = {}, {}


def poll_loop():
    names = {}
    while True:
        st = {}
        try:
            for l in run([ADB, 'devices'], 15).stdout.decode().splitlines()[1:]:
                m = re.match(r'(emulator-\d+)\s+device', l)
                if m:
                    s = m.group(1)
                    if s not in names:
                        names[s] = (adb(s, 'emu', 'avd', 'name').splitlines() or [''])[0].strip()
                    st[names[s]] = (s, adb(s, 'shell', 'getprop', 'sys.boot_completed') == '1')
        except Exception:
            pass
        bus.state.emit(st)
        time.sleep(3)


def start_instance(name, state):
    if name in procs and procs[name].poll() is None:
        return
    cfg = read_cfg(name)
    ram = int(cfg.get('hw.ramSize', '4096'))
    tot, avail = mem_mb()
    safe = min(ram, 8192, tot // 2, max(2048, avail - 1024))   # never starve Windows: qemu aborts when it can't get memory
    if safe != ram:   # this launch only: the saved setting stays as the user chose it
        bus.log.emit(f'[{name}] RAM {ram} MB -> {safe} MB for this start (only {avail} MB free)')
    if not cfg.get('oae.camera_set'):   # first start: use the PC webcam as the front camera if there is one
        cams = webcams()
        write_cfg(name, {'oae.camera_set': 1, **({'hw.camera.front': cams[0][0]} if cams else {})})
    used = {int(s.split('-')[1]) for s, _ in state.values()} | {p for n, p in ports.items() if n in procs and procs[n].poll() is None}
    port = 5554
    while port in used:
        port += 2
    ports[name] = port
    LOGS.mkdir(parents=True, exist_ok=True)
    mode = cfg.get('hw.gpu.mode', 'host')
    mode = 'host' if mode == 'auto' else mode

    def launch(m):
        f = open(LOGS / f'{name}.log', 'wb')
        return subprocess.Popen([str(EMU), '-avd', name, '-port', str(port), '-gpu', m, '-netdelay', 'none',
                                 '-netspeed', 'full', '-no-boot-anim', '-memory', str(safe)], env=ENV, stdout=f, stderr=f, creationflags=NOWIN)

    def go():
        bus.log.emit(f'[{name}] starting on port {port}, GPU {mode}')
        p = procs[name] = launch(mode)
        t = time.time()
        while time.time() - t < 30 and p.poll() is None:
            time.sleep(1)
        if p.poll() is not None and mode != 'swiftshader_indirect':
            bus.log.emit(f'[{name}] crashed on start ({mode}); retrying with software GPU')
            procs[name] = launch('swiftshader_indirect')
    bg(go)


class Card(QFrame):
    def __init__(self, win, name):
        super().__init__()
        self.win, self.name = win, name
        self.setObjectName('card')
        c = read_cfg(name)
        v = QHBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 14)
        left = QVBoxLayout()
        self.title = QLabel(name)
        self.title.setStyleSheet('font-size:15px;font-weight:600')
        sub = QLabel(f"{int(c.get('hw.ramSize', 0)) / 1024:g} GB RAM  -  {c.get('hw.cpu.ncore', '?')} cores  -  "
                     f"{c.get('hw.lcd.width', '?')}x{c.get('hw.lcd.height', '?')}")
        sub.setObjectName('muted')
        sub.setWordWrap(True)
        self.status = QLabel('Stopped')
        self.status.setObjectName('muted')
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.setTextVisible(False)
        self.bar.hide()
        for w in (self.title, sub, self.status, self.bar):
            left.addWidget(w)
        v.addLayout(left, 1)
        self.go = QPushButton('Start')
        self.go.setObjectName('primary')
        self.go.clicked.connect(self.toggle)
        st = QPushButton('Settings')
        st.clicked.connect(lambda: win.settings(name))
        more = QToolButton()
        more.setText('...')
        more.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(more)
        m.addAction('Clone', lambda: win.clone(name))
        m.addAction('Delete', lambda: win.delete(name))
        more.setMenu(m)
        for w in (self.go, st, more):
            v.addWidget(w)
        self.running = False

    def mousePressEvent(self, e):
        self.win.select(self.name)

    def toggle(self):
        self.win.select(self.name)
        (self.win.stop if self.running else self.win.start)(self.name)

    def refresh(self, s, selected):
        alive = self.name in procs and procs[self.name].poll() is None
        self.running = bool(s) or alive
        if s and s[1]:
            self.status.setText(f'Running  -  {s[0]}')
            self.status.setStyleSheet('color:#2DD4A7')
        elif s or alive:
            self.status.setText('Booting Android...')
            self.status.setStyleSheet('color:#E3B341')
        else:
            self.status.setText('Stopped')
            self.status.setStyleSheet('')
        self.bar.setVisible(self.running and not (s and s[1]))
        self.go.setText('Stop' if self.running else 'Start')
        self.go.setObjectName('danger' if self.running else 'primary')
        self.go.style().unpolish(self.go)
        self.go.style().polish(self.go)
        self.setProperty('sel', 'true' if selected else 'false')
        self.style().unpolish(self)
        self.style().polish(self)


class SettingsDlg(QDialog):
    def __init__(self, parent, name):
        super().__init__(parent)
        self.name = name
        self.setWindowTitle(f'Settings - {name}')
        c = read_cfg(name)
        f = QFormLayout(self)
        tot, avail = mem_mb()
        self.ram = QComboBox()
        for g in (2, 3, 4, 6, 8):
            self.ram.addItem(f'{g} GB', g * 1024)
        self.ram.setCurrentIndex(max(0, self.ram.findData(int(c.get('hw.ramSize', 4096))), 2 if self.ram.findData(int(c.get('hw.ramSize', 4096))) < 0 else 0))
        self.cpu = QComboBox()
        for n in range(2, max(2, (os.cpu_count() or 4)) + 1, 2):
            self.cpu.addItem(f'{n} cores', n)
        i = self.cpu.findData(int(c.get('hw.cpu.ncore', 4)))
        self.cpu.setCurrentIndex(max(0, i))
        self.res = QComboBox()
        for k, v in RES.items():
            self.res.addItem(k, v)
        cur = (int(c.get('hw.lcd.width', 0)), int(c.get('hw.lcd.height', 0)), int(c.get('hw.lcd.density', 0)))
        i = self.res.findData(cur)
        self.res.setCurrentIndex(max(0, i))
        self.gpu = QComboBox()
        for k, v in GPU.items():
            self.gpu.addItem(k, v)
        i = self.gpu.findData(c.get('hw.gpu.mode', 'host'))
        self.gpu.setCurrentIndex(max(0, i))
        cams = [('Emulated', 'emulated'), ('Off', 'none')] + [(f'{n} (PC camera)', k) for k, n in webcams()]
        self.cam = {}
        for key, label, dflt in (('hw.camera.front', 'Front camera', 'none'), ('hw.camera.back', 'Back camera', 'emulated')):
            cb = QComboBox()
            for t, v in cams:
                cb.addItem(t, v)
            cb.setCurrentIndex(max(0, cb.findData(c.get(key, dflt))))
            self.cam[key] = cb
        for label, w in (('Memory', self.ram), ('CPU', self.cpu), ('Screen', self.res), ('Graphics', self.gpu),
                         ('Front camera', self.cam['hw.camera.front']), ('Back camera', self.cam['hw.camera.back'])):
            f.addRow(label, w)
        hint = QLabel(f'This PC: {tot // 1024} GB RAM, {avail} MB free now. More than 4 GB on a 16 GB PC risks crashes.\nChanges apply on next start.')
        hint.setObjectName('muted')
        f.addRow(hint)
        b = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        b.accepted.connect(self.save)
        b.rejected.connect(self.reject)
        f.addRow(b)

    def save(self):
        w, h, d = self.res.currentData()
        write_cfg(self.name, {'hw.ramSize': self.ram.currentData(), 'hw.cpu.ncore': self.cpu.currentData(),
                              'hw.lcd.width': w, 'hw.lcd.height': h, 'hw.lcd.density': d,
                              'hw.gpu.mode': self.gpu.currentData(), 'oae.camera_set': 1,
                              **{k: cb.currentData() for k, cb in self.cam.items()}})
        self.accept()


class Win(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('Open Android Emulator')
        self.setWindowIcon(QIcon(str(BASE / 'icon.png')))
        self.setAcceptDrops(True)
        self.resize(1040, 660)
        self.state, self.sel, self.cards = {}, None, {}
        root = QWidget()
        self.setCentralWidget(root)
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        side = QFrame()
        side.setObjectName('side')
        side.setFixedWidth(190)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(12, 16, 12, 16)
        b = QLabel('Open Android\nEmulator')
        b.setObjectName('brand')
        sv.addWidget(b)
        self.stack = QStackedWidget()
        self.navs = []
        for i, t in enumerate(('Emulators', 'System health', 'Activity log')):
            n = QPushButton(t)
            n.setObjectName('nav')
            n.setCheckable(True)
            n.clicked.connect(lambda _, i=i: self.go(i))
            sv.addWidget(n)
            self.navs.append(n)
        sv.addStretch()
        v = QLabel('Android 15 - Google Play')
        v.setObjectName('muted')
        sv.addWidget(v)
        h.addWidget(side)
        h.addWidget(self.stack, 1)
        self.stack.addWidget(self.page_emus())
        self.stack.addWidget(self.page_health())
        self.log = QPlainTextEdit(readOnly=True)
        pg = QWidget()
        pg.setObjectName('page')
        QVBoxLayout(pg).addWidget(self.log)
        self.stack.addWidget(pg)
        bus.log.connect(self.log.appendPlainText)
        bus.state.connect(self.on_state)
        self.rebuild()
        self.go(0)
        t = QTimer(self)
        t.timeout.connect(self.health_tick)
        t.start(3000)
        self.health_tick()
        bg(poll_loop)

    # ---- pages
    def page_emus(self):
        pg = QWidget()
        pg.setObjectName('page')
        v = QVBoxLayout(pg)
        v.setContentsMargins(24, 22, 24, 22)
        top = QHBoxLayout()
        t = QLabel('Emulators')
        t.setObjectName('h1')
        top.addWidget(t)
        top.addStretch()
        add = QPushButton('+ New emulator')
        add.setObjectName('primary')
        add.clicked.connect(self.create)
        top.addWidget(add)
        v.addLayout(top)
        self.banner = QPushButton('Android SDK not installed - click to run first-time setup (about 2 GB download)')
        self.banner.setObjectName('primary')
        self.banner.clicked.connect(self.run_setup)
        v.addWidget(self.banner)
        body = QHBoxLayout()
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName('page')
        self.lv = QVBoxLayout(inner)
        self.lv.setAlignment(Qt.AlignTop)
        sc.setWidget(inner)
        body.addWidget(sc, 1)
        panel = QFrame()
        panel.setObjectName('panel')
        panel.setFixedWidth(230)
        pv = QVBoxLayout(panel)
        pv.setContentsMargins(14, 14, 14, 14)
        self.ptitle = QLabel('Controls')
        self.ptitle.setStyleSheet('font-weight:600')
        pv.addWidget(self.ptitle)
        g = QGridLayout()
        acts = [('Home', lambda: self.key(3)), ('Back', lambda: self.key(4)), ('Recents', lambda: self.key(187)),
                ('Vol +', lambda: self.key(24)), ('Vol -', lambda: self.key(25)), ('Rotate', self.rotate),
                ('Screenshot', self.shot), ('Install APK', self.pick), ('Send file', self.push),
                ('Fingerprint', self.finger)]
        self.ctl = []
        for i, (txt, fn) in enumerate(acts):
            btn = QPushButton(txt)
            btn.clicked.connect(fn)
            g.addWidget(btn, i // 2, i % 2)
            self.ctl.append(btn)
        pv.addLayout(g)
        hint = QLabel('Drop .apk / .apks / .xapk files anywhere in this window to install.')
        hint.setObjectName('muted')
        hint.setWordWrap(True)
        pv.addWidget(hint)
        pv.addStretch()
        body.addWidget(panel)
        v.addLayout(body, 1)
        return pg

    def page_health(self):
        pg = QWidget()
        pg.setObjectName('page')
        v = QVBoxLayout(pg)
        v.setContentsMargins(24, 22, 24, 22)
        t = QLabel('System health')
        t.setObjectName('h1')
        v.addWidget(t)
        self.hl = QLabel()
        self.hl.setStyleSheet('font-size:14px')
        v.addWidget(self.hl)
        for txt, fn in (('Check hardware acceleration', self.accel), ('Run setup / repair', self.run_setup),
                        ('Open logs folder', lambda: (LOGS.mkdir(parents=True, exist_ok=True), os.startfile(LOGS)))):
            b = QPushButton(txt)
            b.clicked.connect(fn)
            v.addWidget(b, 0, Qt.AlignLeft)
        v.addStretch()
        return pg

    def go(self, i):
        self.stack.setCurrentIndex(i)
        for k, n in enumerate(self.navs):
            n.setChecked(k == i)

    # ---- state
    def rebuild(self):
        while self.lv.count():
            w = self.lv.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.cards = {n: Card(self, n) for n in instances()}
        for c in self.cards.values():
            self.lv.addWidget(c)
        if self.sel not in self.cards:
            self.sel = next(iter(self.cards), None)
        self.banner.setVisible(not EMU.exists())
        self.on_state(self.state)

    def on_state(self, st):
        self.state = st
        for n, c in self.cards.items():
            c.refresh(st.get(n), n == self.sel)
        s = st.get(self.sel)
        self.ptitle.setText(f'Controls - {self.sel}' if self.sel else 'Controls')
        for b in self.ctl:
            b.setEnabled(bool(s and s[1]))

    def select(self, n):
        self.sel = n
        self.on_state(self.state)

    def health_tick(self):
        tot, avail = mem_mb()
        self.hl.setText(f'RAM: {avail} MB free of {tot} MB\nDisk: {free_gb()} GB free\n'
                        f'SDK: {"installed" if EMU.exists() else "missing - run setup"}\nRunning emulators: {len(self.state)}')

    # ---- actions
    def start(self, n):
        if not EMU.exists():
            return self.run_setup()
        start_instance(n, self.state)

    def stop(self, n):
        s = self.state.get(n)
        if s:
            bg(adb, s[0], 'emu', 'kill')
        elif n in procs:
            procs[n].terminate()

    def target(self):
        s = self.state.get(self.sel)
        if not (s and s[1]):
            bus.log.emit('Start and boot an emulator first.')
            return None
        return s[0]

    def key(self, code):
        if s := self.target():
            bg(adb, s, 'shell', 'input', 'keyevent', str(code))

    def rotate(self):
        if s := self.target():
            cur = adb(s, 'shell', 'settings', 'get', 'system', 'user_rotation')
            bg(adb, s, 'shell', 'settings put system accelerometer_rotation 0; settings put system user_rotation ' + ('0' if cur == '1' else '1'))

    def shot(self):
        s = self.target()
        if not s:
            return
        def job():
            d = Path.home() / 'Pictures' / 'OpenAndroidEmulator'
            d.mkdir(parents=True, exist_ok=True)
            f = d / f'shot_{datetime.now():%Y%m%d_%H%M%S}.png'
            f.write_bytes(run([ADB, '-s', s, 'exec-out', 'screencap', '-p'], 30).stdout)
            bus.log.emit(f'Screenshot saved: {f}')
        bg(job)

    def finger(self):
        """Windows Hello (PC fingerprint reader) gates the emulator's virtual fingerprint."""
        s = self.target()
        if not s:
            return
        def job():
            bus.log.emit('Windows Hello: touch your PC fingerprint reader...')
            r = windows_hello()
            if r == 'Verified':
                bus.log.emit('Fingerprint accepted: ' + (adb(s, 'emu', 'finger', 'touch', '1') or 'sent to emulator'))
            else:
                bus.log.emit(f'Windows Hello: {r} - nothing sent to the emulator')
        bg(job)

    def push(self):
        s = self.target()
        files, _ = QFileDialog.getOpenFileNames(self, 'Send to emulator Downloads') if s else ([], '')
        for f in files:
            bg(lambda f=f: bus.log.emit(adb(s, 'push', f, '/sdcard/Download/', timeout=600)))

    def pick(self):
        if self.target():
            files, _ = QFileDialog.getOpenFileNames(self, 'APK', '', 'Android (*.apk *.apks *.xapk *.apkm)')
            self.install(files)

    def install(self, files):
        s = self.target()
        if not (s and files):
            return
        def job():
            for f in map(Path, files):
                bus.log.emit(f'Installing {f.name} ...')
                if f.suffix.lower() == '.apk':
                    args = ['install', '-r', str(f)]
                elif f.suffix.lower() in ('.apks', '.xapk', '.apkm'):
                    d = tempfile.mkdtemp()
                    zipfile.ZipFile(f).extractall(d)
                    args = ['install-multiple', '-r', *map(str, sorted(Path(d).rglob('*.apk')))]
                else:
                    bus.log.emit(f'Skipped {f.name}: not an Android package')
                    continue
                bus.log.emit(adb(s, *args, timeout=900) or 'done')
        bg(job)

    def dragEnterEvent(self, e):
        e.acceptProposedAction()

    def dropEvent(self, e):
        self.install([u.toLocalFile() for u in e.mimeData().urls()])

    def settings(self, n):
        if SettingsDlg(self, n).exec():
            bus.log.emit(f'[{n}] settings saved - restart the emulator to apply')
            self.rebuild()

    def create(self):
        if not AVDMGR.exists():
            return self.run_setup()
        name, ok = QInputDialog.getText(self, 'New emulator', 'Name (letters, numbers, _):')
        if not (ok and re.fullmatch(r'\w{1,30}', name or '')) or name in instances():
            return
        def job():
            bus.log.emit(f'Creating {name} ...')
            r = subprocess.run(['cmd', '/c', str(AVDMGR), 'create', 'avd', '-n', name, '-k', IMAGE, '-d', 'pixel_8', '--force'],
                               input=b'no\n', capture_output=True, env=ENV, creationflags=NOWIN, timeout=300)
            write_cfg(name, {'hw.ramSize': 4096, 'hw.cpu.ncore': min(4, os.cpu_count() or 4), 'hw.gpu.mode': 'host',
                             'PlayStore.enabled': 'true', 'hw.keyboard': 'yes',
                             'disk.dataPartition.size': f'{max(6, min(16, free_gb() - 8))}G'})
            bus.log.emit(f'Created {name}' if r.returncode == 0 else r.stdout.decode(errors='replace'))
            bus.refresh.emit()
        bg(job)

    def clone(self, n):
        name, ok = QInputDialog.getText(self, 'Clone emulator', f'Name for the copy of {n}:')
        if not (ok and re.fullmatch(r'\w{1,30}', name or '')) or name in instances():
            return
        shutil.copytree(AVD / f'{n}.avd', AVD / f'{name}.avd')
        ini = (AVD / f'{n}.ini').read_text().replace(f'{n}.avd', f'{name}.avd')
        ini = re.sub(r'(?m)^path=.*$', f'path={AVD / (name + ".avd")}', ini)
        (AVD / f'{name}.ini').write_text(ini)
        write_cfg(name, {'AvdId': name, 'avd.ini.displayname': name})
        for q in (AVD / f'{name}.avd').glob('*.lock'):
            shutil.rmtree(q, ignore_errors=True)
        self.rebuild()

    def delete(self, n):
        if QMessageBox.question(self, 'Delete', f'Delete emulator "{n}" and all its data?') == QMessageBox.Yes:
            self.stop(n)
            shutil.rmtree(AVD / f'{n}.avd', ignore_errors=True)
            (AVD / f'{n}.ini').unlink(missing_ok=True)
            self.rebuild()

    def accel(self):
        def job():
            bus.log.emit(run([EMU, '-accel-check'], 30).stdout.decode(errors='replace').strip() if EMU.exists() else 'SDK missing')
        bg(job)

    def run_setup(self):
        self.go(2)
        def job():
            p = subprocess.Popen(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(BASE / 'setup.ps1')],
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace', creationflags=NOWIN)
            for l in p.stdout:
                bus.log.emit(l.rstrip())
            bus.log.emit(f'[setup exit {p.wait()}]')
            bus.refresh.emit()
        bg(job)


app = QApplication(sys.argv)
app.setStyleSheet(QSS)
w = Win()
bus.refresh.connect(w.rebuild)
w.show()
if '--shot' in sys.argv:   # dev: render to PNG and quit
    QTimer.singleShot(1200, lambda: (w.grab().save(sys.argv[sys.argv.index('--shot') + 1]), app.quit()))
sys.exit(app.exec())
