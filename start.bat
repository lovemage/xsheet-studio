@echo off
rem Double-click: open the example project in the editor.  Usage: start.bat [project folder]
cd /d "%~dp0"
set PROJ=%1
if "%PROJ%"=="" set PROJ=examples\milk-tea
python -m xsheet serve "%PROJ%"
pause
