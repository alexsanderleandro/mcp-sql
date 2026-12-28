@echo off
rem ============================================================
rem  Atalho para desinstalar o MCP SQL CEOSoftware sem esbarrar na
rem  Execution Policy do PowerShell. Um .cmd nao sofre a politica
rem  de execucao e repassa os parametros (%*) ao desinstalar.ps1.
rem  Uso:  .\desinstalar.cmd  [parametros do desinstalar.ps1]
rem ============================================================
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0desinstalar.ps1" %*
set "rc=%ERRORLEVEL%"
if "%~1"=="" pause
exit /b %rc%
