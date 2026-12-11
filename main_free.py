"""Lanzador aislado de la vista previa CYRA Free.

La edición se fija antes de importar ``main`` para que toda la interfaz nazca
con los permisos Free. Al cerrar el proceso, ``main.py`` vuelve a abrir Full.
"""
from __future__ import annotations

import os


os.environ["CYRA_EDITION_OVERRIDE"] = "Free"

from main import main  # noqa: E402


if __name__ == "__main__":
    main()
