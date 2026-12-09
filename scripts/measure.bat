@echo off
rem Pomiar zuzycia zasobow: measure.bat [czas_s=300] [co_ile_s=5] [etykieta=pomiar]
setlocal
set "D=%~1"
if "%D%"=="" set "D=300"
set "I=%~2"
if "%I%"=="" set "I=5"
set "L=%~3"
if "%L%"=="" set "L=pomiar"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0measure.ps1" -Duration %D% -Interval %I% -Label "%L%"
exit /b %errorlevel%
