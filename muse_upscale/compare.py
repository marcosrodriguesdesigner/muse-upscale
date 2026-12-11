#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MUSE UPSCALE — comparador antes/depois com slider (wipe).

Abre uma janela com os dois vídeos sincronizados, quadro a quadro, e uma
linha divisória que pode ser arrastada (ou controlada pelo slider) para
revelar o "antes" à esquerda e o "depois" à direita.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from PIL import Image, ImageTk

from . import engine

# Tamanho de visualização (9:16). Mantém a comparação leve mesmo em 4K.
VIEW_W, VIEW_H = 480, 854
MAX_FPS = 24.0
MAX_FRAMES = 600


def _fmt_time(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


class CompareWindow(tk.Toplevel):
    """Janela de comparação com wipe arrastável e reprodução sincronizada."""

    def __init__(self, master, before: str | Path, after_path: str | Path):
        super().__init__(master)
        self.title("MUSE UPSCALE — Comparador antes/depois")
        self.geometry("1020x700")
        self.minsize(780, 560)
        self.protocol("WM_DELETE_WINDOW", self._close)

        self.before_path = Path(before)
        self.after_path = Path(after_path)
        self.tmp_dir: Path | None = None
        self.before_frames: list[Path] = []
        self.after_frames: list[Path] = []
        self.fps = MAX_FPS
        self.idx = 0
        self.playing = False
        self._job: str | None = None
        self.photo: ImageTk.PhotoImage | None = None
        self.split = 0.5

        self._build()
        self._prepare()

    # ------------------------------------------------------------------ UI
    def _build(self):
        top = ttk.Frame(self)
        top.pack(fill=tk.X, padx=10, pady=(10, 4))
        ttk.Button(top, text="Trocar original (antes)...",
                   command=self._pick_before).pack(side=tk.LEFT)
        ttk.Button(top, text="Trocar 4K (depois)...",
                   command=self._pick_after).pack(side=tk.LEFT, padx=6)
        ttk.Button(top, text="Fechar", command=self._close).pack(side=tk.RIGHT)
        self.lbl_files = ttk.Label(top, text="", foreground="gray",
                                   wraplength=600)
        self.lbl_files.pack(side=tk.LEFT, padx=12)

        mid = ttk.Frame(self)
        mid.pack(fill=tk.BOTH, expand=True, padx=10, pady=4)
        self.canvas = tk.Canvas(mid, width=VIEW_W, height=VIEW_H, bg="black",
                                highlightthickness=1,
                                highlightbackground="#555555")
        self.canvas.pack()
        self.canvas.bind("<ButtonPress-1>", self._drag)
        self.canvas.bind("<B1-Motion>", self._drag)
        ttk.Label(mid, text="Arraste na imagem para mover a divisória "
                            "(esquerda = antes, direita = depois)",
                  foreground="gray").pack(pady=(4, 0))

        ctl = ttk.Frame(self)
        ctl.pack(fill=tk.X, padx=10, pady=8)
        self.btn_play = ttk.Button(ctl, text="▶ Reproduzir", width=16,
                                   command=self._toggle_play)
        self.btn_play.pack(side=tk.LEFT, padx=(0, 10))
        self.var_time = tk.IntVar(value=0)
        self.scl_time = ttk.Scale(ctl, from_=0, to=1,
                                  variable=self.var_time,
                                  command=self._on_time, length=320)
        self.scl_time.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.lbl_time = ttk.Label(ctl, text="00:00 / 00:00", width=14)
        self.lbl_time.pack(side=tk.LEFT, padx=8)

        ctl2 = ttk.Frame(self)
        ctl2.pack(fill=tk.X, padx=10, pady=(0, 10))
        ttk.Label(ctl2, text="Divisória:").pack(side=tk.LEFT)
        self.var_split = tk.DoubleVar(value=50.0)
        ttk.Scale(ctl2, from_=0, to=100, variable=self.var_split,
                  command=self._on_split, length=260).pack(side=tk.LEFT,
                                                           padx=8)
        ttk.Label(ctl2, text="0% = tudo antes  •  100% = tudo depois",
                  foreground="gray").pack(side=tk.LEFT)
        self.lbl_status = ttk.Label(self, text="", foreground="gray")
        self.lbl_status.pack(anchor="w", padx=10, pady=(0, 8))

    def _set_status(self, msg: str):
        self.lbl_status.configure(text=msg)
        self.update_idletasks()

    # ----------------------------------------------------------- preparação
    def _prepare(self):
        self._stop_play()
        old_tmp = self.tmp_dir
        try:
            self._set_status("Localizando ffmpeg e lendo os vídeos...")
            ffmpeg, ffprobe = engine.find_ffmpeg()
            info_b = engine.probe_video(self.before_path, ffmpeg, ffprobe)
            info_a = engine.probe_video(self.after_path, ffmpeg, ffprobe)
            dur = min(info_b["duration"] or 0, info_a["duration"] or 0)
            if dur <= 0:
                dur = 10.0
            fps = min(info_b["fps"] or MAX_FPS,
                      info_a["fps"] or MAX_FPS, MAX_FPS)
            # Limita o número de quadros para não estourar a memória.
            fps = min(fps, MAX_FRAMES / dur)
            fps = max(fps, 1.0)
            self.fps = fps

            self.tmp_dir = Path(tempfile.mkdtemp(prefix="muse_compare_"))
            self.before_frames = self._extract(
                ffmpeg, self.before_path, self.tmp_dir / "antes", fps)
            self.after_frames = self._extract(
                ffmpeg, self.after_path, self.tmp_dir / "depois", fps)
            if not self.before_frames or not self.after_frames:
                raise engine.UpscaleError("Nenhum quadro foi extraído.")

            self.n = min(len(self.before_frames), len(self.after_frames))
            self.idx = 0
            self.var_time.set(0)
            self.scl_time.configure(to=max(1, self.n - 1))
            self.lbl_files.configure(
                text=f"Antes: {self.before_path.name}   |   "
                     f"Depois: {self.after_path.name}")
            self._set_status(f"{self.n} quadros sincronizados "
                             f"({fps:.1f} fps, {dur:.1f}s).")
            self._show()
        except Exception as e:  # noqa: BLE001 — mostra na janela
            messagebox.showerror("MUSE UPSCALE — comparador", str(e),
                                 parent=self)
            self._set_status("Falha ao preparar a comparação.")
        finally:
            if old_tmp and old_tmp != self.tmp_dir:
                shutil.rmtree(old_tmp, ignore_errors=True)

    def _extract(self, ffmpeg: str, video: Path, out_dir: Path,
                 fps: float) -> list[Path]:
        self._set_status(f"Extraindo quadros de {video.name}...")
        out_dir.mkdir(parents=True, exist_ok=True)
        vf = (f"fps={fps:.6f},"
              f"scale={VIEW_W}:{VIEW_H}:force_original_aspect_ratio=decrease,"
              f"pad={VIEW_W}:{VIEW_H}:(ow-iw)/2:(oh-ih)/2")
        cmd = [ffmpeg, "-y", "-v", "error", "-i", str(video),
               "-vf", vf, "-q:v", "3", str(out_dir / "%05d.jpg")]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            raise engine.UpscaleError(
                f"ffmpeg falhou ao extrair {video.name}:\n{r.stderr[-1200:]}")
        return sorted(out_dir.glob("*.jpg"))

    # ------------------------------------------------------------- controls
    def _pick_before(self):
        from tkinter import filedialog
        path = filedialog.askopenfilename(
            parent=self, title="Vídeo original (antes)",
            filetypes=[("Vídeos", "*.mp4 *.mov *.mkv *.avi *.webm *.m4v"),
                       ("Todos", "*.*")])
        if path:
            self.before_path = Path(path)
            self._prepare()

    def _pick_after(self):
        from tkinter import filedialog
        path = filedialog.askopenfilename(
            parent=self, title="Vídeo upscalado (depois)",
            filetypes=[("Vídeos", "*.mp4 *.mov *.mkv *.avi *.webm *.m4v"),
                       ("Todos", "*.*")])
        if path:
            self.after_path = Path(path)
            self._prepare()

    def _on_time(self, value):
        if not hasattr(self, "n") or not self.n:
            return
        self.idx = max(0, min(self.n - 1, int(float(value))))
        self._show()

    def _on_split(self, value):
        self.split = max(0.0, min(1.0, float(value) / 100.0))
        self._show()

    def _drag(self, event):
        self.split = max(0.0, min(1.0, event.x / VIEW_W))
        self.var_split.set(self.split * 100.0)
        self._show()

    def _toggle_play(self):
        if self.playing:
            self._stop_play()
        elif getattr(self, "n", 0):
            self.playing = True
            self.btn_play.configure(text="❚❚ Pausar")
            self._tick()

    def _stop_play(self):
        self.playing = False
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
            self._job = None
        if hasattr(self, "btn_play"):
            self.btn_play.configure(text="▶ Reproduzir")

    def _tick(self):
        if not self.playing:
            return
        self.idx += 1
        if self.idx >= self.n:
            self.idx = 0  # repete em loop
        self.var_time.set(self.idx)
        self._show()
        self._job = self.after(max(1, int(1000 / self.fps)), self._tick)

    def _close(self):
        self._stop_play()
        if self.tmp_dir:
            shutil.rmtree(self.tmp_dir, ignore_errors=True)
        self.destroy()

    # --------------------------------------------------------------- desenho
    def _show(self):
        if not self.before_frames or not self.after_frames:
            return
        i = min(self.idx, len(self.before_frames) - 1,
                len(self.after_frames) - 1)
        try:
            before = Image.open(self.before_frames[i]).convert("RGB")
            after = Image.open(self.after_frames[i]).convert("RGB")
        except OSError:
            return
        w, h = before.size
        cut = max(0, min(w, int(w * self.split)))
        comp = Image.new("RGB", (w, h))
        comp.paste(before.crop((0, 0, cut, h)), (0, 0))
        comp.paste(after.crop((cut, 0, w, h)), (cut, 0))

        self.photo = ImageTk.PhotoImage(comp)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, image=self.photo, anchor="nw")
        self.canvas.create_line(cut, 0, cut, h, fill="#ffcc00", width=2)
        # Alça de arraste no meio da divisória.
        cy = h // 2
        self.canvas.create_polygon(
            [cut - 9, cy - 11, cut + 9, cy - 11, cut, cy + 2],
            fill="#ffcc00", outline="#333333")
        self.canvas.create_text(10, 12, text="ANTES", anchor="nw",
                                fill="white", font=("Segoe UI", 10, "bold"))
        self.canvas.create_text(w - 10, 12, text="DEPOIS (4K)", anchor="ne",
                                fill="white", font=("Segoe UI", 10, "bold"))
        self.lbl_time.configure(
            text=f"{_fmt_time(i / self.fps)} / "
                 f"{_fmt_time(getattr(self, 'n', 0) / self.fps)}")


def open_compare(master, before: str | Path, after_path: str | Path):
    """Abre a janela comparadora (chamada pela interface principal)."""
    return CompareWindow(master, before, after_path)
