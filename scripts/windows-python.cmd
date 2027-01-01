@echo off
setlocal
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONUTF8=1"
set "RX_INTERPRETER="
if defined RUXIAI_PYTHON call :check "%RUXIAI_PYTHON%"
if not defined RX_INTERPRETER for /f "delims=" %%P in ('where.exe python.exe 2^>nul') do call :check "%%P"
if not defined RX_INTERPRETER for /f "delims=" %%P in ('where.exe conda.exe 2^>nul') do call :check "%%~dpP..\python.exe"
if defined RX_INTERPRETER goto run
py -3 -B -c "import sys,sqlite3;sys.exit(sys.version_info[:2] < (3,11))" >nul 2>&1
if errorlevel 1 exit /b 2
py -3 %*
exit /b %errorlevel%
:run
"%RX_INTERPRETER%" %*
exit /b %errorlevel%
:check
if defined RX_INTERPRETER exit /b 0
if not exist "%~f1" exit /b 0
if /i "%~dp1"=="%LOCALAPPDATA%\Microsoft\WindowsApps\" exit /b 0
"%~f1" -B -c "import sys,sqlite3;sys.exit(sys.version_info[:2] < (3,11))" >nul 2>&1
if not errorlevel 1 set "RX_INTERPRETER=%~f1"
exit /b 0
