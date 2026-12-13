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


# --------------------------------------------------------------------------
# Adding songs from the player's own device (browser build)
# --------------------------------------------------------------------------
# A web page can't scan the player's disk, so the browser build opens the
# browser's own file chooser, reads the chosen file and saves a copy in the
# game's virtual "music" folder, where the normal song lists pick it up.
#
# The JavaScript runs through pygbag's `platform.window`. It publishes its
# progress on `window.bsPick`; Python polls that object once per frame so the
# game never blocks.

PICK_EXTS = (".mp3", ".ogg", ".wav", ".flac")

_PICK_JS = r"""
(function () {
  var st = window.bsPick = { state: 'open', name: '', b64: '', err: '' };
  var inp = document.createElement('input');
  inp.type = 'file';
  inp.accept = 'audio/*,.mp3,.ogg,.wav,.flac';
  inp.style.display = 'none';
  document.body.appendChild(inp);
  function done() { if (inp.parentNode) inp.parentNode.removeChild(inp); }
  inp.addEventListener('cancel', function () { st.state = 'cancel'; done(); });
  inp.addEventListener('change', function () {
    var f = inp.files && inp.files[0];
    if (!f) { st.state = 'cancel'; done(); return; }
    st.state = 'reading'; st.name = f.name;
    var fr = new FileReader();
    fr.onload = function () {
      var s = String(fr.result);
      st.b64 = s.substring(s.indexOf(',') + 1);
      st.state = 'ready'; done();
    };
    fr.onerror = function () { st.err = 'could not read that file'; st.state = 'error'; done(); };
    fr.readAsDataURL(f);
  });
  inp.click();
})();
"""


def _js_window():
    """pygbag's handle on the browser's ``window`` (replaced in tests)."""
    from platform import window  # type: ignore[attr-defined]
    return window


def _safe_audio_name(name: str) -> str:
    """A file name that is safe to store: letters, digits, space and . _ -"""
    import re
    base = os.path.basename(name.replace("\\", "/"))
    stem, ext = os.path.splitext(base)
    stem = re.sub(r"[^\w .\-]", "", stem, flags=re.UNICODE).strip(" .") or "song"
    return stem[:80] + ext.lower()


def web_pick_audio_start() -> tuple[bool, str]:
    """Open the browser's file chooser. Returns (started, message)."""
    if not IS_WEB:
        return False, "Adding songs from the device is for the browser version."
    try:
        _js_window().eval(_PICK_JS)
        return True, "Choose a song file (.mp3 .ogg .wav .flac) ..."
    except Exception as e:
        return False, f"Can't open the file chooser here: {e}"


def web_pick_audio_poll(dest_dir: str) -> tuple[str, str]:
    """Check on a chooser started by web_pick_audio_start().

    Returns (status, value):
      ("idle", "")      nothing in progress
      ("waiting", "")   chooser open or file still being read
      ("ok", path)      the song was saved at ``path``
      ("cancel", "")    the player closed the chooser
      ("error", text)   something went wrong; ``text`` explains
    """
    import base64
    try:
        window = _js_window()
        st = window.bsPick
        if st is None:
            return "idle", ""
        state = str(st.state)
    except Exception:
        return "idle", ""

    def _clear():
        try:
            window.eval("window.bsPick = null;")
        except Exception:
            pass

    if state in ("open", "reading"):
        return "waiting", ""
    if state == "cancel":
        _clear()
        return "cancel", ""
    if state == "error":
        msg = str(st.err) or "could not read that file"
        _clear()
        return "error", msg
    if state == "ready":
        try:
            name = _safe_audio_name(str(st.name))
            if os.path.splitext(name)[1] not in PICK_EXTS:
                return "error", "Pick an .mp3, .ogg, .wav or .flac file."
            data = base64.b64decode(str(st.b64))
            os.makedirs(dest_dir, exist_ok=True)
            path = os.path.join(dest_dir, name)
            with open(path, "wb") as f:
                f.write(data)
            return "ok", path
        except Exception as e:
            return "error", f"Couldn't save the song: {e}"
        finally:
            _clear()
    return "waiting", ""
