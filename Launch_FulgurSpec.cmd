@echo off
setlocal
pushd "%~dp0" || exit /b 1
set "FS_PY=%FULGURSPEC_PYTHON%"
if not defined FS_PY set "FS_PY=%LIGHTNINGKEEPER_PYTHON%"
if not defined FS_PY if exist ".venv\Scripts\python.exe" set "FS_PY=%CD%\.venv\Scripts\python.exe"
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
