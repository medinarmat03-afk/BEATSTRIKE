from __future__ import annotations
import bisect
import json
import os
import random
import time as _time_module
import math
import pygame
from abc import ABC, abstractmethod
from typing import Callable, Any, Protocol, runtime_checkable
from dataclasses import dataclass, field
import sys
from webcompat import IS_WEB, kv_load, kv_save, ensure_mixer
from timing import SongClock
GAME_DIR = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))

ensure_mixer()
pygame.mixer.pre_init(44100, -16, 2, 512)

SR = 44100

try:
    import numpy as np
    _HAS_NUMPY = True
except ImportError:
    _HAS_NUMPY = False

try:
    from PIL import Image as PILImage
    _HAS_PIL = True
except ImportError:
    _HAS_PIL = False


@dataclass
class HitEvent:
    lane:    int
    quality: str
    score:   int
    combo:   int

@dataclass
class MissEvent:
    lane: int

@dataclass
class BeatEvent:
    beat_number: int

@dataclass
class LevelEndEvent:
    victory: bool
    score:   int
    grade:   str

@dataclass(frozen=True)
class LaneColumn:
    lane:  int
    x:     int
    color: tuple
    key:   int

    def __post_init__(self) -> None:
        if not (0 <= self.lane < MAX_LANES):
            raise ValueError(f"LaneColumn.lane must be 0–{MAX_LANES-1}, got {self.lane}")

@dataclass
class AchievementRule:
    aid:       str
    condition: Callable

@runtime_checkable
class Updatable(Protocol):
    def update(self, dt: float) -> None: ...

@runtime_checkable
class Drawable(Protocol):
    def draw(self, surf: pygame.Surface) -> None: ...


class EventBus:
    def __init__(self) -> None:
        self._listeners: dict[type, list[Callable]] = {}

    def subscribe(self, event_type: type, fn: Callable) -> None:
        self._listeners.setdefault(event_type, []).append(fn)

    def unsubscribe(self, event_type: type, fn: Callable) -> None:
        self._listeners.get(event_type, []).remove(fn)

    def publish(self, event: Any) -> None:
        for fn in list(self._listeners.get(type(event), [])):
            fn(event)

    def clear(self) -> None:
        self._listeners.clear()


class GameState:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance.event_bus = EventBus()
            cls._instance.profile = None
            cls._instance.music = None
        return cls._instance

    @classmethod
    def get(cls):
        return cls()


GAME_BUS = GameState.get().event_bus

def _load_char_assets() -> dict:
    here = os.path.dirname(os.path.abspath(__file__))
    import importlib.util
    for candidate in (
        os.path.join(here, "character.py"),
        os.path.join(os.getcwd(), "character.py"),
    ):
        if os.path.isfile(candidate):
            try:
                spec = importlib.util.spec_from_file_location("character", candidate)
                mod  = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                assets = getattr(mod, "CHAR_ASSETS", {})
                return assets
            except Exception as e:
                print(f"[bp] ERROR loading {candidate}: {e} - bp.py:113")
    return {}

CHAR_ASSETS = _load_char_assets()

GAME_VERSION = "1.1"
TUTORIAL_COMPLETE_KEY = "tutorial_complete"
AUDIO_OFFSET_MS = 0
PIXELS_PER_SEC = 420.0
BASE_W, BASE_H = 1080, 640
FPS = 60
HIT_LINE_Y = 520
NOTE_W, NOTE_H = 54, 54
PERFECT_WINDOW = 30
GOOD_WINDOW = 65
# Hit windows in seconds, independent of scroll speed. Defined once so the
# judge, the level and the cleanup cutoffs can't drift apart.
PERFECT_S = PERFECT_WINDOW / 420.0   # 420.0 == PIXELS_PER_SEC
GOOD_S = GOOD_WINDOW / 420.0
# Levels with no audio end on their own after this long (see LevelState).
NO_AUDIO_LEVEL_S = 90.0
MISS_TOLERANCE_S = 0.50
MAX_LANES = 8
LANES = 6
PROFILE_PATH = "beatstrike_profile.json"
MUSIC_DIR = os.path.join(GAME_DIR, "music")
os.makedirs(MUSIC_DIR, exist_ok=True)
SUPPORTED_AUDIO_EXTS = (".mp3", ".ogg", ".wav", ".flac")
ANIMATION_SPEED = 0.12
HIT_ZONE_PIXEL_WINDOW = 44

_RIVAL_COLORS = {
    "Easy Rival":   (80, 220, 120),
    "Medium Rival": (80, 160, 255),
    "Hard Rival":   (255, 80, 80),
    "Insane Rival": (220, 60, 220),
    "Chart Rival":  (255, 200, 50),
    "???":          (180, 60, 255),
    "Itadori":      (220, 100, 80),
    "Jotaro":       (80, 100, 200),
    "Dio":          (220, 200, 60),
    "Kira":         (220, 100, 200),
}

DIFFICULTIES = {
    "Easy":   {"speed": 1.5, "notes": 80},
    "Medium": {"speed": 2.0, "notes": 180},
    "Hard":   {"speed": 3.0, "notes": 340},
    "Insane": {"speed": 4.5, "notes": 500},
}

DIFFICULTY_TO_LANES = {
    "Easy": 6, "Medium": 6, "Hard": 6, "Insane": 6,
}

ENEMY_STATS = {
    "Mat":          {"hp": 100, "sick_gain": 5.0, "miss_cost": -6.0, "tier": 1,
                     "taunts": ["Handa ka na ba?", "Subukan mo!", "Kaya mo ba ito?"]},
    "Fin and Jake": {"hp": 110, "sick_gain": 4.5, "miss_cost": -6.5, "tier": 1,
                     "taunts": ["Mathematical!", "Come on!", "Is that all you got?"]},
    "Scott":        {"hp": 95,  "sick_gain": 5.5, "miss_cost": -7.0, "tier": 1,
                     "taunts": ["Too slow!", "Watch the beat!", "Again!"]},
    "Gojo":         {"hp": 140, "sick_gain": 3.5, "miss_cost": -5.5, "tier": 2,
                     "taunts": ["Throughout Heaven and Earth, I alone am the strongest beat.",
                                "You can't touch me.", "Limitless rhythm!"]},
    "Itadori":      {"hp": 120, "sick_gain": 4.2, "miss_cost": -6.5, "tier": 2,
                     "taunts": ["I won't let my friends down!", "Divergent fist!", "Keep pushing!"]},
    "Vox":          {"hp": 125, "sick_gain": 4.0, "miss_cost": -6.0, "tier": 2,
                     "taunts": ["Signal lost.", "Static.", "Frequency mismatch."]},
    "Jotaro":       {"hp": 150, "sick_gain": 3.2, "miss_cost": -5.0, "tier": 3,
                     "taunts": ["Yare yare daze.", "Star Platinum: The Beat.", "ORA ORA ORA ORA!"]},
    "Dio":          {"hp": 160, "sick_gain": 3.0, "miss_cost": -4.5, "tier": 3,
                     "taunts": ["ZA WARUDO!", "Useless! Useless! Useless!",
                                "This is the power of the beat, Dio!"]},
    "Kira":         {"hp": 145, "sick_gain": 3.5, "miss_cost": -5.5, "tier": 3,
                     "taunts": ["I just want a quiet life.", "Killer Queen!", "You've already lost."]},
    "???":          {"hp": 220, "sick_gain": 2.0, "miss_cost": -3.5, "tier": 4,
                     "taunts": ["You don't even know who I am.",
                                "The rhythm bends to no one.", "This ends here, Iskolar."]},
    "BOSS":         {"hp": 300, "sick_gain": 1.5, "miss_cost": -2.5, "tier": 5,
                     "taunts": ["MAXIMUM OVERDRIVE.", "You have no chance.", "FEEL THE FINAL BEAT!"]},
}

P1_KEYS   = [pygame.K_a, pygame.K_s, pygame.K_d, pygame.K_f]
P1_LABELS = ["A", "S", "D", "F"]
P2_KEYS   = [pygame.K_LEFT, pygame.K_DOWN, pygame.K_UP, pygame.K_RIGHT]
P2_LABELS = ["←", "↓", "↑", "→"]
TWO_PLAYER_LANES = 4
LANE_KEYS       = [pygame.K_a, pygame.K_s, pygame.K_d, pygame.K_f,
                   pygame.K_g, pygame.K_h, pygame.K_j, pygame.K_k]
LANE_KEY_LABELS = ["A", "S", "D", "F", "G", "H", "J", "K"]
LANE_COLORS     = [
    (255, 80, 80),   (80, 200, 255),  (255, 220, 50), (100, 255, 150),
    (180, 100, 255), (255, 150, 50), (255, 100, 200), (100, 255, 255),
]
LANE_FREQS = [261, 294, 330, 349, 392, 440, 493, 523]
LANE_W     = BASE_W // LANES

WHITE          = (255, 255, 255)
BLACK          = (0, 0, 0)
CREAM          = (240, 230, 210)
TEAL           = (80, 220, 200)
PANEL_COLOR    = (18, 12, 30)
PIXEL_DARK     = (28, 18, 38)
PURPLE_DARK    = (38, 18, 58)
UI_ACCENT      = (120, 80, 220)
UI_ACCENT_LITE = (180, 140, 255)
UI_SUCCESS     = (80, 220, 120)
UI_DANGER      = (220, 60, 60)
UI_GOLD        = (255, 200, 50)
UI_PANEL_ALPHA = 210

SPRITE_PLAYER_IDLE = "placeholder:player:idle"
SPRITE_PLAYER_WIN  = "placeholder:player:win"
SPRITE_PLAYER_LOSE = "placeholder:player:lose"
SPRITE_ENEMY       = "placeholder:enemy:idle"
SPRITE_ENEMY_DIRS: dict = {}
NOTE_SPRITES: dict[int, None] = {i: None for i in range(MAX_LANES)}

def detect_bpm(path: str, default: float = 120.0) -> float:
    if not path or not os.path.isfile(path):
        return default
    cache_key = f"bpm:{path}"
    if cache_key in _misc_cache:
        return _misc_cache[cache_key]
    bpm = default
    try:
        import librosa
        y, sr = librosa.load(path, sr=22050, mono=True,
                             duration=60.0, res_type="kaiser_fast")
        tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
        bpm = float(tempo) if 60 <= float(tempo) <= 220 else default
    except Exception:
        pass
    _misc_cache[cache_key] = bpm
    return bpm

def _build_columns(lane_count: int) -> dict[int, LaneColumn]:
    lw = BASE_W // lane_count
    return {
        LANE_KEYS[i]: LaneColumn(
            lane=i,
            x=lw * i + lw // 2,
            color=LANE_COLORS[i],
            key=LANE_KEYS[i],
        )
        for i in range(lane_count)
    }





COLUMNS: dict[int, LaneColumn] = _build_columns(LANES)

def rebuild_columns(lane_count: int) -> dict[int, LaneColumn]:
    global COLUMNS
    COLUMNS = _build_columns(lane_count)
    return COLUMNS


def get_placeholder_sprite(name: str, state: str) -> str:
    return f"placeholder:{name}:{state}"

def get_player_sprite(state: str, lane: int = 0) -> str:
    return get_placeholder_sprite("player", state)

def get_enemy_sprite(name: str, state: str, dialogue: bool = False) -> str:
    tag  = "dialogue" if dialogue else state
    path = os.path.join("assets", name, f"{tag}.png")
    return path if os.path.isfile(path) else get_placeholder_sprite(name, state)




