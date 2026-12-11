#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MUSE UPSCALE — motor de upscale de vídeo para 4K 9:16.
#
# Pipeline (validado nesta máquina, CPU):
#   vídeo de entrada (1:1, 9:16 ou outro) -> corte/redimensionamento para 540x960
#   -> Real-ESRGAN realesr-general-x4v3 (SRVGGNetCompact, 4x) via ONNX Runtime
#   -> 2160x3840, libx264 crf 18, áudio copiado, fps original.
#
# O Real-ESRGAN x4 É o upscale (ele reconstrói detalhe). Não há Lanczos 4x
# depois dele. O modo "Rápido Lanczos" usa só ffmpeg, sem IA, para prévia.
#
# Lógica de inferência em tiles adaptada do script validado em
# ~/workspace/real-esrgan-cpu/upscale.py (teste: 1 frame 540x960 em ~46s
# com tile=256, threads=2 nesta VM; tile=384/threads=4 foi pior, ~68s).
# Este arquivo é independente: não importa nada daquela pasta.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from fractions import Fraction
from pathlib import Path

import numpy as np
from PIL import Image

__version__ = "1.0.0"

# ---------------------------------------------------------------- constantes
MODEL_NAME = "realesr-general-x4v3.onnx"
MODEL_URL = (
    "https://huggingface.co/Heliosoph/realesrgan-onnx/"
    "resolve/main/realesr-general-x4v3.onnx"
)
# SHA-256 do arquivo validado (realesr-general-x4v3.onnx, 4.871.181 bytes,
# baixado do Hugging Face Heliosoph/realesrgan-onnx e testado nesta máquina).
MODEL_SHA256 = "09b757accd747d7e423c1d352b3e8f23e77cc5742d04bae958d4eb8082b76fa4"
MODEL_SIZE = 4871181

SCALE = 4
# Proporções de saída. O upscaler é 4x, então o tamanho de trabalho é 1/4.
# Padrão continua 9:16 (540x960 -> 2160x3840).
ASPECTS = ("9:16", "1:1", "16:9")
WORK_SIZES = {"9:16": (540, 960), "1:1": (540, 540), "16:9": (960, 540)}
OUTPUT_SIZES = {"9:16": (2160, 3840), "1:1": (2160, 2160),
                "16:9": (3840, 2160)}
WORK_W, WORK_H = WORK_SIZES["9:16"]
OUT_W, OUT_H = OUTPUT_SIZES["9:16"]


def sizes_for(ratio: str) -> tuple[int, int, int, int]:
    """(work_w, work_h, out_w, out_h) para uma proporção conhecida."""
    ratio = ratio if ratio in WORK_SIZES else "9:16"
    ww, wh = WORK_SIZES[ratio]
    ow, oh = OUTPUT_SIZES[ratio]
    return ww, wh, ow, oh

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"}

MODES = ("auto", "cpu", "gpu", "lanczos", "rtxsvr", "dlss5svr")
MODE_LABELS = {
    "auto": "Automático (GPU se disponível, senão CPU)",
    "cpu": "Somente CPU",
    "gpu": "Somente GPU",
    "lanczos": "Rápido Lanczos (sem IA)",
    "rtxsvr": "RTX SVR / VSR (NVIDIA) — até 2160p",
    "dlss5svr": "DLSS5 neural -> RTX SVR (NVIDIA)",
}

# Ordem de preferência dos provedores ONNX no modo GPU/Auto.
GPU_PROVIDERS = ("CUDAExecutionProvider", "DmlExecutionProvider")

# Padrões otimizados para GPU (tile maior + lote de tiles + pipe rawvideo).
DEFAULT_TILE = 512
DEFAULT_BATCH = 4
_FLAG_CACHE: dict[str, list[str]] = {}
_NVENC_CACHE: dict[str, bool] = {}


def _frame_flags(ffmpeg: str) -> list[str]:
    """-fps_mode (ffmpeg 7+) com fallback para -vsync 0 (ffmpeg 6)."""
    if ffmpeg not in _FLAG_CACHE:
        try:
            r = subprocess.run([ffmpeg, "-hide_banner", "-h", "full"],
                               capture_output=True, text=True, timeout=30)
            _FLAG_CACHE[ffmpeg] = (["-fps_mode", "passthrough"]
                                   if "-fps_mode" in r.stdout
                                   else ["-vsync", "0"])
        except Exception:
            _FLAG_CACHE[ffmpeg] = ["-vsync", "0"]
    return _FLAG_CACHE[ffmpeg]


def has_nvenc(ffmpeg: str) -> bool:
    """Detecta se este ffmpeg tem o encoder h264_nvenc."""
    if ffmpeg not in _NVENC_CACHE:
        try:
            r = subprocess.run([ffmpeg, "-hide_banner", "-encoders"],
                               capture_output=True, text=True, timeout=30)
            _NVENC_CACHE[ffmpeg] = "h264_nvenc" in r.stdout
        except Exception:
            _NVENC_CACHE[ffmpeg] = False
    return _NVENC_CACHE[ffmpeg]


def encoder_args(ffmpeg: str) -> list[str]:
    """NVENC quando disponível; libx264 como fallback."""
    if has_nvenc(ffmpeg):
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "18",
                "-pix_fmt", "yuv420p"]
    return ["-c:v", "libx264", "-crf", "18", "-preset", "veryfast",
            "-pix_fmt", "yuv420p"]


def video_codec(path: str | Path, ffprobe: str) -> str:
    """Codec de vídeo de um arquivo ('' se não conseguir ler)."""
    try:
        r = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=codec_name",
             "-of", "default=nw=1:nk=1", str(path)],
            capture_output=True, text=True, timeout=60)
        lines = [x.strip() for x in r.stdout.splitlines() if x.strip()]
        return lines[0] if lines else ""
    except Exception:
        return ""


