param([ValidateSet('setup','start','stop','status')][string]$Action='status',
      [string]$Iso, [string]$Source='E:\Games\pcsx2-v2.7.523-windows-x64-Qt',
      [string]$Bios="$HOME\Documents\PCSX2\bios\scph39001.bin", [switch]$DebugElf, [switch]$Apply)
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot
$dir=Join-Path $root 'work\emulator\pcsx2'
$exe=Join-Path $dir 'pcsx2-qt.exe'
$ini=Join-Path $dir 'inis\PCSX2.ini'
$port=if ($env:GPO_PINE_PORT) {[int]$env:GPO_PINE_PORT} else {28152}
$ours=@(Get-Process -Name pcsx2-qt -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe })
Write-Output "$Action $exe  port=$port  running=$($ours.Count)"
if ($Action -eq 'status') { return }
if ($Action -eq 'stop') {
    if ($Apply) {
        foreach ($emulator in $ours) {
            [void]$emulator.CloseMainWindow()
            if (!$emulator.WaitForExit(6000) -and $emulator.Path -eq $exe) {
                Stop-Process -InputObject $emulator
                $emulator.WaitForExit()
            }
        }
    }
    return
}
if ($ours.Count) { throw 'Project emulator is already open' }
if ($Action -eq 'setup') {
    if (Test-Path $exe) { throw 'Already installed' }
    if (!(Test-Path "$Source\pcsx2-qt.exe") -or !(Test-Path -LiteralPath $Bios)) {throw 'Missing local emulator or BIOS'}
    Write-Output "Copy $Source and $Bios to portable directory. Both volumes 0, muted."
    if (!$Apply) { return }
    New-Item -ItemType Directory -Force -Path "$dir\bios","$dir\inis","$dir\..\states" | Out-Null
    Get-ChildItem -LiteralPath $Source | Where-Object { $_.Extension -in '.dll','.exe','.conf' -or $_.Name -in 'resources','QtPlugins','translations','D3D12' } | Copy-Item -Destination $dir -Recurse
    Copy-Item -LiteralPath $Bios -Destination "$dir\bios\local.bin"
    New-Item -ItemType File -Path "$dir\portable.ini" | Out-Null
    @"
[UI]
SetupWizardIncomplete = false
SettingsVersion = 1
ConfirmShutdown = false
PauseOnFocusLoss = false

[Filenames]
BIOS = local.bin

[EmuCore]
EnableFastBoot = true
EnablePINE = true
PINESlot = $port
SaveStateOnShutdown = false
SavestateCompressionType = 0
BackupSavestate = false

[SPU2/Output]
OutputVolume = 0
StandardVolume = 0
FastForwardVolume = 0
OutputMuted = true

[Pad1]
Type = DualShock2
Start = Keyboard/Return
Circle = Keyboard/Z
Cross = Keyboard/X
Up = Keyboard/Up
Down = Keyboard/Down
Left = Keyboard/Left
Right = Keyboard/Right
"@ | Set-Content -LiteralPath $ini -Encoding ASCII
    return
}
if (!$Iso) { $Iso=(Get-ChildItem -LiteralPath $root -Filter '*.iso' | Select-Object -First 1).FullName }
$Iso=(Resolve-Path -LiteralPath $Iso).Path
$settings=Get-Content -LiteralPath $ini
foreach ($line in @("PINESlot = $port","StandardVolume = 0","FastForwardVolume = 0","OutputMuted = true")) {
    if ($line -notin $settings) { throw "Check project settings for $line" }
}
if (!(Test-Path "$dir\portable.ini")) { throw 'Missing portable marker' }
$bootArgs=@('-batch','-nofullscreen')
if ($DebugElf) {
    $baseName=[IO.Path]::GetFileNameWithoutExtension($Iso)
    if ($baseName -notmatch '^midori-0\.\d+\.\d+$') { throw 'Specify a versioned project ISO with -DebugElf' }
    $override=(Resolve-Path -LiteralPath "$dir\..\$baseName-debug.elf").Path
    Write-Output "Input test ELF $override"
    $bootArgs+=@('-elf',('"' + $override + '"'))
}
$bootArgs+=('"' + $Iso + '"')
Write-Output "Boot $Iso"
if ($Apply) {
    $listener=[Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,$port)
    try { $listener.Start() } finally { $listener.Stop() }
    Start-Process -FilePath $exe -ArgumentList $bootArgs -WorkingDirectory $dir -WindowStyle Hidden
}
