@echo off
setlocal
cd /d "%~dp0"
python -m tools.android_usb
if errorlevel 3 goto done
if errorlevel 2 goto pair
if errorlevel 1 goto done
:pair
python -m tools.pair_android
:done
pause
