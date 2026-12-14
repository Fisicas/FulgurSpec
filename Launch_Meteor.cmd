@echo off
call "%~dp0Launch_FulgurSpec.cmd" --meteor %*
if errorlevel 1 pause
