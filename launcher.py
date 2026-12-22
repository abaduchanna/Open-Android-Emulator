import base64, ctypes, json, os, re, shutil, subprocess, sys, tempfile, threading, time, urllib.request, zipfile
from datetime import datetime
from pathlib import Path
from PySide6.QtCore import Qt, QObject, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QFrame, QVBoxLayout, QHBoxLayout, QGridLayout,
                               QPushButton, QPlainTextEdit, QFileDialog, QLabel, QStackedWidget, QScrollArea,
                               QProgressBar, QDialog, QFormLayout, QComboBox, QDialogButtonBox, QCheckBox, QInputDialog,
                               QMessageBox, QMenu, QToolButton)

BASE = Path(getattr(sys, '_MEIPASS', Path(__file__).parent))
ROOT = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'OpenAndroidEmulator'
SDK, AVD, LOGS = ROOT / 'sdk', ROOT / 'avd', ROOT / 'logs'
EMU = SDK / 'emulator' / 'emulator.exe'
ADB = SDK / 'platform-tools' / 'adb.exe'
AVDMGR = SDK / 'cmdline-tools' / 'latest' / 'bin' / 'avdmanager.bat'
IMAGE = 'system-images;android-35;google_apis_playstore;x86_64'
BANK_IMAGE = 'system-images;android-35;google_apis;x86_64'   # userdebug image: adb root works (banking mode)
SDKMGR = SDK / 'cmdline-tools' / 'latest' / 'bin' / 'sdkmanager.bat'
RP = '/data/local/tmp/resetprop'   # standalone resetprop, taken once from the official Magisk APK
MTG_URL = ('https://github.com/MindTheGapps/13.0.0-x86_64/releases/download/'
           'MindTheGapps-13.0.0-x86_64-20231025_201203/MindTheGapps-13.0.0-x86_64-20231025_201203.zip')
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


# --- AUTO-TOOLTIP (hover) injection: Qt buttons get a tooltip matching their label ---
def _install_auto_tooltips_qt():
    try:
        from PySide6 import QtWidgets
    except Exception:
        return

    def _patch(cls):
        if getattr(cls, '_auto_tip_patched', False):
            return
        _orig_init = cls.__init__

        def _patched_init(self, *a, **kw):
            _orig_init(self, *a, **kw)
            try:
                t = self.text()
                if t and str(t).strip():
                    self.setToolTip(str(t).strip())
            except Exception:
                pass

        cls.__init__ = _patched_init
        _orig_set_text = cls.setText

        def _patched_set_text(self, text):
            _orig_set_text(self, text)
            try:
                if text and str(text).strip():
                    self.setToolTip(str(text).strip())
            except Exception:
                pass

        cls.setText = _patched_set_text
        cls._auto_tip_patched = True

    for _cls in (QtWidgets.QPushButton, QtWidgets.QToolButton):
        try:
            _patch(_cls)
        except Exception:
            pass


# (old label-only tooltips replaced by ui_tooltips_qt below)
# --- END AUTO-TOOLTIP injection ---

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


# ---- Banking mode: rooted emulator + device-identity spoof so bank/wallet apps open ----
# Real Pixel 8 Pro (husky) Android 15 March-2025 build; public fingerprint of a shipped device.
_FP = 'google/husky/husky:15/BP1A.250305.019/13003188:user/release-keys'
_PARTS = ('system', 'vendor', 'product', 'odm', 'system_ext', 'bootimage')
# prop-NAME fragments that betray an emulator: every getprop hit is deleted at runtime, re-applied every boot
_HIDERE = re.compile(r'(qemu|goldfish|ranchu|sdk_gphone|generic|emulator|avd_label)', re.I)


