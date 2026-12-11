#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MUSE UPSCALE — ponto de entrada.

Sem argumentos: abre a interface gráfica.
Com argumentos: roda a linha de comando (ex.: --input video.mp4).
Use --gui para forçar a interface gráfica.
"""
import sys


def main():
    args = sys.argv[1:]
    if args and args[0] == "--gui":
        from muse_upscale.gui import main as gui_main
        gui_main()
    elif args:
        from muse_upscale.cli import main as cli_main
        raise SystemExit(cli_main(args))
    else:
        from muse_upscale.gui import main as gui_main
        gui_main()


if __name__ == "__main__":
    main()
