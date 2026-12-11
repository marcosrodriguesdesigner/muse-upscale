#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MUSE UPSCALE — interface de linha de comando.

Uso:
    MUSE_UPSCALE.exe --input video.mp4 --mode auto --output pasta/
    MUSE_UPSCALE.exe --input pasta_com_videos/ --mode cpu
    MUSE_UPSCALE.exe --input video.mp4 --test-frame
    MUSE_UPSCALE.exe --input video.mp4 --mode lanczos

O progresso também é gravado em muse_upscale.log dentro da pasta de
saída (útil quando o exe roda sem console, no modo janela).
"""
from __future__ import annotations

import argparse
import sys
import threading
import time
from pathlib import Path

from . import engine


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="MUSE_UPSCALE",
        description="MUSE UPSCALE — upscale de vídeo para 4K 9:16 "
                    "(2160x3840) com Real-ESRGAN (ONNX).")
    p.add_argument("--input", required=True,
                   help="Arquivo de vídeo ou pasta com vídeos.")
    p.add_argument("--mode", choices=engine.MODES, default="auto",
                   help="auto, cpu, gpu, lanczos (rápido) ou "
                        "rtxsvr (RTX SVR/VSR da NVIDIA). Padrão: auto.")
    p.add_argument("--sr-height", type=int, choices=[1080, 1440, 2160],
                   default=2160,
                   help="Altura de saída no modo rtxsvr (padrão: 2160).")
    p.add_argument("--svr-nr-passes", type=int, default=0,
                   help="No modo rtxsvr, aplica DLSS5 neural (NR) depois do "
                        "SVR com N passos (0 = desligado).")
    p.add_argument("--ratio", choices=list(engine.ASPECTS), default="9:16",
                   help="Proporção de saída nos modos Real-ESRGAN/Lanczos "
                        "(padrão: 9:16).")
    p.add_argument("--crop", action="store_true",
                   help="Corta o vídeo para a proporção (padrão: sem crop, "
                        "preserva o quadro com barras pretas).")
    p.add_argument("--output",
                   help="Pasta de saída. Padrão: <pasta do vídeo>/MUSE_UPSCALE_4K")
    p.add_argument("--tile", type=int, default=engine.DEFAULT_TILE,
                   help=f"Tamanho do tile em pixels (padrão: "
                        f"{engine.DEFAULT_TILE}). Menor = menos VRAM.")
    p.add_argument("--batch", type=int, default=engine.DEFAULT_BATCH,
                   help=f"Tiles por chamada GPU (padrão: "
                        f"{engine.DEFAULT_BATCH}). Maior = mais rápido.")
    p.add_argument("--overlap", type=int, default=32,
                   help="Sobreposição dos tiles em pixels (padrão: 32).")
    p.add_argument("--threads", type=int, default=None,
                   help="Threads ONNX. Padrão: nº de CPUs.")
    p.add_argument("--model-dir",
                   help="Pasta do modelo .onnx (padrão: models/ ao lado do exe).")
    p.add_argument("--keep-frames", action="store_true",
                   help="Manter os frames upscalados ao lado da saída.")
    p.add_argument("--test-frame", action="store_true",
                   help="Processar só 1 frame e medir o tempo, sem gerar o vídeo.")
    p.add_argument("--dlss5", nargs="?", const="auto", default=None,
                   help="Ativa o refino DLSS5 2x (DIR). "
                        "Opcionalmente informe o caminho do DLSS5Tool.exe.")
    p.add_argument("--dlss5-passes", type=int, default=1,
                   help="Passos do filtro DLSS5 (padrão: 1).")
    p.add_argument("--dlss5-stage", choices=["pre", "post"], default="pre",
                   help="pre = antes da IA (540x960, mais leve); "
                        "post = depois do 4K.")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    out_dir = Path(args.output) if args.output else None

    dlss5_cfg = None
    if args.dlss5:
        runtime = engine.find_dlss5_runtime(
            None if args.dlss5 == "auto" else args.dlss5)
        if not runtime:
            print("ERRO: runtime DLSS5 não encontrado. Informe o caminho do "
                  "dlss5_video.py com --dlss5 CAMINHO ou defina "
                  "DLSS5_SCRIPT / DLSS5_PYTHON.", file=sys.stderr)
            return 2
        dlss5_cfg = {**runtime, "passes": args.dlss5_passes,
                     "stage": args.dlss5_stage, "detail": 1.0}

    def log(msg: str):
        print(msg, flush=True)

    try:
        videos = engine.collect_videos(args.input)
    except engine.UpscaleError as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return 2
    if not videos:
        print(f"ERRO: nenhum vídeo encontrado em: {args.input}", file=sys.stderr)
        return 2

    # Log em arquivo dentro da pasta de saída (o exe em modo janela não
    # tem console; o log garante que o usuário veja o que aconteceu).
    log_path = None
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)
        log_path = out_dir / "muse_upscale.log"
    elif len(videos) == 1:
        log_path = videos[0].parent / "MUSE_UPSCALE_4K" / "muse_upscale.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
    log_file = open(log_path, "a", encoding="utf-8") if log_path else None

    def log_both(msg: str):
        log(msg)
        if log_file:
            log_file.write(f"[{time.strftime('%H:%M:%S')}] {msg}\n")
            log_file.flush()

    log_both("=== MUSE UPSCALE 1.0.0 ===")
    log_both(f"Proporção: {args.ratio} | "
             f"{'crop central' if args.crop else 'sem crop (preserva o quadro)'}")
    log_both(f"Provedores ONNX disponíveis: {engine.detect_providers() or 'nenhum'}")
    if dlss5_cfg:
        log_both(f"Refino DLSS5 2x (DIR): {dlss5_cfg['script']} | "
                 f"{dlss5_cfg['passes']} passo(s) | etapa {dlss5_cfg['stage']}")
    if args.mode in ("rtxsvr", "dlss5svr"):
        ordem = "depois do SVR" if args.mode == "rtxsvr" else "antes do SVR"
        log_both(f"RTX SVR (NVIDIA VSR): "
                 f"{engine.find_dlss_convert() or 'NAO ENCONTRADO'} | "
                 f"altura {args.sr_height} | "
                 f"DLSS5 NR ({ordem}): {args.svr_nr_passes or 'desligado'}")
    try:
        engine.find_ffmpeg()
    except engine.FFmpegMissing as e:
        log_both(f"ERRO: {e}")
        return 2

    if args.test_frame:
        try:
            r = engine.test_frame(videos[0], mode=args.mode, tile=args.tile,
                                  overlap=args.overlap, threads=args.threads,
                                  models_dir=args.model_dir, log=log_both,
                                  batch=args.batch, sr_height=args.sr_height,
                                  ratio=args.ratio, crop=args.crop)
            log_both(f"1 frame: {r['seconds']:.1f}s "
                     f"-> estimativa p/ clipe de 10s (240 frames): "
                     f"~{r['est_full_10s_min']:.0f} min")
            return 0
        except engine.UpscaleError as e:
            log_both(f"ERRO: {e}")
            return 1

    cancel = threading.Event()
    ok, failed = 0, 0
    for idx, video in enumerate(videos, 1):
        out = engine.output_path_for(video, out_dir)
        log_both(f"\n[{idx}/{len(videos)}] {video.name} -> {out}")
        try:
            engine.upscale_video(
                video, out, mode=args.mode, tile=args.tile,
                overlap=args.overlap, threads=args.threads,
                models_dir=args.model_dir, keep_frames=args.keep_frames,
                cancel=cancel, log=log_both, dlss5=dlss5_cfg,
                batch=args.batch, sr_height=args.sr_height,
                svr_nr_passes=args.svr_nr_passes,
                ratio=args.ratio, crop=args.crop)
            ok += 1
        except engine.Cancelled:
            log_both("Cancelado.")
            break
        except engine.UpscaleError as e:
            log_both(f"ERRO neste vídeo: {e}")
            failed += 1
        except KeyboardInterrupt:
            log_both("Cancelado pelo usuário (Ctrl+C).")
            break
    log_both(f"\nFim: {ok} concluído(s), {failed} com erro, de {len(videos)}.")
    if log_file:
        log_file.close()
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
