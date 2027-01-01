@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
call scripts\windows-python.cmd -B scripts\ruxiai.py play demo\signal-room.ruxipack --players 2 --open --quiet
if errorlevel 1 (
  echo 没能打开试玩。请确认已完整解压，保留了原来的目录结构，并安装了 Python 3.11 或更高版本。
  pause
)
