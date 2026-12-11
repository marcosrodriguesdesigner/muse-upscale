# Como obter o DLSS 5 Video Player

Necessário apenas para os modos **`rtxsvr`** e **`dlss5svr`** do MUSE UPSCALE.
Os outros modos (`auto`, `cpu`, `gpu`, `lanczos`) **não** precisam dele e já
funcionam com o instalador do MUSE UPSCALE sozinho.

> O DLSS 5 Video Player é um projeto comunitário **não oficial da NVIDIA**.
> Baixe somente do link oficial abaixo.

## 1. Requisitos

- Windows 10/11 **64 bits**
- GPU **NVIDIA RTX** (com suporte a DLSS / RTX Video Super Resolution)
- Driver NVIDIA **610.47 ou mais recente**
  - Verifique com: `nvidia-smi` (no Prompt de Comando)
  - Atualize pelo app **NVIDIA App** se estiver abaixo disso
- Espaço em disco para o pacote (~588 MB de download)

## 2. Download (local oficial único)

1. Abra: **https://github.com/2600th/dlss5-video-player/releases**
2. Baixe o arquivo:

   **`dlss5-video-player-v0.30.0-win64.zip`** (~588 MB)

   É esse o pacote certo: ele inclui o player, o **neural runtime** e o
   **RTX VSR**.

3. **Não** use:
   - `Source code (zip)` do GitHub — não contém o runtime e não roda;
   - `DLSSVideoPlayer-v0.30.0-core-win64.zip` — é só o player, sem o runtime
     neural nem o VSR.

4. Baixe também o arquivo `.sha256` que fica ao lado do zip.

## 3. Conferir o download (recomendado)

No PowerShell, na pasta onde você baixou:

```powershell
Get-FileHash .\dlss5-video-player-v0.30.0-win64.zip -Algorithm SHA256
```

Compare o resultado com o conteúdo do `.sha256`.
Depois de extrair, dentro da pasta extraída rode:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\verify_package.ps1
```

## 4. Instalação

1. Extraia o zip para uma **pasta nova e vazia**, por exemplo:

   `F:\Apps\DLSSVideoPlayer`

2. **Mantenha a pasta `neural-runtime\` junto do `DLSSVideoPlayer.exe`.**
   Não mova os arquivos isoladamente — o runtime procura as DLLs ao lado.

3. Execute `DLSSVideoPlayer.exe` uma vez.
   Como o programa não é assinado, o Windows pode mostrar
   *"Windows protegeu seu PC"*. Depois de conferir o download, clique em
   **Mais informações → Executar assim mesmo**.

4. Feche o player. O arquivo que o MUSE UPSCALE usa é
   **`dlss5-convert.exe`**, que fica nessa mesma pasta.

## 5. Conectar ao MUSE UPSCALE

- Se você extraiu em `F:\Apps\DLSSVideoPlayer`, a detecção é **automática**.
- Em qualquer outro local, crie uma variável de ambiente de usuário:

  | Nome | Valor |
  |---|---|
  | `DLSS_CONVERT` | `C:\SEU_CAMINHO\dlss5-convert.exe` |

  (Painel de Controle → Sistema → Configurações avançadas do sistema →
  Variáveis de ambiente). Reabra o MUSE UPSCALE depois de criar.

- Na interface do MUSE UPSCALE:
  1. Modo = **`rtxsvr`** (DLSS5 depois do SVR) ou
     **`dlss5svr`** (DLSS5 antes do SVR);
  2. Clique em **Detectar dispositivos** — deve aparecer
     **`RTX SVR: disponível`**;
  3. Opcionalmente marque **DLSS5 neural (passos)** com 1 a 4 passos;
  4. Clique em **Iniciar upscale**.

## 6. Teste rápido por linha de comando

```bat
MUSE_UPSCALE.exe --input video.mp4 --mode rtxsvr --svr-nr-passes 1 --output C:\saida_4K
MUSE_UPSCALE.exe --input video.mp4 --mode dlss5svr --svr-nr-passes 1 --output C:\saida_4K
```

Saída esperada: **1214×2160** em vídeo 9:16, codificada em H.264
(para as miniaturas do Windows funcionarem).

## 7. Solução de problemas

| Sintoma | Causa provável | Solução |
|---|---|---|
| `RTX SVR: não encontrado` | `dlss5-convert.exe` não está numa pasta conhecida | Defina `DLSS_CONVERT` com o caminho completo |
| DLSS5 falha / erro de runtime | Driver antigo | Atualize para 610.47+ |
| Saída HEVC sem miniatura | Arquivo antigo | Use `corrigir_miniaturas.bat` |
| "Windows protegeu seu PC" | Executável não assinado | Verifique o download e clique em Executar assim mesmo |
