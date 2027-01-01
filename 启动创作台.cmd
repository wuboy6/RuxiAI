@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
title RuxiAI Studio
call scripts\windows-python.cmd -B scripts\ruxiai.py serve --studio --demo
if errorlevel 1 (
  echo 如果剧本库已经打开，请从剧本库进入创作台。否则请确认已完整解压，并安装了 Python 3.11 或更高版本。
  pause
)
endlocal
