# MUSE UPSCALE

**Download direto do instalador (Windows):**  
https://github.com/marcosrodriguesdesigner/muse-upscale/releases/download/v1.0.0/MUSE_UPSCALE_Setup_1.0.0.exe

**Repositório:** https://github.com/marcosrodriguesdesigner/muse-upscale  
**Release (notas):** https://github.com/marcosrodriguesdesigner/muse-upscale/releases/tag/v1.0.0

Upscale de vídeo para **4K 9:16 (2160x3840)** com Real-ESRGAN — com interface
gráfica em português, fila em lote, modo CPU e modo GPU. A saída é **sempre
em 4K**.

Feito para os vídeos da série drift blackout (originais 1:1 de 960x960 ou
9:16 de 720x1280, 10 segundos, 24 fps), mas funciona com qualquer vídeo.

> Exceções: o modo `rtxsvr` usa o RTX SVR/VSR da NVIDIA e limita a saída a
> **2160p de altura** (ex.: 1214x2160 em 9:16). Com `--ratio`, a saída pode ser
> 9:16 (2160x3840), 1:1 (2160x2160) ou 16:9 (3840x2160).

## O que ele faz

1. **Geometria:** o vídeo vai para o tamanho de trabalho 540x960.
   - Entrada 1:1 → corte central para 9:16 (de 960x960: `crop=540:960:210:0`).
   - Entrada já 9:16 → só redimensiona com Lanczos para 540x960.
   - Outro aspecto → corte central para 9:16 e depois redimensiona.
2. **Enhancer (IA):** Real-ESRGAN `realesr-general-x4v3` (SRVGGNetCompact, 4x)
   via ONNX Runtime, quadro a quadro, em tiles (padrão: tile 256,
   sobreposição 32). É ele que reconstrói o detalhe — **não há Lanczos 4x
   depois dele**. Saída: 2160x3840.
3. **Montagem:** vídeo final em libx264, crf 18, preset veryfast, áudio
   copiado do original, fps original, `movflags +faststart`.
4. **Saída:** `<nome original>_4K.mp4` em `<pasta do vídeo>/MUSE_UPSCALE_4K`
   (ou na pasta que você escolher).

Modo **Rápido Lanczos** (sem IA): mesma geometria, mas o upscale final é
só ffmpeg Lanczos até 2160x3840. Serve para prévia rápida — não adiciona
detalhe.

> O RelayVSR (ComfyUI, difusão) **não** faz parte deste sistema: ele exige
> GPU NVIDIA CUDA com 12 a 24 GB de VRAM. O modo GPU aqui é o Real-ESRGAN
> ONNX com provedor CUDA/DirectML, que é bem mais leve.

## CPU x GPU — seja honesto com o tempo

Medido nesta máquina (VM Linux, CPU fraco, 4 núcleos):

| Configuração | 1 frame 540x960 | Clipe de 10 s (240 frames) |
|---|---|---|
| CPU, tile 256, 2 threads | **~46 s** | **~3 horas** |
| CPU, tile 384, 4 threads | ~68 s (pior) | ~4,5 horas |

Ou seja: **em CPU fraco, um clipe de 10 segundos leva horas**. Isso é
normal para Real-ESRGAN em CPU — não é defeito do programa.

Num PC com GPU (NVIDIA com onnxruntime-gpu, ou DirectML no Windows), o
mesmo trabalho leva **minutos, não horas** — cada frame passa de dezenas
de segundos para frações de segundo. Antes de rodar um vídeo inteiro,
use o botão **"Testar 1 frame"** (ou `--test-frame` no CLI): ele mede o
tempo de 1 frame e estima o total do clipe na sua máquina.

Dicas para CPU: tile 256 (ou 192 se a RAM for pouca), threads = nº de
núcleos. Tile maior nem sempre é mais rápido.

## Como gerar o MUSE_UPSCALE.exe (no PC com Windows)

O `.exe` **não** pode ser gerado nesta VM Linux — o PyInstaller não
compila para Windows a partir do Linux. O build é feito no PC:

