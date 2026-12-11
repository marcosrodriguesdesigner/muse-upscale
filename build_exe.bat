@echo off
REM ============================================================
REM  MUSE UPSCALE — build do executável (Windows, duplo clique)
REM  Gera: dist\MUSE_UPSCALE\MUSE_UPSCALE.exe
REM
REM  Uso:
REM    build_exe.bat        -> versão NVIDIA (onnxruntime-gpu) — padrão
REM    build_exe.bat cpu    -> versão CPU (onnxruntime)
REM
REM  Requisitos: Python 3.10 a 3.12 instalado e no PATH.
REM  O ffmpeg NÃO vem embutido: depois do build, coloque
REM  ffmpeg.exe e ffprobe.exe na mesma pasta do MUSE_UPSCALE.exe,
REM  ou instale o ffmpeg no PATH. Baixe em:
REM  https://www.gyan.dev/ffmpeg/builds/  (ffmpeg-release-essentials.zip)
REM ============================================================
chcp 65001 >nul
title MUSE UPSCALE - Build do EXE
cd /d "%~dp0"

echo.
echo === MUSE UPSCALE - build do executavel ===
echo.

where python >nul 2>nul
if errorlevel 1 (
  echo ERRO: Python nao encontrado no PATH.
  echo Instale o Python 3.10 a 3.12 em https://www.python.org/downloads/
  echo e marque "Add Python to PATH" na instalacao.
  pause
  exit /b 1
)
python --version

where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo.
  echo AVISO: ffmpeg nao encontrado no PATH.
  echo O EXE vai funcionar, mas voce precisa colocar ffmpeg.exe e
  echo ffprobe.exe na mesma pasta do MUSE_UPSCALE.exe depois do build.
  echo Baixe em: https://www.gyan.dev/ffmpeg/builds/
  echo.
) else (
  echo ffmpeg: OK
)

if not exist venv (
  echo.
  echo Criando ambiente virtual (venv)...
  python -m venv venv
  if errorlevel 1 (
    echo ERRO: nao consegui criar o venv.
    pause
    exit /b 1
  )
)
call venv\Scripts\activate.bat

echo.
echo Atualizando pip e instalando dependencias...
python -m pip install --upgrade pip

if /I "%~1"=="cpu" (
  echo Modo CPU: instalando requirements-cpu...
  pip install onnxruntime numpy Pillow
) else (
  echo Modo GPU (NVIDIA, padrao): instalando onnxruntime-gpu...
  pip install onnxruntime-gpu numpy Pillow
)
if errorlevel 1 (
  echo ERRO: falha ao instalar dependencias.
  pause
  exit /b 1
)

echo.
echo Instalando PyInstaller...
pip install pyinstaller
if errorlevel 1 (
  echo ERRO: falha ao instalar o PyInstaller.
  pause
  exit /b 1
)

echo.
echo Gerando o executavel (PyInstaller)...
pyinstaller --noconfirm muse_upscale.spec
if errorlevel 1 (
  echo ERRO: o PyInstaller falhou. Veja a mensagem acima.
  pause
  exit /b 1
)

echo.
echo ============================================================
echo  PRONTO!
echo  Executavel criado em:
echo    %CD%\dist\MUSE_UPSCALE\MUSE_UPSCALE.exe
echo.
echo  Para usar:
echo    1. Duplo clique em MUSE_UPSCALE.exe (abre a interface).
echo    2. Na primeira vez, o modelo Real-ESRGAN (~5 MB) baixa
echo       sozinho para a pasta models\ ao lado do exe.
echo       (Sem internet, coloque realesr-general-x4v3.onnx em models\)
echo    3. Coloque ffmpeg.exe e ffprobe.exe na mesma pasta do exe,
echo       se o ffmpeg nao estiver instalado no PATH.
echo ============================================================
pause
