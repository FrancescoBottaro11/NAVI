@echo off
chcp 65001 >nul
title Navi
cd /d "%~dp0"
if not exist "scripts\avvia.py" goto nonestratto
set "PATH=%PATH%;%LOCALAPPDATA%\Programs\Python\Launcher;%LOCALAPPDATA%\Programs\Python\Python313;%ProgramFiles%\nodejs"

call :trovapython
where node >nul 2>nul
if errorlevel 1 set MANCANODE=1
if defined PY if not defined MANCANODE goto avvia

echo Per funzionare Navi ha bisogno di Python e Node.js, due programmi gratuiti.
echo Su questo computer ne manca almeno uno: posso installarlo io.
echo Se Windows chiede il permesso, rispondi di si.
echo.
echo Premi un tasto per continuare, oppure chiudi questa finestra.
pause >nul
where winget >nul 2>nul
if errorlevel 1 goto amano
if not defined PY winget install -e --id Python.Python.3.13 --scope user --accept-package-agreements --accept-source-agreements
if defined MANCANODE winget install -e --id OpenJS.NodeJS.LTS --accept-package-agreements --accept-source-agreements
call :trovapython
where node >nul 2>nul
if errorlevel 1 goto amano
if not defined PY goto amano

:avvia
%PY% scripts\avvia.py %*
goto fine

:trovapython
set "PY="
for %%v in (3.13 3.12 3.14 3.11) do if not defined PY py -%%v -c "import sys" >nul 2>nul && set "PY=py -%%v"
if not defined PY python -c "import sys; sys.exit(not (3, 11) <= sys.version_info[:2] <= (3, 14))" >nul 2>nul && set "PY=python"
exit /b 0

:nonestratto
echo Prima estrai la cartella: tasto destro sul file zip, "Estrai tutto".
echo Poi apri la cartella estratta e fai doppio clic su avvia.
goto fine

:amano
echo.
echo Non sono riuscito a installarli da solo. Scaricali da qui, poi riapri avvia:
echo   Python: https://www.python.org/downloads/   ^(spunta "Add python.exe to PATH"^)
echo   Node.js: https://nodejs.org/

:fine
echo.
pause