1. Copie esta pasta `muse-upscale/` para o PC com Windows.
2. Instale o **Python 3.10 a 3.12** (marque "Add Python to PATH").
3. Duplo clique em **`build_exe.bat`**.
   - Para a versão NVIDIA (GPU): `build_exe.bat gpu` (pelo terminal, ou
     edite o atalho). Ela instala o `onnxruntime-gpu` no lugar do
     `onnxruntime`.
4. O executável sai em: `dist\MUSE_UPSCALE\MUSE_UPSCALE.exe`
5. **ffmpeg:** coloque `ffmpeg.exe` e `ffprobe.exe` na mesma pasta do
   `MUSE_UPSCALE.exe`, ou instale o ffmpeg no PATH. Baixe o build
   estático em https://www.gyan.dev/ffmpeg/builds/
   (`ffmpeg-release-essentials.zip`).
6. Na primeira execução, o modelo Real-ESRGAN (~5 MB) baixa sozinho
   para a pasta `models\` ao lado do exe. Sem internet, coloque o
   arquivo `realesr-general-x4v3.onnx` manualmente em `models\`
   (origem: https://huggingface.co/Heliosoph/realesrgan-onnx).

O que o `build_exe.bat` faz: cria um `venv`, instala as dependências,
instala o PyInstaller e roda `pyinstaller --noconfirm muse_upscale.spec`
(build de uma pasta, console escondido).

## Como usar (interface gráfica)

1. Duplo clique em `MUSE_UPSCALE.exe`.
2. **Escolher vídeo...** (um arquivo) ou **Escolher pasta...** (fila em
   lote — os vídeos rodam um depois do outro).
3. Escolha a pasta de saída (vazio = `<pasta do vídeo>/MUSE_UPSCALE_4K`).
4. Modo:
   - **auto** — GPU se disponível, senão CPU (recomendado).
   - **cpu** — somente CPU (tiled).
   - **gpu** — somente GPU (erro claro se não houver GPU).
   - **lanczos** — rápido, sem IA (prévia).
   - **rtxsvr** — RTX SVR / VSR da NVIDIA (até 2160p, não usa o modelo ONNX).
   - **dlss5svr** — DLSS5 neural **antes** do RTX SVR.
   O painel "Detectar dispositivos" mostra os provedores ONNX
   encontrados (CUDA, DML, CPU) e qual será usado.
5. **Proporção de saída:** 9:16 (2160x3840), 1:1 (2160x2160) ou
   16:9 (3840x2160). Por padrão **sem crop** — o vídeo original é preservado
   com barras pretas. Marque **Cortar para caber (crop)** se quiser o corte
   central (comportamento antigo).
6. Padrão GPU: **tile 512 + lote 4** (mais rápido). Ajuste
   tile/lote/sobreposição/threads se quiser (menores economizam VRAM).
7. **Testar 1 frame** para medir a velocidade, depois **Iniciar upscale**.
8. Acompanhe a barra por vídeo e geral, o ETA e o log. **Cancelar** para
   o trabalho no fim do frame atual.

## Como usar (linha de comando)

```bat
REM Interface gráfica (sem argumentos, também vale no Linux: python main.py)
MUSE_UPSCALE.exe

REM Um vídeo, modo automático, saída padrão
MUSE_UPSCALE.exe --input video.mp4 --mode auto

REM Pasta inteira, só CPU, saída escolhida
MUSE_UPSCALE.exe --input C:\videos --mode cpu --output C:\saida_4K

REM Testar a velocidade com 1 frame antes do vídeo inteiro
MUSE_UPSCALE.exe --input video.mp4 --test-frame

REM Modo rápido (Lanczos, sem IA)
MUSE_UPSCALE.exe --input video.mp4 --mode lanczos

REM Proporção 1:1 sem crop (preserva o quadro) ou 16:9 com crop
MUSE_UPSCALE.exe --input video.mp4 --ratio 1:1
MUSE_UPSCALE.exe --input video.mp4 --ratio 16:9 --crop

