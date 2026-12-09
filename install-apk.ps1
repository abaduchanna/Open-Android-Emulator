# Install .apk, or split bundles (.apks/.xapk/.apkm), into the running emulator.
param([Parameter(ValueFromRemainingArguments)][string[]]$Files)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\common.ps1"
if (-not $Files) { Write-Host 'Drag one or more APK files onto Install-APK.bat'; exit 1 }
& $Adb start-server | Out-Null
& $Adb root | Out-Null          # no-op on the Play Store image; needed so banking emulators can tag the install source
Start-Sleep -Seconds 1
& $Adb wait-for-device
foreach ($f in $Files) {
    Write-Host "Installing $f ..."
    switch -Regex ($f) {
        '\.apk$' {
            $remote = '/data/local/tmp/' + (Split-Path $f -Leaf)
            & $Adb push $f $remote
            $out = & $Adb shell pm install -r --installer com.android.vending $remote   # tag Google Play as the installer (banking apps check the install source)
            if ("$out" -notmatch 'Success') { & $Adb install -r $f }                   # plain fallback if the tag was refused
            & $Adb shell rm -f $remote
            Write-Host $out
        }
        '\.(apks|xapk|apkm)$' {
            $d = Join-Path $env:TEMP ('oae_' + [guid]::NewGuid().ToString('N'))
            Copy-Item $f "$d.zip"; Expand-Archive "$d.zip" $d
            $apks = Get-ChildItem $d -Filter *.apk -Recurse | ForEach-Object FullName
            & $Adb install-multiple -r @apks
            foreach ($obb in Get-ChildItem $d -Filter *.obb -Recurse) {   # xapk game data
                $pkg = $obb.Name -replace '^(main|patch)\.\d+\.(.+)\.obb$','$2'
                & $Adb shell mkdir -p "/sdcard/Android/obb/$pkg"
                & $Adb push $obb.FullName "/sdcard/Android/obb/$pkg/"
            }
            Remove-Item $d, "$d.zip" -Recurse -Force
        }
        default { Write-Host "Unsupported file: $f" -ForegroundColor Red }
    }
}
