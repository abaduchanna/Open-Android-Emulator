import subprocess, sys
from pathlib import Path
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout, QPushButton,
                               QPlainTextEdit, QFileDialog, QLabel)

BASE = Path(getattr(sys, '_MEIPASS', Path(__file__).parent))
NOWIN = 0x08000000  # CREATE_NO_WINDOW


def ps(script, *args):
    return ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(BASE / script), *args]


class Run(QThread):
    line = Signal(str)

    def __init__(self, cmd):
        super().__init__()
        self.cmd = cmd

    def run(self):
        p = subprocess.Popen(self.cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, errors='replace', creationflags=NOWIN)
        for l in p.stdout:
            self.line.emit(l.rstrip())
        self.line.emit(f'[exit {p.wait()}]')


class Win(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('Open Android Emulator - Android 15 + Google Play')
        self.setWindowIcon(QIcon(str(BASE / 'icon.png')))
        self.setAcceptDrops(True)
        self.resize(640, 420)
        self.jobs = []
        v = QVBoxLayout(self)
        v.addWidget(QLabel('Drop .apk / .apks / .xapk files here to install into the running emulator.'))
        row = QHBoxLayout()
        for text, fn in (('1. Setup (once)', self.setup), ('2. Start emulator', self.start),
                         ('3. Install APK...', self.pick)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        v.addLayout(row)
        self.log = QPlainTextEdit(readOnly=True)
        v.addWidget(self.log)

    def go(self, cmd):
        j = Run(cmd)
        j.line.connect(self.log.appendPlainText)
        self.jobs.append(j)
        j.start()

    def setup(self):
        self.go(ps('setup.ps1'))

    def start(self):
        subprocess.Popen(ps('start.ps1'), creationflags=NOWIN)
        self.log.appendPlainText('Emulator starting...')

    def pick(self):
        files, _ = QFileDialog.getOpenFileNames(self, 'APK', '', 'Android (*.apk *.apks *.xapk *.apkm)')
        if files:
            self.go(ps('install-apk.ps1', *files))

    def dragEnterEvent(self, e):
        e.acceptProposedAction()

    def dropEvent(self, e):
        files = [u.toLocalFile() for u in e.mimeData().urls()]
        if files:
            self.go(ps('install-apk.ps1', *files))


app = QApplication(sys.argv)
w = Win()
w.show()
sys.exit(app.exec())
