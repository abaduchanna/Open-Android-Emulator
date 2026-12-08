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

Included: **Banking mode** (rooted emulator + device-identity spoof for banking apps). Not included: game key-mapping (planned).

No exe? Use `Setup.bat`, `Start-Emulator.bat`, `Install-APK.bat` (drag APKs onto it).

Everything lives in `%LOCALAPPDATA%\OpenAndroidEmulator` (SDK + AVD, ~10 GB). Delete that folder to uninstall.

## Banking apps

Banking and wallet apps usually refuse to open on emulators: they look for root and emulator markers (`sdk_gphone64_x86_64`, `ro.kernel.qemu`, dev-keys, permissive SELinux, unlocked bootloader) or fail device checks. **Banking mode** fixes the emulator-side ones:

1. **+ New emulator**, enter a name, answer **Yes** to "Banking apps?" (one-time ~1 GB download of the Google APIs image).
2. **Start** it. Right after boot the emulator roots itself and rewrites its device identity: a real Pixel 8 Pro (Android 15, build `BP1A.250305.019`, release-keys), `ro.kernel.qemu` / `ro.boot.qemu` zeroed, random serial number, SELinux enforcing, debuggable off. On the first boot the identity is also written into `build.prop`, so it survives reboots (banking emulators always start with `-writable-system`).
3. Install the banking APK in that emulator.

Details:

- The spoof identity lives in `avd/<name>.avd/oae_spoof.json` (created per emulator). Edit it to clone another device - for example run `adb shell getprop` on your real phone and copy the matching values into the file.
- Banking emulators use the `google_apis` image instead of `google_apis_playstore`, because only the former allows `adb root`. There is no Play Store app in it, which banking apps do not need.
- If you enable the banking checkbox on an existing Play Store emulator it will not work - that image cannot be rooted. Create a new emulator instead.
- **What it cannot fix**: apps that rely on Play Integrity's certified-device verdict, and ARM-only APKs on this x86_64 image (you get a clear "ARM-only" message when installing those). Those need a real phone or an ARM-based Android device.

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
