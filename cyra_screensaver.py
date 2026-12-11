#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""cyra_screensaver.py — lanzador del protector de pantalla biométrico de CYRA.

    python cyra_screensaver.py               protector real (pantalla completa)
    python cyra_screensaver.py --demo        simulación sin cámara
    python cyra_screensaver.py --demo --exit-after 8

Requiere las dependencias de CYRA (PyQt5 + OpenCV) del entorno .build-free.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from actions.screensaver_guard import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
