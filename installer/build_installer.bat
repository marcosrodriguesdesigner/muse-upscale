@echo off
REM ============================================================
REM  MUSE UPSCALE — build do instalador (Inno Setup 6)
REM  Gera: ..\..\MUSE_UPSCALE_Setup_1.0.0.exe
REM
REM  Requisitos: Inno Setup 6 instalado.
REM    Se nao estiver: winget install JRSoftware.InnoSetup
REM ============================================================
chcp 65001 >nul
title MUSE UPSCALE - Build do instalador
cd /d "%~dp0"

echo.
echo === MUSE UPSCALE - build do instalador ===
echo.

REM --- localiza o ISCC.exe (compilador do Inno Setup) ---
set "ISCC="
REM Tambem procura no PATH (util quando o Inno Setup esta em pasta customizada).
for /f "delims=" %%I in ('where ISCC 2^>nul') do if not defined ISCC set "ISCC=%%I"
REM Ultimo recurso: procurar no perfil do usuario (ex.: ferramentas de agentes).
if not defined ISCC (
  for /f "delims=" %%I in ('dir /s /b "%USERPROFILE%\.minimax\ISCC.exe" 2^>nul') do if not defined ISCC set "ISCC=%%I"
)
for %%P in (
  "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
  "%ProgramFiles%\Inno Setup 6\ISCC.exe"
  "%ProgramFiles(x86)%\Inno Setup 7\ISCC.exe"
  "%ProgramFiles%\Inno Setup 7\ISCC.exe"
) do (
  if exist %%P if not defined ISCC set "ISCC=%%~P"
)

if not defined ISCC (
  echo ERRO: Inno Setup 6 nao encontrado.
  echo Instale com:  winget install JRSoftware.InnoSetup
  echo ou baixe em:  https://jrsoftware.org/isdl.php
  pause
  exit /b 1
)
echo Inno Setup: "%ISCC%"

REM --- confere o payload ---
if not exist "..\dist\MUSE_UPSCALE\MUSE_UPSCALE.exe" (
  echo ERRO: payload nao encontrado em ..\dist\MUSE_UPSCALE
  echo Rode build_exe.bat antes de gerar o instalador.
  pause
  exit /b 1
)

echo.
echo Compilando o instalador (LZMA2, ~2.3 GB de payload, pode demorar)...
echo.
"%ISCC%" /Q MUSE_UPSCALE.iss
if errorlevel 1 (
  echo.
  echo ERRO: a compilacao do instalador falhou.
  pause
  exit /b 1
)

echo.
echo ============================================================
echo  PRONTO! Instalador gerado em:
echo    %CD%\..\..\MUSE_UPSCALE_Setup_1.0.0.exe
echo.
echo  O instalador e autossuficiente: o PC destino nao precisa
echo  de Python, ffmpeg, CUDA Toolkit nem internet.
echo ============================================================
pause