def default_spoof():
    sn = os.urandom(6).hex().upper()
    d = {'ro.product.model': 'Pixel 8 Pro', 'ro.product.brand': 'google', 'ro.product.name': 'husky',
         'ro.product.device': 'husky', 'ro.product.manufacturer': 'Google',
         'ro.build.fingerprint': _FP, 'ro.build.display.id': 'BP1A.250305.019',
         'ro.build.version.incremental': '13003188', 'ro.build.version.security_patch': '2025-03-05',
         'ro.build.type': 'user', 'ro.build.tags': 'release-keys',
         'ro.debuggable': '0', 'ro.secure': '1',
         'ro.boot.verifiedbootstate': '0', 'ro.boot.vbmeta.device_state': 'locked',
         'ro.boot.flash.locked': '1', 'ro.boot.veritymode': 'enforcing',
         'ro.warranty_bit': '0', 'ro.boot.warranty_bit': '0', 'ro.vendor.warranty_bit': '0',
         'ro.hardware': 'husky', 'ro.boot.hardware': 'husky',
         'ro.product.board': 'husky', 'ro.board.platform': 'zuma',
         'ro.soc.manufacturer': 'Google', 'ro.soc.model': 'Tensor G3',
         'ro.build.id': 'BP1A.250305.019', 'ro.build.product': 'husky',
         'ro.build.flavor': 'husky-user',
         'ro.build.description': 'husky-user 15 BP1A.250305.019 13003188 release-keys',
         'ro.product.first_api_level': '33', 'ro.build.version.base_os': _FP,
         'ro.serialno': sn, 'ro.boot.serialno': sn,
         'ro.boot.qemu': '0', 'ro.kernel.qemu': '0'}
    for p in _PARTS:
        for k, v in (('model', 'Pixel 8 Pro'), ('brand', 'google'), ('name', 'husky'),
                     ('device', 'husky'), ('manufacturer', 'Google')):
            d[f'ro.product.{p}.{k}'] = v
        d[f'ro.{p}.build.fingerprint'] = _FP
        d[f'ro.{p}.build.version.incremental'] = '13003188'
    return d


def banking_on(n):
    return read_cfg(n).get('oae.banking') == '1'


def spoof_file(n):
    return AVD / f'{n}.avd' / 'oae_spoof.json'


def spoof_of(n):
    d = default_spoof()
    try:
        d.update(json.loads(spoof_file(n).read_text()))
    except Exception:
        pass
    d['ro.boot.verifiedbootstate'] = '0'   # spoofs saved by older versions carried 'green'; apps check the numeric 0
    return d


def ensure_resetprop(serial, log):
    """Push the standalone resetprop binary (extracted once from the official Magisk APK)."""
    if 'yes' in adb(serial, 'shell', f'[ -f {RP} ] && echo yes'):
        return True
    apk = ROOT / 'magisk' / 'magisk.apk'
    if not apk.exists():
        log('Banking mode: downloading the official Magisk APK once (for the resetprop tool)...')
        with urllib.request.urlopen('https://api.github.com/repos/topjohnwu/Magisk/releases/latest', timeout=60) as r:
            assets = json.loads(r.read().decode()).get('assets', [])
        url = next((a['browser_download_url'] for a in assets if a['name'].lower().endswith('.apk')), None)
        if not url:
            log('Banking mode: Magisk release not found - spoof aborted')
            return False
        apk.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(url, apk)
    so = ROOT / 'magisk' / 'libmagisk64.so'
    if not so.exists():
        with zipfile.ZipFile(apk) as z:
            z.extract('lib/x86_64/libmagisk64.so', str(ROOT / 'magisk'))
        (ROOT / 'magisk' / 'lib' / 'x86_64' / 'libmagisk64.so').replace(so)
    adb(serial, 'push', str(so), RP, timeout=180)
    adb(serial, 'shell', 'chmod', '700', RP)
    return True


def ensure_playstore(serial, log):
    """Google-signed Play Store (com.android.vending): banking images lack it, but apps must be tagged as
    installed from the official store, and that tag needs the package to exist."""
    try:
        if adb(serial, 'shell', 'pm path com.android.vending').strip():
            return True
        gdir = ROOT / 'gapps'
        apk = gdir / 'Phonesky.apk'
        if not apk.exists():
            zipf = gdir / 'mtg_x86_64.zip'
            if not zipf.exists():
                log('Banking mode: downloading the Play Store package once (about 190 MB) ...')
                gdir.mkdir(parents=True, exist_ok=True)
                urllib.request.urlretrieve(MTG_URL, zipf)
            log('Banking mode: extracting the Play Store app ...')
            with zipfile.ZipFile(zipf) as z:
                cand = [i for i in z.namelist()
                        if i.lower().endswith('.apk') and ('phonesky' in i.lower() or 'vending' in i.lower())]
                if not cand:
                    log('Banking mode: no Play Store APK inside the package - skipping install-source tagging')
                    return False
                with z.open(cand[0]) as src, open(apk, 'wb') as dst:
                    shutil.copyfileobj(src, dst)
        log('Banking mode: installing Play Store (the official-store install-source check needs it) ...')
        adb(serial, 'push', str(apk), '/data/local/tmp/Phonesky.apk', timeout=900)
        out = (adb(serial, 'shell', "pm install -r '/data/local/tmp/Phonesky.apk'", timeout=900) or '').strip()
        adb(serial, 'shell', "rm -f '/data/local/tmp/Phonesky.apk'")
        if 'Success' in out:
            return True
        log(f'Banking mode: Play Store install failed ({out or "no output"}) - install-source tagging may fail')
        return False
    except Exception as e:
        log(f'Banking mode: Play Store setup failed ({e}) - install-source tagging may fail')
        return False


