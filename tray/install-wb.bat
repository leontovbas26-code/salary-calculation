@echo off
chcp 65001 >nul
title Установка трей-программы ПВЗ WB
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-wb.ps1"
echo.
pause
