@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Сборка трей-программ ПВЗ (WB и Ozon)

echo ============================================================
echo  Сборка двух .exe: PVZ-WB.exe и PVZ-Ozon.exe
echo  Нужен установленный Python (python.org, при установке
echo  поставить галочку "Add Python to PATH").
echo ============================================================
echo.

where python >nul 2>nul
if errorlevel 1 (
  echo ОШИБКА: Python не найден. Установите Python с сайта
  echo https://www.python.org/downloads/ и при установке поставьте
  echo галочку "Add Python to PATH", затем запустите этот файл снова.
  pause
  exit /b 1
)

echo Устанавливаю нужные пакеты (PyInstaller, pystray, Pillow)...
python -m pip install --upgrade pip pyinstaller pystray Pillow
if errorlevel 1 (
  echo ОШИБКА при установке пакетов. Проверьте интернет и запустите снова.
  pause
  exit /b 1
)

echo.
echo Собираю PVZ-WB.exe (компьютер WB)...
python -m PyInstaller --noconfirm --onefile --windowed --name PVZ-WB --icon "%~dp0icon-wb.ico" pvz_wb_main.py
if errorlevel 1 (
  echo ОШИБКА сборки PVZ-WB.exe. Смотрите сообщение выше.
  pause
  exit /b 1
)

echo.
echo Собираю PVZ-Ozon.exe (компьютер Ozon)...
python -m PyInstaller --noconfirm --onefile --windowed --name PVZ-Ozon --icon "%~dp0icon-ozon.ico" pvz_ozon_main.py
if errorlevel 1 (
  echo ОШИБКА сборки PVZ-Ozon.exe. Смотрите сообщение выше.
  pause
  exit /b 1
)

echo.
echo ============================================================
echo  ГОТОВО! Файлы лежат в папке dist:
echo    dist\PVZ-WB.exe    - для компьютера WB
echo    dist\PVZ-Ozon.exe  - для компьютера Ozon
echo.
echo  Дальше: скопируйте PVZ-WB.exe вместе с install-wb.bat
echo  и install-wb.ps1 на компьютер WB и запустите install-wb.bat.
echo  Аналогично для Ozon. Подробно - в README.md в этой папке.
echo ============================================================
pause