def apply_spoof(serial, n, log):
    log(f'[{n}] banking mode: root + device spoof ...')
    adb(serial, 'root', timeout=60)
    time.sleep(1)
    adb(serial, 'wait-for-device', timeout=60)
    if 'uid=0' not in adb(serial, 'shell', 'id'):
        log(f'[{n}] adb root not available - banking spoof skipped this boot. Restart the emulator once; if it keeps '
            'happening, create a new emulator with "Banking apps" checked (rootable Google APIs image).')
        return False
    if not ensure_resetprop(serial, log):
        return False
    props = spoof_of(n)
    for k, v in props.items():
        adb(serial, 'shell', f"{RP} '{k}' '{v}'")   # value quoted: unquoted 'Pixel 8 Pro' split into 3 args, so the model never got set
    keys = [m.group(1) for m in re.finditer(r'^\[([^\]]+)\]:', adb(serial, 'shell', 'getprop'), re.M)]
    dels = [k for k in keys if _HIDERE.search(k) and k not in props]
    if dels:
        log(f'[{n}] hiding {len(dels)} emulator-marker prop(s) ...')
        adb(serial, 'shell', '; '.join(f"{RP} --delete '{k}'" for k in dels), timeout=180)
    for svc in ('qemud', 'goldfish-setup', 'goldfish-logcat', 'qemu-props'):
        adb(serial, 'shell', f'stop {svc} 2>/dev/null; true')
    time.sleep(1)
    adb(serial, 'shell', '; '.join(f"{RP} --delete 'init.svc.{x}'" for x in
                                   ('qemud', 'goldfish-setup', 'goldfish-logcat', 'qemu-props')), timeout=60)
    adb(serial, 'shell', 'settings put global auto_time 1; settings put global auto_time_zone 1')   # clock: network time
    adb(serial, 'shell', 'settings put secure mock_location 0')
    pkgs = [l.split(':', 1)[-1].strip() for l in adb(serial, 'shell', 'pm list packages -3').splitlines() if ':' in l]
    if pkgs:
        adb(serial, 'shell', '; '.join(f"appops set --user 0 '{p}' MOCK_LOCATION deny" for p in pkgs), timeout=180)
    adb(serial, 'shell', 'setenforce', '1')
    tail = 'Play Store present for official-store install tagging' if ensure_playstore(serial, log) else 'Play Store unavailable'
    log(f'[{n}] identity: Pixel 8 Pro (BP1A.250305.019), qemu/goldfish markers hidden, mock location off, '
        f'network time on, {tail}')
    return True


def persist_spoof(serial, n, log):
    """Make the spoof survive reboots by writing it into build.prop (needs -writable-system)."""
    v = read_cfg(n).get('oae.verity')
    if v == '1':
        if read_cfg(n).get('oae.usbrc') != '1':   # emulators persisted before this update
            adb(serial, 'root', timeout=60)
            time.sleep(1)
            adb(serial, 'remount', timeout=300)
            _remove_adbd_stop_rules(serial, log, n)
            write_cfg(n, {'oae.usbrc': '1'})
        return True
    if v != 'pending':
        adb(serial, 'root', timeout=60)
        out = adb(serial, 'disable-verity', timeout=120).strip()
        log(f'[{n}] disable-verity: {out or "done"}')
        write_cfg(n, {'oae.verity': 'pending'})
        log(f'[{n}] rebooting once to make the spoof permanent ...')
        adb(serial, 'reboot')
        return False
    adb(serial, 'root', timeout=60)
    time.sleep(1)
    adb(serial, 'wait-for-device', timeout=120)
    out = adb(serial, 'remount', timeout=300)
    log(f'[{n}] remount: {(out.splitlines() or ["done"])[-1]}')
    props = spoof_of(n)
    for part in ('/system', '/vendor'):
        for k, val in props.items():
            rk = re.escape(k)
            adb(serial, 'shell', f"sed -i '/^{rk}=/d' {part}/build.prop 2>/dev/null; echo '{k}={val}' >> {part}/build.prop", timeout=120)
    _remove_adbd_stop_rules(serial, log, n)
    write_cfg(n, {'oae.verity': '1', 'oae.usbrc': '1'})
    log(f'[{n}] spoof written to build.prop - it survives reboots now')
    return True


