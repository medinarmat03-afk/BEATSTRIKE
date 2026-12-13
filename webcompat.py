"""Small helpers that let the same code run on desktop and in the browser.

In the browser the game runs under pygbag (CPython compiled to WebAssembly).
That environment has no threads, no tkinter, no PIL, no persistent disk and no
system fonts, so anything that depends on those goes through this module.
"""
from __future__ import annotations

import json
import os
import sys

IS_WEB: bool = sys.platform == "emscripten"

_KV_PREFIX = "beatstrike:"


def _local_storage():
    """Return the browser's localStorage, or None when not running on the web."""
    if not IS_WEB:
        return None
    try:
        from platform import window  # type: ignore[attr-defined]  # pygbag only
        return window.localStorage
    except Exception:
        return None


def kv_load(key: str, fallback_path: str | None = None):
    """Load a JSON value.

    On the web it comes from localStorage; on desktop from ``fallback_path``.
    Raises on missing/corrupt data so callers can keep their existing
    "use defaults" handling.
    """
    storage = _local_storage()
    if storage is not None:
        raw = storage.getItem(_KV_PREFIX + key)
        if raw is None:
            raise FileNotFoundError(f"no saved '{key}' in localStorage")
        return json.loads(str(raw))
    if fallback_path is None:
        raise FileNotFoundError(key)
    with open(fallback_path, encoding="utf-8") as f:
        return json.load(f)


def kv_save(key: str, value, fallback_path: str | None = None) -> None:
    """Save a JSON value to localStorage (web) or ``fallback_path`` (desktop)."""
    storage = _local_storage()
    if storage is not None:
        storage.setItem(_KV_PREFIX + key, json.dumps(value))
        return
    if fallback_path is None:
        raise ValueError("fallback_path is required on desktop")
    with open(fallback_path, "w", encoding="utf-8") as f:
        json.dump(value, f, indent=2)


def bundled_font_path() -> str | None:
    """Path to a font shipped with the game, used on the web where there are
    no system fonts. Returns None if none is bundled."""
    here = os.path.dirname(os.path.abspath(__file__))
    for name in ("DejaVuSansMono-Bold.ttf", "DejaVuSansMono.ttf"):
        path = os.path.join(here, "assets", "fonts", name)
        if os.path.isfile(path):
            return path
    return None


def ensure_mixer() -> bool:
    """Make sure ``pygame.mixer`` exists; return True if it is the real one.

    Some browser builds of pygame don't expose ``pygame.mixer`` after a plain
    ``import pygame`` (or have no audio at all). Rather than crashing at import
    time, fall back to a silent stand-in that implements the few calls this game
    makes. Levels then run on the wall-clock timer (see timing.py).
    """
    import pygame

    if getattr(pygame, "mixer", None) is not None:
        return True
    try:
        import pygame.mixer  # noqa: F401  (registers the submodule)
        if getattr(pygame, "mixer", None) is not None:
            return True
    except Exception:
        pass

    import types

    def _unavailable(*_a, **_k):
        raise pygame.error("audio unavailable")

    class _NullMusic:
        load = staticmethod(_unavailable)

        @staticmethod
        def get_pos(): return -1
        @staticmethod
        def get_busy(): return False
        @staticmethod
        def get_volume(): return 1.0
        @staticmethod
        def play(*_a, **_k): pass
        @staticmethod
        def stop(*_a, **_k): pass
        @staticmethod
        def pause(*_a, **_k): pass
        @staticmethod
        def unpause(*_a, **_k): pass
        @staticmethod
        def fadeout(*_a, **_k): pass
        @staticmethod
        def unload(*_a, **_k): pass
        @staticmethod
        def set_volume(*_a, **_k): pass

    mixer = types.ModuleType("pygame.mixer")
    mixer.music = _NullMusic()
    mixer.init = lambda *a, **k: None
    mixer.pre_init = lambda *a, **k: None
    mixer.quit = lambda *a, **k: None
    mixer.get_init = lambda: None
    mixer.Sound = _unavailable
    mixer.NULL_MIXER = True
    pygame.mixer = mixer
    sys.modules["pygame.mixer"] = mixer
    return False
