# Установка трей-программы ПВЗ Ozon на этот компьютер.
# Запускается из install-ozon.bat. Права администратора не нужны.
$ErrorActionPreference = 'Stop'

$ExeName    = 'PVZ-Ozon.exe'
$PointLabel = 'Ozon'
$SrcDir     = $PSScriptRoot
$SrcExe     = Join-Path $SrcDir $ExeName

Write-Host "Установка трей-программы ПВЗ ($PointLabel)..." -ForegroundColor Cyan

if (-not (Test-Path $SrcExe)) {
    Write-Host ""
    Write-Host "ОШИБКА: рядом с установщиком нет файла $ExeName." -ForegroundColor Red
    Write-Host "Сначала соберите программу: запустите build-exe.bat на компьютере,"
    Write-Host "где установлен Python, затем скопируйте dist\$ExeName в эту же папку"
    Write-Host "и запустите install-ozon.bat снова."
    exit 1
}

$InstallDir = Join-Path $env:LOCALAPPDATA 'PVZ'
New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
$DestExe = Join-Path $InstallDir $ExeName
Copy-Item -Path $SrcExe -Destination $DestExe -Force
Write-Host "Программа скопирована в $DestExe"

# Конфиг этого компьютера (токен сюда впишете позже в самой программе).
# Если конфиг уже есть (например, повторная установка) — не трогаем его, токен сохранится.
$CfgPath = Join-Path $InstallDir 'config.json'
if (-not (Test-Path $CfgPath)) {
    $cfg = [ordered]@{
        point  = 'ozon'
        owner  = 'leontovbas26-code'
        repo   = 'salary-calculation'
        branch = 'main'
        token  = ''
    }
    $cfg | ConvertTo-Json | Set-Content -Path $CfgPath -Encoding UTF8
    Write-Host "Создан config.json (токен добавите в программе: трей -> Настройки GitHub...)"
}

# Страница-инструкция с картинками «как открыть программу из трея»
$HelpSrc = Join-Path $SrcDir 'help'
$HelpDir = Join-Path $InstallDir 'help'
if (Test-Path $HelpSrc) {
    Copy-Item -Path $HelpSrc -Destination $HelpDir -Recurse -Force
    Write-Host "Инструкция с картинками скопирована в $HelpDir"
}

# Автозапуск при входе в Windows (Run в реестре текущего пользователя, без админа)
$RunKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
New-ItemProperty -Path $RunKey -Name 'PVZ Ozon (трей)' -Value "`"$DestExe`"" -PropertyType String -Force | Out-Null
Write-Host "Автозапуск при входе в Windows включён."

# Задача «открываться в 07:00» (с пробуждением компьютера, если получится без админа).
# Это подстраховка: основной механизм — сама программа проверяет время каждую минуту
# и при входе в Windows, поэтому даже без этой задачи всё будет работать.
try {
    $action    = New-ScheduledTaskAction -Execute $DestExe -WorkingDirectory $InstallDir
    $trigger   = New-ScheduledTaskTrigger -Daily -At (Get-Date -Hour 7 -Minute 0 -Second 0)
    $settings  = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable `
                    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
                    -ExecutionTimeLimit (New-TimeSpan -Seconds 0)
    $principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive
    Register-ScheduledTask -TaskName 'PVZ Ozon - открытие в 07:00' -Action $action `
        -Trigger $trigger -Settings $settings -Principal $principal -Force -ErrorAction Stop | Out-Null
    Write-Host "Задача на 07:00 создана (с пробуждением компьютера, если это разрешено)."
} catch {
    Write-Warning "Задачу на 07:00 создать не удалось: $($_.Exception.Message). Это не страшно: программа сама откроется в 07:00 или сразу после включения компьютера после 07:00."
}

# Ярлыки: рабочий стол и меню «Пуск»
$WshShell = New-Object -ComObject WScript.Shell
$desktopLnk = Join-Path ([Environment]::GetFolderPath('Desktop')) "ПВЗ Ozon - рабочее время.lnk"
$sc = $WshShell.CreateShortcut($desktopLnk)
$sc.TargetPath = $DestExe
$sc.WorkingDirectory = $InstallDir
$sc.Description = "ПВЗ Ozon - учёт рабочего времени"
$sc.Save()

$startMenuDir = Join-Path ([Environment]::GetFolderPath('Programs')) 'ПВЗ'
New-Item -ItemType Directory -Force -Path $startMenuDir | Out-Null
$startLnk = Join-Path $startMenuDir "ПВЗ Ozon - рабочее время.lnk"
$sc2 = $WshShell.CreateShortcut($startLnk)
$sc2.TargetPath = $DestExe
$sc2.WorkingDirectory = $InstallDir
$sc2.Description = "ПВЗ Ozon - учёт рабочего времени"
$sc2.Save()

# Ярлык инструкции с картинками на рабочем столе (открывает страницу в браузере)
$helpHtml = Join-Path $HelpDir 'help.html'
if (Test-Path $helpHtml) {
    $helpLnk = Join-Path ([Environment]::GetFolderPath('Desktop')) "ПВЗ Ozon - инструкция с картинками.lnk"
    $sch = $WshShell.CreateShortcut($helpLnk)
    $sch.TargetPath = $helpHtml
    $sch.WorkingDirectory = $HelpDir
    $sch.Description = "Как открыть программу ПВЗ из трея (с картинками)"
    $sch.Save()
}

Write-Host ""
Write-Host "ГОТОВО! Программа запускается..." -ForegroundColor Green
Start-Process -FilePath $DestExe -WorkingDirectory $InstallDir

Write-Host ""
Write-Host "Что дальше (один раз на этом компьютере):"
Write-Host "  1. Найдите значок программы в трее (у часов, справа внизу; если значка не видно —"
Write-Host "     нажмите стрелку ^ и перетащите значок на панель, чтобы он был всегда виден)."
Write-Host "  2. Двойной клик по значку -> «Настройки GitHub...» -> вставьте токен -> «Сохранить»."
Write-Host "     Токен получают один раз на сайте (Настройки -> Подключить GitHub), он нужен обоим компьютерам."
Write-Host "  3. Нажмите «Проверить соединение» — должно появиться подтверждение."
Write-Host ""
Write-Host "Как работает: в 07:00 программа откроется сама, сотрудник выберет себя и окно"
Write-Host "свернётся в трей. Время работы вводят из трея в любой момент дня."
