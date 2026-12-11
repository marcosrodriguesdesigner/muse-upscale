param(
    [Parameter(Mandatory = $true)]
    [string]$Pasta
)

$ErrorActionPreference = "Stop"
$raiz = Split-Path -Parent $MyInvocation.MyCommand.Path
$ffmpeg = Join-Path $raiz "dist\MUSE_UPSCALE\ffmpeg.exe"
$ffprobe = Join-Path $raiz "dist\MUSE_UPSCALE\ffprobe.exe"

if (-not (Test-Path -LiteralPath $ffmpeg)) {
    Write-Host "ERRO: ffmpeg nao encontrado em $ffmpeg" -ForegroundColor Red
    exit 1
}

$pasta = (Resolve-Path -LiteralPath $Pasta).Path
Write-Host "Pasta: $pasta" -ForegroundColor Cyan
$total = 0
$ok = 0
$falhas = 0

Get-ChildItem -LiteralPath $pasta -Filter "*.mp4" -File | ForEach-Object {
    $arquivo = $_
    $codec = ""
    try {
        $codec = (& $ffprobe -v error -select_streams v:0 `
            -show_entries stream=codec_name -of default=nw=1:nk=1 `
            $arquivo.FullName 2>$null | Select-Object -First 1).Trim()
    } catch { }

    if ($codec -ne "hevc" -and $codec -ne "hvc1") {
        return
    }

    $total++
    $tmp = Join-Path $pasta ($arquivo.BaseName + "_h264_tmp.mp4")
    Write-Host "Convertendo: $($arquivo.Name) (hevc -> h264)" -ForegroundColor Yellow
    & $ffmpeg -y -v error -i $arquivo.FullName `
        -map 0:v:0 -map "0:a?" -c:a copy `
        -c:v h264_nvenc -preset p4 -cq 18 -pix_fmt yuv420p `
        -movflags +faststart $tmp 2>&1 | Out-Null

    if ($LASTEXITCODE -eq 0 -and (Test-Path -LiteralPath $tmp)) {
        Move-Item -LiteralPath $tmp -Destination $arquivo.FullName -Force
        Write-Host "  OK" -ForegroundColor Green
        $ok++
    } else {
        Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue
        Write-Host "  FALHOU" -ForegroundColor Red
        $falhas++
    }
}

Write-Host ""
Write-Host "Concluido: $ok convertido(s), $falhas falha(s), de $total HEVC encontrado(s)." -ForegroundColor Cyan
if ($total -eq 0) {
    Write-Host "Nenhum video HEVC na pasta. Se as miniaturas ainda nao aparecerem, "
    Write-Host "verifique em Opcoes de Pasta > Exibir se 'Sempre mostrar icones, nunca miniaturas' esta desmarcado."
}
