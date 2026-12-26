@echo off
chcp 65001 >nul
title NAVI
cd /d "%~dp0"
if not exist "scripts\start.py" goto notextracted
set "PATH=%PATH%;%LOCALAPPDATA%\Programs\Python\Launcher;%LOCALAPPDATA%\Programs\Python\Python313;%ProgramFiles%\nodejs"

call :findpython
where node >nul 2>nul
if errorlevel 1 set NONODE=1
if defined PY if not defined NONODE goto start

echo NAVI needs Python and Node.js, two free programs.
echo At least one is missing on this computer: I can install it.
echo If Windows asks for permission, answer yes.
echo.
echo Press a key to continue, or close this window.
pause >nul
where winget >nul 2>nul
if errorlevel 1 goto byhand
if not defined PY winget install -e --id Python.Python.3.13 --scope user --accept-package-agreements --accept-source-agreements
if defined NONODE winget install -e --id OpenJS.NodeJS.LTS --accept-package-agreements --accept-source-agreements
call :findpython
where node >nul 2>nul
if errorlevel 1 goto byhand
if not defined PY goto byhand

:start
%PY% scripts\start.py %*
 goto end

:findpython
set "PY="
for %%v in (3.13 3.12 3.14 3.11) do if not defined PY py -%%v -c "import sys" >nul 2>nul && set "PY=py -%%v"
if not defined PY python -c "import sys; sys.exit(not (3, 11) <= sys.version_info[:2] <= (3, 14))" >nul 2>nul && set "PY=python"
exit /b 0

:notextracted
echo Extract the folder first: right click the zip file, "Extract all".
echo Then open the extracted folder and double click start.
 goto end

:byhand
echo.
echo I could not install them. Download them here, then open start again:
echo   Python: https://www.python.org/downloads/   ^(tick "Add python.exe to PATH"^)
echo   Node.js: https://nodejs.org/

:end
echo.
pause
