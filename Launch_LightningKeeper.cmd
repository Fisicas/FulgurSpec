@echo off
setlocal
cd /d "%~dp0"
set "LK_PY=%LIGHTNINGKEEPER_PYTHON%"
if not defined LK_PY if exist ".venv\Scripts\python.exe" set "LK_PY=%CD%\.venv\Scripts\python.exe"
if not defined LK_PY if defined LIGHTKEEPER_PYTHON set "LK_PY=%LIGHTKEEPER_PYTHON%"
if not defined LK_PY if exist "%USERPROFILE%\.venvs\codex-science-v1\Scripts\python.exe" set "LK_PY=%USERPROFILE%\.venvs\codex-science-v1\Scripts\python.exe"
if defined LK_PY (
    "%LK_PY%" -B -X utf8 -m lightningkeeper
) else (
    py -3.12 -B -X utf8 -m lightningkeeper
)
if errorlevel 1 pause
