# Proba copiei de siguranta cu contul real al serviciului (LOCAL SERVICE), DPAPI real si o partajare de retea. Doar in CI: creeaza un cont Windows.
param([string]$Python = (Get-Command python).Source)
$ErrorActionPreference = "Stop"
if (-not $env:CI) { throw "Doar in CI." }
$base = "C:\hubproba"; $repo = (Resolve-Path "$PSScriptRoot\..").Path
New-Item -ItemType Directory -Force "$base\date", "$base\date2", "$base\copii", "$base\nas" | Out-Null
icacls $base /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" "*S-1-5-19:(OI)(CI)RX" /Q | Out-Null
icacls "$base\date" /grant "*S-1-5-19:(OI)(CI)M" /Q | Out-Null
icacls "$base\date2" /grant "*S-1-5-19:(OI)(CI)M" /Q | Out-Null
icacls $repo /grant "*S-1-5-19:(OI)(CI)RX" /T /C /Q | Out-Null
icacls (Split-Path $Python) /grant "*S-1-5-19:(OI)(CI)RX" /T /C /Q | Out-Null
New-LocalUser -Name hubnas -Password (ConvertTo-SecureString "Proba-Nas-2026!" -AsPlainText -Force) | Out-Null
icacls "$base\nas" /grant "hubnas:(OI)(CI)M" /Q | Out-Null
New-SmbShare -Name hubnas -Path "$base\nas" -FullAccess hubnas | Out-Null

function Proba([string]$pas) {
    $a = New-ScheduledTaskAction -Execute $Python -Argument "-X utf8 `"$repo\tests\serviciu_windows.py`" $pas $base" -WorkingDirectory $repo
    $p = New-ScheduledTaskPrincipal -UserId "NT AUTHORITY\LOCAL SERVICE" -LogonType ServiceAccount -RunLevel Limited
    Register-ScheduledTask -TaskName "hubproba" -Action $a -Principal $p -Force | Out-Null
    Start-ScheduledTask -TaskName "hubproba"
    $t = 0; do { Start-Sleep 1; $t++; $i = Get-ScheduledTaskInfo -TaskName "hubproba" } while (((Get-ScheduledTask -TaskName "hubproba").State -eq "Running" -or $i.LastTaskResult -in 267009, 267011) -and $t -lt 180)
    Get-Content "$base\date\rezultat_$pas.log" -Encoding UTF8 -ErrorAction Continue
    if ($i.LastTaskResult -ne 0) { throw "Pasul $pas a esuat ($($i.LastTaskResult))" }
}
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Proba "refuz"
icacls "$base\copii" /grant "*S-1-5-19:(OI)(CI)M" /Q | Out-Null      # exact comanda pe care o recomanda Hub-ul
Proba "local"
Proba "nas"
Proba "nou"
Write-Host "Copia de siguranta merge ca LOCAL SERVICE, local, pe retea si pe alta instalare."
