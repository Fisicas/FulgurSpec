@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "FS_PY=%FULGURSPEC_PYTHON%"
if not defined FS_PY set "FS_PY=%LIGHTNINGKEEPER_PYTHON%"
if not defined FS_PY if exist ".venv\Scripts\python.exe" set "FS_PY=%CD%\.venv\Scripts\python.exe"
rem The portable runtime's ._pth points specifically to its sibling FulgurSpec folder.
for %%I in ("%CD%") do set "FS_FOLDER=%%~nxI"
if /i "%FS_FOLDER%"=="FulgurSpec" if not defined FS_PY if exist "..\runtime\python312._pth" if exist "..\runtime\python.exe" set "FS_PY=%CD%\..\runtime\python.exe"
if not defined FULGURSPEC_USB_DEPS if not defined LIGHTNINGKEEPER_USB_DEPS if exist "..\usb_deps\seabreeze" set "FULGURSPEC_USB_DEPS=%CD%\..\usb_deps"
if not defined FS_PY if defined LIGHTKEEPER_PYTHON set "FS_PY=%LIGHTKEEPER_PYTHON%"
if not defined FS_PY if exist "%USERPROFILE%\.venvs\codex-science-v1\Scripts\python.exe" set "FS_PY=%USERPROFILE%\.venvs\codex-science-v1\Scripts\python.exe"
if defined FS_PY (
    "%FS_PY%" -B -X utf8 -m fulgurspec %*
) else (
    py -3.12 -B -X utf8 -m fulgurspec %*
)
set "FS_RESULT=%ERRORLEVEL%"
popd
if not "%FS_RESULT%"=="0" if "%~1"=="" pause
exit /b %FS_RESULT%