def ensure_h264(path: str | Path, ffmpeg: str, ffprobe: str, log=print) -> bool:
    """Converte HEVC para H.264 para o Windows mostrar miniatura.

    O player DLSS5 grava HEVC, que o Explorer não decodifica sem a extensão
    paga da Microsoft. A conversão preserva o áudio e a resolução.
    """
    path = Path(path)
    codec = video_codec(path, ffprobe)
    if codec not in ("hevc", "hvc1"):
        return False
    tmp = path.with_name(path.stem + "_h264_tmp.mp4")
    cmd = [ffmpeg, "-y", "-v", "error", "-i", str(path),
           "-map", "0:v:0", "-map", "0:a?", "-c:a", "copy"]
    cmd += encoder_args(ffmpeg) + ["-movflags", "+faststart", str(tmp)]
    log(f"Convertendo HEVC -> H.264 para miniaturas: {path.name}")
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not tmp.is_file():
        tmp.unlink(missing_ok=True)
        log(f"Aviso: falha ao converter para H.264: {r.stderr[-300:]}")
        return False
    os.replace(tmp, path)
    return True


class UpscaleError(Exception):
    """Erro de uso/processamento com mensagem pronta para o usuário."""


class FFmpegMissing(UpscaleError):
    pass


class Cancelled(UpscaleError):
    pass


