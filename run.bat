@echo off
rem Vinyl Setup Analyzer - launcher (Windows). Without parameters it opens the graphical interface, parameters are passed on to the program:
rem   run.bat                                    the application window
rem   run.bat list                               the list of LPs and tracks
rem   run.bat side --lp ap --sides AB both.wav   analysis of a whole side without graphics
rem If libraries are missing, install.bat runs first by itself. The .venv in the application folder is used if it exists; otherwise the system Python.
setlocal EnableExtensions
set "APP=%~dp0"

set "PYEXE="
set "PYARG="
if exist "%APP%.venv\Scripts\python.exe" set "PYEXE=%APP%.venv\Scripts\python.exe"
if not defined PYEXE call :findpy
if not defined PYEXE goto :nopython

"%PYEXE%" %PYARG% "%APP%tools\check_deps.py"
if not errorlevel 1 goto :start

echo.
echo Missing or outdated libraries - starting the installation ...
call "%APP%install.bat" nopause
if errorlevel 1 goto :fail
if exist "%APP%.venv\Scripts\python.exe" set "PYARG="
if exist "%APP%.venv\Scripts\python.exe" set "PYEXE=%APP%.venv\Scripts\python.exe"

:start
rem No cd into the application folder: relative paths to WAV files in the parameters are valid from where you run the script.
if defined PYTHONPATH set "PYTHONPATH=%APP%;%PYTHONPATH%"
if not defined PYTHONPATH set "PYTHONPATH=%APP%"
"%PYEXE%" %PYARG% -m vsa %*
exit /b %ERRORLEVEL%

:nopython
echo ERROR: Python 3.10 or newer was not found.
echo Install it from https://www.python.org/downloads/ - turn on "Add python.exe to PATH" and "tcl/tk and IDLE".
goto :fail

:fail
echo.
pause
exit /b 1

:findpy
set "PYEXE="
set "PYARG="
py -3 "%APP%tools\check_deps.py" --pyver >nul 2>nul
if not errorlevel 1 (
    set "PYEXE=py"
    set "PYARG=-3"
    goto :eof
)
python "%APP%tools\check_deps.py" --pyver >nul 2>nul
if not errorlevel 1 (
    set "PYEXE=python"
    goto :eof
)
python3 "%APP%tools\check_deps.py" --pyver >nul 2>nul
if not errorlevel 1 set "PYEXE=python3"
goto :eof
