#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MUSE UPSCALE — interface gráfica (Tkinter, só biblioteca padrão).

Título: MUSE UPSCALE. Tudo em português.
O processamento roda numa thread separada; a interface é atualizada por
uma fila (queue) e pelo loop after(), para não travar durante o upscale.
"""
from __future__ import annotations

import os
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

from . import engine


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("MUSE UPSCALE — vídeo para 4K")
        self.geometry("860x820")
        self.minsize(760, 700)

        self.queue_items: list[dict] = []   # {"path": Path, "status": str}
        self.cancel_event = threading.Event()
        self.worker: threading.Thread | None = None
        self.msg_queue: queue.Queue = queue.Queue()
        self.running = False
        self.current_total = 0

        self.var_input = tk.StringVar(value="(nenhum vídeo selecionado)")
        self.var_output = tk.StringVar(value="")
        self.var_mode = tk.StringVar(value="auto")
        self.var_devices = tk.StringVar(value="Clique em 'Detectar dispositivos'.")
        self.var_tile = tk.IntVar(value=engine.DEFAULT_TILE)
        self.var_batch = tk.IntVar(value=engine.DEFAULT_BATCH)
        self.var_ratio = tk.StringVar(value="9:16")
        self.var_crop = tk.BooleanVar(value=False)
        self.var_overlap = tk.IntVar(value=32)
        self.var_threads = tk.IntVar(value=os.cpu_count() or 4)
        self.var_keep = tk.BooleanVar(value=False)
        self.var_status = tk.StringVar(value="Pronto.")
        self.var_eta = tk.StringVar(value="")

        self._build()
        self.detect_devices()
        self.after(150, self._poll)

    # ------------------------------------------------------------------ UI
    def _build(self):
        pad = {"padx": 8, "pady": 4}
        main = ttk.Frame(self)
        main.pack(fill=tk.BOTH, expand=True, **pad)

        ttk.Label(main, text="MUSE UPSCALE",
                  font=("Segoe UI", 16, "bold")).pack(anchor="w")
        ttk.Label(main, text="Upscale de vídeo para 4K 9:16 (2160x3840) "
                             "com Real-ESRGAN — saída sempre em 4K.",
                  foreground="gray").pack(anchor="w", pady=(0, 8))

        # Entrada
        box = ttk.LabelFrame(main, text="1. Vídeos de entrada")
        box.pack(fill=tk.X, **pad)
        row = ttk.Frame(box)
        row.pack(fill=tk.X, **pad)
        ttk.Button(row, text="Escolher vídeo...",
                   command=self._pick_file).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(row, text="Escolher pasta...",
                   command=self._pick_folder).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(row, text="Remover selecionado",
                   command=self._remove_selected).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(row, text="Limpar fila",
                   command=self._clear_queue).pack(side=tk.LEFT)
        self.listbox = tk.Listbox(box, height=5, selectmode=tk.SINGLE)
        self.listbox.pack(fill=tk.X, **pad)

        # Saída
        box = ttk.LabelFrame(main, text="2. Pasta de saída")
        box.pack(fill=tk.X, **pad)
        row = ttk.Frame(box)
        row.pack(fill=tk.X, **pad)
        self.entry_out = ttk.Entry(row, textvariable=self.var_output, width=70)
        self.entry_out.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
        ttk.Button(row, text="Escolher...",
                   command=self._pick_output).pack(side=tk.LEFT)
        ttk.Label(box, text="Vazio = <pasta do vídeo>/MUSE_UPSCALE_4K. "
                            "Arquivo de saída: <nome original>_4K.mp4",
                  foreground="gray").pack(anchor="w", **pad)

        # Modo + dispositivos
        box = ttk.LabelFrame(main, text="3. Modo e dispositivo")
        box.pack(fill=tk.X, **pad)
        row = ttk.Frame(box)
        row.pack(fill=tk.X, **pad)
        ttk.Label(row, text="Modo:").pack(side=tk.LEFT)
        combo = ttk.Combobox(
            row, textvariable=self.var_mode, state="readonly", width=42,
            values=list(engine.MODES))
        combo.bind("<<ComboboxSelected>>",
                   lambda _e: (self.detect_devices(), self._refresh_mode_ui()))
        combo.pack(side=tk.LEFT, padx=6)
        ttk.Label(row, text="auto = GPU se houver • "
                            "rtxsvr = NVIDIA VSR (até 2160p)").pack(side=tk.LEFT)
        ttk.Label(box, textvariable=self.var_devices,
                  foreground="gray", wraplength=760).pack(anchor="w", **pad)
        ttk.Button(box, text="Detectar dispositivos",
                   command=self.detect_devices).pack(anchor="w", **pad)
        self.lbl_mode_note = ttk.Label(box, text="", foreground="#a00000")
        self.lbl_mode_note.pack(anchor="w", **pad)

        # Configuração
        box = ttk.LabelFrame(main, text="4. Configuração do Real-ESRGAN")
        box.pack(fill=tk.X, **pad)
        row = ttk.Frame(box)
        row.pack(fill=tk.X, **pad)
        ttk.Label(row, text="Tile:").pack(side=tk.LEFT)
        ttk.Spinbox(row, from_=128, to=768, increment=64,
                    textvariable=self.var_tile, width=6).pack(side=tk.LEFT, padx=4)
        ttk.Label(row, text="Lote:").pack(side=tk.LEFT)
        ttk.Spinbox(row, from_=1, to=16, increment=1,
                    textvariable=self.var_batch, width=5).pack(side=tk.LEFT, padx=4)
        ttk.Label(row, text="Sobreposição:").pack(side=tk.LEFT)
        ttk.Spinbox(row, from_=0, to=64, increment=16,
                    textvariable=self.var_overlap, width=6).pack(side=tk.LEFT, padx=4)
        ttk.Label(row, text="Threads:").pack(side=tk.LEFT)
        ttk.Spinbox(row, from_=1, to=32,
                    textvariable=self.var_threads, width=6).pack(side=tk.LEFT, padx=4)
        ttk.Checkbutton(row, text="Manter frames",
                        variable=self.var_keep).pack(side=tk.LEFT, padx=8)
        ttk.Label(box, text="Tile 512 + lote 4 = padrão GPU (mais rápido). "
                            "Tile/lote menores usam menos VRAM. "
                            "Use 'Testar 1 frame' antes de um vídeo longo.",
                  foreground="gray").pack(anchor="w", **pad)
        row_ratio = ttk.Frame(box)
        row_ratio.pack(fill=tk.X, **pad)
        ttk.Label(row_ratio, text="Proporção de saída:").pack(side=tk.LEFT)
        ttk.Combobox(row_ratio, textvariable=self.var_ratio, state="readonly",
                     width=8, values=list(engine.ASPECTS)).pack(side=tk.LEFT,
                                                              padx=6)
        ttk.Checkbutton(row_ratio, text="Cortar para caber (crop)",
                        variable=self.var_crop).pack(side=tk.LEFT, padx=(12, 4))
        ttk.Label(row_ratio, text="sem crop = preserva o vídeo original "
                                  "com barras pretas",
                  foreground="gray").pack(side=tk.LEFT)

        row_sr = ttk.Frame(box)
        row_sr.pack(fill=tk.X, **pad)
        ttk.Label(row_sr, text="Altura RTX SVR:").pack(side=tk.LEFT)
        self.var_sr_height = tk.IntVar(value=2160)
        ttk.Combobox(row_sr, textvariable=self.var_sr_height, state="readonly",
                     width=8, values=[1080, 1440, 2160]).pack(side=tk.LEFT,
                                                             padx=6)
        ttk.Label(row_sr, text="modo rtxsvr: saída 9:16 até 2160p (não 4K)",
                  foreground="gray").pack(side=tk.LEFT)
        self.var_svr_nr = tk.BooleanVar(value=False)
        ttk.Checkbutton(row_sr, text="DLSS5 neural (passos)",
                        variable=self.var_svr_nr).pack(side=tk.LEFT, padx=(12, 4))
        self.var_svr_nr_passes = tk.IntVar(value=1)
        ttk.Spinbox(row_sr, from_=1, to=4, increment=1, width=3,
                    textvariable=self.var_svr_nr_passes).pack(side=tk.LEFT)

        # DLSS5 (executável externo)
        box = ttk.LabelFrame(main, text="5. Refino DLSS5 2x (opcional, RTX)")
        box.pack(fill=tk.X, **pad)
        row = ttk.Frame(box)
        row.pack(fill=tk.X, **pad)
        self.var_dlss5 = tk.BooleanVar(value=False)
        ttk.Checkbutton(row, text="Ativar (módulo 2x DIR)",
                        variable=self.var_dlss5).pack(side=tk.LEFT)
        ttk.Label(row, text="Passos:").pack(side=tk.LEFT, padx=(12, 4))
        self.var_dlss5_passes = tk.IntVar(value=1)
        ttk.Spinbox(row, from_=1, to=3, increment=1, width=3,
                    textvariable=self.var_dlss5_passes).pack(side=tk.LEFT)
        ttk.Label(row, text="Onde:").pack(side=tk.LEFT, padx=(12, 4))
        self.var_dlss5_stage = tk.StringVar(value="pre")
        ttk.Combobox(row, textvariable=self.var_dlss5_stage, state="readonly",
                     width=8, values=["pre", "post"]).pack(side=tk.LEFT)
        ttk.Label(row, text="pre = 540x960 (leve) • post = 4K (pesado)",
                  foreground="gray").pack(side=tk.LEFT, padx=6)
        row2 = ttk.Frame(box)
        row2.pack(fill=tk.X, **pad)
        _rt = engine.find_dlss5_runtime()
        self.var_dlss5_exe = tk.StringVar(
            value=_rt["script"] if _rt else "")
        ttk.Entry(row2, textvariable=self.var_dlss5_exe,
                  width=70).pack(side=tk.LEFT, fill=tk.X, expand=True,
                                 padx=(0, 6))
        ttk.Button(row2, text="Procurar...",
                   command=self._pick_dlss5).pack(side=tk.LEFT)
        ttk.Label(box, text="Requer ComfyUI-DLSS5 (script + Python com "
                            "VapourSynth) e GPU RTX. Módulo 2x = reconstrução "
                            "por escala (down/upscale).",
                  foreground="gray").pack(anchor="w", **pad)

        # Ações
        row = ttk.Frame(main)
        row.pack(fill=tk.X, **pad)
        self.btn_test = ttk.Button(row, text="Testar 1 frame",
                                   command=self._test_frame)
        self.btn_test.pack(side=tk.LEFT, padx=(0, 6))
        self.btn_start = ttk.Button(row, text="Iniciar upscale",
                                    command=self._start)
        self.btn_start.pack(side=tk.LEFT, padx=(0, 6))
        self.btn_cancel = ttk.Button(row, text="Cancelar",
                                     command=self._cancel, state=tk.DISABLED)
        self.btn_cancel.pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(row, text="Comparar antes/depois",
                   command=self._compare).pack(side=tk.LEFT)

        # Progresso
        box = ttk.LabelFrame(main, text="Progresso")
        box.pack(fill=tk.X, **pad)
        ttk.Label(box, textvariable=self.var_status).pack(anchor="w", **pad)
        self.bar_video = ttk.Progressbar(box, length=400, mode="determinate")
        self.bar_video.pack(fill=tk.X, **pad)
        ttk.Label(box, text="Fila (geral):").pack(anchor="w", **pad)
        self.bar_total = ttk.Progressbar(box, length=400, mode="determinate")
        self.bar_total.pack(fill=tk.X, **pad)
        ttk.Label(box, textvariable=self.var_eta).pack(anchor="w", **pad)

        # Log
        box = ttk.LabelFrame(main, text="Registro (log)")
        box.pack(fill=tk.BOTH, expand=True, **pad)
        self.log_text = scrolledtext.ScrolledText(box, height=9, state=tk.DISABLED)
        self.log_text.pack(fill=tk.BOTH, expand=True, **pad)
        self._refresh_mode_ui()

    def _refresh_mode_ui(self):
        """Avisa que o refino DLSS5 é ignorado no modo RTX SVR."""
        if not hasattr(self, "lbl_mode_note"):
            return
        if self.var_mode.get() in ("rtxsvr", "dlss5svr"):
            ordem = ("ANTES do SVR" if self.var_mode.get() == "dlss5svr"
                     else "DEPOIS do SVR")
            self.lbl_mode_note.configure(
                text=f"RTX SVR: até 2160p • DLSS5 neural {ordem} "
                     "(marque o checkbox; módulo DIR 2x ignorado)")
        else:
            self.lbl_mode_note.configure(text="")

    # ------------------------------------------------------------- helpers
    def _log(self, msg: str):
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.insert(tk.END, msg + "\n")
        self.log_text.see(tk.END)
        self.log_text.configure(state=tk.DISABLED)

    def _refresh_list(self):
        self.listbox.delete(0, tk.END)
        for item in self.queue_items:
            self.listbox.insert(tk.END, f"[{item['status']}] {item['path'].name}")

    def _set_status(self, idx: int, status: str):
        if 0 <= idx < len(self.queue_items):
            self.queue_items[idx]["status"] = status
            self._refresh_list()

    def _pick_file(self):
        path = filedialog.askopenfilename(
            title="Escolher vídeo",
            filetypes=[("Vídeos", "*.mp4 *.mov *.mkv *.avi *.webm *.m4v"),
                       ("Todos", "*.*")])
        if path:
            self.queue_items.append({"path": Path(path), "status": "na fila"})
            self._refresh_list()

    def _pick_folder(self):
        folder = filedialog.askdirectory(title="Escolher pasta com vídeos")
        if folder:
            try:
                videos = engine.collect_videos(folder)
            except engine.UpscaleError as e:
                messagebox.showerror("MUSE UPSCALE", str(e))
                return
            for v in videos:
                self.queue_items.append({"path": v, "status": "na fila"})
            self._refresh_list()
            if not videos:
                messagebox.showinfo("MUSE UPSCALE",
                                    "Nenhum vídeo encontrado nessa pasta.")

    def _remove_selected(self):
        sel = self.listbox.curselection()
        if sel:
            del self.queue_items[sel[0]]
            self._refresh_list()

    def _clear_queue(self):
        if not self.running:
            self.queue_items.clear()
            self._refresh_list()

    def _pick_output(self):
        folder = filedialog.askdirectory(title="Escolher pasta de saída")
        if folder:
            self.var_output.set(folder)

    def _pick_dlss5(self):
        path = filedialog.askopenfilename(
            title="dlss5_video.py (CLI do DLSS5)",
            filetypes=[("Script DLSS5", "dlss5_video.py"), ("Todos", "*.*")])
        if path:
            self.var_dlss5_exe.set(path)

    def detect_devices(self):
        try:
            engine.find_ffmpeg()
            ffmpeg_msg = "ffmpeg: OK"
        except engine.FFmpegMissing:
            ffmpeg_msg = ("ffmpeg: NÃO ENCONTRADO — instale o ffmpeg ou "
                          "coloque ffmpeg.exe ao lado do MUSE_UPSCALE.exe")
        vsr = engine.find_dlss_convert()
        vsr_msg = ("RTX SVR: disponível" if vsr else
                   "RTX SVR: não encontrado (dlss5-convert.exe)")
        providers = engine.detect_providers()
        if self.var_mode.get() in ("rtxsvr", "dlss5svr"):
            self.var_devices.set(f"{ffmpeg_msg} • {vsr_msg} "
                                 "• modo RTX SVR/DLSS5 (não usa ONNX)")
            return
        if providers:
            try:
                chosen = engine.resolve_providers(self.var_mode.get(), providers)
                use = f"Usando: {chosen[0]}"
            except engine.UpscaleError as e:
                use = str(e).split("\n")[0]
            self.var_devices.set(
                f"{ffmpeg_msg} • {vsr_msg} • "
                f"Provedores ONNX: {', '.join(providers)} • {use}")
        else:
            self.var_devices.set(
                f"{ffmpeg_msg} • {vsr_msg} • ONNX Runtime não detectado — "
                "o modo CPU/GPU precisa de onnxruntime instalado.")

    # -------------------------------------------------------------- execução
    def _emit(self, kind: str, data: dict):
        self.msg_queue.put((kind, data))

    def _poll(self):
        try:
            while True:
                kind, data = self.msg_queue.get_nowait()
                if kind == "log":
                    self._log(data["msg"])
                elif kind == "frame":
                    total = data["total"]
                    self.bar_video["maximum"] = total
                    self.bar_video["value"] = data["i"]
                    self.var_status.set(data["msg"])
                    self.var_eta.set(f"ETA deste vídeo: {data['eta']/60:.1f} min")
                elif kind == "stage":
                    self.var_status.set(data["msg"])
                elif kind == "video_done":
                    self.bar_total["value"] = data["done"]
                    self.bar_video["value"] = 0
                elif kind == "finished":
                    self._finish()
                    messagebox.showinfo("MUSE UPSCALE", data["msg"])
        except queue.Empty:
            pass
        self.after(150, self._poll)

    def _start(self):
        if self.running:
            return
        if not self.queue_items:
            messagebox.showwarning("MUSE UPSCALE",
                                   "Escolha ao menos um vídeo ou pasta.")
            return
        try:
            engine.find_ffmpeg()
        except engine.FFmpegMissing as e:
            messagebox.showerror("MUSE UPSCALE — ffmpeg ausente", str(e))
            return
        self._dlss5_cfg = None
        if self.var_dlss5.get():
            runtime = engine.find_dlss5_runtime(
                self.var_dlss5_exe.get().strip() or None)
            if not runtime:
                messagebox.showerror(
                    "MUSE UPSCALE — DLSS5",
                    "Runtime DLSS5 não encontrado (script, Python com "
                    "VapourSynth e DLLs). Escolha o dlss5_video.py no botão "
                    "'Procurar...' da seção DLSS5.")
                return
            self._dlss5_cfg = {**runtime,
                               "passes": self.var_dlss5_passes.get(),
                               "stage": self.var_dlss5_stage.get(),
                               "detail": 1.0}

        self.running = True
        self.cancel_event.clear()
        self.btn_start.configure(state=tk.DISABLED)
        self.btn_test.configure(state=tk.DISABLED)
        self.btn_cancel.configure(state=tk.NORMAL)
        self.bar_total["maximum"] = len(self.queue_items)
        self.bar_total["value"] = 0
        self.worker = threading.Thread(target=self._run_queue, daemon=True)
        self.worker.start()

    def _run_queue(self):
        mode = self.var_mode.get()
        out_dir = self.var_output.get().strip() or None
        tile, overlap = self.var_tile.get(), self.var_overlap.get()
        batch = self.var_batch.get()
        sr_height = self.var_sr_height.get()
        ratio, crop = self.var_ratio.get(), self.var_crop.get()
        svr_nr_passes = (self.var_svr_nr_passes.get()
                         if self.var_svr_nr.get() else 0)
        threads = self.var_threads.get()
        keep = self.var_keep.get()
        ok = failed = 0
        for idx, item in enumerate(self.queue_items):
            if self.cancel_event.is_set():
                self._set_status(idx, "cancelado")
                continue
            self._set_status(idx, "processando")
            out = engine.output_path_for(item["path"], out_dir)
            self._emit("log", {"msg": f"[{idx+1}/{len(self.queue_items)}] "
                                      f"{item['path'].name} -> {out}"})

            def progress(kind, data, _idx=idx):
                if kind == "frame":
                    self._emit("frame", data)
                elif kind == "stage":
                    self._emit("stage", data)
                elif kind == "done":
                    self._emit("log", {"msg": f"Concluído: {data['output']}"})

            def log(msg, _idx=idx):
                self._emit("log", {"msg": msg})

            try:
                engine.upscale_video(
                    item["path"], out, mode=mode, tile=tile, overlap=overlap,
                    threads=threads, keep_frames=keep,
                    cancel=self.cancel_event, progress_cb=progress, log=log,
                    dlss5=self._dlss5_cfg, batch=batch,
                    sr_height=sr_height, svr_nr_passes=svr_nr_passes,
                    ratio=ratio, crop=crop)
                self._set_status(idx, "concluído")
                ok += 1
            except engine.Cancelled:
                self._set_status(idx, "cancelado")
                self._emit("log", {"msg": "Cancelado pelo usuário."})
                break
            except engine.UpscaleError as e:
                self._set_status(idx, "erro")
                self._emit("log", {"msg": f"ERRO: {e}"})
                failed += 1
            except Exception as e:  # noqa: BLE001 — mostra o erro na UI
                self._set_status(idx, "erro")
                self._emit("log", {"msg": f"ERRO inesperado: {e}"})
                failed += 1
            self._emit("video_done", {"done": idx + 1})
        self._emit("finished", {"msg": f"Fim: {ok} concluído(s), "
                                       f"{failed} com erro, "
                                       f"de {len(self.queue_items)}."})

    def _finish(self):
        self.running = False
        self.btn_start.configure(state=tk.NORMAL)
        self.btn_test.configure(state=tk.NORMAL)
        self.btn_cancel.configure(state=tk.DISABLED)
        self.var_status.set("Pronto.")
        self.var_eta.set("")

    def _cancel(self):
        self.cancel_event.set()
        self.var_status.set("Cancelando... (termina o frame atual)")

    def _compare(self):
        """Abre o comparador antes/depois com slider (wipe)."""
        from .compare import open_compare

        try:
            engine.find_ffmpeg()
        except engine.FFmpegMissing as e:
            messagebox.showerror("MUSE UPSCALE — ffmpeg ausente", str(e))
            return
        out_dir = self.var_output.get().strip() or None

        if self.queue_items:
            before = self.queue_items[0]["path"]
            after = engine.output_path_for(before, out_dir)
            if not after.is_file():
                after = filedialog.askopenfilename(
                    title="Vídeo upscalado (depois) — não encontrado ao lado do original",
                    filetypes=[("Vídeos", "*.mp4 *.mov *.mkv *.avi *.webm *.m4v"),
                               ("Todos", "*.*")])
                if not after:
                    return
        else:
            before = filedialog.askopenfilename(
                title="Vídeo original (antes)",
                filetypes=[("Vídeos", "*.mp4 *.mov *.mkv *.avi *.webm *.m4v"),
                           ("Todos", "*.*")])
            if not before:
                return
            before = Path(before)
            after = engine.output_path_for(before, out_dir)
            if not after.is_file():
                after = filedialog.askopenfilename(
                    title="Vídeo upscalado (depois)",
                    filetypes=[("Vídeos", "*.mp4 *.mov *.mkv *.avi *.webm *.m4v"),
                               ("Todos", "*.*")])
                if not after:
                    return
        open_compare(self, before, after)

    def _test_frame(self):
        if self.running or not self.queue_items:
            messagebox.showwarning("MUSE UPSCALE",
                                   "Escolha ao menos um vídeo primeiro.")
            return
        video = self.queue_items[0]["path"]
        self.var_status.set("Testando 1 frame com IA...")
        self.update_idletasks()

        def run():
            try:
                out_png = Path(self.var_output.get().strip() or
                               video.parent / "MUSE_UPSCALE_4K") / \
                    f"{video.stem}_teste_1frame.png"
                r = engine.test_frame(video, mode=self.var_mode.get(),
                                      tile=self.var_tile.get(),
                                      overlap=self.var_overlap.get(),
                                      threads=self.var_threads.get(),
                                      batch=self.var_batch.get(),
                                      sr_height=self.var_sr_height.get(),
                                      ratio=self.var_ratio.get(),
                                      crop=self.var_crop.get(),
                                      save_to=out_png,
                                      log=lambda m: self._emit("log", {"msg": m}))
                self._emit("log", {"msg": f"1 frame: {r['seconds']:.1f}s — "
                                          f"estimativa p/ 10s (240 frames): "
                                          f"~{r['est_full_10s_min']:.0f} min"})
                self._emit("stage", {"msg": f"Teste: {r['seconds']:.1f}s/frame "
                                            f"({r['provider']})."})
            except engine.UpscaleError as e:
                self._emit("log", {"msg": f"ERRO no teste: {e}"})
                self._emit("stage", {"msg": "Teste falhou — veja o log."})

        threading.Thread(target=run, daemon=True).start()


def main():
    try:
        app = App()
    except tk.TclError:
        # Sem tela (ex.: servidor Linux sem display): orienta para o CLI.
        print("MUSE UPSCALE: sem display para a interface gráfica.\n"
              "Use a linha de comando, por exemplo:\n"
              "  python main.py --input video.mp4 --mode cpu",
              file=sys.stderr)
        raise SystemExit(2)
    app.mainloop()


if __name__ == "__main__":
    main()
