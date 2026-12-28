@echo off
rem ============================================================
rem  Atalho para instalar o MCP SQL CEOSoftware sem esbarrar na
rem  Execution Policy do PowerShell. Um .cmd nao sofre a politica
rem  de execucao e repassa os parametros (%*) ao instalar.ps1.
rem  Uso:  .\instalar.cmd  [parametros do instalar.ps1]
rem ============================================================
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar.ps1" %*
set "rc=%ERRORLEVEL%"
if "%~1"=="" pause
exit /b %rc%
