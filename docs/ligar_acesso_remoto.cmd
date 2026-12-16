@echo off
setlocal
rem Liga o acesso remoto (Remote Control do Claude Code) ao MCP SQL deste computador.
rem Uso: clique duas vezes. Opcional: ligar_acesso_remoto.cmd "Outro nome da sessao"
rem Guarde este arquivo FORA da pasta das sessoes (C:\CEOSoftware\consultas): as sessoes podem alterar os arquivos de la.

set "NOME=ERP escritorio"
if not "%~1"=="" set "NOME=%~1"
set "PASTA=C:\CEOSoftware\consultas"
title Acesso remoto - %NOME%

rem 1. Nao rodar como administrador: as sessoes abertas pelo celular teriam direitos de administrador
net session >nul 2>&1
if %errorlevel%==0 (
    echo.
    echo ERRO: esta janela esta como Administrador.
    echo Feche e abra o arquivo com clique duplo normal, sem "Executar como administrador".
    echo.
    pause
    exit /b 1
)

rem 2. Localizar o Claude Code
set "CLAUDE="
for /f "delims=" %%c in ('where claude 2^>nul') do if not defined CLAUDE set "CLAUDE=%%c"
if not defined CLAUDE if exist "%USERPROFILE%\.local\bin\claude.exe" set "CLAUDE=%USERPROFILE%\.local\bin\claude.exe"
if not defined CLAUDE (
    echo.
    echo ERRO: Claude Code nao encontrado neste usuario do Windows.
    echo Instale o Claude Code ou veja o passo 1 do REMOTO_desktop.txt.
    echo.
    pause
    exit /b 1
)

rem 3. Pasta vazia so para as sessoes remotas
if not exist "%PASTA%" mkdir "%PASTA%"
cd /d "%PASTA%" || (echo ERRO: nao foi possivel abrir %PASTA% & pause & exit /b 1)

echo.
echo Acesso remoto: sessao "%NOME%" na pasta %PASTA%
echo - Responda y nas perguntas de confianca e de ativacao (so na primeira vez).
echo - Deixe esta janela aberta. Tecla espaco mostra o QR code. Ctrl+C desliga.
echo - No celular: app Claude, aba Code, sessao "%NOME%".
echo.

"%CLAUDE%" remote-control --name "%NOME%"

echo.
echo Acesso remoto desligado.
pause
