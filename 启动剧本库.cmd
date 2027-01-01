@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
title RuxiAI
call scripts\windows-python.cmd -B scripts\ruxiai.py serve --demo --choose --open
if errorlevel 1 (
  echo 剧本库没能启动。请先完整解压，确认已安装 Python 3.11 或更高版本。如果剧本库已经打开，请回到原窗口。
  pause
)
endlocal