def _remove_adbd_stop_rules(serial, log, n):
    """Apps must see USB debugging OFF, but the launcher still needs adb. Remove the init rules that stop
    adbd, so the framework's 'debugging disabled' state no longer kills the daemon on this emulator."""
    out = adb(serial, 'shell', "grep -rl 'stop adbd' /system/etc/init/ /vendor/etc/init/ 2>/dev/null", timeout=120).strip()
    if out:
        files = ' '.join(out.splitlines())
        adb(serial, 'shell', f"sed -i '/stop adbd/d' {files}", timeout=120)
        log(f'[{n}] init rc: removed adbd stop rules from {len(out.splitlines())} file(s) - adb stays usable while apps see debugging off')


def lock_down(serial, n, log):
    log(f'[{n}] banking lock: hiding developer/debug switches from apps ...')
    adb(serial, 'shell', 'settings put global development_settings_enabled 0')
    adb(serial, 'shell', 'settings put global adb_enabled 0')
    time.sleep(2)
    adb(serial, 'shell', 'setprop sys.usb.config adb')   # revive adbd for this boot; later boots stay up via the removed rc rules
    time.sleep(2)
    alive = 'device' in run([ADB, '-s', serial, 'get-state'], 10).stdout.decode(errors='replace')
    log(f'[{n}] strict lock ON - apps see Developer options and USB debugging OFF'
        + ('; ADB stays usable for the launcher' if alive else
           '; ADB down this boot - restart the emulator once (from the next boot it stays manageable)'))


