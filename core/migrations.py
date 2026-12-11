# -*- coding: utf-8 -*-
"""
core/migrations.py — Migraciones de configuración de CYRA (v1.0)

OBJETIVO
========
`cyra_config.json` y `api_keys.json` cambian con el tiempo. Sin migraciones,
los usuarios con archivos viejos quedan con features rotas o defaults
incorrectos. Este módulo aplica una cadena de mutaciones idempotentes al
arranque.

FORMATO
=======
Cada migración es una función (cfg: dict) -> dict que recibe el dict cargado
y devuelve el nuevo dict. Se identifican por clave "X.Y.Z->A.B.C".

EJEMPLO
=======
    MIGRATIONS["1.0.0->1.1.0"] = lambda c: {**c, "theme": c.get("theme", "cyra")}

USO
===
    from core.migrations import migrate_cyra_config
    migrate_cyra_config()    # idempotente
"""
from __future__ import annotations

import logging
from typing import Callable

from core.config_registry import CURRENT_VERSION

_LOG = logging.getLogger("cyra.migrations")
if not _LOG.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("[migrations] %(levelname)s %(message)s"))
    _LOG.addHandler(_h)
    _LOG.setLevel(logging.INFO)


MIGRATIONS: dict[str, Callable[[dict], dict]] = {
    # 1.0.0 está recién creada; sin migraciones previas por ahora.
    # Las futuras se agregan acá. Ejemplo:
    # "1.0.0->1.1.0": lambda c: {**c, "config_version": "1.1.0",
    #                            "theme": c.get("theme", "cyra")},
}


def _parse_ver(v: str) -> tuple[int, ...]:
    try:
        return tuple(int(x) for x in (v or "").split("."))
    except Exception:
        return (0,)


def _migrate_dict(cfg: dict, from_v: str, to_v: str) -> dict:
    out = cfg
    cur = from_v
    target = to_v
    # Caminamos aplicando migraciones cuyo 'origen' coincida con la versión actual.
    # Como las migraciones son opcionales y discontinuas, hacemos pasada simple.
    for key, fn in MIGRATIONS.items():
        if "->" not in key:
            continue
        src, dst = key.split("->", 1)
        if _parse_ver(cur) < _parse_ver(src) <= _parse_ver(target):
            try:
                out = fn(out) or out
                _LOG.info("aplicada migración %s", key)
                cur = dst
            except Exception as e:  # noqa: BLE001
                _LOG.warning("migración %s falló: %s", key, e)
    return out


def migrate_cyra_config(*, target: str | None = None) -> bool:
    """Migra cyra_config.json hasta `target` (default = CURRENT_VERSION).

    Devuelve True si se modificó el archivo.
    """
    target = target or CURRENT_VERSION
    from core.config_registry import get_registry, CYRA_CONFIG
    reg = get_registry()
    reg.invalidate()
    cfg = reg._load_cyra_config()  # type: ignore[attr-defined]
    current = str(cfg.get("config_version") or "1.0.0")
    if _parse_ver(current) >= _parse_ver(target):
        _LOG.debug("config ya en versión %s (target %s)", current, target)
        return False
    new_cfg = _migrate_dict(cfg, current, target)
    if new_cfg.get("config_version") != target:
        new_cfg["config_version"] = target
    import json
    from pathlib import Path
    tmp = CYRA_CONFIG.with_suffix(CYRA_CONFIG.suffix + ".tmp")
    tmp.write_text(json.dumps(new_cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    import os
    os.replace(tmp, CYRA_CONFIG)
    reg.invalidate()
    _LOG.info("cyra_config.json migrado %s -> %s", current, target)
    return True


def register_migration(version_from: str, version_to: str, fn: Callable[[dict], dict]) -> None:
    """Registra una migración dinámicamente (útil para tests o plugins)."""
    key = f"{version_from}->{version_to}"
    MIGRATIONS[key] = fn
    _LOG.debug("migración registrada: %s", key)


__all__ = ["MIGRATIONS", "migrate_cyra_config", "register_migration",
           "CURRENT_VERSION"]
