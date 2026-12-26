@echo off
setlocal
cd /d "%~dp0"
python -m tools.pair_android
pause
