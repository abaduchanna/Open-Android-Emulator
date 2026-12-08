# One-time setup: official Google Android SDK + Emulator + Play Store image + AVD. No admin needed (except virtualization, see README).
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
. "$PSScriptRoot\common.ps1"

if (-not (Get-Command java -ErrorAction SilentlyContinue)) {
    Write-Host 'Java 17 missing. Run: winget install Microsoft.OpenJDK.17  then re-run setup.' -ForegroundColor Red; exit 1
}
New-Item -ItemType Directory -Force $Sdk, $AvdDir | Out-Null

if (-not (Test-Path $SdkMgr)) {
    Write-Host 'Downloading Android command-line tools...'
    $zip = Join-Path $env:TEMP 'cmdline-tools.zip'
    Invoke-WebRequest 'https://dl.google.com/android/repository/commandlinetools-win-13114758_latest.zip' -OutFile $zip
    $tmp = Join-Path $env:TEMP 'cmdline-tools-x'
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
    Expand-Archive $zip $tmp
    New-Item -ItemType Directory -Force "$Sdk\cmdline-tools" | Out-Null
    Move-Item "$tmp\cmdline-tools" "$Sdk\cmdline-tools\latest"
    Remove-Item $zip, $tmp -Recurse -Force
}

Write-Host 'Accepting licenses and installing emulator + Play Store image (~2 GB)...'
(1..60 | ForEach-Object { 'y' }) | & $SdkMgr --sdk_root=$Sdk --licenses | Out-Null
& $SdkMgr --sdk_root=$Sdk 'platform-tools' 'emulator' $Image
if ($LASTEXITCODE -or -not (Test-Path (Join-Path $Sdk ($Image -replace ';', [IO.Path]::DirectorySeparatorChar)))) { throw 'sdkmanager failed (licenses not accepted or download error)' }

Write-Host "Creating AVD '$AvdName'..."
$known = & $AvdMgr list device -c
$dev = 'pixel_10','pixel_9','pixel_8' | Where-Object { $known -contains $_ } | Select-Object -First 1
if (-not $dev) { $dev = 'pixel_8' }
Write-Host "Device profile: $dev"
'no' | & $AvdMgr create avd -n $AvdName -k $Image -d $dev --force
if ($LASTEXITCODE) { throw 'avdmanager failed' }

$cfg = Join-Path $AvdDir "$AvdName.avd\config.ini"
# Wanted: 12 GB RAM, 256 GB storage. The emulator allocates the data partition up front, so cap both to what the PC really has.
$wantRamMB = 12288; $wantDiskGB = 256
$hostMB = [int]((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1MB)
$ramMB  = [math]::Min($wantRamMB, $hostMB - 4096)
$freeGB = [int]((Get-PSDrive ($Root.Substring(0,1))).Free / 1GB)
$diskGB = [math]::Max(8, [math]::Min($wantDiskGB, $freeGB - 8))
if ($ramMB -lt $wantRamMB -or $diskGB -lt $wantDiskGB) {
    Write-Host "Capped to this PC: RAM ${ramMB} MB (wanted $wantRamMB), storage ${diskGB} GB (wanted $wantDiskGB). Free disk space for more, then re-run setup." -ForegroundColor Yellow
}
$set = @{ 'hw.ramSize'="$ramMB"; 'hw.keyboard'='yes'; 'disk.dataPartition.size'="${diskGB}G"; 'hw.gpu.mode'='auto'; 'PlayStore.enabled'='true'; 'hw.cpu.ncore'='4' }
$lines = Get-Content $cfg | Where-Object { $k = ($_ -split '=')[0].Trim(); -not $set.ContainsKey($k) }
$lines + ($set.GetEnumerator() | ForEach-Object { "$($_.Key)=$($_.Value)" }) | Set-Content $cfg

Write-Host 'Checking hardware acceleration...'
& $Emu -accel-check
if ($LASTEXITCODE) {
    Write-Host "`nVirtualization is OFF. Enable 'Windows Hypervisor Platform' (admin PowerShell):" -ForegroundColor Yellow
    Write-Host '  Enable-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform -All' -ForegroundColor Yellow
    Write-Host 'Reboot, and make sure Intel VT-x / AMD-V is on in BIOS.' -ForegroundColor Yellow
}
Write-Host "`nDone. Run Start-Emulator.bat" -ForegroundColor Green
