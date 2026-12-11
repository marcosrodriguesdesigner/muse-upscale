# MUSE UPSCALE — instalador para Windows

Instalador **autossuficiente** do MUSE UPSCALE 1.0.0: um único `.exe` que leva
o programa inteiro para o PC de destino.

## O que é

| Arquivo | O que é |
|---|---|
| `MUSE_UPSCALE_Setup_1.0.0.exe` | O instalador (pronto, testado) |
| `muse-upscale\installer\MUSE_UPSCALE.iss` | O script do Inno Setup (fonte do instalador) |
| `muse-upscale\installer\build_installer.bat` | Recompila o instalador (duplo clique) |
| `muse-upscale\installer\LEIAME.txt` | Manual que vai instalado junto do programa |
| `muse-upscale\installer\*.bmp`, `*.ico` | Ícone e painel do assistente |

## Como instalar

1. Copie `MUSE_UPSCALE_Setup_1.0.0.exe` para o PC de destino.
2. Duplo clique. O assistente oferece **"Instalar para todos os usuários"**
   (Program Files) ou **"apenas para mim"** (sem pedir elevação).
3. No fim, optionally **Executar o MUSE UPSCALE**.

Depois da instalação:
- atalho na **Área de Trabalho** e no **menu Iniciar** (a opção de criar o
  atalho na área de trabalho vem marcada por padrão e pode ser desmarcada);
- entrada em **Painel de Controle › Programas › MUSE UPSCALE** (com desinstalador);
- opção de desinstalar pelo menu Iniciar.

## O PC de destino NÃO precisa de

- ❌ Python — o runtime (3.14) já está embutido
- ❌ ffmpeg — `ffmpeg.exe` e `ffprobe.exe` vão junto
- ❌ CUDA Toolkit — só as DLLs de runtime vão junto
- ❌ internet — o modelo Real-ESRGAN (~5 MB) já vem instalado
- ❌ ONNX Runtime — já embutido

Só precisa de um **driver NVIDIA** para o modo GPU. Sem GPU NVIDIA, o modo CPU
funciona (bem mais lento).

> Os modos `rtxsvr` e `dlss5svr` são a exceção: eles chamam o
> **DLSS 5 Video Player** instalado no PC (`dlss5-convert.exe`). Esse programa
> externo **não** vem no instalador — é necessário tê-lo nesses modos.
> O tutorial passo a passo está em `installer\COMO_OBTER_DLSS5.md` e também
> é instalado na pasta do programa.
> A saída desses modos é convertida para H.264 automaticamente para que as
> miniaturas funcionem no Windows.

## O que é instalado (2,3 GB)

```
MUSE_UPSCALE.exe        programa (GUI + CLI)
_internal\              Python 3.14, ONNX Runtime 1.32 (GPU), numpy, PIL
ffmpeg.exe ffprobe.exe  ferramentas de vídeo
models\                 realesr-general-x4v3.onnx (modelo Real-ESRGAN)
*.dll                   runtimes CUDA 12/13 e cuDNN 9
```

### Detalhe importante sobre as DLLs do CUDA

O build usa **ONNX Runtime 1.32**, que é **CUDA 13** (`cublas64_13.dll` /
`cublasLt64_13.dll`, dentro de `_internal`). O **cuDNN 9** empacotado é a build
para **CUDA 12**, então ele carrega `cublasLt64_12.dll` (na raiz da instalação).
As duas pilhas coexistem no mesmo processo — isso foi verificado com o
**rastreamento de DLLs carregadas em tempo de execução**, não por suposição.

> Driver NVIDIA **r580 ou mais novo** é recomendado para o modo GPU. O
> instalador avisa se detectar um driver antigo. O modo CPU não tem esse
> requisito.

## Testes executados

O instalador foi validado de ponta a ponta nesta máquina (Windows 10 Pro
22H2, RTX 3070 Ti, driver 617.14):

- instalação silenciosa → OK
- todos os arquivos presentes (exe, ffmpeg, modelo, ONNX Runtime, CUDA 13, cuDNN 9) → OK
- entrada em "Adicionar ou Remover Programas" com versão 1.0.0 → OK
- atalhos no menu Iniciar e na Área de Trabalho → OK
- **programa instalado** executando `--mode gpu --test-frame` → `CUDAExecutionProvider` ativo, 1 frame em ~12 s → OK
- desinstalação → remove arquivos, atalhos e registro → OK

Antes disso, o build empacotado foi testado diretamente (sem instalar):

- **modo GPU**: `Provedores ONNX disponíveis: ['TensorrtExecutionProvider',
  'CUDAExecutionProvider', 'CPUExecutionProvider']`, 1 frame em 12,09 s
- **rastreamento de DLLs carregadas em tempo de execução** — o que provou
  que as duas pilhas de CUDA são mesmo necessárias (e que não há peso morto):
  ```
  cublas64_13.dll          cublasLt64_13.dll     (ONNX Runtime 1.32 / CUDA 13)
  cublasLt64_12.dll        cudnn64_9.dll + cudnn_*.dll   (cuDNN 9 / build CUDA 12)
  ```
  Note que `cublas64_12.dll` e `cudart64_12.dll` **não** são carregados em
  tempo de execução. Eles foram mantidos no pacote por segurança (113 MB),
  já que o instalador entrega exatamente o build que foi testado aqui.
- **interface gráfica**: abre com o título `MUSE UPSCALE — vídeo para 4K`

### Nota sobre o compilador

O ISCC 6.7.3 usa o identificador de arquitetura `x64os` (Windows 64 bits).
Versões anteriores do script usavam `x64`, que a partir da 6.7.3 é marcado
como obsoleto e substituído automaticamente por `x64os` — mesmo comportamento.

## Recompilar (após mexer no programa)

```bat
cd muse-upscale
build_exe.bat            REM gera dist\MUSE_UPSCALE\ (PyInstaller)
cd installer
build_installer.bat      REM gera MUSE_UPSCALE_Setup_1.0.0.exe
```

Requer Python 3.10+ e Inno Setup 6 (`winget install JRSoftware.InnoSetup`).

## Licenças

- Real-ESRGAN — Xintao Wang et al., BSD-3-Clause
  (https://github.com/xinntao/Real-ESRGAN)
- Exportação ONNX do modelo: https://huggingface.co/Heliosoph/realesrgan-onnx
- FFmpeg — build estático (https://www.gyan.dev/ffmpeg/builds/), LGPL/GPL
- PyInstaller — GPL com exceção de bundle