REM Ajustes finos
MUSE_UPSCALE.exe --input video.mp4 --mode cpu --tile 192 --overlap 32 --threads 2 --keep-frames
```

Opções: `--mode auto|cpu|gpu|lanczos|rtxsvr|dlss5svr`, `--sr-height 1080|1440|2160`,
`--svr-nr-passes N`, `--ratio 9:16|1:1|16:9`, `--crop`,
`--output`, `--tile`,
`--batch`, `--overlap`, `--threads`, `--model-dir`, `--keep-frames`, `--test-frame`,
`--dlss5 [caminho/do/dlss5_video.py]`, `--dlss5-passes N`, `--dlss5-stage pre|post`.
O progresso também é gravado em `muse_upscale.log` na pasta de saída
(o exe em modo janela não tem console).

Sem o exe, rode direto do Python (Linux/Windows, com as dependências
instaladas): `python main.py --input video.mp4 --mode cpu`

## O modelo (licença)

O upscaler é o **Real-ESRGAN** (`realesr-general-x4v3`, SRVGGNetCompact),
de Xintao Wang e colaboradores, licença **BSD-3-Clause**
(https://github.com/xinntao/Real-ESRGAN). O arquivo usado aqui é a
exportação ONNX do repositório
https://huggingface.co/Heliosoph/realesrgan-onnx
(`realesr-general-x4v3.onnx`, ~5 MB, SHA-256 verificado pelo programa
na primeira execução).

O modelo **não** é incluído neste repositório (veja `.gitignore`): ele
baixa sozinho na primeira execução, ou pode ser colocado manualmente
em `models/`.

## Limitações conhecidas

- **CPU é lento** (veja a tabela acima). Para lotes grandes, use o PC
  com GPU.
- Entradas 1:1 são **cortadas** para 9:16 (corte central) — as laterais
  são perdidas. É o comportamento desejado para saída vertical 4K.
- O Real-ESRGAN reconstrói detalhe, mas **não inventa** detalhe como um
  modelo de difusão (RelayVSR/SeedVR2). A melhora é de nitidez e
  textura, não de conteúdo novo.
- O áudio é **copiado** do original, sem reencodificação.
- Requer `ffmpeg` + `ffprobe` (no PATH ou ao lado do exe) e conexão na
  primeira execução (para baixar o modelo).
- O build do `.exe` só funciona no Windows (PyInstaller não compila
  para Windows a partir do Linux).

## Estrutura do projeto

```
muse-upscale/
├── README.md               este arquivo
├── main.py                 entrada: sem args abre a GUI, com args roda o CLI
├── requirements.txt        onnxruntime, numpy, Pillow (sem torch)
├── muse_upscale.spec       spec do PyInstaller (pasta MUSE_UPSCALE, sem console)
├── build_exe.bat           duplo clique no Windows -> gera o MUSE_UPSCALE.exe
├── .gitignore              não versiona o .onnx, venv, dist, build, logs
├── models/
│   └── .gitkeep            o .onnx baixa aqui na 1ª execução
└── muse_upscale/
    ├── __init__.py         versão
    ├── engine.py           motor: geometria, Real-ESRGAN ONNX em tiles,
    │                       download do modelo, ffmpeg, modo rápido
    ├── gui.py              interface Tkinter em português (fila, progresso,
    │                       ETA, log, cancelar, testar 1 frame, comparador,
    │                       refino DLSS5 2x)
    ├── compare.py          comparador antes/depois com slider (wipe)
    └── cli.py              linha de comando (+ log em arquivo, --dlss5)
