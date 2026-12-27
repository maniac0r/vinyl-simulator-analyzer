@echo off
rem Vinyl Setup Analyzer - installation of the Python dependencies (Windows).
rem
rem Checks whether the libraries from requirements.txt (numpy, scipy, matplotlib, soundfile, pypdf, sounddevice) are installed in a sufficient version.
rem If everything is there, it does nothing. If something is missing or old, it installs it into the virtual environment .venv in the application folder
rem (the system Python is not changed). Python 3.10+ itself must be installed: https://www.python.org/downloads/
rem When installing Python, turn on "Add python.exe to PATH" and leave "tcl/tk and IDLE" turned on (the graphical interface).
setlocal EnableExtensions
set "APP=%~dp0"
title Vinyl Setup Analyzer - installation

call :findpy
if not defined PYEXE goto :nopython
"%PYEXE%" %PYARG% --version

set "VENVPY=%APP%.venv\Scripts\python.exe"
if exist "%VENVPY%" goto :usevenv

"%PYEXE%" %PYARG% "%APP%tools\check_deps.py"
if not errorlevel 1 goto :allok

echo.
echo Creating the virtual environment .venv - the system Python is not changed ...
"%PYEXE%" %PYARG% -m venv --system-site-packages "%APP%.venv"
if errorlevel 1 goto :venvfail

:usevenv
"%VENVPY%" "%APP%tools\check_deps.py"
if not errorlevel 1 goto :verify
echo.
echo Installing the missing libraries - pip install -r requirements.txt ...
"%VENVPY%" -m pip install --disable-pip-version-check -r "%APP%requirements.txt"
if errorlevel 1 goto :pipfail

:verify
echo.
echo Verifying that the libraries can be loaded ...
"%VENVPY%" "%APP%tools\check_deps.py" --import
if errorlevel 1 goto :fail
goto :done

:allok
echo All required libraries are already installed - nothing to install.
echo.
echo Verifying that the libraries can be loaded ...
"%PYEXE%" %PYARG% "%APP%tools\check_deps.py" --import
if errorlevel 1 goto :fail

:done
echo.
echo Done. To start the application: run.bat
if /i "%~1"=="nopause" exit /b 0
pause
exit /b 0

:nopython
echo ERROR: Python 3.10 or newer was not found.
echo Install it from https://www.python.org/downloads/ - turn on "Add python.exe to PATH" and "tcl/tk and IDLE".
echo Then run install.bat again.
goto :fail

:venvfail
echo ERROR: the virtual environment could not be created.
rmdir /s /q "%APP%.venv" 2>nul
goto :fail

:pipfail
echo ERROR: the installation of the libraries failed - check the internet connection and the output above.
goto :fail

:fail
echo.
if /i "%~1"=="nopause" exit /b 1
pause
exit /b 1

:findpy
rem Finds Python 3.10+: the launcher "py -3", then python, then python3. Result: PYEXE and PYARG.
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
