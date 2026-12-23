# Instalare eSurvey AI Hub pe Windows (serverul BLADE, alături de Server Manager)
# Rulează din PowerShell deschis ca Administrator, din dosarul Hub-ului (recomandat C:\eSurveyAIHub):
#   powershell -ExecutionPolicy Bypass -File .\instalare.ps1
# Portul Hub-ului e deschis doar pentru rețeaua locală (LocalSubnet). Nu-l redirecționa din router: accesul din internet se activează din Server Manager.

param(
    [string]$PermiteDeLa = "LocalSubnet",
    [int]$Port = 8600,
    [string]$Python = "",     # calea către python.exe (instalarea din Server Manager); altfel îl caută în PATH
    [string]$Admin = ""       # primul administrator, fără întrebări (parola în variabila HUB_ADMIN_PASSWORD)
)
$ErrorActionPreference = "Stop"
$env:PYTHONIOENCODING = "utf-8"; $env:PYTHONUTF8 = "1"   # mesajele cu diacritice/✔ nu mai cad când ieșirea e redirecționată
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $dir

$esteAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $esteAdmin) { Write-Host "Rulează scriptul din PowerShell deschis ca Administrator." -ForegroundColor Red; exit 1 }

# 1. Python (același ca pentru Server Manager)
$py = $null
if ($Python) {
    if (-not (Test-Path $Python)) { Write-Host "Nu există $Python" -ForegroundColor Red; exit 1 }
    $py = "`"$Python`""
}
if (-not $py) { foreach ($c in @("py -3", "python")) {
    try { $v = & cmd /c "$c --version" 2>$null; if ($v -match "Python 3\.(1[0-9])") { $py = $c; break } } catch {}
} }
if (-not $py) {
    if ($Admin) { Write-Host "Nu am găsit Python 3.10+." -ForegroundColor Red; exit 1 }
    Write-Host "Nu am găsit Python 3.10+. Îl instalez cu winget..." -ForegroundColor Yellow
    winget install -e --id Python.Python.3.12 --scope machine --accept-package-agreements --accept-source-agreements
    Write-Host "Python a fost instalat. Închide PowerShell, deschide-l din nou ca Administrator și rulează din nou scriptul." -ForegroundColor Yellow
    exit 0
}
Write-Host "✔ Python: $py"

# 2. Mediu virtual + pachete
if (-not (Test-Path ".venv")) { if ($Python) { & $Python -m venv .venv } else { cmd /c "$py -m venv .venv" } }
if (-not (Test-Path ".venv\Scripts\python.exe")) { Write-Host "Mediul Python (.venv) nu a putut fi creat." -ForegroundColor Red; exit 1 }
$vpy = Join-Path $dir ".venv\Scripts\python.exe"
# Hub-ul rulează sub LOCAL SERVICE: Python-ul de bază trebuie să fie instalat pentru toți utilizatorii
$pyHome = ((Get-Content ".venv\pyvenv.cfg") | Where-Object { $_ -like "home*" }) -replace "^home\s*=\s*", ""
if ($pyHome -like "C:\Users\*") {
    Write-Host "Python e instalat doar pentru contul tău ($pyHome); serviciul Hub-ului nu-l poate folosi." -ForegroundColor Red
    Write-Host "Instalează-l pentru toți utilizatorii: winget install -e --id Python.Python.3.12 --scope machine" -ForegroundColor Yellow
    Write-Host "apoi șterge dosarul .venv și rulează din nou scriptul." -ForegroundColor Yellow
    exit 1
}
& $vpy -m pip install --upgrade pip -q
# versiuni fixe, verificate după hash (requirements.lock)
& $vpy -m pip install --require-hashes --only-binary ":all:" -r requirements.lock -q
if ($LASTEXITCODE -ne 0) { Write-Host "Instalarea pachetelor Python a eșuat." -ForegroundColor Red; exit 1 }
Write-Host "✔ Pachete instalate"

# 3. Primul administrator, 2FA, certificat (la reinstalare păstrează conturile existente)
if ($Admin) { & $vpy configurare.py --admin $Admin } else { & $vpy configurare.py --fara-cont }
if ($LASTEXITCODE -ne 0) { exit 1 }

# 4. Port în config
$cfgPath = Join-Path $dir "data\config.json"
# prin Python: Get-Content din PowerShell 5 citeste fisierul ca ANSI si strica diacriticele
& $vpy configurare.py --port $Port
if ($LASTEXITCODE -ne 0) { Write-Host "Portul nu a putut fi scris in config.json." -ForegroundColor Red; exit 1 }

# 5. Drepturi Windows
#    Codul: doar Administratorii și SYSTEM îl pot modifica; serviciul (LOCAL SERVICE) doar îl citește.
#    Fără asta, dosarul moștenește din C:\ dreptul „Modify” pentru orice cont Windows de pe server.
#    Datele (parole, 2FA, conversații, cheia CA-ului): serviciul le modifică; în rest doar SYSTEM și Administratorii.
$data = Join-Path $dir "data"
icacls $dir /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" "*S-1-5-19:(OI)(CI)RX" /C /Q | Out-Null
icacls "$dir\*" /reset /T /C /Q | Out-Null
icacls $data /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" "*S-1-5-19:(OI)(CI)M" /C /Q | Out-Null
icacls "$data\*" /reset /T /C /Q 2>$null | Out-Null
Write-Host "✔ Drepturi: codul doar citibil de serviciu, datele doar pentru serviciu și Administratori"

# 6. Firewall: doar rețeaua locală
Remove-NetFirewallRule -Name "eSurveyAIHub" -ErrorAction SilentlyContinue
New-NetFirewallRule -Name "eSurveyAIHub" -DisplayName "eSurvey AI Hub" -Direction Inbound -Action Allow `
    -Protocol TCP -LocalPort $Port -RemoteAddress ($PermiteDeLa -split ",") -Profile Any | Out-Null
Write-Host "✔ Firewall: portul $Port deschis pentru: $PermiteDeLa"

# 7. Pornire automată la boot, sub contul LOCAL SERVICE (drepturi reduse, nu SYSTEM), cu repornire dacă se oprește
$action = New-ScheduledTaskAction -Execute $vpy -Argument "-m app.main" -WorkingDirectory $dir
$trigger = New-ScheduledTaskTrigger -AtStartup
$trigger.Delay = "PT60S"     # după Ollama și Server Manager
$principal = New-ScheduledTaskPrincipal -UserId "NT AUTHORITY\LOCAL SERVICE" -LogonType ServiceAccount -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
Register-ScheduledTask -TaskName "eSurveyAIHub" -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
Stop-ScheduledTask -TaskName "eSurveyAIHub" -ErrorAction SilentlyContinue
Start-ScheduledTask -TaskName "eSurveyAIHub"
Write-Host "✔ Hub-ul pornește automat la boot și a fost pornit acum"

$ip = (Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -like "192.168.*" -or $_.IPAddress -like "10.*" } | Select-Object -First 1).IPAddress
$name = (Get-Content $cfgPath -Raw -Encoding UTF8 | ConvertFrom-Json).name
Write-Host ""
Write-Host "Gata! Deschide în browser:  https://${name}:$Port   (sau https://${ip}:$Port)" -ForegroundColor Green
Write-Host "Pentru numele ${name}: în ClouDNS, înregistrare A  '$($name.Split('.')[0])'  ->  $ip"
Write-Host "Pe fiecare calculator din birou instalează o dată certificatul firmei: https://${ip}:$Port/ca.crt"
Write-Host "  (deschizi fișierul -> Install Certificate -> Local Machine -> Trusted Root Certification Authorities)"
