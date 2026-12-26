@echo off
chcp 65001 >nul
cd /d "%~dp0"
for %%v in (3.13 3.12 3.14 3.11) do (
  py -%%v -c "" >nul 2>nul && (
    py -%%v scripts\avvia.py %*
    goto fine
  )
)
python -c "" >nul 2>nul && (
  python scripts\avvia.py %*
  goto fine
)
echo Serve Python 3.11 o piu recente: https://www.python.org/downloads/
echo Durante l'installazione spunta "Add python.exe to PATH".
:fine
pause
