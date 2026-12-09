@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Starting Quark Promo Console...
python main.py
if errorlevel 1 pause
