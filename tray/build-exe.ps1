# Сборка трей-программ ПВЗ: PVZ-WB.exe и PVZ-Ozon.exe.
# Запускается из build-exe.bat (или напрямую: powershell -File build-exe.ps1).
# Логика специально живёт здесь, а не в .bat: PowerShell нормально читает
# файл из репозитория, а cmd.exe ломается о концы строк и скобки в .bat.
Set-Location -LiteralPath $PSScriptRoot

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host " Сборка двух .exe: PVZ-WB.exe и PVZ-Ozon.exe"
Write-Host " Нужен установленный Python (python.org, при установке"
Write-Host " поставить галочку `"Add Python to PATH`")."
Write-Host "============================================================"
Write-Host ""

$pythonCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $pythonCmd) {
    Write-Host "ОШИБКА: Python не найден." -ForegroundColor Red
    Write-Host "Установите Python с сайта https://www.python.org/downloads/"
    Write-Host "и при установке поставьте галочку `"Add Python to PATH`","
    Write-Host "затем запустите build-exe.bat снова."
    exit 1
}

$ver = (& python --version 2>&1 | Select-Object -First 1)
if ("$ver" -notmatch '^Python 3\.') {
    Write-Host "ОШИБКА: команда python работает неправильно (ответ: $ver)." -ForegroundColor Red
    Write-Host "Похоже, находится заглушка Microsoft Store, а не настоящий Python."
    Write-Host "Установите Python с https://www.python.org/downloads/ с галочкой `"Add Python to PATH`","
    Write-Host "затем запустите build-exe.bat снова."
    exit 1
}
Write-Host "Найден Python: $ver"
Write-Host ""

Write-Host "Устанавливаю нужные пакеты (PyInstaller, pystray, Pillow)..."
& python -m pip install --upgrade pip pyinstaller pystray Pillow
if ($LASTEXITCODE -ne 0) {
    Write-Host "ОШИБКА при установке пакетов. Проверьте интернет и запустите снова." -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "Собираю PVZ-WB.exe (компьютер WB)..."
& python -m PyInstaller --noconfirm --onefile --windowed --name PVZ-WB --icon icon-wb.ico --add-data "help;help" --add-data "icon-wb.ico;." pvz_wb_main.py
if (($LASTEXITCODE -ne 0) -or (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'dist\PVZ-WB.exe')))) {
    Write-Host "ОШИБКА сборки PVZ-WB.exe. Смотрите сообщение выше." -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "Собираю PVZ-Ozon.exe (компьютер Ozon)..."
& python -m PyInstaller --noconfirm --onefile --windowed --name PVZ-Ozon --icon icon-ozon.ico --add-data "help;help" --add-data "icon-ozon.ico;." pvz_ozon_main.py
if (($LASTEXITCODE -ne 0) -or (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'dist\PVZ-Ozon.exe')))) {
    Write-Host "ОШИБКА сборки PVZ-Ozon.exe. Смотрите сообщение выше." -ForegroundColor Red
    exit 1
}

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host " ГОТОВО! Файлы лежат в папке dist:"
Write-Host "   dist\PVZ-WB.exe    - для компьютера WB"
Write-Host "   dist\PVZ-Ozon.exe  - для компьютера Ozon"
Write-Host ""
Write-Host " Дальше: скопируйте PVZ-WB.exe вместе с install-wb.bat,"
Write-Host " install-wb.ps1 и папкой help на компьютер WB и запустите"
Write-Host " install-wb.bat. Аналогично для Ozon. Подробно - в README.md."
Write-Host "============================================================"