def banking_reapply(serial, n):
    def log(m):
        bus.log.emit(m)
    try:
        if apply_spoof(serial, n, log) and persist_spoof(serial, n, log):
            lock_down(serial, n, log)
    except Exception as e:
        log(f'[{n}] banking mode error: {e}')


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
    names, prev = {}, {}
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
        for name, (s, booted) in st.items():
            if booted and not prev.get(name) and banking_on(name):
                bg(banking_reapply, s, name)
        prev = {k: v[1] for k, v in st.items()}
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
        args = [str(EMU), '-avd', name, '-port', str(port), '-gpu', m, '-netdelay', 'none',
                '-netspeed', 'full', '-no-boot-anim', '-memory', str(safe)]
        if cfg.get('oae.banking') == '1':
            args.append('-writable-system')   # lets adb remount write the spoof into build.prop
        return subprocess.Popen(args, env=ENV, stdout=f, stderr=f, creationflags=NOWIN)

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
        self.bank = QCheckBox('Banking apps (rooted, hides the emulator from apps)')
        self.bank.setChecked(c.get('oae.banking') == '1')
        self.img = str(c.get('image.sysdir.1', ''))
        f.addRow(self.bank)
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
                              'hw.gpu.mode': self.gpu.currentData(), 'oae.banking': int(self.bank.isChecked()),
                              'oae.camera_set': 1,
                              **{k: cb.currentData() for k, cb in self.cam.items()}})
        if self.bank.isChecked() and 'playstore' in self.img.lower():
            QMessageBox.warning(self, 'Banking mode', 'This emulator uses the Google Play image, which cannot be rooted, '
                                'so the device spoof will not work here. Create a NEW emulator with "Banking apps" checked - '
                                'that one uses the rootable Google APIs image.')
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
            nm = (adb(s, 'emu', 'avd', 'name').splitlines() or [''])[0].strip()
            bank = bool(nm) and read_cfg(nm).get('oae.banking') == '1'
            if bank:   # adb root so pm can tag the official-store install source
                adb(s, 'root', timeout=60)
                time.sleep(1)
                if not ensure_playstore(s, bus.log.emit):
                    bus.log.emit('Play Store package unavailable - the install-source check may still fail in banking apps')
            for f in map(Path, files):
                bus.log.emit(f'Installing {f.name} ...')
                out = ''
                if f.suffix.lower() == '.apk':
                    if bank:
                        remote = '/data/local/tmp/' + f.name
                        adb(s, 'push', str(f), remote, timeout=900)
                        out = (adb(s, 'shell', f"pm install -r --installer com.android.vending '{remote}'", timeout=900) or '').strip()
                        if 'Success' not in out:
                            out = (adb(s, 'shell', f"pm install -r '{remote}'", timeout=900) or '').strip()
                        adb(s, 'shell', f"rm -f '{remote}'")
                    else:
                        out = (adb(s, 'install', '-r', str(f), timeout=900) or '').strip()
                elif f.suffix.lower() in ('.apks', '.xapk', '.apkm'):
                    d = tempfile.mkdtemp()
                    zipfile.ZipFile(f).extractall(d)
                    apks = sorted(Path(d).rglob('*.apk'))
                    if bank:
                        pushed = []
                        for i, p in enumerate(apks):
                            rp = f'/data/local/tmp/oae_split_{i}.apk'
                            adb(s, 'push', str(p), rp, timeout=900)
                            pushed.append(rp)
                        sess = (adb(s, 'shell', 'pm install-create -r --installer com.android.vending') or '').strip()
                        if 'Success' not in sess:
                            sess = (adb(s, 'shell', 'pm install-create -r') or '').strip()
                        m = re.search(r'\[(\d+)\]', sess)
                        if m and 'Success' in sess:
                            for i, rp in enumerate(pushed):
                                adb(s, 'shell', f'pm install-write {m.group(1)} split_{i} {rp}', timeout=600)
                            out = (adb(s, 'shell', f'pm install-commit {m.group(1)}', timeout=900) or '').strip()
                        else:
                            out = 'install-create failed: ' + sess
                        for rp in pushed:
                            adb(s, 'shell', f"rm -f '{rp}'")
                        shutil.rmtree(d, ignore_errors=True)
                    else:
                        out = (adb(s, 'install-multiple', '-r', *map(str, apks), timeout=900) or '').strip()
                else:
                    bus.log.emit(f'Skipped {f.name}: not an Android package')
                    continue
                if 'NO_MATCHING_ABIS' in out:
                    bus.log.emit(f'{f.name}: FAILED - {out}\n'
                                 'This APK is ARM-only (most banking apps are). This emulator runs x86_64 Android, so ARM apps cannot run here. '
                                 "Use the app's x86_64 build if one exists; otherwise such apps need a real phone or an ARM-based device.")
                elif 'Success' not in out:
                    bus.log.emit(f'{f.name}: FAILED - {out or "adb returned nothing"}\n'
                                 'If the app installs but refuses to OPEN, create a new emulator with "Banking apps" checked - '
                                 'that one hides the emulator from apps like banks.')
                elif bank:
                    bus.log.emit(f'{f.name}: {out or "done"} (banking mode - install source tagged as Google Play; if the app '
                                 'was installed here before, uninstall it once and install again so the new tag applies)')
                else:
                    bus.log.emit(out or 'done')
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
        bank = QMessageBox.question(
            self, 'Banking apps?',
            'Will you run banking, wallet or other apps that refuse to open on emulators?\n\n'
            'Yes = rooted emulator with the device identity hidden from apps (Google APIs image; one-time ~1 GB download if not installed yet).\n'
            'No = normal emulator with Google Play.') == QMessageBox.Yes
        img = BANK_IMAGE if bank else IMAGE
        def job():
            if bank and not (SDK / 'system-images' / 'android-35' / 'google_apis' / 'x86_64').exists():
                bus.log.emit(f'Downloading the banking image ({img}, about 1 GB) ...')
                subprocess.run(['cmd', '/c', str(SDKMGR), '--sdk_root=' + str(SDK), img],
                               input=b'y\n' * 8, capture_output=True, env=ENV, creationflags=NOWIN, timeout=3600)
                if not (SDK / 'system-images' / 'android-35' / 'google_apis' / 'x86_64').exists():
                    bus.log.emit('Banking image download failed - check your internet, then create the emulator again')
                    return
                bus.log.emit('Banking image ready')
            bus.log.emit(f'Creating {name} ...')
            r = subprocess.run(['cmd', '/c', str(AVDMGR), 'create', 'avd', '-n', name, '-k', img, '-d', 'pixel_8', '--force'],
                               input=b'no\n', capture_output=True, env=ENV, creationflags=NOWIN, timeout=300)
            write_cfg(name, {'hw.ramSize': 4096, 'hw.cpu.ncore': min(4, os.cpu_count() or 4), 'hw.gpu.mode': 'host',
                             'PlayStore.enabled': 'true', 'hw.keyboard': 'yes',
                             'disk.dataPartition.size': f'{max(6, min(16, free_gb() - 8))}G',
                             **({'oae.banking': 1, 'PlayStore.enabled': 'no'} if bank else {})})
            if bank and r.returncode == 0:
                spoof_file(name).write_text(json.dumps(default_spoof(), indent=1))
                bus.log.emit(f'Created {name} in banking mode - start it once; the device spoof is applied right after boot')
            else:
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
try:
    import ui_tooltips_qt
    ui_tooltips_qt.install(app)
except Exception:
    pass  # tooltips are cosmetic
app.setStyleSheet(QSS)
w = Win()
bus.refresh.connect(w.rebuild)
w.show()
if '--shot' in sys.argv:   # dev: render to PNG and quit
    QTimer.singleShot(1200, lambda: (w.grab().save(sys.argv[sys.argv.index('--shot') + 1]), app.quit()))
sys.exit(app.exec())