# ------------------------------------------------------------------ ffmpeg
def _exe_dir() -> Path:
    """Pasta do executável (PyInstaller) ou do script."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def find_ffmpeg() -> tuple[str, str]:
    """Localiza ffmpeg e ffprobe.

    Ordem: PATH, pasta do exe (ffmpeg.exe / ffmpeg/bin/ffmpeg.exe),
    pasta do projeto. Levanta FFmpegMissing com instrução clara.
    """
    base = _exe_dir()
    candidates = []
    for name in ("ffmpeg", "ffprobe"):
        # Prefere o binário incluído ao lado do exe (versão conhecida),
        # só depois usa o PATH (que pode ter ffmpeg 9, sem -vsync).
        for sub in (f"{name}.exe", f"ffmpeg/bin/{name}.exe",
                    f"ffmpeg/bin/{name}", name):
            p = base / sub
            if p.is_file():
                candidates.append(str(p))
                break
        else:
            found = shutil.which(name)
            candidates.append(found or "")
    ffmpeg, ffprobe = candidates[0], candidates[1]
    if not ffmpeg:
        raise FFmpegMissing(
            "ffmpeg não encontrado.\n\n"
            "No Windows: baixe o build estático em "
            "https://www.gyan.dev/ffmpeg/builds/ (ffmpeg-release-essentials.zip), "
            "extraia e coloque ffmpeg.exe e ffprobe.exe na mesma pasta do "
            "MUSE_UPSCALE.exe, ou adicione a pasta bin do ffmpeg ao PATH.\n"
            "No Linux: sudo apt install ffmpeg"
        )
    if not ffprobe:
        ffprobe = ffmpeg  # fallback: usa `ffmpeg -i` para sondar o vídeo
    return ffmpeg, ffprobe


# -------------------------------------------------------------------- DLSS5
# O DLSS5 é externo (runtime NVIDIA proprietário). O módulo "2x" é o DIR:
# downscale 2x + upscale 2x em torno do filtro neural, reconstruindo detalhe.
# O DLSS5Tool.exe é apenas a GUI; o processamento real é o dlss5_video.py,
# executado pelo Python que tem VapourSynth (python-bridge do ComfyUI-DLSS5).
DLSS5_HOME_SCRIPT = Path.home() / "DLSS5-Video" / "dlss5_video.py"
DLSS5_COMFY_HINT = Path(
    r"F:\Codex\2026-10-26\fa\outputs\ComfyUI_windows_portable\ComfyUI"
    r"\custom_nodes\ComfyUI-DLSS5")


def find_dlss5_runtime(explicit_script: str | Path | None = None) -> dict | None:
    """Localiza script, Python com VapourSynth e DLLs do runtime DLSS5."""
    script = None
    for c in (explicit_script, os.environ.get("DLSS5_SCRIPT"),
              DLSS5_HOME_SCRIPT):
        if c and Path(c).is_file():
            script = Path(c)
            break
    if not script:
        return None

    comfy = Path(os.environ.get("DLSS5_COMFY") or DLSS5_COMFY_HINT)
    runtime_dir = comfy / "runtime"
    plugin = os.environ.get("DLSS5_PLUGIN") or str(runtime_dir / "vsdlssnr.dll")
    snippet = os.environ.get("DLSS5_SNIPPET") or str(
        runtime_dir / "nvngx_dlssnr.dll")
    python_exe = os.environ.get("DLSS5_PYTHON")
    if not python_exe or not Path(python_exe).is_file():
        for p in sorted(runtime_dir.glob("nightly-*/python-bridge/python.exe")):
            if p.is_file():
                python_exe = str(p)
                break
    if not python_exe or not Path(python_exe).is_file():
        return None
    if not Path(plugin).is_file() or not Path(snippet).is_file():
        return None
    return {"script": str(script), "python": python_exe,
            "plugin": plugin, "snippet": snippet, "comfy": str(comfy)}


def apply_dlss5(input_path: str | Path, output_path: str | Path,
                runtime: dict, ffmpeg: str, passes: int = 1,
                detail: float = 1.0, crf: int = 18, log=print) -> Path:
    """Aplica o refino DLSS5 2x (DIR) em um vídeo, via runtime externo."""
    input_path, output_path = Path(input_path), Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["DLSS5_PYTHON"] = runtime["python"]
    env["DLSS5_COMFY"] = runtime["comfy"]
    env["DLSS5_PLUGIN"] = runtime["plugin"]
    env["DLSS5_SNIPPET"] = runtime["snippet"]
    cmd = [runtime["python"], runtime["script"], str(input_path),
           "-o", str(output_path),
           "--passes", str(max(1, int(passes))),
           "--detail", str(detail),
           "--dir", "--dir-where", "pos",
           "--crf", str(crf), "--ffmpeg", str(ffmpeg)]
    log(f"DLSS5 2x (DIR, {passes} passo(s)): {input_path.name} -> "
        f"{output_path.name}")
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    tail = (r.stderr or r.stdout or "").strip().splitlines()
    if r.returncode != 0 or not output_path.is_file():
        raise UpscaleError(
            "DLSS5 falhou. Verifique se o runtime NVIDIA RTX está instalado "
            "e se a GPU tem VRAM livre.\n"
            f"Script: {runtime['script']}\n"
            + "\n".join(tail[-12:]))
    log(f"DLSS5 concluído: {output_path.name}")
    return output_path


# ----------------------------------------------------------------- RTX SVR
# RTX SVR = NVIDIA Video Super Resolution (VSR), via dlss5-convert.exe,
# que expõe `--stages sr --sr-engine vsr`. Não usa o modelo ONNX.
DLSS_CONVERT_HINT = r"F:\Apps\DLSSVideoPlayer\dlss5-convert.exe"


def find_dlss_convert(explicit: str | Path | None = None) -> Path | None:
    """Localiza o CLI de exportação com RTX VSR (dlss5-convert.exe)."""
    for c in (explicit, os.environ.get("DLSS_CONVERT"), DLSS_CONVERT_HINT,
              _exe_dir() / "dlss5-convert.exe"):
        if c:
            p = Path(c)
            if p.is_file():
                return p
            found = shutil.which(str(c))
            if found:
                return Path(found)
    return None


def dlss5_neural_video(input_path: str | Path, output_path: str | Path,
                       exe: str | Path, passes: int = 1,
                       range_spec: str | None = None,
                       cancel: threading.Event | None = None,
                       progress_cb=None, log=print) -> Path:
    """Refino neural DLSS5 (--stages nr) sobre um vídeo já upscalado."""
    input_path, output_path = Path(input_path), Path(output_path)
    cmd = [str(exe), str(input_path), "--stages", "nr",
           "--passes", str(max(1, int(passes)))]
    if range_spec:
        cmd += ["--range", range_spec]
    cmd += ["-o", str(output_path), "--overwrite"]
    log(f"DLSS5 neural (NR, {passes} passo(s)): {input_path.name} -> "
        f"{output_path.name}")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    lines: list[str] = []
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            line = line.rstrip()
            if line:
                lines.append(line)
                log(line)
            m = re.search(r"(\d+)/\d+ Neural rendering: (\d+)/(\d+) frames",
                          line)
            if m and progress_cb:
                done, total = int(m.group(2)), int(m.group(3))
                progress_cb("frame", {"i": done, "total": total,
                                      "dt": 0.0, "avg": 0.0, "eta": 0.0,
                                      "msg": f"DLSS5 NR: {done}/{total} frames"})
            if cancel is not None and cancel.is_set():
                proc.terminate()
                raise Cancelled("Cancelado pelo usuário.")
    finally:
        if proc.poll() is None:
            proc.wait()
    if proc.returncode != 0 or not output_path.is_file():
        raise UpscaleError(
            "DLSS5 neural (NR) falhou. Verifique o runtime NGX e a VRAM.\n"
            + "\n".join(lines[-15:]))
    return output_path


def rtxsvr_video(input_path: str | Path, output_path: str | Path,
                 exe: str | Path, height: int = 2160,
                 cancel: threading.Event | None = None,
                 progress_cb=None, log=print,
                 range_spec: str | None = None,
                 nr_passes: int = 0,
                 nr_order: str = "after") -> dict:
    """Upscale com RTX SVR/VSR (NVIDIA), em vez do Real-ESRGAN.

    A altura é absoluta: 1080/1440/2160. Para 9:16, 2160 gera 1214x2160.
    """
    input_path, output_path = Path(input_path), Path(output_path)
    exe = Path(exe)
    if not exe.is_file():
        raise UpscaleError(f"dlss5-convert.exe não encontrado: {exe}")
    if not input_path.is_file():
        raise UpscaleError(f"Entrada não encontrada: {input_path}")
    if height not in (1080, 1440, 2160):
        raise UpscaleError("Altura RTX SVR inválida (use 1080, 1440 ou 2160).")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # DLSS5 neural pode vir ANTES do SVR (modo dlss5svr) ou DEPOIS (rtxsvr).
    svr_source = input_path
    if nr_passes and nr_passes > 0 and nr_order == "before":
        pre = output_path.with_name(output_path.stem + "_nr_before_tmp.mp4")
        dlss5_neural_video(input_path, pre, exe, passes=nr_passes,
                           range_spec=range_spec, cancel=cancel,
                           progress_cb=progress_cb, log=log)
        svr_source = pre
        log("DLSS5 neural aplicado ANTES do RTX SVR.")

    cmd = [str(exe), str(svr_source), "--stages", "sr",
           "--sr-engine", "vsr", "--height", str(height)]
    if range_spec:
        cmd += ["--range", range_spec]
    cmd += ["-o", str(output_path), "--overwrite"]
    log(f"RTX SVR (NVIDIA VSR): {input_path.name} -> {output_path.name} "
        f"(altura {height})")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    lines: list[str] = []
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            line = line.rstrip()
            if line:
                lines.append(line)
                log(line)
            m = re.search(r"(\d+)/\d+ RTX VSR: (\d+)/(\d+) frames", line)
            if m and progress_cb:
                done, total = int(m.group(2)), int(m.group(3))
                msg = f"RTX VSR: {done}/{total} frames"
                progress_cb("frame", {"i": done, "total": total,
                                      "dt": 0.0, "avg": 0.0,
                                      "eta": 0.0, "msg": msg})
            if cancel is not None and cancel.is_set():
                proc.terminate()
                raise Cancelled("Cancelado pelo usuário.")
    finally:
        if proc.poll() is None:
            proc.wait()
    if proc.returncode != 0 or not output_path.is_file():
        raise UpscaleError(
            "RTX SVR falhou. Verifique o runtime NVIDIA NGX/VSR e se a GPU "
            "é compatível (RTX).\n" + "\n".join(lines[-15:]))
    if nr_passes and nr_passes > 0 and nr_order == "after":
        nr_out = output_path.with_name(output_path.stem + "_nr_tmp.mp4")
        dlss5_neural_video(output_path, nr_out, exe, passes=nr_passes,
                           cancel=cancel, progress_cb=progress_cb, log=log)
        os.replace(nr_out, output_path)
        log(f"DLSS5 NR aplicado após o RTX SVR ({nr_passes} passo(s)).")

    ffmpeg, ffprobe = find_ffmpeg()
    ensure_h264(output_path, ffmpeg, ffprobe, log=log)
    info = probe_video(output_path, ffmpeg, ffprobe)
    result = {"input": str(input_path), "output": str(output_path),
              "width": info["width"], "height": info["height"],
              "frames": 0, "fps": info["fps"], "seconds": 0.0,
              "avg_per_frame": 0.0,
              "provider": (f"DLSS5 NR ({nr_order}) + NVIDIA RTX SVR"
                           if nr_passes else "NVIDIA RTX SVR (VSR)"),
              "dlss5": (f"NR, {nr_passes} passo(s), {nr_order}")
                       if nr_passes else None,
              "size_mb": output_path.stat().st_size / 1e6}
    log(f"CONCLUÍDO: {output_path} ({info['width']}x{info['height']}, "
        f"{result['size_mb']:.1f} MB)")
    if progress_cb:
        progress_cb("done", result)
    return result


def _parse_rate(value) -> float:
    try:
        return float(Fraction(str(value)))
    except Exception:
        try:
            return float(value)
        except Exception:
            return 0.0


def probe_video(path: str | Path, ffmpeg: str, ffprobe: str) -> dict:
    """Retorna width, height, fps, duration, has_audio do vídeo."""
    path = str(path)
    if ffprobe and Path(ffprobe).name.startswith("ffprobe"):
        cmd = [ffprobe, "-v", "error", "-select_streams", "v:0",
               "-show_entries",
               "stream=width,height,r_frame_rate,avg_frame_rate,duration",
               "-show_entries", "format=duration",
               "-of", "json", path]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if r.returncode == 0 and r.stdout.strip():
            data = json.loads(r.stdout)
            streams = data.get("streams", [{}])
            v = streams[0] if streams else {}
            fps = _parse_rate(v.get("avg_frame_rate") or v.get("r_frame_rate"))
            dur = float(v.get("duration") or
                        data.get("format", {}).get("duration") or 0)
            audio = subprocess.run(
                [ffprobe, "-v", "error", "-select_streams", "a",
                 "-show_entries", "stream=index", "-of", "csv", path],
                capture_output=True, text=True, timeout=60)
            return {"width": int(v.get("width", 0)),
                    "height": int(v.get("height", 0)),
                    "fps": fps or 24.0, "duration": dur,
                    "has_audio": bool(audio.stdout.strip())}
    # Fallback: `ffmpeg -i` (o ffprobe pode não existir em builds mínimos).
    r = subprocess.run([ffmpeg, "-hide_banner", "-i", path],
                       capture_output=True, text=True, timeout=60)
    err = r.stderr
    import re
    m = re.search(r"Stream #\d+:\d+.*Video:.* (\d+)x(\d+)", err)
    f = re.search(r"(\d+(?:\.\d+)?) fps", err)
    d = re.search(r"Duration: (\d+):(\d+):([\d.]+)", err)
    dur = 0.0
    if d:
        dur = int(d.group(1)) * 3600 + int(d.group(2)) * 60 + float(d.group(3))
    if not m:
        raise UpscaleError(f"Não consegui ler as informações do vídeo: {path}")
    return {"width": int(m.group(1)), "height": int(m.group(2)),
            "fps": float(f.group(1)) if f else 24.0, "duration": dur,
            "has_audio": "Audio:" in err}


# --------------------------------------------------------------- geometria
def _even(n: int) -> int:
    return n if n % 2 == 0 else n - 1


def build_filter(width: int, height: int, target_w: int, target_h: int,
                 crop: bool = False) -> str:
    """Filtro ffmpeg que leva qualquer vídeo a target_w x target_h.

    crop=False (padrão): escala cabendo inteiro e preenche com barras pretas —
    preserva o quadro original, sem cortar nada.
    crop=True: corte central para a proporção alvo (comportamento antigo).
    """
    if width <= 0 or height <= 0:
        raise UpscaleError(f"Dimensões inválidas: {width}x{height}")
    tw, th = target_w, target_h
    aspect = width / height
    target_aspect = tw / th

    if not crop and abs(aspect - target_aspect) >= 0.005:
        return (f"scale={tw}:{th}:force_original_aspect_ratio=decrease:"
                f"flags=lanczos,pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2:color=black")
    if abs(aspect - target_aspect) < 0.005:
        if width == tw and height == th:
            return "null"
        return f"scale={tw}:{th}:flags=lanczos"
    if aspect > target_aspect:
        # Vídeo mais largo: corta as laterais.
        cw = _even(int(round(height * target_aspect)))
        ch = height
        x = _even((width - cw) // 2)
        crop_filter = f"crop={cw}:{ch}:{x}:0"
    else:
        # Vídeo mais alto: corta em cima/embaixo.
        cw = width
        ch = _even(int(round(width / target_aspect)))
        y = _even((height - ch) // 2)
        crop_filter = f"crop={cw}:{ch}:0:{y}"
    if cw == tw and ch == th:
        return crop_filter
    return f"{crop_filter},scale={tw}:{th}:flags=lanczos"


def work_filter(width: int, height: int, ratio: str = "9:16",
                crop: bool = False) -> str:
    """Filtro até o tamanho de trabalho (1/4 da saída) antes da IA."""
    ww, wh, _ow, _oh = sizes_for(ratio)
    return build_filter(width, height, ww, wh, crop=crop)


def fast_filter(width: int, height: int, ratio: str = "9:16",
                crop: bool = False) -> str:
    """Filtro direto até a resolução final (modo Rápido Lanczos)."""
    _ww, _wh, ow, oh = sizes_for(ratio)
    return build_filter(width, height, ow, oh, crop=crop)


# ------------------------------------------------------------------- modelo
def default_models_dir() -> Path:
    """Pasta models/ ao lado do exe (ou do projeto, em desenvolvimento)."""
    return _exe_dir() / "models"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def ensure_model(models_dir: str | Path | None = None,
                 progress_cb=None, log=print) -> Path:
    """Garante o modelo .onnx: usa o local, ou baixa do Hugging Face.

    Também aceita o arquivo colocado manualmente em models/.
    Verifica o SHA-256; se divergir, baixa novamente uma vez.
    """
    models_dir = Path(models_dir) if models_dir else default_models_dir()
    models_dir.mkdir(parents=True, exist_ok=True)
    path = models_dir / MODEL_NAME

    def _ok(p: Path) -> bool:
        if not p.is_file() or p.stat().st_size < 1_000_000:
            return False
        try:
            return _sha256(p) == MODEL_SHA256
        except OSError:
            return False

    if path.is_file() and _ok(path):
        log(f"Modelo OK: {path} ({path.stat().st_size / 1e6:.1f} MB)")
        return path
    if path.is_file():
        log("Modelo local com hash diferente do esperado — baixando novamente...")
        try:
            path.unlink()
        except OSError:
            pass

    log(f"Baixando modelo Real-ESRGAN ({MODEL_SIZE / 1e6:.1f} MB) de:")
    log(f"  {MODEL_URL}")
    tmp = path.with_suffix(".onnx.download")
    try:
        req = urllib.request.Request(MODEL_URL, headers={"User-Agent": "MUSE-UPSCALE/1.0"})
        with urllib.request.urlopen(req, timeout=180) as resp, open(tmp, "wb") as f:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = resp.read(1024 * 256)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress_cb and total:
                    progress_cb(done / total)
        if not _ok(tmp):
            raise UpscaleError(
                "Download do modelo terminou com hash inválido. "
                "Baixe manualmente e coloque o arquivo em:\n"
                f"  {models_dir}\n"
                "Arquivo: realesr-general-x4v3.onnx\n"
                "Origem: https://huggingface.co/Heliosoph/realesrgan-onnx")
        tmp.replace(path)
    except urllib.error.URLError as e:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
        raise UpscaleError(
            "Não consegui baixar o modelo (sem internet ou Hugging Face "
            f"indisponível: {e}).\n\n"
            "Baixe manualmente e coloque o arquivo em:\n"
            f"  {models_dir}\n"
            "Arquivo: realesr-general-x4v3.onnx\n"
            "Origem: https://huggingface.co/Heliosoph/realesrgan-onnx")
    log(f"Modelo baixado: {path}")
    return path


# ------------------------------------------------------------------- ONNX
def detect_providers() -> list[str]:
    """Provedores ONNX Runtime disponíveis nesta máquina (ou [])."""
    try:
        import onnxruntime as ort
        return list(ort.get_available_providers())
    except Exception:
        return []


def resolve_providers(mode: str, available: list[str]) -> list[str]:
    """Provedores a usar para cada modo. Levanta erro claro se não houver."""
    if mode == "lanczos":
        return []
    if mode == "cpu":
        if "CPUExecutionProvider" not in available:
            raise UpscaleError(
                "ONNX Runtime não instalado ou sem provedor de CPU.\n"
                "Reinstale com: pip install onnxruntime")
        return ["CPUExecutionProvider"]
    if mode == "gpu":
        for p in GPU_PROVIDERS:
            if p in available:
                return [p, "CPUExecutionProvider"]
        raise UpscaleError(
            "Nenhuma GPU encontrada para o ONNX Runtime nesta máquina.\n"
            "Provedores disponíveis: "
            + (", ".join(available) if available else "nenhum (ONNX Runtime não instalado?)")
            + "\nUse o modo Automático ou Somente CPU, ou instale "
            "onnxruntime-gpu (NVIDIA) / onnxruntime-directml (Windows).")
    # auto
    chosen = [p for p in (*GPU_PROVIDERS, "CPUExecutionProvider")
              if p in available]
    if not chosen:
        raise UpscaleError(
            "ONNX Runtime não instalado.\n"
            "Instale com: pip install onnxruntime")
    return chosen


def make_session(model_path: str | Path, providers: list[str], threads: int):
    """Cria a sessão ONNX (import preguiçoso: o módulo importa sem ONNX)."""
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = max(1, threads)
    opts.inter_op_num_threads = 1
    if providers == ["CPUExecutionProvider"]:
        opts.enable_cpu_mem_arena = False  # mantém a RAM baixa no modo CPU
    sess = ort.InferenceSession(str(model_path), opts, providers=providers)
    inp = sess.get_inputs()[0]
    return sess, inp.name


# ------------------------------------------------------- inferência em tiles
def _tile_starts(length: int, tile: int, overlap: int) -> list[int]:
    step = tile - overlap
    starts = list(range(0, length - tile + 1, step))
    if not starts or starts[-1] != length - tile:
        starts.append(length - tile)
    return starts


def upscale_frame(sess, input_name: str, img_arr, tile: int, overlap: int,
                  scale: int = SCALE, batch: int = DEFAULT_BATCH):
    """img_arr: float32 HxWx3 em [0,1]. Retorna uint8 H*scale x W*scale x3.

    Tiles com sobreposição, mantendo só a região central de cada tile.
    Vários tiles são empilhados em um único `sess.run()` (lote), o que
    reduz drasticamente as idas e vindas CPU↔GPU.
    """
    h, w, _ = img_arr.shape
    out_h, out_w = h * scale, w * scale
    out = np.zeros((out_h, out_w, 3), dtype=np.float32)
    xs = _tile_starts(w, tile, overlap)
    ys = _tile_starts(h, tile, overlap)
    tiles: list[np.ndarray] = []
    positions: list[tuple[int, int]] = []
    for y0 in ys:
        for x0 in xs:
            tile_in = img_arr[y0:y0 + tile, x0:x0 + tile, :]
            tiles.append(np.transpose(tile_in, (2, 0, 1)))
            positions.append((x0, y0))

    batch = max(1, int(batch))
    for start in range(0, len(tiles), batch):
        chunk = tiles[start:start + batch]
        inp = np.stack(chunk, axis=0).astype(np.float32)
        res = sess.run(None, {input_name: inp})[0]  # [N,3,4*tile,4*tile]
        for j, (x0, y0) in enumerate(positions[start:start + batch]):
            tile_out = np.transpose(res[j], (1, 2, 0))
            ox0, oy0, ox1, oy1 = 0, 0, tile, tile
            if x0 > 0:
                ox0 = overlap // 2
            if y0 > 0:
                oy0 = overlap // 2
            if x0 + tile < w:
                ox1 = tile - overlap // 2
            if y0 + tile < h:
                oy1 = tile - overlap // 2
            dst_x0, dst_y0 = (x0 + ox0) * scale, (y0 + oy0) * scale
            dst_x1, dst_y1 = (x0 + ox1) * scale, (y0 + oy1) * scale
            out[dst_y0:dst_y1, dst_x0:dst_x1, :] = tile_out[
                oy0 * scale:oy1 * scale, ox0 * scale:ox1 * scale, :]
    return np.clip(out * 255.0, 0, 255).astype(np.uint8)


def _process_frame(sess, input_name, src: Path, dst: Path, tile, overlap,
                   batch: int = DEFAULT_BATCH) -> float:
    t0 = time.time()
    img = Image.open(src).convert("RGB")
    arr = np.asarray(img, dtype=np.float32) / 255.0
    up = upscale_frame(sess, input_name, arr, tile, overlap, batch=batch)
    Image.fromarray(up).save(dst)
    return time.time() - t0


# ------------------------------------------------------------------ pipeline
def extract_frames(video: Path, ffmpeg: str, filt: str, out_dir: Path,
                   log=print) -> int:
    """Extrai os frames do vídeo já no tamanho de trabalho 540x960."""
    out_dir.mkdir(parents=True, exist_ok=True)
    base = [ffmpeg, "-y", "-v", "error", "-i", str(video), "-vf", filt]
    pattern = str(out_dir / "%05d.png")
    log("Extraindo frames (540x960)...")
    r = subprocess.run(base + _frame_flags(ffmpeg) + [pattern],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise UpscaleError(f"ffmpeg falhou ao extrair frames:\n"
                           f"{(r.stderr if r else '')[-2000:]}")
    n = len(list(out_dir.glob("*.png")))
    if n == 0:
        raise UpscaleError("Nenhum frame extraído — verifique o arquivo de vídeo.")
    return n


def encode_video(frames_dir: Path, fps: float, src_video: Path,
                 has_audio: bool, ffmpeg: str, output: Path, log=print):
    """Monta o vídeo final 2160x3840 a partir dos frames upscalados."""
    cmd = [ffmpeg, "-y", "-v", "error",
           "-framerate", f"{fps:.6f}", "-i", str(frames_dir / "%05d.png")]
    if has_audio:
        cmd += ["-i", str(src_video), "-map", "0:v:0", "-map", "1:a:0",
                "-c:a", "copy"]
    cmd += ["-c:v", "libx264", "-crf", "18", "-preset", "veryfast",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(output)]
    log("Codificando vídeo final (2160x3840, crf 18)...")
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise UpscaleError(f"ffmpeg falhou ao codificar o vídeo final:\n{r.stderr[-2000:]}")


class _RawReader:
    """Lê quadros RGB do ffmpeg por pipe — sem PNGs temporários no disco."""

    def __init__(self, ffmpeg: str, video: Path, filt: str,
                 w: int = WORK_W, h: int = WORK_H):
        self.size = w * h * 3
        cmd = [ffmpeg, "-y", "-v", "error", "-i", str(video), "-vf", filt]
        cmd += _frame_flags(ffmpeg)
        cmd += ["-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
        self.err = tempfile.TemporaryFile(mode="w+b")
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                     stderr=self.err)

    def read(self):
        buf = bytearray()
        while len(buf) < self.size:
            chunk = self.proc.stdout.read(self.size - len(buf))
            if not chunk:
                return None
            buf.extend(chunk)
        return bytes(buf)

    def close(self, check: bool = True):
        try:
            self.proc.stdout.close()
        except Exception:
            pass
        rc = self.proc.wait()
        if check and rc != 0:
            self.err.seek(0)
            msg = self.err.read().decode(errors="replace")
            raise UpscaleError(f"ffmpeg falhou ao ler os quadros:\n{msg[-1500:]}")
        self.err.close()


class _RawWriter:
    """Recebe quadros 4K em RGB e codifica com NVENC (ou libx264)."""

    def __init__(self, ffmpeg: str, fps: float, src_video: Path,
                 has_audio: bool, output: Path,
                 out_w: int = OUT_W, out_h: int = OUT_H):
        cmd = [ffmpeg, "-y", "-v", "error",
               "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", f"{out_w}x{out_h}", "-framerate", f"{fps:.6f}",
               "-i", "pipe:0"]
        if has_audio:
            cmd += ["-i", str(src_video), "-map", "0:v:0", "-map", "1:a:0",
                    "-c:a", "copy"]
        cmd += encoder_args(ffmpeg) + ["-movflags", "+faststart", str(output)]
        self.err = tempfile.TemporaryFile(mode="w+b")
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                                     stderr=self.err)

    def write(self, frame):
        self.proc.stdin.write(frame.tobytes())

    def close(self, check: bool = True):
        try:
            self.proc.stdin.close()
        except Exception:
            pass
        rc = self.proc.wait()
        if check and rc != 0:
            self.err.seek(0)
            msg = self.err.read().decode(errors="replace")
            raise UpscaleError(f"ffmpeg falhou ao codificar o vídeo:\n{msg[-1500:]}")
        self.err.close()


def upscale_video(input_path: str | Path, output_path: str | Path,
                  mode: str = "auto", tile: int = DEFAULT_TILE,
                  overlap: int = 32, threads: int | None = None,
                  models_dir: str | Path | None = None,
                  keep_frames: bool = False,
                  cancel: threading.Event | None = None,
                  progress_cb=None, log=print,
                  dlss5: dict | None = None,
                  batch: int = DEFAULT_BATCH,
                  sr_height: int = 2160,
                  svr_nr_passes: int = 0,
                  ratio: str = "9:16",
                  crop: bool = False) -> dict:
    """Upscale completo com Real-ESRGAN. Retorna um resumo do resultado.

    progress_cb(evento: str, dados: dict) — eventos: "stage", "frame",
    "download", "done".
    """
    if mode not in MODES:
        raise UpscaleError(f"Modo inválido: {mode}")
    if mode == "lanczos":
        return fast_video(input_path, output_path, cancel=cancel,
                          progress_cb=progress_cb, log=log,
                          ratio=ratio, crop=crop)
    if mode in ("rtxsvr", "dlss5svr"):
        exe = find_dlss_convert()
        if not exe:
            raise UpscaleError(
                "RTX SVR não encontrado: dlss5-convert.exe. "
                "Instale o DLSS 5 Video Player ou defina DLSS_CONVERT.")
        return rtxsvr_video(input_path, output_path, exe, height=sr_height,
                            cancel=cancel, progress_cb=progress_cb, log=log,
                            nr_passes=svr_nr_passes,
                            nr_order="after" if mode == "rtxsvr" else "before")

    ww, wh, ow, oh = sizes_for(ratio)
    threads = threads or os.cpu_count() or 4
    input_path, output_path = Path(input_path), Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg, ffprobe = find_ffmpeg()
    info = probe_video(input_path, ffmpeg, ffprobe)
    log(f"Entrada: {info['width']}x{info['height']}, {info['fps']:.2f} fps, "
        f"{info['duration']:.1f}s")
    if progress_cb:
        progress_cb("stage", {"msg": "Detectando dispositivos..."})
    available = detect_providers()
    providers = resolve_providers(mode, available)
    log(f"Provedores ONNX disponíveis: {available}")
    log(f"Provedor em uso: {providers[0]}")
    if progress_cb:
        progress_cb("stage", {"msg": f"Provedor: {providers[0]}"})

    model = ensure_model(models_dir, log=log)
    sess, input_name = make_session(model, providers, threads)
    log(f"Modelo carregado: {MODEL_NAME} | tile={tile} overlap={overlap} "
        f"threads={threads}")

    filt = work_filter(info["width"], info["height"], ratio, crop=crop)
    log(f"Geometria: {info['width']}x{info['height']} -> {ww}x{wh} "
        f"({'crop' if crop else 'sem crop / padding'}, filtro: {filt}) "
        f"-> {ow}x{oh} (Real-ESRGAN x4)")

    tmp = Path(tempfile.mkdtemp(prefix="muse_upscale_"))
    frames_dir, out_dir = tmp / "frames", tmp / "frames_out"
    try:
        # Refino DLSS5 opcional: "pre" atua no vídeo de trabalho 540x960
        # (antes da IA — bem mais leve na VRAM); "post" atua no 4K final.
        frames_source, frames_filter = input_path, filt
        if dlss5 and dlss5.get("stage") == "pre":
            stage = dlss5.get("stage", "pre")
            log(f"Preparando vídeo de trabalho para DLSS5 ({stage})...")
            pre_video = tmp / f"pre_{ww}x{wh}.mp4"
            cmd = [ffmpeg, "-y", "-v", "error", "-i", str(input_path),
                   "-vf", filt, "-an", "-c:v", "libx264", "-crf", "18",
                   "-preset", "veryfast", "-pix_fmt", "yuv420p",
                   str(pre_video)]
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode != 0:
                raise UpscaleError(
                    f"ffmpeg falhou ao preparar o vídeo para DLSS5:\n"
                    f"{r.stderr[-1500:]}")
            enhanced = tmp / "pre_dlss5.mp4"
            apply_dlss5(pre_video, enhanced, dlss5, ffmpeg,
                        passes=dlss5.get("passes", 1),
                        detail=dlss5.get("detail", 1.0), log=log)
            frames_source, frames_filter = enhanced, "null"

        n = max(1, int(round(info["duration"] * info["fps"])))
        log(f"Pipe rawvideo: {ww}x{wh} -> {ow}x{oh} | tile={tile} | "
            f"lote={batch} | {encoder_args(ffmpeg)[1]}")
        if progress_cb:
            progress_cb("stage", {"msg": "Extraindo e processando frames..."})
        reader = _RawReader(ffmpeg, frames_source, frames_filter, ww, wh)
        writer = _RawWriter(ffmpeg, info["fps"], input_path,
                            info["has_audio"], output_path, ow, oh)
        out_dir.mkdir(parents=True, exist_ok=True)
        t_start = time.time()
        done = 0
        error = None
        try:
            while True:
                raw = reader.read()
                if raw is None:
                    break
                if cancel is not None and cancel.is_set():
                    raise Cancelled("Cancelado pelo usuário.")
                arr = (np.frombuffer(raw, dtype=np.uint8)
                       .reshape(wh, ww, 3).astype(np.float32) / 255.0)
                t0 = time.time()
                up = upscale_frame(sess, input_name, arr, tile, overlap,
                                   batch=batch)
                dt = time.time() - t0
                if keep_frames:
                    Image.fromarray(up).save(out_dir / f"{done + 1:05d}.png")
                writer.write(up)
                done += 1
                elapsed = time.time() - t_start
                avg = elapsed / done
                eta = avg * max(0, n - done)
                msg = (f"[{done}/{n}] frame: {dt:.2f}s | "
                       f"média {avg:.2f}s/frame | "
                       f"decorrido {elapsed/60:.1f} min | ETA {eta/60:.1f} min")
                log(msg)
                if progress_cb:
                    progress_cb("frame", {"i": done, "total": n, "dt": dt,
                                          "avg": avg, "eta": eta, "msg": msg})
        except Exception as e:  # noqa: BLE001 — repassado após fechar pipes
            error = e
        finally:
            for obj in (reader, writer):
                try:
                    obj.close(check=error is None)
                except Exception as e:  # noqa: BLE001
                    if error is None:
                        error = e
        if error is not None:
            raise error
        if dlss5 and dlss5.get("stage") == "post":
            enhanced = tmp / "final_dlss5.mp4"
            apply_dlss5(output_path, enhanced, dlss5, ffmpeg,
                        passes=dlss5.get("passes", 1),
                        detail=dlss5.get("detail", 1.0), log=log)
            os.replace(enhanced, output_path)
        total = time.time() - t_start
        result = {"input": str(input_path), "output": str(output_path),
                  "width": ow, "height": oh, "ratio": ratio,
                  "crop": crop, "frames": n,
                  "fps": info["fps"], "seconds": total,
                  "avg_per_frame": total / max(1, n),
                  "provider": providers[0],
                  "dlss5": (f"2x DIR, {dlss5.get('passes', 1)} passo(s), "
                            f"{dlss5.get('stage', 'pre')}") if dlss5 else None,
                  "size_mb": output_path.stat().st_size / 1e6}
        log(f"CONCLUÍDO: {output_path} ({result['size_mb']:.1f} MB, "
            f"{total/60:.1f} min, {result['avg_per_frame']:.1f}s/frame)")
        if keep_frames:
            keep_dir = output_path.parent / (output_path.stem + "_frames")
            shutil.copytree(out_dir, keep_dir, dirs_exist_ok=True)
            log(f"Frames mantidos em: {keep_dir}")
        if progress_cb:
            progress_cb("done", result)
        return result
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def fast_video(input_path: str | Path, output_path: str | Path,
               cancel: threading.Event | None = None,
               progress_cb=None, log=print, ratio: str = "9:16",
               crop: bool = False) -> dict:
    """Modo Rápido Lanczos: sem IA, só ffmpeg (para prévia)."""
    input_path, output_path = Path(input_path), Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _ww, _wh, ow, oh = sizes_for(ratio)
    ffmpeg, ffprobe = find_ffmpeg()
    info = probe_video(input_path, ffmpeg, ffprobe)
    filt = fast_filter(info["width"], info["height"], ratio, crop=crop)
    log(f"Rápido Lanczos: {info['width']}x{info['height']} -> {ow}x{oh} "
        f"(filtro: {filt})")
    if progress_cb:
        progress_cb("stage", {"msg": "Modo Rápido Lanczos (sem IA)..."})
    cmd = [ffmpeg, "-y", "-v", "error", "-i", str(input_path),
           "-vf", filt] + encoder_args(ffmpeg)
    if info["has_audio"]:
        cmd += ["-c:a", "copy"]
    cmd += ["-movflags", "+faststart", str(output_path)]
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise UpscaleError(f"ffmpeg falhou no modo rápido:\n{r.stderr[-2000:]}")
    total = time.time() - t0
    result = {"input": str(input_path), "output": str(output_path),
              "width": ow, "height": oh, "ratio": ratio, "crop": crop,
              "fps": info["fps"], "seconds": total,
              "provider": "ffmpeg Lanczos (sem IA)",
              "size_mb": output_path.stat().st_size / 1e6}
    log(f"CONCLUÍDO: {output_path} ({result['size_mb']:.1f} MB, {total:.1f}s)")
    if progress_cb:
        progress_cb("done", result)
    return result


def test_frame(input_path: str | Path, mode: str = "auto",
               tile: int = DEFAULT_TILE, overlap: int = 32,
               threads: int | None = None,
               models_dir: str | Path | None = None,
               save_to: str | Path | None = None, log=print,
               batch: int = DEFAULT_BATCH, sr_height: int = 2160,
               ratio: str = "9:16", crop: bool = False) -> dict:
    """Processa 1 frame com IA e mede o tempo (para testar a velocidade).

    Retorna {"seconds": ..., "output_size": (2160, 3840), ...}.
    """
    if mode in ("rtxsvr", "dlss5svr"):
        exe = find_dlss_convert()
        if not exe:
            raise UpscaleError(
                "RTX SVR não encontrado: dlss5-convert.exe. "
                "Instale o DLSS 5 Video Player ou defina DLSS_CONVERT.")
        tmp = Path(tempfile.mkdtemp(prefix="muse_svr_test_"))
        try:
            out = tmp / "frame_1.mp4"
            # 12 frames diluem a inicialização do NGX e dão uma estimativa
            # realista (o progresso do convert é exibido em bursts).
            n_test = 12
            t0 = time.time()
            result = rtxsvr_video(input_path, out, exe, height=sr_height,
                                  range_spec=f"f0-f{n_test}", log=log)
            dt_total = time.time() - t0
            per_frame = dt_total / n_test
            size = (result["width"], result["height"])
            if save_to:
                save_to = Path(save_to).with_suffix(".mp4")
                save_to.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(out, save_to)
                log(f"Frame de teste salvo em: {save_to}")
            log(f"TESTE RTX SVR: {n_test} frames em {dt_total:.2f}s "
                f"({per_frame:.2f}s/frame) -> {size[0]}x{size[1]} "
                f"(altura {sr_height})")
            return {"seconds": per_frame, "output_size": size,
                    "provider": "NVIDIA RTX SVR (VSR)", "tile": 0,
                    "batch": 0, "threads": 0,
                    "est_full_10s_min": per_frame * 240 / 60}
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    ww, wh, ow, oh = sizes_for(ratio)
    threads = threads or os.cpu_count() or 4
    input_path = Path(input_path)
    ffmpeg, ffprobe = find_ffmpeg()
    info = probe_video(input_path, ffmpeg, ffprobe)
    available = detect_providers()
    providers = resolve_providers(mode, available)
    model = ensure_model(models_dir, log=log)
    sess, input_name = make_session(model, providers, threads)
    filt = work_filter(info["width"], info["height"], ratio, crop=crop)

    reader = _RawReader(ffmpeg, input_path, filt, ww, wh)
    try:
        raw = reader.read()
        if raw is None:
            raise UpscaleError("ffmpeg falhou ao extrair o frame de teste.")
    finally:
        reader.close(check=False)
    arr = (np.frombuffer(raw, dtype=np.uint8)
           .reshape(wh, ww, 3).astype(np.float32) / 255.0)
    t0 = time.time()
    up = upscale_frame(sess, input_name, arr, tile, overlap, batch=batch)
    dt = time.time() - t0
    size = (ow, oh)
    if save_to:
        save_to = Path(save_to)
        save_to.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(up).save(save_to)
        log(f"Frame de teste salvo em: {save_to}")
    log(f"TESTE 1 frame: {dt:.2f}s -> {size[0]}x{size[1]} "
        f"(provedor {providers[0]}, tile={tile}, lote={batch}, "
        f"threads={threads})")
    return {"seconds": dt, "output_size": size, "provider": providers[0],
            "tile": tile, "batch": batch, "threads": threads,
            "ratio": ratio, "crop": crop,
            "est_full_10s_min": dt * 240 / 60}


def collect_videos(path: str | Path) -> list[Path]:
    """Um arquivo de vídeo, ou todos os vídeos de uma pasta (ordenados)."""
    path = Path(path)
    if path.is_file():
        return [path]
    if path.is_dir():
        return sorted(p for p in path.iterdir()
                      if p.is_file() and p.suffix.lower() in VIDEO_EXTS)
    raise UpscaleError(f"Entrada não encontrada: {path}")


def output_path_for(input_path: str | Path, output_dir: str | Path | None) -> Path:
    """<saída>/<original>_4K.mp4 (padrão: <pasta do vídeo>/MUSE_UPSCALE_4K)."""
    input_path = Path(input_path)
    out_dir = Path(output_dir) if output_dir else \
        input_path.parent / "MUSE_UPSCALE_4K"
    return out_dir / f"{input_path.stem}_4K.mp4"
