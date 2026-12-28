@echo off
rem DroidPulse - atalho de instalacao no Windows.
rem Uso: Install-DroidPulse.bat [-Check | -DryRun | -Yes | ...]
rem Sem argumentos, abre o instalador interativo (pede confirmacao p/ winget).
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install-DroidPulse.ps1" %*
set "EXITCODE=%ERRORLEVEL%"
if not "%EXITCODE%"=="0" (
  echo.
  echo Instalador terminou com erro %EXITCODE%. Veja as mensagens acima.
  pause
)
exit /b %EXITCODE%
