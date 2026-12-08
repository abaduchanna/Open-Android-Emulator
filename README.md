# PlayEmu

Free Android emulator for Windows **with Google Play Store**, built on Google's official, signed Android Emulator. No third-party emulator binaries, so endpoint security (SentinelOne etc.) has nothing unusual to flag. Install your own APKs and test them.

## Use

1. `Setup.bat` (once, ~2 GB download). Needs Java 17 (`winget install Microsoft.OpenJDK.17`).
2. `Start-Emulator.bat`. First boot takes a minute. Sign in to Google Play from the emulator.
3. Install your own apps:
   - drag an `.apk` onto `Install-APK.bat` (also `.apks`, `.xapk`, `.apkm`), or
   - drag the APK straight onto the emulator window.

Everything lives in `%LOCALAPPDATA%\PlayEmu` (SDK, AVD, ~10 GB). Delete that folder to uninstall.

## Virtualization

The emulator needs hardware acceleration. If setup reports it is off:

1. Turn on Intel VT-x / AMD-V in BIOS.
2. Admin PowerShell: `Enable-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform -All`, then reboot.

## Details

Android 14 (API 34) `google_apis_playstore` x86_64 image, Pixel 6 profile, 4 GB RAM, 8 GB data. Edit `common.ps1` / `setup.ps1` to change.

Play Store images are Google-certified, so Play Protect and most apps work. Apps that block emulators (banking, some games) may still refuse to run.

License: MIT
