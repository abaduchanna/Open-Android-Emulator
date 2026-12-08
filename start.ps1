$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\common.ps1"
if (-not (Test-Path $Emu)) { Write-Host 'Run Setup.bat first.' -ForegroundColor Red; exit 1 }
& $Emu -avd $AvdName -gpu auto -netdelay none -netspeed full -no-boot-anim