def _make_rival_surface(name: str, w: int = 90, h: int = 120) -> pygame.Surface:
    col  = _RIVAL_COLORS.get(name, (160, 160, 160))
    dark = tuple(max(0, c - 60) for c in col)
    surf = pygame.Surface((w, h), pygame.SRCALPHA).convert_alpha()
    pygame.draw.rect(surf, col,  (w // 2 - 14, h // 2 - 10, 28, 38), border_radius=6)
    pygame.draw.circle(surf, col, (w // 2, h // 2 - 22), 18)
    pygame.draw.circle(surf, (0, 0, 0), (w // 2 - 6, h // 2 - 24), 4)
    pygame.draw.circle(surf, (0, 0, 0), (w // 2 + 6, h // 2 - 24), 4)
    pygame.draw.circle(surf, (255, 255, 255), (w // 2 - 5, h // 2 - 25), 2)
    pygame.draw.circle(surf, (255, 255, 255), (w // 2 + 7, h // 2 - 25), 2)
    pygame.draw.rect(surf, dark, (w // 2 - 28, h // 2 - 8,  14, 8),  border_radius=4)
    pygame.draw.rect(surf, dark, (w // 2 + 14, h // 2 - 8,  14, 8),  border_radius=4)
    pygame.draw.rect(surf, dark, (w // 2 - 14, h // 2 + 28, 11, 22), border_radius=4)
    pygame.draw.rect(surf, dark, (w // 2 + 3,  h // 2 + 28, 11, 22), border_radius=4)
    try:
        _rival_font_key = 18
        if not hasattr(_make_rival_surface, "_font_cache"):
            _make_rival_surface._font_cache = {}
        if _rival_font_key not in _make_rival_surface._font_cache:
            _make_rival_surface._font_cache[_rival_font_key] = pygame.font.Font(None, 18)
        f = _make_rival_surface._font_cache[_rival_font_key]
        tag = name.split()[0][0]
        lbl = f.render(tag, True, (255, 255, 255))
        surf.blit(lbl, (w // 2 - lbl.get_width() // 2, h - 16))
    except Exception:
        pass
    return surf


def _pil_normalize_sheet(path: str, cols: int = 6) -> "pygame.Surface | None":
    if not _HAS_PIL:
        return None
    try:
        img    = PILImage.open(path).convert("RGBA")
        iw, ih = img.size
        fw     = iw / float(cols)
        frames = []
        for i in range(cols):
            x0, x1 = int(i * fw), int((i + 1) * fw)
            frame  = img.crop((x0, 0, x1, ih))
            bbox   = frame.getbbox()
            if bbox is None:
                frames.append(PILImage.new("RGBA", (x1 - x0, ih), (0, 0, 0, 0)))
                continue
            content    = frame.crop(bbox)
            cw, ch     = content.size
            canvas     = PILImage.new("RGBA", (x1 - x0, ih), (0, 0, 0, 0))
            canvas.paste(content, ((canvas.width - cw) // 2, (canvas.height - ch) // 2))
            frames.append(canvas)
        strip  = PILImage.new("RGBA", (sum(f.width for f in frames), ih), (0, 0, 0, 0))
        offset = 0
        for f in frames:
            strip.paste(f, (offset, 0))
            offset += f.width
        return pygame.image.fromstring(strip.tobytes(), strip.size, "RGBA").convert_alpha()
    except Exception:
        return None


from collections import OrderedDict


class BoundedDict:

    def __init__(self, max_size=512):
        self._data = OrderedDict()
        self._max_size = max_size

    def get(self, key, default=None):
        if key in self._data:
            self._data.move_to_end(key)
        return self._data.get(key, default)

    def set(self, key, value):
        if key in self._data:
            self._data.move_to_end(key)
        elif len(self._data) >= self._max_size:
            self._data.popitem(last=False)
        self._data[key] = value

    def __contains__(self, key):
        return key in self._data

    def __setitem__(self, key, value):
        self.set(key, value)

    def __getitem__(self, key):
        if key in self._data:
            self._data.move_to_end(key)
        return self._data[key]

    def clear(self):
        self._data.clear()


_frame_cache = BoundedDict(max_size=256)
_misc_cache = BoundedDict(max_size=128)


def _load_frame_set(path: str, count: int, target_h: int,
                    start_index: int = 0, frame_w: int = 0) -> list[pygame.Surface]:
    cache_key = f"{path}:{count}:{target_h}:{start_index}"
    if cache_key in _frame_cache:
        return _frame_cache.get(cache_key)
    if not path or not os.path.isfile(path):
        _frame_cache.set(cache_key, [])
        return []
    try:
        sheet    = pygame.image.load(path).convert_alpha()
        sw, sh   = sheet.get_size()
        fw       = frame_w if frame_w > 0 else sw
        ratio    = target_h / max(sh, 1)
        tw       = max(1, int(fw * ratio))
        frames   = []
        for i in range(count):
            x = (start_index + i) * fw
            if x + fw > sw:
                break
            f = sheet.subsurface(pygame.Rect(x, 0, fw, sh)).copy()
            frames.append(pygame.transform.smoothscale(f, (tw, target_h)))
        _frame_cache[cache_key] = frames
        return list(frames)
    except Exception:
        _frame_cache.set(cache_key, [])
        return []


def load_character_from_config(char_cfg: dict, target_h: int = 160) -> tuple[list, list]:
    _here = os.path.dirname(os.path.abspath(__file__))

    def _resolve(p):
        if not p:
            return p
        if os.path.isabs(p) and os.path.isfile(p):
            return p
        full = os.path.join(_here, p)
        if os.path.isfile(full):
            return full
        cwd = os.path.join(os.getcwd(), p)
        if os.path.isfile(cwd):
            return cwd
        return p

    idle_path  = _resolve(char_cfg.get("asset") or char_cfg.get("idle") or "")
    pose_path  = _resolve(char_cfg.get("asset_pose") or char_cfg.get("pose") or "")
    frame_data = char_cfg.get("frame_data", [])

    if frame_data:
        idle_frames = _load_frames_from_data(idle_path, frame_data, target_h)
        pose_frames = _load_frames_from_data(pose_path, frame_data, target_h)
    else:
        idle_frames = _load_single_image(idle_path, target_h)
        pose_frames = _load_single_image(pose_path, target_h)

    if not idle_frames and idle_path:
        idle_frames = _load_single_image(idle_path, target_h)
    if not pose_frames and pose_path:
        pose_frames = _load_single_image(pose_path, target_h)

    return idle_frames, pose_frames


def _load_frames_from_data(path: str, frame_data: list,
                           target_h: int) -> list[pygame.Surface]:
    path = _resolve_asset_path(path)
    if not path or not os.path.isfile(path):
        return []
    cache_key = f"fdata:{path}:{target_h}:{len(frame_data)}"
    if cache_key in _frame_cache:
        return list(_frame_cache[cache_key])
    try:
        sheet    = pygame.image.load(path).convert_alpha()
        sw, sh   = sheet.get_size()
        non_zero = [fd for fd in frame_data if fd.get("w", 0) > 0 and fd.get("h", 0) > 0]
        n_frames = len(non_zero)
        is_uniform  = False
        nominal_fh  = sh
        if n_frames > 1:
            unique_ws  = {fd["w"] for fd in non_zero}
            unique_hs  = {fd["h"] for fd in non_zero}
            is_uniform = (len(unique_ws) == 1 and len(unique_hs) == 1)
            nominal_fh = list(unique_hs)[0]

        islands = []
        if is_uniform:
            try:
                if not _HAS_PIL or not _HAS_NUMPY:
                    raise ImportError
                raw_str = pygame.image.tostring(sheet, "RGBA")
                pil_img = PILImage.frombytes("RGBA", sheet.get_size(), raw_str)
                alpha = pil_img.split()[3]
                col_sums = list(np.array(alpha).sum(axis=0))
                in_island = False
                start = 0
                for x in range(sw):
                    if col_sums[x] > 0 and not in_island:
                        in_island = True
                        start = x
                    elif col_sums[x] == 0 and in_island:
                        in_island = False
                        islands.append((start, x))
                if in_island:
                    islands.append((start, sw))
            except Exception:
                    pass

        raw_cuts    = []
        is_full     = []
        use_islands = (len(islands) == n_frames)
        float_idx   = 0

        for i, fd in enumerate(frame_data):
            sx, sy, fw, fh = fd["x"], fd["y"], fd["w"], fd["h"]
            if fw == 0 or fh == 0:
                scale  = target_h / max(sh, 1)
                draw_w = max(1, int(sw * scale))
                raw_cuts.append(pygame.transform.smoothscale(sheet, (draw_w, target_h)))
                is_full.append(True)
                continue
            if use_islands:
                ix0, ix1 = islands[float_idx]
                sx    = ix0
                act_w = ix1 - ix0
                act_h = min(nominal_fh, sh - sy)
                float_idx += 1
            elif is_uniform:
                x0    = round(float_idx * sw / n_frames)
                x1    = round((float_idx + 1) * sw / n_frames)
                sx    = x0
                act_w = x1 - x0
                act_h = min(nominal_fh, sh - sy)
                float_idx += 1
            else:
                act_w = min(fw, sw - sx)
                act_h = min(fh, sh - sy)
            if act_w <= 0 or act_h <= 0:
                continue
            raw_cuts.append(sheet.subsurface(pygame.Rect(sx, sy, act_w, act_h)).copy())
            is_full.append(False)

        if not raw_cuts:
            _frame_cache[cache_key] = []
            return []

        uy0 = uy1 = None
        try:
            if not _HAS_PIL:
                raise ImportError
            for surf, full in zip(raw_cuts, is_full):
                if full:
                    continue
                raw_str  = pygame.image.tostring(surf, "RGBA")
                pil_surf = PILImage.frombytes("RGBA", surf.get_size(), raw_str)
                bbox     = pil_surf.getbbox()
                if not bbox:
                    continue
                _, by0, _, by1 = bbox
                uy0 = by0 if uy0 is None else min(uy0, by0)
                uy1 = by1 if uy1 is None else max(uy1, by1)
            if uy0 is not None:
                PAD      = 6
                uy0      = max(0, uy0 - PAD)
                ref_surf = next((s for s, f in zip(raw_cuts, is_full) if not f), None)
                ref_h    = ref_surf.get_height() if ref_surf else sh
                uy1      = min(ref_h, uy1 + PAD)
                use_norm = (uy1 > uy0)
            else:
                use_norm = False
        except ImportError:
            use_norm = False

        frames = []
        for surf, full in zip(raw_cuts, is_full):
            if full:
                frames.append(surf)
                continue
            if use_norm:
                cw = surf.get_width()
                ch = min(uy1, surf.get_height()) - uy0
                if cw > 0 and ch > 0:
                    try:
                        surf = surf.subsurface(pygame.Rect(0, uy0, cw, ch)).copy()
                    except Exception:
                        pass
            scale  = target_h / max(surf.get_height(), 1)
            draw_w = max(1, int(surf.get_width() * scale))
            frames.append(pygame.transform.smoothscale(surf, (draw_w, target_h)))

        _frame_cache[cache_key] = frames
        return list(frames)
    except Exception:
        _frame_cache[cache_key] = []
        return []


def _load_single_image(path: str, target_h: int) -> list[pygame.Surface]:
    if not path:
        return []
    if not os.path.isabs(path):
        resolved = os.path.join(os.path.dirname(os.path.abspath(__file__)), path)
        if os.path.isfile(resolved):
            path = resolved
    if not os.path.isfile(path):
        return []
    cache_key = f"single:{path}:{target_h}"
    if cache_key in _frame_cache:
        return list(_frame_cache[cache_key])
    try:
        img    = pygame.image.load(path).convert_alpha()
        iw, ih = img.get_size()
        scale  = target_h / max(ih, 1)
        draw_w = max(1, int(iw * scale))
        scaled = pygame.transform.smoothscale(img, (draw_w, target_h))
        _frame_cache[cache_key] = [scaled]
        return list(_frame_cache[cache_key])
    except Exception:
        _frame_cache[cache_key] = []
        return []

def _resolve_asset_path(path: str) -> str:
    if not path:
        return path
    if os.path.isabs(path) and os.path.isfile(path):
        return path
    here = os.path.dirname(os.path.abspath(__file__))
    for candidate in (os.path.join(here, path), os.path.join(os.getcwd(), path)):
        if os.path.isfile(candidate):
            return candidate
    return path


def analyse_sheets(working_path: str, problem_path: str,
                   cols: int = 6, out_dir: str = "sheet_debug") -> dict:
    if not _HAS_PIL:
        print("[analyse_sheets] Pillow not installed. - bp.py:575")
        return {}
    os.makedirs(out_dir, exist_ok=True)
    report: dict = {}
    for label, path in (("working", working_path), ("problem", problem_path)):
        if not os.path.isfile(path):
            continue
        img    = PILImage.open(path).convert("RGBA")
        iw, ih = img.size
        fw     = iw / float(cols)
        bbox_sizes:     list = []
        center_offsets: list = []
        frame_dir = os.path.join(out_dir, label)
        os.makedirs(frame_dir, exist_ok=True)
        for i in range(cols):
            x0, x1 = int(i * fw), int((i + 1) * fw)
            frame  = img.crop((x0, 0, x1, ih))
            bbox   = frame.getbbox()
            if bbox:
                bw = bbox[2] - bbox[0]
                bh = bbox[3] - bbox[1]
                bbox_sizes.append((bw, bh))
                cx = (bbox[0] + bbox[2]) / 2.0
                cy = (bbox[1] + bbox[3]) / 2.0
                center_offsets.append((cx - (x1 - x0) / 2.0, cy - ih / 2.0))
            else:
                bbox_sizes.append((0, 0))
                center_offsets.append((0.0, 0.0))
            frame.save(os.path.join(frame_dir, f"frame_{i:02d}.png"))
        avg_bw = sum(b[0] for b in bbox_sizes) / max(1, len(bbox_sizes))
        avg_bh = sum(b[1] for b in bbox_sizes) / max(1, len(bbox_sizes))
        max_cx = max(abs(o[0]) for o in center_offsets)
        max_cy = max(abs(o[1]) for o in center_offsets)
        report[label] = {
            "canvas":           (iw, ih),
            "avg_content":      (round(avg_bw, 1), round(avg_bh, 1)),
            "max_pivot_offset": (round(max_cx, 2), round(max_cy, 2)),
        }
    return report


def _load_story_levels() -> list[dict]:
    here = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(here, "dialogue.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        levels = data.get("levels", [])
        for lv in levels:
            if isinstance(lv.get("bg"), list):
                lv["bg"] = tuple(lv["bg"])
            lv.setdefault("audio_file", "")
        return levels
    except Exception as e:
        print(f"[bp] WARNING: Could not load dialogue.json ({e}). - bp.py:629")
        return []


STORY_LEVELS: list[dict] = _load_story_levels()


_ACHIEVEMENT_RULES: list[AchievementRule] = [
    AchievementRule("first_clear",     lambda p, sc, rk, df, ac, ms: p.total_games >= 1),
    AchievementRule("ten_clears",      lambda p, sc, rk, df, ac, ms: p.total_games >= 10),
    AchievementRule("s_rank",          lambda p, sc, rk, df, ac, ms: rk == "S"),
    AchievementRule("s_rank_hard",     lambda p, sc, rk, df, ac, ms: rk == "S" and df == "Hard"),
    AchievementRule("perfect_accuracy",lambda p, sc, rk, df, ac, ms: ac >= 1.0),
    AchievementRule("story_complete",  lambda p, sc, rk, df, ac, ms: p.story_progress >= len(STORY_LEVELS)),
    AchievementRule("no_miss",         lambda p, sc, rk, df, ac, ms: ms == 0),
    AchievementRule("on_fire",         lambda p, sc, rk, df, ac, ms: p.streak >= 10),
    AchievementRule("veteran",         lambda p, sc, rk, df, ac, ms: p.total_games >= 50),
    AchievementRule("shopaholic",      lambda p, sc, rk, df, ac, ms: len(p.owned_upgrades) >= 5),
    AchievementRule("insane_s",        lambda p, sc, rk, df, ac, ms: rk == "S" and df == "Insane"),
]


def _frames(*indices: int) -> list[int]:
    return list(indices)

def _frame_span(count: int) -> list[int]:
    return list(range(max(1, count)))


class AnimState:
    __slots__ = ("frame_indices", "fps", "loop", "hold_s", "beat_sync",
                 "start_time", "is_playing")

    def __init__(self, frame_indices: list[int], fps: float = 12.0,
                 loop: bool = True, hold_s: float = 0.18,
                 beat_sync: bool = False) -> None:
        self.frame_indices = frame_indices
        self.fps        = max(0.1, fps)
        self.loop       = loop
        self.hold_s     = hold_s
        self.beat_sync  = beat_sync
        self.start_time = 0.0
        self.is_playing = False

    def get_frame(self, current_time: float, bpm: float = 120.0) -> int:
        if not self.frame_indices:
            return 0
        elapsed   = current_time - self.start_time
        eff_fps   = self.fps * (bpm / 120.0) if self.beat_sync else self.fps
        frame_dur = 1.0 / eff_fps
        index     = int(elapsed / frame_dur)
        if self.loop:
            return self.frame_indices[index % len(self.frame_indices)]
        return self.frame_indices[min(index, len(self.frame_indices) - 1)]


PLAYER_ANIM_STATES = {
    "idle":  AnimState(_frames(0, 1),   fps=4.0,  loop=True,  beat_sync=True),
    "left":  AnimState(_frame_span(3),  fps=10.0, loop=False, hold_s=0.35),
    "down":  AnimState(_frame_span(3),  fps=10.0, loop=False, hold_s=0.35),
    "up":    AnimState(_frame_span(3),  fps=10.0, loop=False, hold_s=0.35),
    "right": AnimState(_frame_span(3),  fps=10.0, loop=False, hold_s=0.35),
    "miss":  AnimState(_frame_span(2),  fps=8.0,  loop=False, hold_s=0.45),
    "win":   AnimState(_frames(0, 1),   fps=4.0,  loop=True),
    "lose":  AnimState(_frames(0, 1),   fps=4.0,  loop=True),
}
ENEMY_ANIM_STATES = {
    "idle":  AnimState(_frames(0, 1),   fps=4.0,  loop=True,  beat_sync=True),
    "left":  AnimState(_frame_span(3),  fps=10.0, loop=False, hold_s=0.35),
    "down":  AnimState(_frame_span(3),  fps=10.0, loop=False, hold_s=0.35),
    "up":    AnimState(_frame_span(3),  fps=10.0, loop=False, hold_s=0.35),
    "right": AnimState(_frame_span(3),  fps=10.0, loop=False, hold_s=0.35),
    "miss":  AnimState(_frame_span(2),  fps=6.0,  loop=False, hold_s=0.45),
    "taunt": AnimState(_frame_span(3),  fps=7.0,  loop=False, hold_s=0.55),
    "win":   AnimState(_frames(0, 1),   fps=4.0,  loop=True),
    "lose":  AnimState(_frames(0, 1),   fps=4.0,  loop=True),
}


class CharacterAnimController:
    _STATE_IDLE   = 0
    _STATE_ACTION = 1
    _DEFAULT_FPS_MS = 250

    def __init__(self, bpm: float = 120.0) -> None:
        self._state         = self._STATE_IDLE
        self._frame_idx     = 0
        self._timer         = 0
        self._action_timer  = 0
        self._total_frames  = 6
        self._on_action_end = None
        self.set_bpm(bpm)

    def set_bpm(self, bpm: float) -> None:
        ms_per_beat  = 60000.0 / max(bpm, 1.0)
        self._fps_ms = max(80, int(ms_per_beat / 2))

    def trigger_action(self, hold_ms: int = 0) -> None:
        self._state        = self._STATE_ACTION
        self._frame_idx    = 0
        self._timer        = 0
        self._action_timer = hold_ms if hold_ms > 0 else self._fps_ms * 2

    def set_on_action_end(self, callback) -> None:
        self._on_action_end = callback

    def update(self, dt_ms: int) -> None:
        self._timer += dt_ms
        if self._timer >= self._fps_ms:
            self._timer    -= self._fps_ms
            self._frame_idx = (self._frame_idx + 1) % max(self._total_frames, 1)
        if self._state == self._STATE_ACTION:
            self._action_timer -= dt_ms
            if self._action_timer <= 0:
                self._state     = self._STATE_IDLE
                self._frame_idx = 0
                if self._on_action_end:
                    self._on_action_end()

    @property
    def is_action(self) -> bool:
        return self._state == self._STATE_ACTION

    def stop_action(self) -> None:
        if self._state == self._STATE_ACTION:
            self._state     = self._STATE_IDLE
            self._frame_idx = 0

    @property
    def frame_index(self) -> int:
        return self._frame_idx

    @property
    def total_frames(self) -> int:
        return self._total_frames

    @total_frames.setter
    def total_frames(self, n: int) -> None:
        self._total_frames = max(1, n)
        self._frame_idx    = min(self._frame_idx, self._total_frames - 1)


class SyncManager:
    def __init__(self, bpm: float = 120.0) -> None:
        self.bpm                = bpm
        self.ms_per_beat        = 60000.0 / bpm
        self._prev_beat         = -1
        self.beat_count         = 0
        self.bump               = False
        self._music_start_wall  = -1.0
        self._music_started     = False
        # True: song time comes from the mixer. False: from the wall clock,
        # for levels with no audio (set by LevelState once it knows).
        self.audio_driven       = True
        self._clock             = SongClock()

    def pause(self) -> None:
        self._clock.pause()

    def resume(self) -> None:
        self._clock.resume()

    def notify_music_started(self) -> None:
        self._clock.start()
        self._music_start_wall = pygame.time.get_ticks()
        self._music_started    = True
        self._prev_beat        = -1
        self.beat_count        = 0
        self._snapped_pos      = 0.0

    def update_bpm(self, bpm: float) -> None:
        self.bpm         = max(1.0, float(bpm))
        self.ms_per_beat = 60000.0 / self.bpm

    def get_ms(self) -> float:
        if not self.audio_driven:
            return self._clock.now() * 1000.0
        pos = pygame.mixer.music.get_pos()
        if pos >= 0:
            return float(pos)
        return 0.0

    def get_current_beat(self) -> float:
        return self.get_ms() / self.ms_per_beat

    def get_beat_progress(self) -> float:
        return self.get_current_beat() % 1.0

    _OFFSET_S: float = 0.0

    _OFFSET_PRECOMPUTED: float = 0.0

    def get_pos_s(self) -> float:
        if not self.audio_driven:
            raw = self._clock.now() + self._OFFSET_PRECOMPUTED
            return raw if raw > 0.0 else 0.0
        pos = pygame.mixer.music.get_pos()
        raw = (pos / 1000.0 if pos >= 0 else 0.0) + self._OFFSET_PRECOMPUTED
        return raw if raw > 0.0 else 0.0
    def snap(self) -> float:
        self._snapped_pos: float = self.get_pos_s()
        return self._snapped_pos

    @property
    def pos_s(self) -> float:
        return getattr(self, '_snapped_pos', self.get_pos_s())

    def update(self) -> bool:
        beat     = self.get_current_beat()
        new_beat = int(beat)
        if new_beat != self._prev_beat and new_beat > self._prev_beat:
            self._prev_beat = float(new_beat)
            self.beat_count = new_beat
            self.bump       = True
            return True
        self.bump = False
        return False


class SpriteAnimator:
    def __init__(self, state_table: dict, sync: SyncManager,
                 default_state: str = "idle") -> None:
        self._table         = state_table
        self._sync          = sync
        self._state_name    = default_state
        self._state         = state_table[default_state]
        self._time_in_state = 0.0
        self._last_audio_s  = -1.0

        self.frame_index    = 0
        self.frame_frac     = 0.0
        self._on_state_end  = None

    @property
    def state_name(self) -> str:
        return self._state_name

    def play(self, name: str, force: bool = False) -> None:
        if name not in self._table:
            name = "idle"
        self._state_name        = name
        self._state             = self._table[name]
        self._time_in_state     = 0.0
        self._state.start_time  = self._sync.get_pos_s()
        self._state.is_playing  = True

    def update(self) -> None:
        curr_audio_s = self._sync.pos_s
        if self._last_audio_s < 0:
            dt = 0.0
        else:
            audio_dt = curr_audio_s - self._last_audio_s
            dt = min(3.0 / max(FPS, 1), max(0.0, audio_dt))
        self._last_audio_s = curr_audio_s
        self._time_in_state += dt

        if self._state.beat_sync:
            beat_progress    = self._sync.get_current_beat() % 1.0
            n                = len(self._state.frame_indices)
            idx              = int(beat_progress * n) % max(n, 1)
            self.frame_index = self._state.frame_indices[idx]
            self.frame_frac  = (beat_progress * n) % 1.0
        else:
            n        = len(self._state.frame_indices)
            duration = n / max(self._state.fps, 0.1)
            raw_idx  = self._time_in_state * self._state.fps
            if self._time_in_state < duration:
                idx              = int(raw_idx)
                self.frame_index = self._state.frame_indices[min(idx, n - 1)]
                self.frame_frac  = raw_idx % 1.0
            elif self._state.loop:
                self._time_in_state %= duration
                idx              = int(self._time_in_state * self._state.fps)
                self.frame_index = self._state.frame_indices[min(idx, n - 1)]
                self.frame_frac  = (self._time_in_state * self._state.fps) % 1.0
            elif self._time_in_state > duration + self._state.hold_s:
                cb = self._on_state_end
                if cb:
                    cb(self._state_name)
                self.play("idle")
            else:
                self.frame_index = self._state.frame_indices[-1]
                self.frame_frac  = 1.0

    def set_on_state_end(self, callback) -> None:
        self._on_state_end = callback


class SpritesheetPlayer:
    _rival_surf_cache: dict[str, pygame.Surface] = {}

    def __init__(self, char_key: str, target_h: int = 160) -> None:
        self._key  = char_key
        cfg        = CHAR_ASSETS.get(char_key)
        if cfg is None:
            cfg = {"idle": "", "pose": ""}
        self.idle_frames, self.pose_frames = load_character_from_config(cfg, target_h)
        self._ctrl      = CharacterAnimController()
        self._target_h  = target_h
        self._rival_surf: pygame.Surface | None = None
        rival_keys = set(_RIVAL_COLORS.keys()) | {
            "Easy Rival", "Medium Rival", "Hard Rival", "Insane Rival", "Chart Rival"}
        if not self.idle_frames and char_key in rival_keys:
            key = f"{char_key}:{target_h}"
            if key not in SpritesheetPlayer._rival_surf_cache:
                SpritesheetPlayer._rival_surf_cache[key] = _make_rival_surface(
                    char_key, w=target_h, h=target_h)
            self._rival_surf = SpritesheetPlayer._rival_surf_cache[key]

    def set_pose(self, lane: int = 0) -> None:
        self._ctrl.trigger_action()

    def set_idle(self) -> None:
        self._ctrl.stop_action()

    def update(self, dt_s: float) -> None:
        self._ctrl.update(int(dt_s * 1000))


    def get_surface(self, animator: "SpriteAnimator | None" = None) -> "pygame.Surface | None":
        if animator is not None:
            use_pose = (animator.state_name not in ("idle", "win", "lose")
                        and bool(self.pose_frames))
            frames = self.pose_frames if use_pose else self.idle_frames
        else:
            use_pose = self._ctrl.is_action and bool(self.pose_frames)
            frames = self.pose_frames if use_pose else self.idle_frames

        if not frames:

            return self._rival_surf

        idx = animator.frame_index if animator is not None else self._ctrl.frame_index

        return frames[idx % len(frames)]

    @property
    def current_surface(self) -> "pygame.Surface | None":
        return self.get_surface(animator=None)

    def surface_from_animator(self, animator: "SpriteAnimator") -> "pygame.Surface | None":
        return self.get_surface(animator=animator)


class BaseSoundManager(ABC):
    @abstractmethod
    def play(self, name: str, lane: int = 0) -> None:
        pass

    @abstractmethod
    def play_note(self, lane: int, quality: str = "good") -> None:
        pass

    @property
    @abstractmethod
    def has_audio(self) -> bool:
        pass


class SoundManager(BaseSoundManager):
    _SILENT = frozenset({"sick", "good"})

    def __init__(self, lane_freqs: list[float] | None = None) -> None:
        self._sounds: dict = {}
        self.lane_freqs = lane_freqs or LANE_FREQS
        self._generated = False

    def _ensure_generated(self) -> None:
        if self._generated or not _HAS_NUMPY:
            return
        # Mark first so a failure (e.g. no mixer / no sndarray in the browser)
        # degrades to silence once instead of raising on every note.
        self._generated = True
        try:
            self._gen_all()
        except Exception as e:
            self._sounds.clear()
            print(f"[Sound] synthesis unavailable, running silent: {e}")

    def play(self, name: str, lane: int = 0) -> None:
        self._ensure_generated()
        if not self._sounds:
            return
        try:
            if name == "miss":
                self._sounds["miss"].play()
            elif name == "blip":
                self._sounds["blip"].play()
            elif name == "victory":
                self._sounds["victory"].play()
            elif name == "unlock":
                self._sounds["unlock"].play()
            elif name == "taunt":
                self._sounds["taunt"].play()
            elif name == "gameover":
                self._sounds["gameover"].play()
            elif name == "dialogue":
                self._sounds["dialogue"].play()
        except Exception:
            pass

    def play_note(self, lane: int, quality: str = "good") -> None:
        self._ensure_generated()
        if not self._sounds:
            return
        try:
            idx = lane % len(self.lane_freqs)
            if quality == "sick":
                self._sounds["lane_perfect"][idx].play()
            else:
                self._sounds["lane_good"][idx].play()
        except Exception:
            pass



    def _make(self, freq: float, dur_ms: int, vol: float = 0.35,
              wave: str = "piano") -> "pygame.mixer.Sound":
        import numpy as np
        n       = int(SR * dur_ms / 1000)
        t       = np.linspace(0.0, dur_ms / 1000.0, n, dtype=np.float32)
        attack  = np.minimum(1.0, np.arange(n, dtype=np.float32) / max(1, int(SR * 0.006)))
        release = np.minimum(1.0, (n - np.arange(n, dtype=np.float32)) / max(1, int(SR * 0.15)))
        env     = attack * release
        if wave == "piano":
            v = (np.sin(2 * np.pi * freq * t) * 0.55
                 + np.sin(2 * np.pi * freq * 2 * t) * 0.28
                 + np.sin(2 * np.pi * freq * 3 * t) * 0.12
                 + np.sin(2 * np.pi * freq * 4 * t) * 0.05)
        elif wave == "square":
            v = np.sign(np.sin(2 * np.pi * freq * t)).astype(np.float32)
        elif wave == "sine":
            v = np.sin(2 * np.pi * freq * t)
        else:
            v = np.random.uniform(-1, 1, n).astype(np.float32)
        samples = np.clip(v * env * vol * 32767, -32767, 32767).astype(np.int16)
        return pygame.sndarray.make_sound(np.column_stack((samples, samples)))

    def _gen_all(self) -> None:
        self._sounds["lane_good"]    = [self._make(f, 320, 0.50, "piano") for f in self.lane_freqs]
        self._sounds["lane_perfect"] = [self._make(f * 2, 180, 0.55, "sine") for f in self.lane_freqs]
        self._sounds["miss"]         = self._make(110, 180, 0.30, "square")
        self._sounds["gameover"]     = self._make(90,  700, 0.40, "square")
        self._sounds["blip"]         = self._make(440, 55,  0.25, "sine")
        self._sounds["taunt"]        = self._make(160, 240, 0.20, "square")
        self._sounds["victory"]      = self._make(660, 420, 0.45, "sine")
        self._sounds["unlock"]       = self._make(528, 260, 0.42, "sine")
        self._sounds["dialogue"]     = self._make(380, 35,  0.18, "sine")


    @property
    def has_audio(self) -> bool:
        return bool(self._sounds)


class SilentSoundManager(BaseSoundManager):
    def play(self, name: str, lane: int = 0) -> None:
        pass

    def play_note(self, lane: int, quality: str = "good") -> None:
        pass

    @property
    def has_audio(self) -> bool:
        return False


class MusicEngine:
    def __init__(self) -> None:
        self._loaded_path = None
        self._paused      = False

    def load_file(self, path: str) -> bool:
        if path and os.path.isfile(path):
            try:
                pygame.mixer.music.load(path)
                self._loaded_path = path
                self._paused      = False
                return True
            except pygame.error as e:
                print(f"Error loading music {path}: {e} - bp.py:1085")
        self._loaded_path = None
        return False

    def play(self, loops: int = 0, start_time: float = 0.0) -> None:
        if self._loaded_path:
            try:
                pygame.mixer.music.play(loops, start_time)
                self._paused = False
            except pygame.error as e:
                print(f"Error playing music: {e} - bp.py:1095")

    def pause(self) -> None:
        if self._loaded_path and not self._paused:
            pygame.mixer.music.pause()
            self._paused = True

    def resume(self) -> None:
        if self._loaded_path and self._paused:
            pygame.mixer.music.unpause()
            self._paused = False

    def stop(self) -> None:
        pygame.mixer.music.stop()
        self._paused = False

    def fade_out(self, time_ms: int = 1000) -> None:
        pygame.mixer.music.fadeout(time_ms)

    def unload(self) -> None:
        self.stop()
        try:
            pygame.mixer.music.unload()
        except Exception:
            pass
        self._loaded_path = None

    def set_volume(self, v: float) -> None:
        pygame.mixer.music.set_volume(max(0.0, min(1.0, v)))

    def scan_music_dir(self, directory: str = "") -> list[str]:
        d = directory or MUSIC_DIR
        if not os.path.isdir(d):
            return []
        return sorted([
            os.path.join(d, f) for f in os.listdir(d)
            if os.path.splitext(f)[1].lower() in SUPPORTED_AUDIO_EXTS
        ])

    def get_duration_s(self, path: str = "") -> float:

        target = path or self._loaded_path or ""
        return LevelState._read_duration_fast(target)

    @property
    def is_loaded(self) -> bool:
        return self._loaded_path is not None

    @property
    def is_playing(self) -> bool:
        return pygame.mixer.music.get_busy()

    @property
    def position_s(self) -> float:
        pos = pygame.mixer.music.get_pos()
        return pos / 1000.0 if pos >= 0 else -1.0


class NoteData:
    __slots__ = ("time_stamp", "lane", "note_type", "hit", "hold_duration")

    def __init__(self, time_stamp: float, lane: int, note_type: str = "tap",
                 hold_duration: float = 0.0) -> None:
        self.time_stamp    = time_stamp
        self.lane          = lane
        self.note_type     = note_type
        self.hit           = False
        self.hold_duration = hold_duration

    def __add__(self, other: "NoteData") -> "NoteData":
        return NoteData(min(self.time_stamp, other.time_stamp), self.lane, note_type="hold")

    def __sub__(self, other: "NoteData") -> float:
        return abs(self.time_stamp - other.time_stamp)

    def __repr__(self) -> str:
        return f"NoteData(t={self.time_stamp:.2f}, lane={self.lane}, type={self.note_type})"


class NoteObj:
    __slots__ = ("data", "lane", "speed", "x", "y", "hit", "missed",
                 "note_type", "hold_duration", "hold_active",
                 "_ghost_mode", "_trail_mode",
                 "_hold_start_s", "_hold_quality", "_hold_elapsed", "hold_state")

    def __init__(self, data: NoteData, scroll_speed: float,
                 sprite_path: str = "", columns: "dict | None" = None) -> None:
        self.data      = data
        self.lane      = data.lane
        self.speed     = scroll_speed
        self.note_type = data.note_type
        self.hit = False
        self.missed = False
        self.y = float(-NOTE_H)
        self.hold_duration = data.hold_duration
        self.hold_active = False
        self._ghost_mode = False
        self._trail_mode = False
        self._hold_start_s = 0.0
        self._hold_quality = "good"
        self._hold_elapsed = 0.0
        self.hold_state = "queued"
        cols = columns or COLUMNS
        lane_count = max(len(cols), 1)
        lane_w = BASE_W // lane_count
        col_info = next(
            (c for c in cols.values()
             if (c.lane if isinstance(c, LaneColumn) else c["lane"]) == data.lane),
            None,
        )
        cx = (col_info.x if isinstance(col_info, LaneColumn) else col_info["x"]
        if col_info is not None
        else data.lane * lane_w + lane_w // 2)
        self.x = cx - NOTE_W // 2

    @property
    def time_stamp(self) -> float:
        return self.data.time_stamp

    def update(self, current_audio_s: float, dt: float) -> None:
        if not isinstance(current_audio_s, (int, float)) or current_audio_s < 0:
            return
        if self.speed <= 0:
            return
        self.y = HIT_LINE_Y - (self.data.time_stamp - current_audio_s) * (PIXELS_PER_SEC * self.speed)

    def draw(self, surf: pygame.Surface) -> None:
        if self.hit or self.missed:
            return
        if not (0 <= self.y < BASE_H):
            return
        color = LANE_COLORS[self.lane % len(LANE_COLORS)]
        r, g, b = color


        if self.note_type == "hold" and self.hold_duration > 0:
            full_tail_h = max(12, int(
                self.hold_duration * PIXELS_PER_SEC * self.speed))
            tail_x = int(self.x) + (NOTE_W - NOTE_W + 10) // 2 + 5
            tail_w = NOTE_W - 10

            if self.hold_active:
                pygame.draw.rect(surf, (r // 2, g // 2, b // 2),
                                 (tail_x, int(self.y) + NOTE_H,
                                  tail_w, full_tail_h), border_radius=3)
                pygame.draw.rect(surf, color,
                                 (tail_x, int(self.y) + NOTE_H,
                                  tail_w, full_tail_h), 2, border_radius=3)
            else:

                pygame.draw.rect(surf, (r // 2, g // 2, b // 2),
                                 (tail_x, int(self.y) + NOTE_H,
                                  tail_w, full_tail_h), border_radius=3)
                pygame.draw.rect(surf, color,
                                 (tail_x, int(self.y) + NOTE_H,
                                  tail_w, full_tail_h), 2, border_radius=3)

                pygame.draw.rect(surf, color,
                                 (tail_x, int(self.y) + NOTE_H + full_tail_h - 6,
                                  tail_w, 6), border_radius=3)


        head_color = (
            (min(255, r + 60), min(255, g + 60), min(255, b + 60))
            if self.hold_active else color
        )
        pygame.draw.rect(surf, head_color,
                         (int(self.x), int(self.y), NOTE_W, NOTE_H),
                         border_radius=4)

        if self.hold_active:
            pygame.draw.rect(surf, (255, 255, 255),
                             (int(self.x), int(self.y), NOTE_W, NOTE_H),
                             2, border_radius=4)

class LaneStrategy(ABC):
    @abstractmethod
    def pick(self, step: int, lanes: int, prev_lanes: list[int]) -> int:
        pass

class SteadyStrategy(LaneStrategy):
    def pick(self, step: int, lanes: int, prev_lanes: list[int]) -> int:
        lane = step % lanes
        if lane not in prev_lanes:
            return lane
        for offset in range(1, lanes):
            candidate = (lane + offset) % lanes
            if candidate not in prev_lanes:
                return candidate
        return lane

class AltStrategy(LaneStrategy):
    def pick(self, step: int, lanes: int, prev_lanes: list[int]) -> int:
        lane = (step * 2 + step // max(lanes, 1)) % lanes
        if lane not in prev_lanes:
            return lane
        for offset in range(1, lanes):
            candidate = (lane + offset) % lanes
            if candidate not in prev_lanes:
                return candidate
        return lane

class BurstStrategy(LaneStrategy):
    def pick(self, step: int, lanes: int, prev_lanes: list[int]) -> int:
        lane = (step // 4 + step % 2) % lanes
        if lane not in prev_lanes:
            return lane
        for offset in range(1, lanes):
            candidate = (lane + offset) % lanes
            if candidate not in prev_lanes:
                return candidate
        return lane


class ChaosStrategy(LaneStrategy):
    def pick(self, step: int, lanes: int, prev_lanes: list[int]) -> int:
        for _ in range(12):
            lane = random.randint(0, lanes - 1)
            if lane not in prev_lanes:
                return lane
        return random.randint(0, lanes - 1)


LANE_STRATEGIES: dict[str, LaneStrategy] = {
    "steady": SteadyStrategy(),
    "alt":    AltStrategy(),
    "burst":  BurstStrategy(),
    "chaos":  ChaosStrategy(),
}
# Per-story-level rolling-note profiles.
# Each entry is keyed by story_idx (0-based). Tune freely per stage.
# - strategy:      key into LANE_STRATEGIES, or a custom name registered below
# - density_mult:  >1 = sparser (slower notes), <1 = denser (faster notes)
# - hold_chance:   probability a note becomes a hold
# - lane_bias:     optional list of lane weights (len == lanes); None = uniform
# - seed:          deterministic per-level RNG seed; None = random each run
STORY_LEVEL_GENS: list[dict] = [
    {"strategy": "steady", "density_mult": 1.20, "hold_chance": 0.05, "lane_bias": None,                 "seed": 1001},
    {"strategy": "alt",    "density_mult": 1.10, "hold_chance": 0.08, "lane_bias": None,                 "seed": 1002},
    {"strategy": "steady", "density_mult": 1.00, "hold_chance": 0.10, "lane_bias": [3,1,1,3,1,1],        "seed": 1003},
    {"strategy": "burst",  "density_mult": 0.90, "hold_chance": 0.12, "lane_bias": None,                 "seed": 1004},
    {"strategy": "alt",    "density_mult": 0.85, "hold_chance": 0.14, "lane_bias": [1,2,3,3,2,1],        "seed": 1005},
    {"strategy": "chaos",  "density_mult": 0.80, "hold_chance": 0.16, "lane_bias": None,                 "seed": 1006},
    {"strategy": "burst",  "density_mult": 0.75, "hold_chance": 0.18, "lane_bias": [1,1,2,2,3,3],        "seed": 1007},
    {"strategy": "chaos",  "density_mult": 0.70, "hold_chance": 0.20, "lane_bias": None,                 "seed": 1008},
    {"strategy": "burst",  "density_mult": 0.65, "hold_chance": 0.22, "lane_bias": [3,2,1,1,2,3],        "seed": 1009},
    {"strategy": "chaos",  "density_mult": 0.55, "hold_chance": 0.28, "lane_bias": None,                 "seed": 1010},
]


class BiasedStrategy(LaneStrategy):
    """Wraps another strategy but biases lane selection by a weight vector."""
    def __init__(self, inner: LaneStrategy, weights: list[int]) -> None:
        self._inner = inner
        self._w = list(weights)

    def pick(self, step: int, lanes: int, prev_lanes: list[int]) -> int:
        # 60% follow the inner strategy, 40% weighted-random — keeps shape but adds bias.
        if random.random() < 0.6:
            return self._inner.pick(step, lanes, prev_lanes)
        w = self._w[:lanes] if len(self._w) >= lanes else (self._w + [1]*(lanes-len(self._w)))
        total = sum(w) or 1
        r = random.uniform(0, total)
        acc = 0
        for i, wi in enumerate(w):
            acc += wi
            if r <= acc and i not in prev_lanes:
                return i
        return random.randint(0, lanes - 1)


def build_story_rolling(story_idx: int, bpm: float, lanes: int,
                        scroll_speed: float, difficulty: str) -> "RollingNoteGenerator":
    """Factory: build a RollingNoteGenerator configured for a specific story level."""
    cfg = (STORY_LEVEL_GENS[story_idx]
           if 0 <= story_idx < len(STORY_LEVEL_GENS)
           else {"strategy": "steady", "density_mult": 1.0, "hold_chance": 0.10,
                 "lane_bias": None, "seed": None})

    base_strat = LANE_STRATEGIES.get(cfg["strategy"], LANE_STRATEGIES["steady"])
    strat = BiasedStrategy(base_strat, cfg["lane_bias"]) if cfg.get("lane_bias") else base_strat

    if cfg.get("seed") is not None:
        random.seed(cfg["seed"])

    gen = RollingNoteGenerator(
        bpm=bpm, lanes=lanes, scroll_speed=scroll_speed,
        difficulty=difficulty, strategy=strat,
    )
    # Apply density + hold-chance overrides.
    gen._note_gap_s = max(RollingNoteGenerator.MIN_GAP_S,
                          gen._note_gap_s * float(cfg.get("density_mult", 1.0)))
    gen._story_hold_chance = float(cfg.get("hold_chance", 0.10))
    return gen


class RollingNoteGenerator:
    LOOKAHEAD_S = 8.0
    MIN_GAP_S   = 0.10

    def __init__(self, bpm, lanes, scroll_speed, difficulty="Medium",
                 strategy=None, density_override=None):
        self.bpm = max(60.0, bpm)
        self.lanes = max(1, min(lanes, MAX_LANES))
        self.scroll_speed = scroll_speed
        self.difficulty = difficulty
        beat_s = 60.0 / self.bpm


        density = {"Easy": 5.5, "Medium": 2.5, "Hard": 1, "Insane": 0.35}
        base = density_override if density_override is not None else density.get(difficulty, 2)
        self._note_gap_s = max(self.MIN_GAP_S, beat_s * base)

        self._next_ts = 3.0
        self._prev_lanes: list[int] = [-1, -1]

        if strategy is not None:
            self._strategy = strategy
        else:
            pool = {
                "Easy": ["steady", "steady", "steady"],
                "Medium": ["steady", "steady", "alt"],
                "Hard": ["burst", "alt", "chaos"],
                "Insane": ["chaos", "chaos", "burst"],
            }.get(difficulty, ["steady", "burst", "alt"])
            self._strategy = LANE_STRATEGIES[random.choice(pool)]

    def _pick_lane(self) -> int:
        step = int(self._next_ts / max(self._note_gap_s, 0.01))
        return self._strategy.pick(step, self.lanes, self._prev_lanes)

    def poll(self, now_s: float, scroll_speed: float | None = None) -> list[NoteData]:
        if scroll_speed is not None:
            self.scroll_speed = scroll_speed
        new_notes: list[NoteData] = []
        target       = now_s + self.LOOKAHEAD_S
        next_ts      = self._next_ts
        _gap         = self._note_gap_s
        _lanes       = self.lanes
        _strategy    = self._strategy
        _prev        = self._prev_lanes
        _hold_chance = getattr(self, "_story_hold_chance", None)
        if _hold_chance is None:
            _hold_chance = {"Easy": 0.06, "Medium": 0.10, "Hard": 0.16, "Insane": 0.22}.get(self.difficulty, 0.10)

        _rand        = random.random
        _uniform     = random.uniform
        MAX_PER_POLL = 64
        while next_ts < target and len(new_notes) < MAX_PER_POLL:
            lane  = _strategy.pick(int(next_ts / _gap), _lanes, _prev)
            _prev = [_prev[-1], lane]
            if _rand() < _hold_chance:
                new_notes.append(NoteData(next_ts, lane, "hold", round(_uniform(0.3, 1.2), 2)))
            else:
                new_notes.append(NoteData(next_ts, lane, "tap", 0.0))
            next_ts += _gap
        self._prev_lanes = _prev
        self._next_ts    = next_ts
        return new_notes


class BaseChart(ABC):
    @classmethod
    def from_json(cls, path: str) -> "BaseChart":
        instance = cls.__new__(cls)
        instance.load_chart(path)
        return instance

    @abstractmethod
    def load_chart(self, path: str) -> tuple:
        pass

    @abstractmethod
    def generate(self) -> list:
        pass

    @abstractmethod
    def validate(self) -> bool:
        pass

    @abstractmethod
    def save(self, path: str) -> bool:
        pass

class Chart(BaseChart):
    def __init__(self, bpm: float = 120.0, lanes: int = LANES,
                 scroll_speed: float = 6.0) -> None:
        self.notes:        list[NoteData] = []
        self.bpm          = max(1.0, float(bpm))
        self.lanes        = min(lanes, MAX_LANES)
        self.scroll_speed = scroll_speed

    def add_note(self, time_stamp: float, lane: int, note_type: str = "tap") -> None:
        self.notes.append(NoteData(time_stamp, lane, note_type))
        self.notes.sort(key=lambda n: n.time_stamp)

    def generate_pattern(self, note_count: int = 300,
                         song_duration_s: float = 0.0,
                         strategy_name: str = "steady") -> list[NoteData]:
        if note_count <= 0:
            self.notes = []
            return self.notes
        self.notes  = []
        beat_sec    = 60.0 / self.bpm
        timestamps: set[float] = set()
        for sub in (1, 2, 4, 8, 16):
            sub_sec = beat_sec / sub
            span    = ((song_duration_s - beat_sec) if song_duration_s > 0
                       else note_count * beat_sec * 1.5)
            span    = max(span, beat_sec * 2)
            t       = beat_sec
            while t < span - 0.01:
                timestamps.add(round(t, 4))
                t += sub_sec
            if len(timestamps) >= note_count * 2:
                break
        all_ts = sorted(timestamps)
        if len(all_ts) > note_count:
            step   = (len(all_ts) - 1) / (note_count - 1)
            all_ts = [all_ts[int(i * step)] for i in range(note_count)]
        strategy_name = strategy_name if note_count >= 8 else "steady"
        strategy = LANE_STRATEGIES.get(strategy_name, LANE_STRATEGIES["steady"])
        prev_lanes = [-1, -1]
        pending: "NoteData | None" = None
        pad_step = max(0.01, beat_sec / 16)
        while len(all_ts) < note_count:
            last = all_ts[-1] if all_ts else 0.0
            all_ts.append(round(last + pad_step, 4))
        for i, ts in enumerate(all_ts):
            for _ in range(10):
                lane = strategy.pick(i, self.lanes, prev_lanes)
                if lane not in prev_lanes:
                    break
            prev_lanes = [prev_lanes[-1], lane]
            n_type     = "hold" if random.random() < 0.10 else "tap"
            new_note   = NoteData(ts, lane, n_type)
            if (pending is not None
                    and pending.lane == new_note.lane
                    and (new_note - pending) < 0.08):
                self.notes.append(pending + new_note)
                pending = None
            else:
                if pending is not None:
                    self.notes.append(pending)
                pending = new_note
        if pending is not None:
            self.notes.append(pending)
        return self.notes

    def load_chart(self, path: str) -> tuple[str, str]:
        _backup = list(self.notes)
        self.notes = []

        if not path or not os.path.isfile(path):
            print(f"[Chart] File not found: {path}")
            return "Untitled", ""

        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)

            if not isinstance(d, dict):
                raise ValueError("Chart root must be dict")

            self.bpm = max(1.0, float(d.get("bpm", 120.0)))
            self.lanes = min(max(1, int(d.get("lanes", LANES))), MAX_LANES)
            self.scroll_speed = max(0.1, float(d.get("scroll_speed", 6.0)))

            for i, n in enumerate(d.get("notes", [])):
                if not isinstance(n, dict):
                    continue
                if "time_stamp" not in n or "lane" not in n:
                    continue
                try:
                    self.notes.append(NoteData(
                        float(n["time_stamp"]),
                        int(n["lane"]),
                        str(n.get("note_type", "tap")),
                        float(n.get("hold_duration", 0.0)),
                    ))
                except (TypeError, ValueError):
                    pass

            return str(d.get("title", "Untitled")), str(d.get("audio_file", ""))

        except (json.JSONDecodeError, ValueError, OSError) as e:
            print(f"[Chart] Load error {path}: {type(e).__name__}: {e}")
            self.notes = _backup
            return "Untitled", ""
        except Exception as e:
            print(f"[Chart] UNEXPECTED error {path}: {e}")
            self.notes = _backup
            return "Untitled", ""

    def generate(self) -> list:
        return self.notes

    def validate(self) -> bool:
        return len(self.notes) > 0 and self.bpm > 0

    def save(self, path: str) -> bool:
        return self.save_chart(path)

    def save_chart(self, path: str, title: str = "Untitled",
                   audio_file: str = "") -> bool:
        os.makedirs(os.path.dirname(path) if os.path.dirname(path) else ".", exist_ok=True)
        data = {
            "title": title, "audio_file": audio_file,
            "bpm": self.bpm, "lanes": self.lanes,
            "scroll_speed": self.scroll_speed,
            "notes": [{"time_stamp": n.time_stamp, "lane": n.lane,
                       "note_type": n.note_type,
                       "hold_duration": n.hold_duration} for n in self.notes],
        }
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            return True
        except Exception:
            return False

    def __len__(self) -> int:
        return len(self.notes)

    def __iter__(self):
        return iter(self.notes)

    def build_note_objects(self, note_sprite_path="placeholder:note") -> list[NoteObj]:
        def _path_for(lane: int) -> str:
            if isinstance(note_sprite_path, dict):
                return note_sprite_path.get(lane, "placeholder:note")
            return str(note_sprite_path)
        return [NoteObj(nd, self.scroll_speed, _path_for(nd.lane))
                for nd in sorted(self.notes, key=lambda n: n.time_stamp)]


class AutoChart(BaseChart):
    def load_chart(self, path: str) -> tuple:
        return ("", "")

    def generate(self) -> list:
        return []

    def validate(self) -> bool:
        return True

    def save(self, path: str) -> bool:
        return True

class Song:
    def __init__(self, title: str = "Rock Anthem", bpm: float = 120.0,
                 audio_file: str = "", difficulty: str = "Medium") -> None:
        self.title      = title
        self.bpm        = bpm
        self.audio_file = audio_file
        self.difficulty = difficulty
        config          = DIFFICULTIES.get(difficulty, DIFFICULTIES["Medium"])
        self.chart      = Chart(bpm=bpm, scroll_speed=config["speed"])

    def __repr__(self) -> str:
        return (f"Song(title={self.title!r}, bpm={self.bpm}, "
                f"difficulty={self.difficulty!r}, "
                f"audio={self.audio_file!r})")

    def generate_chart(self, duration_s=0.0, strategy_name="steady"):
        d = DIFFICULTIES.get(self.difficulty, DIFFICULTIES["Medium"])
        self.chart.generate_pattern(note_count=d["notes"], song_duration_s=duration_s, strategy_name=strategy_name)
        return self.chart


class Score:
    __slots__ = ("_value", "_multiplier")

    def __init__(self, value: int = 0, multiplier: int = 1) -> None:
        self._value      = value
        self._multiplier = multiplier

    @property
    def value(self) -> int:
        return self._value

    def add(self, pts: int, combo: int = 1, bonus: int = 0) -> int:
        earned   = (pts * max(1, combo) * self._multiplier) + bonus
        self._value += earned
        return earned

    def reset(self) -> None:
        self._value = 0

    def _set_direct(self, v: int) -> None:
        self._value = max(0, int(v))

    def __int__(self)  -> int:  return self._value
    def __add__(self, other: "Score") -> "Score": return Score(self._value + other._value, self._multiplier)
    def __gt__(self,  other: "Score") -> bool:    return self._value > other._value
    def __lt__(self,  other: "Score") -> bool:    return self._value < other._value
    def __eq__(self,  other: "Score") -> bool:    return self._value == other._value
    def __repr__(self) -> str: return f"Score({self._value}, x{self._multiplier})"


class FNFHealthBar(ABC):
    def __init__(self, enemy_name: str = "Mat", training: bool = False,
                 difficulty: str = "Medium") -> None:
        stats            = ENEMY_STATS.get(enemy_name, {})
        self.sick_gain   = stats.get("sick_gain", 3.5)
        self.good_gain   = self.sick_gain * 0.4

        raw_miss = stats.get("miss_cost", -8.0)
        self.miss_cost = max(raw_miss, -5.0)
        self.enemy_tick = {
            "Easy": -0.010, "Medium": -0.020,
            "Hard": -0.030, "Insane": -0.040,
        }.get(difficulty, -0.020)
        self._value      = 50.0
        self._lerp_value = 50.0
        self.training    = training

    @property
    def value(self) -> float:
        return self._value

    @value.setter
    def value(self, v: float) -> None:
        min_val      = 1.0 if self.training else 0.0
        self._value  = max(min_val, min(100.0, v))

    @property
    def lerp_value(self) -> float:
        return self._lerp_value

    @lerp_value.setter
    def lerp_value(self, v: float) -> None:
        self._lerp_value = max(0.0, min(100.0, v))

    def update_hit(self, quality: str) -> None:
        if quality == "sick":
            self.value += self.sick_gain
        elif quality == "good":
            self.value += self.good_gain
        elif quality == "miss" and not self.training:
            self.value += self.effective_miss_cost

    @property
    def effective_miss_cost(self) -> float:

        return self.miss_cost

    def update_tick(self, dt: float) -> None:
        lv = self._lerp_value
        if lv > 65.0:
            drain = self.enemy_tick * 0.08
        elif lv > 50.0:
            drain = self.enemy_tick * 0.30
        elif lv > 35.0:
            drain = self.enemy_tick * 0.80
        else:
            drain = self.enemy_tick * 1.20
        tick_delta = max(drain * min(dt * 60.0, 2.0), -0.35)
        if not self.training and self._value > 1.0:
            self.value += tick_delta
        self._lerp_value = lv + (self._value - lv) * 0.08



    @property
    def player_ratio(self) -> float:
        return self._lerp_value / 100.0

    @property
    def enemy_ratio(self) -> float:
        return 1.0 - self.player_ratio

    @property
    def is_dead(self) -> bool:
        return self._value <= 0.0

    @property
    def is_victory(self) -> bool:
        return self._value >= 100.0

class StoryHealthBar(FNFHealthBar):
    def __init__(self, enemy_name: str = "Mat", difficulty: str = "Medium") -> None:
        super().__init__(enemy_name=enemy_name, training=False, difficulty=difficulty)

    def __repr__(self) -> str:
        return f"StoryHealthBar(value={self._value:.1f})"



class InfiniteHealthBar(FNFHealthBar):

    def update_hit(self, quality: str) -> None:
        pass

    def update_tick(self, dt: float) -> None:
        pass

    @property
    def is_dead(self) -> bool:
        return False

    @property
    def is_victory(self) -> bool:
        return False


class TrainingHealthBar(InfiniteHealthBar):

    def __init__(self, enemy_name: str = "Mat") -> None:
        super().__init__(enemy_name=enemy_name, training=True)

    def update_hit(self, quality: str) -> None:
        pass

    def update_tick(self, dt: float) -> None:
        self.value      = 100.0
        self.lerp_value = 100.0

    @property
    def is_dead(self) -> bool:
        return False

    @property
    def is_victory(self) -> bool:
        return False


class PracticeHealthBar(InfiniteHealthBar):
    pass

class HitJudge:

    def __init__(self, scroll_speed: float) -> None:
        self._sick_s = PERFECT_S
        self._good_s = GOOD_S

    def judge(self, delta_s: float) -> "str | None":
        if delta_s <= self._sick_s:
            return "sick"
        if delta_s <= self._good_s:
            return "good"
        return None


class Entity(ABC):
    def __init__(self, sync: "SyncManager | None" = None) -> None:
        self.sprite_state = "idle"
        self.idle_frame   = 0
        self._sync        = sync
        self._animator: "SpriteAnimator | None" = None

    def attach_sync(self, sync: "SyncManager") -> None:
        self._sync = sync

    def update_anim(self) -> None:
        if self._animator:
            self._animator.update()

    @property
    def frame_index(self) -> int:
        return self._animator.frame_index if self._animator else 0

    @abstractmethod
    def describe(self) -> str:
        pass

    @abstractmethod
    def perform_action(self, lane: int = 0) -> None:
        pass

    @abstractmethod
    def reset(self) -> None:
        pass


class Enemy(Entity):
    TAUNTS = [
        "You call that rhythm?", "Is that ALL you've got?",
        "Feel the heat!", "Can't keep up with me!", "This is MY stage!",
        "BORING!", "I've seen better from a beginner!", "You're falling apart!",
    ]
    IDLE  = "idle"
    PLAY  = "play"
    TAUNT = "taunt"
    WIN   = "win"
    LOSE  = "lose"

    def __init__(self, name: str = "Rival", difficulty: str = "Medium",
                 pattern_style: str = "steady",
                 sync: "SyncManager | None" = None) -> None:
        super().__init__(sync)
        self.name          = name
        self.difficulty    = difficulty
        self.health        = ENEMY_STATS.get(name, {}).get("hp", 100)
        self.flip_x        = CHAR_ASSETS.get(name, {}).get("flip_x", True)
        self.pattern_style = pattern_style
        self._diff_level   = {"Easy": 1, "Medium": 2, "Hard": 3, "Insane": 4}.get(difficulty, 2)
        self.play_lane     = 0
        self._next_play    = random.randint(18, 45)
        self._frame        = 0
        self._sprite_key = "_sprite_ref"
        if sync:
            self.attach_sync(sync)


    def attach_sync(self, sync: "SyncManager") -> None:
        super().attach_sync(sync)
        self._animator = SpriteAnimator(ENEMY_ANIM_STATES, sync)

    @property
    def animator(self) -> "SpriteAnimator | None":
        return self._animator

    @property
    def frame_index(self) -> int:
        return self._animator.frame_index if self._animator else 0

    def taunt(self) -> str:
        pool = ENEMY_STATS.get(self.name, {}).get("taunts") or self.TAUNTS
        return f"{self.name}: {random.choice(pool)}"

    def take_damage(self, amount: int = 5, source=None, piercing: bool = False) -> None:
        if not piercing and hasattr(self, "defense"):
            amount = max(0, amount - self.defense)
        self.health = max(0, self.health - amount)


    def set_taunt_anim(self) -> None:
        self.sprite_state = self.TAUNT
        if self._animator:
            self._animator.play("taunt")

    def describe(self) -> str:
        return f"Enemy '{self.name}' | HP: {self.health} | Difficulty: {self.difficulty}"

    def perform_action(self, lane: int = 0) -> None:
        self.play_lane = lane
        self.set_taunt_anim()

    def increase_difficulty(self) -> None:
        self._diff_level   = min(self._diff_level + 1, 4)
        tiers              = ["Easy", "Easy", "Medium", "Hard", "Insane"]
        self.difficulty    = tiers[self._diff_level]
        self.pattern_style = (
            "chaos" if self._diff_level >= 4 else
            "burst" if self._diff_level >= 3 else
            "steady"
        )

    def update_anim(self) -> None:
        if self._animator:
            self._animator.update()
            anim = self._animator.state_name
            if anim == "idle":
                self.sprite_state = self.IDLE
            elif anim in ("left", "down", "up", "right"):
                self.sprite_state = self.PLAY
            elif anim == "taunt":
                self.sprite_state = self.TAUNT
            else:
                self.sprite_state = anim

        spr = getattr(self, getattr(self, "_sprite_key", "_sprite_ref"), None)
        if spr:
            spr.update(1.0 / 60)

    def reset(self) -> None:
        self.sprite_state = "idle"
        self.idle_frame   = 0
        self.health       = ENEMY_STATS.get(self.name, {}).get("hp", 100)
        self.play_lane    = 0
        if self._animator:
            self._animator.play("idle")

    def __repr__(self) -> str:
        return (f"Enemy(name={self.name!r}, difficulty={self.difficulty!r}, "
                f"hp={self.health}, pattern={self.pattern_style!r})")

    @property
    def is_defeated(self) -> bool:
        return self.health <= 0


class Boss(Enemy):
    def __init__(self, sync: "SyncManager | None" = None) -> None:
        super().__init__(name="BOSS", difficulty="Insane",
                         pattern_style="chaos", sync=sync)
        self._diff_level = 5

    def describe(self) -> str:
        return f"Boss '{self.name}' | HP: {self.health} | Tier 5 — Final Stage"

    def perform_action(self, lane: int = 0) -> None:
        self.sprite_state = "taunt"
        if self._animator:
            self._animator.play("taunt")

    def increase_difficulty(self) -> None:
        super().increase_difficulty()
        self.health = min(self.health + 50, 500)

    def reset(self) -> None:
        super().reset()
        self._diff_level = 5


class Player(Entity):
    IDLE = "idle"
    HIT  = "hit"
    MISS = "miss"
    WIN  = "win"
    LOSE = "lose"

    def __init__(self, name: str = "Player 1",
                 sync: "SyncManager | None" = None) -> None:
        super().__init__(sync)
        self.name          = name
        self._combo        = 0
        self._max_combo    = 0
        self._score_obj    = Score()
        self.accuracy      = 1.0
        self.perfect_count = 0
        self.good_count    = 0
        self.miss_count    = 0
        self.notes_hit     = 0
        self.last_hit_lane = 0
        self.hit_frame_idx = 0
        self._sprite_key = "_sprite_player"
        if sync:
            self.attach_sync(sync)


    @property
    def score(self) -> int:
        return self._score_obj.value

    @score.setter
    def score(self, v: int) -> None:
        self._score_obj._set_direct(v)

    @property
    def combo(self) -> int:
        return self._combo

    @property
    def max_combo(self) -> int:
        return self._max_combo

    @property
    def health(self) -> int:
        return 100

    @property
    def max_health(self) -> int:
        return 100

    @property
    def frame_index(self) -> int:
        return self._animator.frame_index if self._animator else 0

    def attach_sync(self, sync: "SyncManager") -> None:
        super().attach_sync(sync)
        self._animator = SpriteAnimator(PLAYER_ANIM_STATES, sync)

    def miss_note(self) -> None:
        self._combo     = 0
        self.miss_count += 1
        self._recalc()
        self.sprite_state = self.MISS
        if self._animator:
            self._animator.play("miss")

    def hit_note(self, quality: str = "good", multiplier: int = 1, bonus: int = 0) -> int:
        self._combo     += 1
        self._max_combo  = max(self._max_combo, self._combo)
        if quality == "sick":
            self.perfect_count += 1
            pts = 400
        else:
            self.good_count += 1
            pts = 100
        self._score_obj.add(pts, self._combo, bonus)
        self.notes_hit += 1
        self._recalc()
        return pts

    def set_win(self) -> None:
        self.sprite_state = self.WIN
        if self._animator:
            self._animator.play("win")

    def set_lose(self) -> None:
        self.sprite_state = self.LOSE
        if self._animator:
            self._animator.play("lose")

    def describe(self) -> str:
        return (f"Player '{self.name}' | Score: {self.score} | "
                f"Combo: {self._combo}x | Grade: {self.grade()}")

    def perform_action(self, lane: int = 0) -> None:
        self.last_hit_lane = lane
        if self._animator:
            direction = ("left", "down", "up", "right",
                         "left", "down", "up", "right")[lane % 8]
            self._animator.play(direction)

    def update_anim(self) -> None:
        if self._animator:
            self._animator.update()
            anim = self._animator.state_name
            if anim == "idle":
                self.sprite_state = self.IDLE
            elif anim in ("left", "down", "up", "right"):
                self.sprite_state = self.HIT
            else:
                self.sprite_state = anim
            self.idle_frame = self._animator.frame_index


    def _recalc(self) -> None:
        total         = self.perfect_count + self.good_count + self.miss_count
        self.accuracy = (1.0 if total == 0
                         else (self.perfect_count * 400 + self.good_count * 100) / (total * 400))

    def grade(self) -> str:
        for threshold, letter in ((0.95, "S"), (0.85, "A"), (0.70, "B"),
                                   (0.55, "C"), (0.40, "D")):
            if self.accuracy >= threshold:
                return letter
        return "F"

    def reset(self) -> None:
        self.sprite_state  = "idle"
        self.idle_frame    = 0
        self._combo        = 0
        self._max_combo    = 0
        self.perfect_count = 0
        self.good_count    = 0
        self.miss_count    = 0
        self.notes_hit     = 0
        self.accuracy      = 1.0
        self._score_obj.reset()
        if self._animator:
            self._animator.play("idle")

    def __gt__(self, other: "Player") -> bool: return self.score > other.score
    def __lt__(self, other: "Player") -> bool: return self.score < other.score
    def __eq__(self, other: "Player") -> bool: return self.score == other.score

    def __add__(self, other: "Player") -> "Player":
        merged               = Player(f"{self.name}+{other.name}")
        merged.score         = self.score + other.score

        merged._combo        = max(self._combo,        other._combo)
        merged._max_combo    = max(self._max_combo,    other._max_combo)
        merged.perfect_count = self.perfect_count + other.perfect_count
        merged.good_count    = self.good_count    + other.good_count
        merged.miss_count    = self.miss_count    + other.miss_count
        merged.notes_hit     = self.notes_hit     + other.notes_hit
        merged._recalc()
        return merged

    def __repr__(self) -> str:
        return f"Player('{self.name}', score={self.score}, grade={self.grade()})"
class PlayerTwo:

    def __init__(self) -> None:
        self.score  = 0
        self.combo  = 0
        self.misses = 0
        self.hits   = 0

    def on_hit(self, quality: str) -> int:
        self.combo += 1
        pts = (400 if quality == "sick" else 100) * max(1, self.combo)
        self.score += pts
        self.hits  += 1
        return pts

    def on_miss(self) -> None:
        self.combo  = 0
        self.misses += 1

    def grade(self) -> str:
        total = self.hits + self.misses
        if total == 0:
            return "S"
        acc = self.hits / total
        for threshold, letter in ((0.95,"S"),(0.85,"A"),(0.70,"B"),
                                   (0.55,"C"),(0.40,"D")):
            if acc >= threshold:
                return letter
        return "F"
    def reset(self) -> None:
        self.score = self.combo = self.misses = self.hits = 0

class DialogueState:
    def __init__(self, lines: list[str]) -> None:
        self._lines    = lines
        self._idx      = 0
        self._reveal   = 0
        self._timer    = 0.0
        self._blink_t  = 0.0
        self._finished = False

    @property
    def current_line(self) -> str:
        if self._finished or self._idx >= len(self._lines):
            return ""
        return self._lines[self._idx]

    @property
    def revealed(self) -> str:
        return self.current_line[:self._reveal]

    @property
    def fully_revealed(self) -> bool:
        line = self.current_line
        return True if not line else self._reveal >= len(line)

    @property
    def done(self) -> bool:
        return self._finished

    @property
    def progress(self) -> tuple[int, int]:
        return self._idx, len(self._lines)

    def update(self, dt: float) -> None:
        if self._finished or self._idx >= len(self._lines):
            return
        self._timer   += dt
        self._blink_t += dt
        if self._timer >= 0.04 and self._reveal < len(self._lines[self._idx]):
            self._reveal += 1
            self._timer   = 0.0

    def advance(self) -> None:
        if self._finished or self._idx >= len(self._lines):
            self._finished = True
            return
        if self._reveal < len(self._lines[self._idx]):
            self._reveal = len(self._lines[self._idx])

            if self._idx >= len(self._lines) - 1:
                self._finished = True
            return
        self._idx   += 1
        self._reveal = 0
        if self._idx >= len(self._lines):
            self._finished = True

    def draw_dialogue(self, surf: pygame.Surface,
                      font_body: pygame.font.Font,
                      font_name: pygame.font.Font,
                      speaker: str) -> None:
        if self.done or self._idx >= len(self._lines):
            return
        rect = pygame.Rect(50, BASE_H - 150, BASE_W - 100, 130)
        pygame.draw.rect(surf, (10, 5, 20), rect)
        pygame.draw.rect(surf, (120, 80, 200), rect, 3)
        if speaker:
            surf.blit(font_name.render(speaker, True, (120, 220, 255)),
                      (rect.x + 20, rect.y + 15))
        surf.blit(font_body.render(self._lines[self._idx][:self._reveal], True, (240, 230, 210)),
                  (rect.x + 20, rect.y + 50))


class OpponentState:
    PH: int = BASE_H

    def __init__(self, chart: Chart, scroll_speed: float) -> None:
        self.notes = chart.build_note_objects()
        self._scroll_speed = scroll_speed
        self._last_audio_pos: float = 0.0

        self._perfect_s = PERFECT_WINDOW / (PIXELS_PER_SEC * max(scroll_speed, 1e-9))
        self._good_s    = GOOD_WINDOW    / (PIXELS_PER_SEC * max(scroll_speed, 1e-9))

        self.notes.sort(key=lambda n: n.data.time_stamp)
        self._ts_list = [n.data.time_stamp for n in self.notes]

        self.hit_flash = [0] * MAX_LANES
        self.combo = 0
        self._frame = 0
        self._num_lanes = chart.lanes

    @property
    def num_lanes(self) -> int:
        return self._num_lanes

    def _sync_ts_list_after_prune(self, keep_from: int) -> None:

        if keep_from <= 0:
            return
        self._ts_list = self._ts_list[keep_from:]

    def update(self, audio_pos_s: float) -> list[int]:
        self._last_audio_pos = audio_pos_s
        self._frame += 1
        hit_lanes: list[int] = []

        _hl = HIT_LINE_Y
        _pps_spd = PIXELS_PER_SEC * self._scroll_speed

        _perf_s = self._perfect_s
        _miss_tol = audio_pos_s - MISS_TOLERANCE_S


        _window_s = max(self._good_s * 2.0, self._perfect_s * 2.0)

        left = bisect.bisect_left(self._ts_list, audio_pos_s - _window_s)
        right = bisect.bisect_right(self._ts_list, audio_pos_s + _window_s)

        for note in self.notes[left:right]:
            if note.hit or note.missed:
                continue

            ts = note.data.time_stamp

            note.y = _hl - (ts - audio_pos_s) * _pps_spd


            do_hit = (self._frame % 3 == 0)

            if do_hit:
                if abs(ts - audio_pos_s) <= _perf_s:
                    note.hit = note.data.hit = True
                    self.combo += 1
                    lane = note.lane
                    if lane < MAX_LANES:
                        self.hit_flash[lane] = 14
                        hit_lanes.append(lane)
                elif ts < _miss_tol:
                    note.missed = True


        for i in range(MAX_LANES):
            if self.hit_flash[i] > 0:
                self.hit_flash[i] -= 1


        if self._frame % 60 == 0 and self.notes:
            cutoff = audio_pos_s - 1.0

            keep_from = 0
            for i, n in enumerate(self.notes):
                if n.data.time_stamp > cutoff or not (n.hit or n.missed):
                    keep_from = i
                    break

            if keep_from > 0:
                self.notes = self.notes[keep_from:]
                self._sync_ts_list_after_prune(keep_from)

        return hit_lanes


class LevelState:
    _END_GRACE_S   = 2.0
    _LOOP_LEAD_IN  = 3.0

    def __init__(self, difficulty: str, sound: BaseSoundManager,
                 music: MusicEngine, audio_file: str, **kwargs) -> None:
        self.difficulty  = difficulty
        self.sound       = sound
        self.music       = music
        self.audio_file  = audio_file
        cfg              = DIFFICULTIES.get(difficulty, DIFFICULTIES["Medium"])

        self._rolling:           "RollingNoteGenerator | None" = None
        self._sick_s:            float = PERFECT_S
        self._good_s:            float = GOOD_S
        self._columns:           dict  = _build_columns(6)

        self._grace_timer: float = 0.0
        self._prune_counter: int = 0
        self._story_miss_scale: float = 0.5

        self.sync   = SyncManager(bpm=120)
        self.player = Player("You")
        self.player.attach_sync(self.sync)

        enemy_arg   = kwargs.get("enemy", "Mat")
        self.enemy  = enemy_arg if isinstance(enemy_arg, Enemy) else Enemy(
            name=str(enemy_arg), difficulty=difficulty)

        self.song          = kwargs.get("song") or Song(difficulty=difficulty)
        self.training_mode = kwargs.get("training_mode", False)
        self.custom_mode = kwargs.get("custom_mode", False)
        self._pattern_style = kwargs.get("pattern_style", "steady")

        self.enemy.attach_sync(self.sync)
        self._setup_sprites()

        self.health_bar = (TrainingHealthBar(self.enemy.name) if self.training_mode
                           else StoryHealthBar(self.enemy.name, difficulty=self.difficulty))

        num_lanes_val = DIFFICULTY_TO_LANES.get(difficulty, 6)
        self._judge = HitJudge(cfg["speed"])
        seed = kwargs.get("seed", None)
        if seed is not None:
            random.seed(seed)
        self._setup_chart(cfg, num_lanes_val, kwargs)
        self._setup_state(kwargs)

        self._cached_miss_cost = (
                self.health_bar.effective_miss_cost * self._story_miss_scale)
        if self.audio_file:
            self.music.load_file(self.audio_file)
        # No usable audio -> run the song on the wall clock instead of the mixer.
        self.sync.audio_driven = bool(self.audio_file and self.music.is_loaded)

    def _song_active(self) -> bool:
        """True while the song is "playing": mixer busy, or (for audio-less
        levels) the wall clock running."""
        if self.sync.audio_driven:
            return pygame.mixer.music.get_busy()
        return self._countdown_done and not self.done

    def _setup_chart(self, cfg: dict, num_lanes: int, kwargs: dict = None) -> None:
        if kwargs is None:
            kwargs = {}

        if self.training_mode:
            self.song.chart.notes = []
        elif not self.song.chart.notes:
            enemy_style = getattr(self.enemy, "pattern_style", "steady")
            self.song.generate_chart(strategy_name=enemy_style)
        _strategy     = LANE_STRATEGIES.get(getattr(self.enemy, "pattern_style", "steady"))
        story_idx = kwargs.get("story_level", None)
        if story_idx is not None and not self.training_mode and not self.custom_mode:
            # Per-level unique generator for story mode.
            self._rolling = build_story_rolling(
                story_idx=story_idx,
                bpm=self.song.bpm,
                lanes=num_lanes,
                scroll_speed=cfg["speed"],
                difficulty=self.difficulty,
            )
        else:
            _strategy = LANE_STRATEGIES.get(getattr(self.enemy, "pattern_style", "steady"))
            self._rolling = RollingNoteGenerator(
                bpm=self.song.bpm, lanes=num_lanes,
                scroll_speed=cfg["speed"], difficulty=self.difficulty,
                strategy=_strategy,
            )

        if self.training_mode:
            self._rolling._next_ts = 5.0
            self._cached_last_ts = 0.0
        elif self.custom_mode:
            self._rolling = None
            self._cached_last_ts = 0.0
        else:
            # STORY: keep rolling alive, seed after prebuilt chart.
            if self.song.chart.notes:
                self._cached_last_ts = max(n.time_stamp for n in self.song.chart.notes)
            else:
                self._cached_last_ts = 0.0
            self._rolling._next_ts = max(5.0, self._cached_last_ts + self._rolling._note_gap_s)

        self._columns = rebuild_columns(num_lanes)
        self.notes = self.song.chart.build_note_objects()
        self.opponent = OpponentState(self.song.chart, self.song.chart.scroll_speed)
        self.opponent.notes = self.song.chart.build_note_objects()  # ← ADD THIS LINE
        self.lane_pressed = [False] * max(num_lanes, 6)

        self._note_ts_set: set[tuple] = {
            (round(n.data.time_stamp, 3), n.lane) for n in self.notes
        }
        _pat = getattr(self.enemy, "pattern_style", "steady")
        if not self.training_mode and not self.custom_mode and not self.song.chart.notes:
            self.song.generate_chart(strategy_name=self._pattern_style)


        self._chart_loop_offset: float      = 0.0
        self._chart_master_notes: list      = list(self.song.chart.notes)
        self._chart_loop_span = (
            (max(n.time_stamp for n in self._chart_master_notes) + 1.0)
            if self._chart_master_notes else 0.0
        )

    def _setup_sprites(self) -> None:
        bpm                    = getattr(self.song, "bpm", 120.0)
        self.enemy_sprite      = SpritesheetPlayer(self.enemy.name)
        self.enemy._sprite_ref = self.enemy_sprite
        self.enemy_sprite._ctrl.set_bpm(bpm)
        self.player._sprite_player = SpritesheetPlayer("player")
        self.player._sprite_player._ctrl.set_bpm(bpm)

        p_frames = self.player._sprite_player.idle_frames
        if p_frames:
            self.player._sprite_player._ctrl.total_frames = len(p_frames)
        e_frames = self.enemy_sprite.idle_frames
        if e_frames:
            self.enemy_sprite._ctrl.total_frames = len(e_frames)


        _max_h2 = max(1, 220 - 40)
        _max_w2 = max(1, 112 - 10)
        _flip   = getattr(self.enemy, "flip_x", True)

        def _prescale_frames(frames):
            out = {}
            for i, f in enumerate(frames):
                if f is None:
                    continue
                ew, eh = f.get_width(), f.get_height()
                sc2 = min(_max_h2 / max(eh, 1), _max_w2 / max(ew, 1))
                ew2 = max(1, int(ew * sc2))
                eh2 = max(1, int(eh * sc2))
                try:
                    s = pygame.transform.smoothscale(f, (ew2, eh2))
                    if _flip:
                        s = pygame.transform.flip(s, True, False)
                    out[i] = (s, ew2, eh2)
                except Exception:
                    pass
            return out

        self.enemy_sprite._prescaled = _prescale_frames(
            self.enemy_sprite.idle_frames or [])
        pose = self.enemy_sprite.pose_frames
        self.enemy_sprite._prescaled_pose = _prescale_frames(pose or [])

    @staticmethod
    def _read_duration_fast(path: str) -> float:

        if not path or not os.path.isfile(path):
            return 0.0
        try:
            import mutagen
            f = mutagen.File(path)
            if f is not None and hasattr(f, 'info') and hasattr(f.info, 'length'):
                return float(f.info.length)
        except Exception:
            pass

        try:
            ext = os.path.splitext(path)[1].lower()
            size = os.path.getsize(path)

            if ext in ('.mp3', '.ogg'):
                return size / 16000.0
            if ext == '.wav':
                return size / 176400.0
        except Exception:
            pass
        return 0.0

    def _setup_state(self, kwargs: dict) -> None:
        self.done                   = False
        self._countdown_s           = 3.0
        self._countdown_done        = False
        self._feedback_events:  list[dict] = []
        self._particle_events:  list[dict] = []
        self._opponent_hit_events: list[int] = []
        self.level_name             = kwargs.get("level_name", "Stage")
        self.story_level            = kwargs.get("story_level", None)
        self.bg_color               = kwargs.get("bg_color", (0, 0, 0))
        self.taunt_text             = ""
        self.taunt_alpha            = 0
        self._started               = False
        self._result_alive          = False
        self._enemy_defeated        = False
        self._silence_timer         = 0.0
        self._song_duration_s = self._read_duration_fast(self.audio_file)
        if self._song_duration_s <= 0 and self.audio_file:
            self._song_duration_s = 999.0

        self._grace_timer           = 2.0
        self._story_miss_scale = {
            "Easy": 0.25, "Medium": 0.45, "Hard": 0.75, "Insane": 1.0
        }.get(self.difficulty, 0.5)
        self._cached_miss_cost: float = getattr(self, "_cached_miss_cost", 0.0)
        self._combo_milestones = {25, 50, 100, 150, 200}
        self._announced_milestones: set[int] = set()
        self._prune_counter = 0
        self._training_restarting = False
        self._tick = 0
        self._sorted_ts_cache: list = []
        self._ts_cache_dirty: bool = True

        self._ts_list: list[float] = []
        self._last_restart_s: float = -999.0

    @property
    def feedback_events(self) -> list[dict]:
        return self._feedback_events

    @property
    def particle_events(self) -> list[dict]:
        return self._particle_events

    @property
    def opponent_hit_events(self) -> list[int]:
        return self._opponent_hit_events

    @property
    def grace_active(self) -> bool:
        return self._grace_timer > 0

    @property
    def countdown_done(self) -> bool:
        return self._countdown_done

    @property
    def song_duration_s(self) -> float:
        return self._song_duration_s

    @property
    def columns(self) -> dict:
        return self._columns

    @property
    def grace_timer(self) -> float:
        return self._grace_timer

    @property
    def rolling(self) -> "RollingNoteGenerator | None":
        return self._rolling

    @property
    def enemy_defeated(self) -> bool:
        return self._enemy_defeated

    @property
    def audio_pos_s(self) -> float:
        return self.sync.get_pos_s()

    def tick_countdown(self, dt: float) -> None:
        self._countdown_s -= dt
        if self._countdown_s <= 0:
            self._countdown_done = True
            loops = -1 if self.training_mode else 0
            if self.audio_file and self.music.is_loaded:
                self.music.play(loops=loops)
            self.sync.notify_music_started()

    def get_countdown_number(self) -> int:
        if self._countdown_done:
            return 0
        return max(0, int(self._countdown_s) + 1)

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        if self.audio_file and self.music.is_loaded:
            self.music.play(0)
        self.sync.notify_music_started()

    def end(self) -> None:
        pygame.mixer.music.stop()
        self._result_alive = not self.health_bar.is_dead
        self.done          = True
        if self._result_alive:
            self.player.set_win()
            self.enemy.sprite_state = Enemy.LOSE
            if self.enemy.animator:
                self.enemy.animator.play("lose")
        else:
            self.player.set_lose()
            self.enemy.sprite_state = Enemy.WIN
            if self.enemy.animator:
                self.enemy.animator.play("win")
        GAME_BUS.publish(LevelEndEvent(
            victory=self._result_alive,
            score=self.player.score,
            grade=self.player.grade(),
        ))

    def check_victory(self) -> bool:
        return self._result_alive if self.done else not self.health_bar.is_dead

    def _inject_chart_loop(self) -> None:

        self._chart_loop_offset += self._chart_loop_span

        _existing: set[tuple] = set(self._note_ts_set)

        spd = self.song.chart.scroll_speed
        new_player_notes: list[NoteObj] = []
        new_opponent_notes: list[NoteObj] = []

        for nd in self._chart_master_notes:
            new_ts = nd.time_stamp + self._chart_loop_offset
            key    = (round(new_ts, 3), nd.lane)
            if key in _existing:
                continue
            shifted = NoteData(new_ts, nd.lane, nd.note_type, nd.hold_duration)
            new_player_notes.append(NoteObj(shifted, spd))
            new_opponent_notes.append(NoteObj(shifted, spd))
            _existing.add(key)

        self.notes.extend(new_player_notes)
        self.opponent.notes.extend(new_opponent_notes)

    def _restart_training_music(self) -> None:
        self._training_restarting = True
        try:
            self.music.play(0)
            self.sync.notify_music_started()
            self.sync._prev_beat = -1
            self.sync.beat_count = 0
            self._silence_timer = 0.0
        finally:
            self._training_restarting = False

    def _check_music_loop(self, now: float) -> None:
        _RESTART_COOLDOWN_S = 1.0

        if self.training_mode:
            if self.audio_file and self.music.is_loaded:
                if (not self._song_active()
                        and not self._training_restarting
                        and (now - getattr(self, "_last_restart_s", -999.0))
                        >= _RESTART_COOLDOWN_S):
                    self._last_restart_s = now
                    self._restart_training_music()
            self._silence_timer = 0.0
            return

        if not self.custom_mode:
            if not self._song_active():
                self._silence_timer += 1.0 / FPS
                if self._silence_timer >= self._END_GRACE_S and not self.done:
                    self.end()
            else:
                self._silence_timer = 0.0

    def _check_chart_loop(self, now: float) -> None:

        _LOOP_LEAD_IN_S = 4.0

        if not (self._chart_master_notes
                and self._chart_loop_span > 0
                and self._song_active()):
            return
        if not self.training_mode and not self.custom_mode:
            return


        max_unresolved_ts: "float | None" = None
        for n in self.notes[::-1]:
            if not n.hit and not n.missed:
                max_unresolved_ts = n.data.time_stamp
                break
        last_loop_ts = (
                self._chart_loop_offset
                + self._chart_master_notes[-1].time_stamp
        )

        needs_loop = (
                max_unresolved_ts is None
                or (last_loop_ts - max_unresolved_ts) < _LOOP_LEAD_IN_S
        )
        if needs_loop:
            self._inject_chart_loop()

    def update(self, dt: float) -> None:
        if self.done or not self._countdown_done:
            return
        dt = min(dt, 1.0 / 45.0)
        now = self.sync.snap()
        self._tick += 1
        self.sync.update()
        in_grace = self._grace_timer > 0
        if in_grace:
            self._grace_timer -= dt

        if self._rolling is not None:

            _music_playing = self._song_active()
            _allow_roll = (
                    self.training_mode
                    or self.custom_mode
                    or _music_playing
            )
            if _allow_roll:
                new_nds = self._rolling.poll(now, self.song.chart.scroll_speed)
                if new_nds:
                    spd = self.song.chart.scroll_speed
                    for nd in new_nds:
                        key = (round(nd.time_stamp, 3), nd.lane)
                        if key not in self._note_ts_set:
                            self._note_ts_set.add(key)
                            obj = NoteObj(nd, spd)
                            if getattr(self, '_upg_ghost_notes', False):
                                obj._ghost_mode = True
                            if getattr(self, '_upg_note_trail', False):
                                obj._trail_mode = True
                            self.notes.append(obj)
                            self._ts_cache_dirty = True
                            self.opponent.notes.append(NoteObj(nd, spd))

        _hit_line = HIT_LINE_Y
        _pps = PIXELS_PER_SEC
        _miss_cost = self._cached_miss_cost
        _feedback = self._feedback_events
        _miss_thresh = _hit_line + 60

        if self._ts_cache_dirty:
            self.notes.sort(key=lambda n: n.data.time_stamp)
            self._ts_list = [n.data.time_stamp for n in self.notes]
            self._ts_cache_dirty = False
        _window_s = max(self._good_s + 0.5, 1.0)
        _start = bisect.bisect_left(self._ts_list, now - _window_s)
        _end = bisect.bisect_right(self._ts_list, now + _window_s)
        for note in self.notes[_start:_end]:
            if note.hit or note.missed:
                continue
            _ts = note.data.time_stamp
            note.y = _hit_line - (_ts - now) * (_pps * note.speed)
            if note.y > _miss_thresh:

                if note.note_type == "hold" and note.hold_state != "queued":
                    continue
                if note.hit or note.missed:
                    continue

                note.missed = True
                note.hold_state = "failed"
                note.hold_active = False
                if not in_grace and note.data.time_stamp > 0.5:
                    self.player.miss_note()
                    self.health_bar.value += _miss_cost
                    self.sound.play("miss")
                    _feedback.append(
                        {"text": "MISS", "color": (220, 60, 60), "lane": note.lane}
                    )
                    GAME_BUS.publish(MissEvent(lane=note.lane))

        self._prune_counter += 1
        if self._prune_counter >= 30:
            self._prune_counter = 0
            _scroll_spd = max(0.1, self.song.chart.scroll_speed)
            _travel_s = HIT_LINE_Y / (PIXELS_PER_SEC * _scroll_spd)
            _good_s = GOOD_WINDOW / (PIXELS_PER_SEC * _scroll_spd)
            cutoff = now - (_travel_s + _good_s + 0.5)

            _ts_list_prune = [n.data.time_stamp for n in self.notes]
            _cut_idx = bisect.bisect_left(_ts_list_prune, cutoff)
            dead = self.notes[:_cut_idx]
            pruned_keys = {
                (round(n.data.time_stamp, 3), n.lane)
                for n in dead if n.hit or n.missed
            }
            self._note_ts_set -= pruned_keys
            if pruned_keys:
                self.notes = self.notes[_cut_idx:]
                self._ts_list = self._ts_list[_cut_idx:]
                self._ts_cache_dirty = False

        hits = self.opponent.update(now)
        self._opponent_hit_events.extend(hits)
        for h in hits:
            self.enemy_sprite.set_pose(h)
        if not self._enemy_defeated and self.enemy.health <= 0:
            self._enemy_defeated = True


        music_busy = self._song_active()
        if music_busy:
            self.health_bar.update_tick(dt)


        if self.taunt_alpha > 0:
            self.taunt_alpha = max(0, self.taunt_alpha - 2)


        if self.health_bar.is_dead and not self.training_mode:
            self.done = True
            self.end()
            return

        if (not self.training_mode
                and not self.custom_mode
                and not self.done
                and self._song_duration_s > 0):
            if (not self._song_active()
                    and self._silence_timer >= self._END_GRACE_S):
                self.end()
                return

        if not self.sync.audio_driven and not self.training_mode and not self.done:
            if self.custom_mode:
                _last = getattr(self, "_cached_last_ts", 0.0)
                _finished = _last > 0 and now >= _last + self._END_GRACE_S
            else:
                _finished = self._enemy_defeated or now >= NO_AUDIO_LEVEL_S
            if _finished:
                self.end()
                return

        if (not self.training_mode
                and not self.custom_mode
                and self._rolling is not None
                and self.song.chart.notes):
            self._rolling._next_ts = max(
                self._rolling._next_ts,
                self._cached_last_ts + self._rolling._note_gap_s)


        self._check_music_loop(now)
        self._check_chart_loop(now)

    def handle_game_input(self, key: int) -> None:
        col = self._columns.get(key)
        if col is None:
            return
        lane = col.lane if isinstance(col, LaneColumn) else col["lane"]
        self.handle_key_down(lane)

    def handle_key_down(self, lane: int) -> None:

        if not (0 <= lane < len(self.lane_pressed)):
            return
        self.lane_pressed[lane] = True
        self.player.last_hit_lane = lane
        self._try_hit(lane)
        if self._ts_cache_dirty:
            self.notes.sort(key=lambda n: n.data.time_stamp)
            self._ts_list = [n.data.time_stamp for n in self.notes]
            self._ts_cache_dirty = False

    def handle_key_held(self, lane: int, dt: float) -> None:
        if lane >= len(self.lane_pressed):
            return
        now = self.sync.pos_s
        _window = self._good_s + 0.5
        _start = bisect.bisect_left(self._ts_list, now - _window)
        _end = bisect.bisect_right(self._ts_list, now + _window)
        for note in self.notes[_start:_end]:
            if (note.lane == lane
                    and note.note_type == "hold"
                    and note.hold_state == "active"
                    and not note.hit
                    and not note.missed):
                elapsed = now - note._hold_start_s
                note._hold_elapsed = elapsed
                if elapsed >= note.hold_duration:

                    note.hit = note.data.hit = True
                    note.hold_active = False
                    note.hold_state = "completed"
                    self.player.hit_note("sick")
                    self.health_bar.update_hit("sick")
                    self.enemy.take_damage(5)
                    self._feedback_events.append(
                        {"text": "SICK!", "color": LANE_COLORS[lane % len(LANE_COLORS)],
                         "lane": lane})

                    GameState.get().event_bus.publish(HitEvent(lane=lane, quality="sick",
                                              score=self.player.score,
                                              combo=self.player.combo))
                break
            if self._ts_cache_dirty:
                self.notes.sort(key=lambda n: n.data.time_stamp)
                self._ts_list = [n.data.time_stamp for n in self.notes]
                self._ts_cache_dirty = False

    def handle_key_up(self, lane: int) -> None:
        if lane < len(self.lane_pressed):
            self.lane_pressed[lane] = False
        now = self.sync.pos_s
        _window = self._good_s + 1.5
        _start = bisect.bisect_left(self._ts_list, now - _window)
        _end = bisect.bisect_right(self._ts_list, now + _window)
        for note in self.notes[_start:_end]:
            if note.lane != lane or note.note_type != "hold":
                continue

            if note.hit or note.missed:
                continue

            if note.hold_state != "active":
                continue

            elapsed = now - note._hold_start_s
            ratio = elapsed / max(note.hold_duration, 0.01)


            note.hold_active = False

            if ratio >= 0.85:

                note.hit = note.data.hit = True
                note.hold_state = "completed"
                _bonus = (int(self.player.combo * 100 * 0.25)
                          if getattr(self, "_upg_score_boost", False) else 0)
                self.player.hit_note("sick", bonus=_bonus)
                self.health_bar.update_hit("sick")
                self._feedback_events.append(
                    {"text": "SICK!", "color": LANE_COLORS[lane % len(LANE_COLORS)],
                     "lane": lane})

                GameState.get().event_bus.publish(HitEvent(lane=lane, quality="sick",
                                          score=self.player.score,
                                          combo=self.player.combo))

            elif ratio >= 0.5:

                note.hit = note.data.hit = True
                note.hold_state = "completed"
                self.player.hit_note("good")
                self.health_bar.update_hit("good")
                self._feedback_events.append(
                    {"text": "GOOD", "color": (200, 220, 255), "lane": lane})

                GameState.get().event_bus.publish(HitEvent(lane=lane, quality="good",
                                          score=self.player.score,
                                          combo=self.player.combo))

            else:

                note.missed = True
                note.hold_state = "failed"

                self.player.miss_note()

                self.health_bar.update_hit("miss")
                self.sound.play("miss")
                self._feedback_events.append(
                    {"text": "MISS", "color": (220, 60, 60), "lane": lane})

                GAME_BUS.publish(MissEvent(lane=lane))


            break

    def clear_frame_events(self) -> None:
        self._feedback_events.clear()
        self._particle_events.clear()
        self._opponent_hit_events.clear()

    def _cx(self, lane: int) -> int:
        if not hasattr(self, "_cx_cache") or len(self._cx_cache) != len(self._columns):
            self._cx_cache = {}
            for col in self._columns.values():
                cl = col.lane if isinstance(col, LaneColumn) else col["lane"]
                cx = col.x if isinstance(col, LaneColumn) else col["x"]
                self._cx_cache[cl] = cx
        return self._cx_cache.get(lane, lane * (BASE_W // LANES) + (BASE_W // LANES) // 2)

    def _try_hit(self, lane: int) -> None:
        now = self.sync.pos_s
        best = None
        best_dt = 9999.0
        _lane = lane
        _window = self._good_s + 0.1
        _ts_list = [n.data.time_stamp for n in self.notes]
        _start = bisect.bisect_left(_ts_list, now - _window)
        _end = bisect.bisect_right(_ts_list, now + _window)
        for note in self.notes[_start:_end]:
            if note.hit or note.missed or note.lane != _lane:
                continue
            d = abs(note.data.time_stamp - now)
            if d < best_dt:
                best_dt = d
                best = note

        if best is None:
            self.player.miss_note()
            self.health_bar.value += (
                    self.health_bar.effective_miss_cost * self._story_miss_scale)
            self._feedback_events.append(
                {"text": "MISS", "color": (220, 60, 60), "lane": lane})
            self.sound.play("miss")
            GAME_BUS.publish(MissEvent(lane=lane))
            return

        quality = self._judge.judge(best_dt)


        if quality is None:
            self.player.miss_note()
            self.health_bar.value += (
                    self.health_bar.effective_miss_cost * self._story_miss_scale)
            self._feedback_events.append(
                {"text": "MISS", "color": (220, 60, 60), "lane": lane})
            self.sound.play("miss")
            GAME_BUS.publish(MissEvent(lane=lane))
            return

        cx = self._cx(lane)
        self.player.last_hit_lane = lane

        if best.note_type == "hold" and best.hold_duration > 0:

            if best.hold_state == "active":
                return
            if best.hold_state != "queued":
                return

            best.hold_active = True
            best.hold_state = "active"
            best._hold_start_s = self.sync.pos_s
            best._hold_quality = quality
            self._feedback_events.append(
                {"text": "HOLD!", "color": LANE_COLORS[lane % len(LANE_COLORS)],
                 "lane": lane})
            return


        best.hit = True
        best.data.hit = True
        self.player.hit_note(quality)
        label = "SICK!" if quality == "sick" else "GOOD"
        color = (LANE_COLORS[lane % len(LANE_COLORS)]
                 if quality == "sick" else (200, 220, 255))
        self._feedback_events.append(
            {"text": label, "color": color, "lane": lane})
        if quality == "sick":
            self._particle_events.append({
                "x": cx, "y": HIT_LINE_Y,
                "color": LANE_COLORS[lane % len(LANE_COLORS)],
                "count": 4,
            })
            self.enemy.take_damage(5)
        GameState.get().event_bus.publish(HitEvent(lane=lane, quality=quality,
                                  score=self.player.score,
                                  combo=self.player.combo))
        self.health_bar.update_hit(quality)
        combo = self.player.combo
        for milestone in sorted(self._combo_milestones):
            if combo >= milestone and milestone not in self._announced_milestones:
                self._announced_milestones.add(milestone)
                self._feedback_events.append({
                    "text": f"{milestone}x COMBO!",
                    "color": (255, 215, 0), "lane": lane})
                self.sound.play("victory")
                if milestone >= 50:
                    self.taunt_text = self.enemy.taunt()
                    self.taunt_alpha = 220
                break




class Profile:

    def __init__(self) -> None:
        self.name            = "Player 1"
        self.total_games     = 0
        self.high_scores     = {"Easy": 0, "Medium": 0, "Hard": 0, "Insane": 0}
        self.song_bests:  dict[str, dict] = {}
        self.song_stars:  dict[str, int]  = {}
        self.achievements: list[str] = []
        self.history:      list      = []
        self.story_progress   = 0
        self.story_audio: dict[str, str] = {}
        self._settings:   dict = {}
        self.tutorial_done    = False
        self.streak = 0
        self.volume: int = 80
        self.scroll_speed: int = 6
        self.note_speed: float = 1.0
        self.audio_offset_ms: int = 0
        self.lanes: int = 6
        self._owned_upgrades: list[str] = []
        self._coins: int = 0
        self.load()



    def load(self) -> None:
        try:
            d = kv_load("profile", PROFILE_PATH)
            self.name           = d.get("name",           self.name)
            self.total_games    = d.get("total_games",    0)
            saved_hs = d.get("high_scores", {})
            for diff in ("Easy", "Medium", "Hard", "Insane"):
                if isinstance(saved_hs.get(diff), int):
                    self.high_scores[diff] = saved_hs[diff]
            self.history        = d.get("history",        [])
            self.story_progress = d.get("story_progress", 0)
            self.story_audio    = d.get("story_audio",    {})
            self._settings      = d.get("settings",       {})
            self.song_bests     = d.get("song_bests",     {})
            self.song_stars     = d.get("song_stars",     {})
            self.achievements   = d.get("achievements",   [])
            self._owned_upgrades = [
                str(u) for u in d.get("owned_upgrades", [])
                if isinstance(u, str)
            ]
            self.tutorial_done  = d.get("tutorial_done",  False)
            self._coins         = max(0, int(d.get("coins", 0)))
            self.streak         = d.get("streak",         0)
            self.volume = d.get("volume", 80)
            self.scroll_speed = d.get("scroll_speed", 6)
            self.note_speed = d.get("note_speed", 1.0)
            self.audio_offset_ms = d.get("audio_offset_ms", 0)
            self.lanes = d.get("lanes", 6)
            for idx_str, path in self.story_audio.items():
                try:
                    idx = int(idx_str)
                    if 0 <= idx < len(STORY_LEVELS):
                        STORY_LEVELS[idx]["audio_file"] = path
                except (ValueError, TypeError):
                    pass
        except Exception as e:
            print(f"[Profile] Load error ({type(e).__name__}): {e}  using defaults. - bp.py:2991")

    def save(self) -> None:
        data = {
            "name":               self.name,
            "total_games":        self.total_games,
            "high_scores":        self.high_scores,
            "history":            self.history[-20:],
            "story_progress":     self.story_progress,
            "story_audio":        self.story_audio,
            "settings":           self._settings,
            "song_bests":         self.song_bests,
            "song_stars":         self.song_stars,
            "achievements":       self.achievements,
            "tutorial_done":      self.tutorial_done,
            "streak":             self.streak,
            "volume":             getattr(self, "volume",        80),
            "scroll_speed":       getattr(self, "scroll_speed",  6),
            "note_speed":         getattr(self, "note_speed",    1.0),
            "audio_offset_ms":    getattr(self, "audio_offset_ms", 0),
            "lanes":              getattr(self, "lanes",          6),
            "owned_upgrades":     list(self._owned_upgrades),
            "coins":              self._coins,
        }
        try:
            kv_save("profile", data, PROFILE_PATH)
        except Exception as e:  # OSError on disk, JS errors (quota) on web
            print(f"[Profile] Save error ({type(e).__name__}): {e}")

    @property
    def owned_upgrades(self) -> list[str]:
        return getattr(self, "_owned_upgrades", [])

    def record_result(self, score: int, rank: str, difficulty: str,
                      accuracy: float, song_title: str = "",
                      miss_count: int = 0) -> None:
        self.total_games += 1
        self._update_high_score(score, difficulty)
        self._update_song_bests(score, rank, song_title, accuracy)
        self._update_history(score, rank, difficulty, accuracy, song_title)
        self._update_streak(rank)
        self._check_achievements(score, rank, difficulty, accuracy, miss_count)
        self.save()

    def _update_high_score(self, score: int, difficulty: str) -> None:
        if score > self.high_scores.get(difficulty, 0):
            self.high_scores[difficulty] = score

    def _update_song_bests(self, score: int, rank: str,
                           song_title: str, accuracy: float) -> None:
        if not song_title:
            return
        prev  = self.song_bests.get(song_title, {})
        if score > prev.get("score", 0):
            self.song_bests[song_title] = {
                "score": score, "rank": rank,
                "accuracy": round(accuracy * 100, 1),
            }
        stars = 3 if rank == "S" else 2 if rank in ("A", "B") else 1
        self.song_stars[song_title] = max(
            self.song_stars.get(song_title, 0), stars)

    def _update_history(self, score: int, rank: str, difficulty: str,
                        accuracy: float, song_title: str) -> None:
        self.history.append({
            "score": score, "rank": rank, "difficulty": difficulty,
            "accuracy": round(accuracy * 100, 1), "song": song_title,
        })
        self.history = self.history[-20:]

    def _update_streak(self, rank: str) -> None:
        self.streak = self.streak + 1 if rank != "F" else 0

    def _check_achievements(self, score: int, rank: str, difficulty: str,
                            accuracy: float, miss_count: int = 0) -> None:
        for rule in _ACHIEVEMENT_RULES:
            if rule.condition(self, score, rank, difficulty, accuracy, miss_count):
                self.earn_achievement(rule.aid)

    def earn_achievement(self, aid: str) -> bool:
        if aid not in self.achievements:
            self.achievements.append(aid)
            self.save()
            return True
        return False





    def get_setting(self, key: str, default=None):
        return self._settings.get(key, default)

    def set_setting(self, key: str, value) -> None:
        self._settings[key] = value
        self.save()

    def unlock_story_level(self, level_idx: int) -> None:
        if level_idx + 1 > self.story_progress:
            self.story_progress = level_idx + 1
            self.save()

    def set_story_audio(self, level_idx: int, path: str) -> None:
        self.story_audio[str(level_idx)] = path
        if 0 <= level_idx < len(STORY_LEVELS):
            STORY_LEVELS[level_idx]["audio_file"] = path
        self.save()


class LevelFactory:
    @staticmethod
    def create(difficulty: str, sound: BaseSoundManager,
               music: MusicEngine, audio_file: str, **kwargs) -> LevelState:
        GAME_BUS.clear()
        return LevelState(
            difficulty=difficulty,
            sound=sound,
            music=music,
            audio_file=audio_file,
            **kwargs,
        )


class GameManager:
    VALID_STATES = {"MAIN_MENU", "LOBBY", "STORY_MODE", "CHART_CREATOR",
                    "TUTORIAL", "MUSIC_LIBRARY"}

    def __init__(self, width: int = BASE_W, height: int = BASE_H,
                 caption: str = "BeatStrike") -> None:
        pygame.init()
        self.width    = width
        self.height   = height
        self.caption  = caption
        self.screen   = pygame.display.set_mode((self.width, self.height))
        self.clock    = pygame.time.Clock()

        self.sound: BaseSoundManager = SoundManager() if _HAS_NUMPY else SilentSoundManager()
        self.music    = MusicEngine()
        self.profile  = Profile()
        self.level:   "LevelState | None" = None
        self._state       = "MAIN_MENU"
        self._prev_state  = ""
        self._running     = True
        self._asset_report: list[str] = []
        self._state_handlers: dict[str, Callable] = {
            "STORY_MODE":    self._enter_story_mode,
            "LOBBY":         self._enter_idle_state,
            "MAIN_MENU":     self._enter_idle_state,
            "CHART_CREATOR": self._enter_idle_state,
            "TUTORIAL":      self._enter_idle_state,
            "MUSIC_LIBRARY": self._enter_idle_state,
        }

    def tick(self) -> list:
        dt_ms  = self.clock.tick(FPS)
        dt     = dt_ms / 1000.0
        events = pygame.event.get()
        if self.level and not self.level.done:
            if not self.level._countdown_done:
                self.level.tick_countdown(dt)
            else:
                self.level.update(dt)
        return events

    def init_display(self) -> pygame.Surface:
        if not pygame.get_init():
            pygame.init()
        if not pygame.mixer.get_init():
            pygame.mixer.init(frequency=SR, size=-16, channels=2, buffer=256)
        self.screen = pygame.display.set_mode((self.width, self.height))
        pygame.display.set_caption(self.caption)
        self.clock  = pygame.time.Clock()
        return self.screen

    @property
    def state(self) -> str:
        return self._state

    def switch_state(self, new_state: str, **kwargs) -> None:
        if new_state not in self.VALID_STATES:
            raise ValueError(f"Unknown state '{new_state}'.")
        self._prev_state = self._state
        self._state      = new_state
        handler = self._state_handlers.get(new_state)
        if handler:
            handler(**kwargs)

    def _enter_story_mode(self, **kwargs) -> None:
        difficulty = kwargs.get("difficulty", "Medium")
        story_level = kwargs.get("story_level", 0)
        audio_file = kwargs.get("audio_file", "")
        bg_color = kwargs.get("bg_color", PANEL_COLOR)
        enemy_name = kwargs.get("enemy_name", "Mat")

        pattern_style = {
            "Easy": "steady",
            "Medium": "alt",
            "Hard": "burst",
            "Insane": "chaos",
        }.get(difficulty, "steady")

        enemy = Enemy(
            name=enemy_name,
            difficulty=difficulty,
            pattern_style=pattern_style,
        )

        seed = 1000 + story_level

        self.level = LevelFactory.create(
            difficulty=difficulty,
            sound=self.sound,
            music=self.music,
            level_name=kwargs.get("level_name", f"Stage {story_level + 1}"),
            enemy=enemy,
            audio_file=audio_file,
            story_level=story_level,
            bg_color=bg_color,
            seed=seed,
        )

    def _enter_idle_state(self, **kwargs) -> None:
        self.music.stop()
        self.level = None

    def go_back(self) -> None:
        if self._prev_state:
            self.switch_state(self._prev_state)

    def dispatch_events(self, events: list) -> None:
        for ev in events:
            if ev.type == pygame.QUIT:
                self._running = False
            elif ev.type == pygame.KEYDOWN:
                self._handle_keydown(ev.key)
            elif ev.type == pygame.KEYUP:
                col = COLUMNS.get(ev.key)
                if col is not None and self.level:
                    lane = col.lane if isinstance(col, LaneColumn) else col["lane"]
                    self.level.handle_key_up(lane)

    def _handle_keydown(self, key: int) -> None:
        if self._state == "STORY_MODE" and self.level:
            self.level.handle_game_input(key)
            if self.level.done:
                self._finish_level()
        elif key == pygame.K_ESCAPE:
            if self._state in ("STORY_MODE", "LOBBY", "CHART_CREATOR"):
                self.switch_state("MAIN_MENU")

    def _finish_level(self) -> None:
        if self.level is None:
            return
        won = self.level.check_victory()
        self.profile.record_result(
            score=self.level.player.score,
            rank=self.level.player.grade(),
            difficulty=self.level.difficulty,
            accuracy=self.level.player.accuracy,
            song_title=self.level.level_name)
        if won and self.level.story_level is not None:
            self.profile.unlock_story_level(self.level.story_level)
        self.switch_state("MAIN_MENU")

    def run(self) -> None:
        while self._running:
            events = self.tick()
            self.dispatch_events(events)
            self.screen.fill((20, 15, 30))
            pygame.display.flip()
        pygame.quit()


def trigger_action_on_all(game_objects: list, lane: int = 0) -> None:
    for obj in game_objects:
        if hasattr(obj, "perform_action"):
            obj.perform_action(lane)
        if hasattr(obj, "describe"):
            print(f"[{type(obj).__name__}] {obj.describe()} - bp.py:3247")


def reset_all(game_objects: list) -> None:
    for obj in game_objects:
        if hasattr(obj, "reset"):
            obj.reset()


if __name__ == "__main__":
    pygame.init()

    boss   = Boss()
    player = Player("Ako ang bida")
    enemy  = Enemy(name="Gojo", difficulty="Hard")

    print(boss.describe())
    print(player.describe())
    print(enemy.describe())

    boss.perform_action(lane=0)
    player.perform_action(lane=2)
    enemy.perform_action(lane=4)

    player.score = 9999
    print(f"Before reset: {player.describe()} - bp.py:3272")
    player.reset()
    print(f"After reset: {player.describe()} - bp.py:3274")

    story_bar    = StoryHealthBar("Gojo")
    training_bar = TrainingHealthBar("Gojo")
    practice_bar = PracticeHealthBar("Gojo")

    story_bar.update_hit("miss")
    training_bar.update_hit("miss")
    practice_bar.update_hit("miss")

    print(f"story: {story_bar.value:.1f} - bp.py:3284")
    print(f"training: {training_bar.value:.1f} - bp.py:3285")
    print(f"practice: {practice_bar.value:.1f} - bp.py:3286")

    chart = Chart(bpm=120)
    auto  = AutoChart()
    chart.generate_pattern(note_count=10)
    print(f"chart notes: {len(chart.generate())} - bp.py:3291")
    print(f"chart valid: {chart.validate()} - bp.py:3292")
    print(f"auto notes:  {auto.generate()} - bp.py:3293")
    print(f"auto valid:  {auto.validate()} - bp.py:3294")


__all__ = [
    "BASE_W", "BASE_H", "LANES", "MAX_LANES", "FPS", "HIT_LINE_Y",
    "NOTE_W", "NOTE_H", "PERFECT_WINDOW", "GOOD_WINDOW", "MISS_TOLERANCE_S",
    "SR", "ANIMATION_SPEED", "HIT_ZONE_PIXEL_WINDOW",
    "DIFFICULTIES", "ENEMY_STATS", "DIFFICULTY_TO_LANES",
    "PIXELS_PER_SEC", "NOTE_SPRITES",
    "LANE_KEYS", "LANE_KEY_LABELS", "LANE_COLORS", "LANE_FREQS", "COLUMNS",
    "WHITE", "BLACK", "CREAM", "TEAL", "PANEL_COLOR", "PIXEL_DARK", "PURPLE_DARK",
    "PROFILE_PATH", "STORY_LEVELS",
    "SPRITE_PLAYER_IDLE", "SPRITE_PLAYER_WIN", "SPRITE_PLAYER_LOSE",
    "SPRITE_ENEMY", "SPRITE_ENEMY_DIRS",
    "get_player_sprite", "get_enemy_sprite",
    "analyse_sheets", "load_character_from_config", "_load_single_image",
    "LaneColumn", "CharacterAnimController",
    "AnimState", "PLAYER_ANIM_STATES", "ENEMY_ANIM_STATES",
    "SpriteAnimator", "SpritesheetPlayer", "SyncManager",
    "BaseSoundManager", "SoundManager", "SilentSoundManager",
    "FNFHealthBar", "StoryHealthBar", "TrainingHealthBar", "PracticeHealthBar",
    "MusicEngine", "HitJudge",
    "NoteData", "NoteObj", "BaseChart", "Chart", "Song", "RollingNoteGenerator",
    "LaneStrategy", "SteadyStrategy", "AltStrategy", "BurstStrategy", "ChaosStrategy",
    "LANE_STRATEGIES",
    "Score", "Player", "Enemy", "Boss", "DialogueState", "OpponentState",
    "trigger_action_on_all", "reset_all",
    "LevelState", "LevelFactory", "Profile", "GameManager","detect_bpm",
    "GAME_VERSION", "AUDIO_OFFSET_MS", "PIXELS_PER_SEC",
    "MUSIC_DIR", "SUPPORTED_AUDIO_EXTS",
    "UI_ACCENT", "UI_ACCENT_LITE", "UI_SUCCESS", "UI_DANGER", "UI_GOLD", "UI_PANEL_ALPHA",
    "TUTORIAL_COMPLETE_KEY",
    "CHAR_ASSETS", "_make_rival_surface", "_RIVAL_COLORS",
    "AchievementRule", "_ACHIEVEMENT_RULES",
    "Updatable", "Drawable",
]