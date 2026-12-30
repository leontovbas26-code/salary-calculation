param(
  [string]$Url = 'https://leontovbas26-code.github.io/salary-calculation/ozon.html',
  [string]$Label = 'Salary OZON'
)

$ErrorActionPreference = 'Stop'

# Desktop shortcut (.url) to the Ozon-only program
$desktop = [Environment]::GetFolderPath('Desktop')
$urlFile = Join-Path $desktop ($Label + '.url')
Set-Content -LiteralPath $urlFile -Encoding ASCII -Value @('[InternetShortcut]', ('URL=' + $Url))
Write-Host ('Desktop shortcut created: ' + $urlFile)

# Allow wake timers (may require Administrator; if it fails, continue with the task)
try {
  powercfg /SETACVALUEINDEX SCHEME_CURRENT SUB_SLEEP RTCWAKE 1 | Out-Null
  powercfg /SETDCVALUEINDEX SCHEME_CURRENT SUB_SLEEP RTCWAKE 1 | Out-Null
  powercfg /S SCHEME_CURRENT | Out-Null
  Write-Host 'Wake timers: enabled (AC and DC).'
} catch {
  Write-Warning 'Could not enable wake timers automatically. Run this installer once as Administrator.'
}

# Daily 07:00 task that wakes the computer and opens the program
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -Command `"Start-Process '$Url'`""
$trigger = New-ScheduledTaskTrigger -Daily -At '07:00'
$settings = New-ScheduledTaskSettingsSet -WakeToRun -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 5)
$userId = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $userId -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName ($Label + ' 07-00') -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null

Write-Host 'Scheduled task created: daily at 07:00, wake computer enabled.'
Write-Host 'Note: a fully switched-off PC cannot be started by Windows. Enable RTC Power On / Wake-on-LAN in BIOS, or keep the PC in sleep/hibernate.'
