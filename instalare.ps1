# Instalare eSurvey AI Hub pe Windows (serverul BLADE, alături de Server Manager)
# Rulează din PowerShell deschis ca Administrator, din dosarul Hub-ului (recomandat C:\eSurveyAIHub):
#   powershell -ExecutionPolicy Bypass -File .\instalare.ps1
# Hub-ul e accesibil doar din rețeaua locală (LocalSubnet). Nu redirecționa portul lui din router.

param(
    [string]$PermiteDeLa = "LocalSubnet",
    [int]$Port = 8444
)
$ErrorActionPreference = "Stop"
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $dir

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { Write-Host "Rulează scriptul din PowerShell deschis ca Administrator." -ForegroundColor Red; exit 1 }

# 1. Python (același ca pentru Server Manager)
$py = $null
foreach ($c in @("py -3", "python")) {
    try { $v = & cmd /c "$c --version" 2>$null; if ($v -match "Python 3\.(1[0-9])") { $py = $c; break } } catch {}
}
if (-not $py) {
    Write-Host "Nu am găsit Python 3.10+. Îl instalez cu winget..." -ForegroundColor Yellow
    winget install -e --id Python.Python.3.12 --scope machine --accept-package-agreements --accept-source-agreements
    Write-Host "Python a fost instalat. Închide PowerShell, deschide-l din nou ca Administrator și rulează din nou scriptul." -ForegroundColor Yellow
    exit 0
}
Write-Host "✔ Python: $py"

# 2. Mediu virtual + pachete
if (-not (Test-Path ".venv")) { cmd /c "$py -m venv .venv" }
$vpy = Join-Path $dir ".venv\Scripts\python.exe"
& $vpy -m pip install --upgrade pip -q
# versiuni fixe, verificate după hash (requirements.lock)
& $vpy -m pip install --require-hashes --only-binary ":all:" -r requirements.lock -q
Write-Host "✔ Pachete instalate"

# 3. Primul administrator, 2FA, certificat (la reinstalare păstrează conturile existente)
& $vpy configurare.py --fara-cont
if ($LASTEXITCODE -ne 0) { exit 1 }

# 4. Port în config
$cfgPath = Join-Path $dir "data\config.json"
$cfg = Get-Content $cfgPath -Raw | ConvertFrom-Json
$cfg.port = $Port
$cfg | ConvertTo-Json -Depth 5 | Set-Content $cfgPath -Encoding UTF8

# 5. Dosarul de date (parole, 2FA, conversații): doar SYSTEM și Administratori
icacls (Join-Path $dir "data") /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" | Out-Null
Write-Host "✔ Drepturi restrânse pe dosarul data"

# 6. Firewall: doar rețeaua locală
Remove-NetFirewallRule -Name "eSurveyAIHub" -ErrorAction SilentlyContinue
New-NetFirewallRule -Name "eSurveyAIHub" -DisplayName "eSurvey AI Hub" -Direction Inbound -Action Allow `
    -Protocol TCP -LocalPort $Port -RemoteAddress ($PermiteDeLa -split ",") -Profile Any | Out-Null
Write-Host "✔ Firewall: portul $Port deschis pentru: $PermiteDeLa"

# 7. Pornire automată la boot (ca SYSTEM), cu repornire dacă se oprește
$action = New-ScheduledTaskAction -Execute $vpy -Argument "-m app.main" -WorkingDirectory $dir
$trigger = New-ScheduledTaskTrigger -AtStartup
$trigger.Delay = "PT60S"     # după Ollama și Server Manager
$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
Register-ScheduledTask -TaskName "eSurveyAIHub" -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
Stop-ScheduledTask -TaskName "eSurveyAIHub" -ErrorAction SilentlyContinue
Start-ScheduledTask -TaskName "eSurveyAIHub"
Write-Host "✔ Hub-ul pornește automat la boot și a fost pornit acum"

$ip = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } | Select-Object -First 1).IPAddress
Write-Host ""
Write-Host "Gata! Deschide în browser:  https://${ip}:$Port" -ForegroundColor Green
Write-Host "(Browserul va avertiza că certificatul e autosemnat — e normal în rețeaua locală.)"
