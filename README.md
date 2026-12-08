# Open Android Emulator

Free, open-source Android emulator for Windows **with Google Play Store**. A MuMu Player alternative built on Google's official, signed Android Emulator: Android 15 (API 35), latest Pixel profile, one-click setup, install your own APKs and test them.

No third-party emulator binaries, so endpoint security (SentinelOne etc.) has nothing unusual to flag.

**Download:** `OpenAndroidEmulator.exe` from the [latest release](../../releases/latest) · **Site:** https://abaduchanna.github.io/Open-Android-Emulator/

## Use

1. Run `OpenAndroidEmulator.exe`. First run shows a **Setup** banner (once, ~2 GB download). Needs Java 17: `winget install Microsoft.OpenJDK.17`.
2. **Start** an emulator. Boots in under a minute. Sign in to Google Play inside it.
3. Install your own apps: drop `.apk` / `.apks` / `.xapk` / `.apkm` anywhere on the window.

### Features

- **Multi-instance manager**: create, clone, delete and run several emulators side by side.
- **Per-emulator settings**: memory, CPU cores, screen size/DPI presets, GPU mode.
- **Controls panel**: Home / Back / Recents, volume, rotate, screenshot, send files to the emulator.
- **PC camera**: the front camera uses your webcam by default; pick the front/back camera per emulator in Settings.
- **Fingerprint via Windows Hello**: the **Fingerprint** button asks Windows Hello (your PC's fingerprint reader) first, and only then sends a touch to the emulator's virtual fingerprint. The Android side needs a one-time setup: set a screen lock, then Settings > Security > Fingerprint, and press the button for each enrollment touch. Your real fingerprint never leaves Windows; Android only gets "touch 1".
- **Crash-proof start**: RAM is capped to what Windows can spare for that start only (your saved setting is not changed), and the launcher retries with the software GPU if the host GPU fails.
- **System health**: free RAM and disk, acceleration check, logs folder.

Not included: root, and game key-mapping (planned).

No exe? Use `Setup.bat`, `Start-Emulator.bat`, `Install-APK.bat` (drag APKs onto it).

Everything lives in `%LOCALAPPDATA%\OpenAndroidEmulator` (SDK + AVD, ~10 GB). Delete that folder to uninstall.

## Virtualization

The emulator needs hardware acceleration. If setup reports it is off:

1. Turn on Intel VT-x / AMD-V in BIOS.
2. Admin PowerShell: `Enable-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform -All`, then reboot.

## Details

Android 15 `google_apis_playstore` x86_64 image, latest Pixel profile available (Pixel 10, 9, then 8), 12 GB RAM, 256 GB data (sparse, grows with use; RAM/storage set in `setup.ps1`). Change in `common.ps1` / `setup.ps1`.

Play Store images are Google-certified, so Play Protect and most apps work. Apps that block emulators (banking, some games) may still refuse to run.

## Build the exe

`pip install PySide6 pyinstaller`, then `pyinstaller --onefile --windowed -n OpenAndroidEmulator --icon icon.ico --add-data "icon.png;." --add-data "common.ps1;." --add-data "setup.ps1;." --add-data "start.ps1;." --add-data "install-apk.ps1;." launcher.py`. CI builds it on every `v*` tag.

License: MIT
