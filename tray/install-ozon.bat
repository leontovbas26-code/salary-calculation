@echo off
chcp 65001 >nul
title Установка трей-программы ПВЗ Ozon
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-ozon.ps1"
echo.
pause
