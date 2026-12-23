$T = $env:RUNNER_TEMP; $log = "$T\probe.log"
function L($m) { "$(Get-Date -f HH:mm:ss) $m" | Add-Content $log -Encoding utf8 }
function Procs { Get-Process | ? { $_.MainWindowTitle -or $_.Name -match 'Monitor|setup|msiexec' } | % { L "  proc $($_.Id) $($_.Name) $([int]($_.WorkingSet64/1MB))MB '$($_.MainWindowTitle)'" } }
function Run($f, $a, $sec) {
  $p = Start-Process $f -ArgumentList $a -PassThru; $null = $p.Handle
  $end = (Get-Date).AddSeconds($sec)
  while (-not $p.HasExited -and (Get-Date) -lt $end) { Start-Sleep -Milliseconds 300 }
  if ($p.HasExited) { L "OK $(Split-Path $f -Leaf) $a exit=$($p.ExitCode)" } else { L "TIMEOUT $f $a"; Procs; cmd /c "taskkill /T /F /PID $($p.Id) >nul 2>&1"; cmd /c "taskkill /F /IM msiexec.exe >nul 2>&1" }
}
function Inst($v) { if ($env:FMT -eq 'Msi') { Run "msiexec.exe" "/i `"$T\setup-$v.msi`" /qn /norestart /l*v `"$T\msi-$v.log`"" 45 } else { Run "$T\setup-$v.exe" "/qn" 45 } }
function Show { foreach ($h in 'HKCU:','HKLM:') { Get-ItemProperty "$h\Software\Microsoft\Windows\CurrentVersion\Uninstall\*" -EA 0 | ? DisplayName -like "MonitorProbe*" | % { L "  reg $h $($_.DisplayName) $($_.DisplayVersion) loc=$($_.InstallLocation) un=$($_.UninstallString)" } } }
Inst "0.1.0"; Show
$exe = Get-ChildItem "$env:LOCALAPPDATA\MonitorProbe","$env:LOCALAPPDATA\Programs\MonitorProbe","$env:ProgramFiles\MonitorProbe" -Recurse -Filter MonitorProbe.exe -EA 0 | select -First 1 -Expand FullName
L "exe=$exe"
if (-not $exe) { exit 0 }
L "size=$([int]((Get-ChildItem (Split-Path $exe) -Recurse | measure Length -Sum).Sum/1MB)) MB"
Get-ChildItem "$env:APPDATA\Microsoft\Windows\Start Menu","$env:USERPROFILE\Desktop" -Recurse -Filter MonitorProbe* | % { L "  link $($_.FullName)" }
Run $exe "--selftest $T\out.txt" 40
if (Test-Path "$T\out.txt") { Get-Content "$T\out.txt" -Encoding utf8 | % { L "  | $_" } }
$w = Start-Process $exe -PassThru; Start-Sleep 10; L "window alive=$(-not $w.HasExited)"; Procs
Inst "0.1.1"; Show; L "old window alive=$(-not $w.HasExited)"
cmd /c "taskkill /F /IM MonitorProbe.exe >nul 2>&1"; Start-Sleep 1
L "exe exists=$(Test-Path $exe)"
L "same version again"; Inst "0.1.1"; L "exe exists=$(Test-Path $exe)"
L "downgrade"; Inst "0.1.0"; Show
exit 0
