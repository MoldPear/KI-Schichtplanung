@echo off
setlocal
cd /d "%~dp0"
if errorlevel 1 goto folder_error
if not exist "scripts\start_app.py" goto files_error

rem Prefer the project's own environment. All paths may contain spaces.
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import sys,struct; sys.exit(0 if sys.version_info[:2] == (3,12) and struct.calcsize('P') == 8 else 1)" >nul 2>&1
    if not errorlevel 1 (
        ".venv\Scripts\python.exe" "scripts\start_app.py" %*
        goto finished
    )
)
if defined KI_PLAN_PYTHON (
    "%KI_PLAN_PYTHON%" -c "import sys,struct; sys.exit(0 if sys.version_info[:2] == (3,12) and struct.calcsize('P') == 8 else 1)" >nul 2>&1
    if errorlevel 1 (
        echo FEHLER: KI_PLAN_PYTHON verweist nicht auf ein lauffaehiges Python 3.12 mit 64 Bit.
        goto failed
    )
    "%KI_PLAN_PYTHON%" "scripts\start_app.py" %*
    goto finished
)
py -3.12 -c "import struct,sys; sys.exit(0 if struct.calcsize('P') == 8 else 1)" >nul 2>&1
if not errorlevel 1 (
    py -3.12 "scripts\start_app.py" %*
    goto finished
)
python -c "import sys,struct; sys.exit(0 if sys.version_info[:2] == (3,12) and struct.calcsize('P') == 8 else 1)" >nul 2>&1
if not errorlevel 1 (
    python "scripts\start_app.py" %*
    goto finished
)
if exist "%LocalAppData%\Programs\Python\Python312\python.exe" (
    "%LocalAppData%\Programs\Python\Python312\python.exe" "scripts\start_app.py" %*
    goto finished
)
echo.
echo FEHLER: Python 3.12 mit 64 Bit wurde nicht gefunden.
echo Bitte Python 3.12 von https://www.python.org/downloads/windows/ installieren.
echo Eine Installation nur fuer das eigene Benutzerkonto genuegt.
echo Alternativ KI_PLAN_PYTHON auf den vollstaendigen Pfad zu python.exe setzen.
goto failed

:folder_error
echo FEHLER: Der Projektordner konnte nicht geoeffnet werden.
goto failed
:files_error
echo FEHLER: scripts\start_app.py fehlt. Bitte den vollstaendigen Abgabeordner verwenden.
goto failed
:finished
if errorlevel 1 goto failed
endlocal
exit /b 0
:failed
echo.
echo Der Start wurde abgebrochen. Die Fehlermeldung steht oberhalb.
pause
endlocal
exit /b 1
