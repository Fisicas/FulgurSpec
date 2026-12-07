@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "FS_BOOT=%FULGURSPEC_PYTHON%"
if not defined FS_BOOT if exist "..\runtime\python312._pth" set "FS_BOOT=%CD%\..\runtime\python.exe"
if not defined FS_BOOT if exist ".venv\Scripts\python.exe" set "FS_BOOT=%CD%\.venv\Scripts\python.exe"
if defined FS_BOOT (
    "%FS_BOOT%" -B -X utf8 "%CD%\tools\station_update.py" %*
) else (
    py -3.12 -B -X utf8 "%CD%\tools\station_update.py" %*
)
set "FS_CODE=%ERRORLEVEL%"
popd
if not "%FS_CODE%"=="0" if "%~1"=="" pause
exit /b %FS_CODE%