```

## Versão NVIDIA (build atual)

O EXE foi gerado com **`onnxruntime-gpu`** e usa `CUDAExecutionProvider`
(`TensorrtExecutionProvider` é ignorado). Para o CUDA funcionar, a pasta do
EXE inclui as DLLs do cuDNN 9 e do CUDA 12 necessárias; é preciso apenas um
driver NVIDIA atual e uma GPU com VRAM livre. Não é necessário instalar o
CUDA Toolkit para usar o EXE.

Quatro otimizações estão ativas por padrão: **tile 512** (menos chamadas
GPU), **lote de 4 tiles por inferência**, **pipe rawvideo** (sem PNGs no
disco) e **codificação NVENC** (`h264_nvenc`, com fallback para libx264).
Nesta RTX 3070 Ti isso reduziu de ~1,5 s/frame para **~0,8 s/frame**
(10 s de vídeo em ≈3–4 min). Use `--tile 256 --batch 1` se precisar
economizar VRAM.

Para gerar de novo: `build_exe.bat` (padrão NVIDIA) ou `build_exe.bat cpu`.

## Modo RTX SVR (VSR da NVIDIA)

Adiciona o modo **`rtxsvr`**, que usa o **RTX Video Super Resolution** da
NVIDIA (`dlss5-convert.exe --sr-engine vsr`) em vez do Real-ESRGAN. Requer o
**DLSS 5 Video Player** instalado (o programa localiza `dlss5-convert.exe`
automaticamente; você também pode definir `DLSS_CONVERT`). O botão "Detectar dispositivos"
mostra se o RTX SVR está disponível.

Alturas de saída: 1080, 1440 ou 2160 (padrão 2160). Em vídeo 9:16, a altura
2160 gera **1214x2160** — diferente dos 4K dos outros modos. O áudio é
preservado e a codificação usa HEVC. O "Testar 1 frame" mede 12 frames para
uma estimativa realista.

**Combinar com DLSS5 neural:** marque **“DLSS5 neural (passos)”** na
interface (1 a 4 passos) ou use `--svr-nr-passes N`. O `dlss5-convert` não
permite SR+NR com VSR na mesma chamada, então o app encadeia:

- `--mode rtxsvr` → DLSS5 neural **depois** do SVR;
- `--mode dlss5svr` → DLSS5 neural **antes** do SVR.

O refino **DIR 2x** da seção 5 é ignorado nesses dois modos.

Tutorial para instalar o DLSS 5 Video Player (componente externo):
`installer\COMO_OBTER_DLSS5.md`.

**Miniaturas:** o player DLSS5 grava HEVC, que o Explorer do Windows não
mostra como miniatura sem a extensão paga. O app converte automaticamente a
saída para **H.264** (NVENC), preservando áudio e resolução — as miniaturas
aparecem normalmente. Para arquivos HEVC já existentes, use
**`corrigir_miniaturas.bat`**: arraste a pasta com os vídeos para o arquivo
(ou cole o caminho) e todos os `.mp4` HEVC são convertidos para H.264.
No CLI: `--mode rtxsvr --sr-height 2160 --svr-nr-passes 1`.

## Comparador antes/depois (slide)

Botão **"Comparar antes/depois"** na interface: abre os dois vídeos
sincronizados com uma divisória arrastável — **antes** à esquerda,
**depois (4K)** à direita. Também tem slider da divisória, linha do tempo,
play/pause em loop e botões para trocar os vídeos. O vídeo "depois" é
localizado automaticamente em `<pasta>/MUSE_UPSCALE_4K/<nome>_4K.mp4`;
se não existir, escolha-o manualmente.

## Refino DLSS5 2x (opcional)

Seção **"5. Refino DLSS5 2x"** da interface: usa o **módulo DIR** do
DLSS5 (downscale 2x → filtro neural → upscale 2x) para reconstruir detalhe.
É um recurso externo: requer o runtime **ComfyUI-DLSS5** instalado
(`dlss5_video.py`, um Python com VapourSynth e as DLLs `vsdlssnr.dll` /
`nvngx_dlssnr.dll`). O programa detecta o runtime automaticamente; se não
achar, use **"Procurar..."** para indicar o `dlss5_video.py`.

- **pre** (padrão): aplica o DLSS5 no vídeo de trabalho 540x960, antes da
  IA — muito mais leve em VRAM.
- **post**: aplica no vídeo 4K final — mais detalhe, porém bem mais pesado.

No CLI: `--dlss5 --dlss5-passes 1 --dlss5-stage pre`.

## Próximos passos (ideia registrada)

Se o MUSE UPSCALE funcionar bem, a ideia é testar uma versão com
**DLSS5, 1 a 3 passes**, para melhorar ainda mais o detalhe. O DLSS5
Visual Enhancer é Windows + GPU NVIDIA RTX, então seria um passo no
PC, não nesta VM.
