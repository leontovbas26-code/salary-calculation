@echo off
setlocal
cd /d "%~dp0"
echo Cleaning tray build artifacts...
if exist dist rmdir /s /q dist
if exist build rmdir /s /q build
del /q *.spec 2>nul
del /q *.exe 2>nul
for /d /r %%D in (__pycache__) do rmdir /s /q "%%D" 2>nul
echo Done. Built apps removed.
pause
