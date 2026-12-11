@echo off
chcp 65001 >nul
title Corrigir miniaturas de video (HEVC -> H.264)
cd /d "%~dp0"

set "PASTA=%~1"
if "%PASTA%"=="" (
  echo Arraste a PASTA com os videos para este arquivo,
  echo ou cole o caminho da pasta abaixo e pressione Enter.
  echo.
  set /p "PASTA=Caminho da pasta: "
)

if "%PASTA%"=="" (
  echo Nenhuma pasta informada.
  pause
  exit /b 1
)

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0corrigir_miniaturas.ps1" -Pasta "%PASTA%"
echo.
pause
