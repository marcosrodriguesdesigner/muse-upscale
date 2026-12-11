# MUSE UPSCALE v1.0.0 — Release notes

Upscale de vídeo para **4K 9:16 (2160×3840)** com Real-ESRGAN, interface em
português, fila em lote e modos NVIDIA RTX. Build do Windows com PyInstaller +
Inno Setup.

> Idioma: português (pt-BR).

## Novidades desta versão

### GPU NVIDIA (padrão)
- Build com **`onnxruntime-gpu`**: provedor `CUDAExecutionProvider` ativo.
- Runtimes **CUDA 12/13 + cuDNN 9** incluídos no instalador — o PC de destino
  só precisa de um driver NVIDIA atualizado (não precisa de Python, ffmpeg,
  CUDA Toolkit nem internet).

### Quatro otimizações ativas por padrão
| Otimização | Antes | Depois |
|---|---|---|
| Tile 512 (antes 256) | mais chamadas GPU | menos idas/vindas |
| Lote de 4 tiles por inferência | 1 tile/chamada | 4 tiles/chamada |
| Pipe rawvideo (sem PNGs temporários) | ffmpeg → disco → PIL | ffmpeg → RAM → GPU |
| Codificação NVENC | libx264 na CPU | `h264_nvenc` na GPU |

Numa RTX 3070 Ti: **~1,5 s/frame → ~0,8 s/frame** (clipe de 10 s em ~3–4 min).
Ajuste com `--tile`, `--batch` e `--threads` se precisar economizar VRAM.

### Modos disponíveis
- `auto` — GPU se houver, senão CPU
- `cpu` — somente CPU
- `gpu` — somente GPU (CUDA/DML)
- `lanczos` — prévia rápida, sem IA
- `rtxsvr` — **RTX SVR / VSR da NVIDIA** + DLSS5 neural **depois** do SVR
- `dlss5svr` — DLSS5 neural **antes** do SVR

Os modos `rtxsvr`/`dlss5svr` geram até **2160p de altura** (1214×2160 em
9:16) e exigem o **DLSS 5 Video Player** instalado. Tutorial completo em
[`installer/COMO_OBTER_DLSS5.md`](installer/COMO_OBTER_DLSS5.md).

### Refino DLSS5 2x (DIR)
Checkbox **“Ativar (módulo 2x DIR)”** na seção 5: downscale 2x → filtro
neural → upscale 2x com 1–3 passos, antes da IA ou depois do 4K. Usa o runtime
ComfyUI-DLSS5 (detectado automaticamente).

### Proporção de saída (novo)
Escolha em **9:16** (2160×3840), **1:1** (2160×2160) ou **16:9**
(3840×2160). Por padrão **sem crop**: o vídeo original é preservado por
completo, com barras pretas onde falta imagem. O **crop central** continua
disponível como opção (`--crop` / checkbox “Cortar para caber”).

```bat
MUSE_UPSCALE.exe --input video.mp4 --ratio 1:1
MUSE_UPSCALE.exe --input video.mp4 --ratio 16:9 --crop
```

Vale para os modos Real-ESRGAN (`auto/cpu/gpu`) e `lanczos`. Os modos
`rtxsvr`/`dlss5svr` mantêm a proporção do vídeo de origem (limite do VSR).

### Comparador antes/depois
Botão **“Comparar antes/depois”**: divisória arrastável (wipe), slider de
posição, timeline, play/pause em loop e troca dos vídeos.

### Miniaturas no Windows
As saídas dos modos DLSS5/RTX SVR são convertidas automaticamente para
**H.264**, porque o Explorer não mostra miniaturas de HEVC sem a extensão paga.
Para arquivos antigos: `corrigir_miniaturas.bat` (arraste a pasta para o arquivo).

## Instalação

**Link direto (download puro do .exe):**

https://github.com/marcosrodriguesdesigner/muse-upscale/releases/download/v1.0.0/MUSE_UPSCALE_Setup_1.0.0.exe

1. Baixe **`MUSE_UPSCALE_Setup_1.0.0.exe`** nesta release.
2. Duplo clique; escolha “instalar para todos” ou “apenas para mim”.
3. Opcionalmente marque o atalho na Área de Trabalho.
4. Abra o programa pela Área de Trabalho ou menu Iniciar.

O instalador inclui: `MUSE_UPSCALE.exe`, `_internal\` (Python 3.14, ONNX
Runtime 1.32 GPU, numpy, Pillow), `ffmpeg.exe`, `ffprobe.exe`, modelo
`realesr-general-x4v3.onnx`, DLLs CUDA/cuDNN, `LEIAME.txt`,
`COMO_OBTER_DLSS5.md` e `corrigir_miniaturas.bat/.ps1`.

## Uso rápido

```bat
MUSE_UPSCALE.exe --input video.mp4 --mode auto
MUSE_UPSCALE.exe --input C:\videos --mode gpu --output C:\saida_4K
MUSE_UPSCALE.exe --input video.mp4 --test-frame
MUSE_UPSCALE.exe --input video.mp4 --mode rtxsvr --svr-nr-passes 1
MUSE_UPSCALE.exe --input video.mp4 --mode dlss5svr --svr-nr-passes 1
```

Opções: `--mode`, `--tile`, `--batch`, `--overlap`, `--threads`,
`--test-frame`, `--dlss5`, `--dlss5-passes`, `--dlss5-stage`,
`--sr-height 1080|1440|2160`, `--svr-nr-passes`.

## Requisitos
- Windows 10/11 **64 bits**
- Modo GPU: NVIDIA RTX com driver **610.47+** recomendado (CUDA 13 / cuDNN 9)
- Modo CPU: funciona em qualquer PC, porém muito lento
- Modos `rtxsvr`/`dlss5svr`: DLSS 5 Video Player (externo — ver tutorial)

## Limitações conhecidas
- CPU é lenta: um clipe de 10 s pode levar horas. Use “Testar 1 frame” antes.
- Entradas 1:1 são cortadas para 9:16 (corte central).
- Real-ESRGAN reconstrói detalhe, não inventa conteúdo como modelos de difusão.
- `rtxsvr`/`dlss5svr` não geram 4K (limite de 2160p de altura do VSR).
- O instalador do DLSS 5 Video Player não é redistribuído aqui (projeto de
  terceiros, runtime não assinado).

## Licenças
Real-ESRGAN (BSD-3-Clause), modelo ONNX de Heliosoph, FFmpeg (LGPL/GPL),
PyInstaller (GPL com exceção de bundle), NVIDIA RTX Video SDK / DLSS.
