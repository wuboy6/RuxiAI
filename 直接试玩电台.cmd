@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
title RuxiAI Midnight Radio
call scripts\windows-python.cmd -B -S scripts\ruxiai.py play demo\radio.ruxipack --players 2 --open --quiet
if errorlevel 1 (
  echo 没能打开电台。请确认压缩包已完整解压，并安装了 Python 3.11 或更高版本。
  pause
)
endlocal
