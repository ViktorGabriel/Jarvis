@echo off
setlocal
cd /d "%~dp0"
title Jarvis

where node >nul 2>&1
if errorlevel 1 (
    echo [ERRO] Node.js nao encontrado. Instale a versao 22.12 ou mais nova: https://nodejs.org
    goto erro
)

REM 1. Ambiente Python (so instala o que falta)
if not exist "venv\Scripts\python.exe" (
    echo Criando o ambiente Python...
    py -3 -m venv venv 2>nul || python -m venv venv
)
if not exist "venv\Scripts\python.exe" (
    echo [ERRO] Python 3.12 ou mais novo nao encontrado: https://www.python.org/downloads
    goto erro
)
REM Reinstala quando core\requirements.txt muda desde a ultima instalacao
fc /b core\requirements.txt venv\requirements.installed >nul 2>&1
if errorlevel 1 (
    echo Instalando as dependencias do nucleo...
    venv\Scripts\python.exe -m pip install -r core\requirements.txt
    if errorlevel 1 goto erro
    copy /y core\requirements.txt venv\requirements.installed >nul
)

REM 2. Configuracao
if not exist ".env" (
    copy ".env.example" ".env" >nul
    echo Criei o arquivo .env. Preencha GEMINI_API_KEY para o Jarvis responder perguntas livres.
    notepad ".env"
)

REM 3. Interface
cd hud
if not exist "node_modules\vite" (
    echo Instalando as dependencias da interface...
    call npm install
    if errorlevel 1 goto erro
)
if not exist "node_modules\electron\dist\electron.exe" (
    echo Baixando o Electron...
    node node_modules\electron\install.js
    if errorlevel 1 goto erro
)
echo Preparando a interface...
call npm run build >nul
if errorlevel 1 (
    call npm run build
    goto erro
)

REM O HUD inicia o nucleo Python e o encerra ao sair
start "" "node_modules\electron\dist\electron.exe" .
exit /b 0

:erro
echo.
echo O Jarvis nao foi iniciado. Pressione uma tecla para fechar.
pause >nul
exit /b 1
