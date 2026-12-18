# Oprește și scoate eSurvey AI Hub din pornirea automată și din firewall.
# Dosarul (cu data\: conturi și conversații) rămâne pe disc; îl ștergi manual dacă nu mai ai nevoie de el.
$ErrorActionPreference = "Continue"
Stop-ScheduledTask -TaskName "eSurveyAIHub" -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName "eSurveyAIHub" -Confirm:$false -ErrorAction SilentlyContinue
Remove-NetFirewallRule -Name "eSurveyAIHub" -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like "*app.main*" -and $_.ExecutablePath -like "$PSScriptRoot*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Write-Host "eSurvey AI Hub a fost oprit și scos din pornirea automată. Datele au rămas în $PSScriptRoot\data."
