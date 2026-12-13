from __future__ import annotations
import json, math, random, os, re
import pygame
from webcompat import (IS_WEB, bundled_font_path, ensure_mixer,
                       web_pick_audio_start, web_pick_audio_poll)
from abc import ABC, abstractmethod as _am
from bp import (
    BASE_W, BASE_H, BLACK, COLUMNS, DIFFICULTIES, FPS,
    UI_ACCENT, UI_ACCENT_LITE, UI_SUCCESS, UI_DANGER, UI_GOLD, UI_PANEL_ALPHA,
    MUSIC_DIR, SUPPORTED_AUDIO_EXTS, TUTORIAL_COMPLETE_KEY,
    HIT_LINE_Y, HIT_ZONE_PIXEL_WINDOW, LANE_COLORS, LANE_KEY_LABELS, LANE_KEYS,
    LANES, MAX_LANES, NOTE_H, NOTE_W, PANEL_COLOR, PIXEL_DARK,
    PURPLE_DARK, STORY_LEVELS, TEAL, WHITE,
    Chart, DialogueState, Enemy, FNFHealthBar, LevelState, MusicEngine,
    NoteObj, Player, Profile, Song, SoundManager, SyncManager,
    SPRITE_PLAYER_IDLE, SPRITE_PLAYER_WIN, SPRITE_PLAYER_LOSE,
    SPRITE_ENEMY, SPRITE_ENEMY_DIRS,
    get_player_sprite, get_enemy_sprite, ANIMATION_SPEED,
    SpriteAnimator, ENEMY_ANIM_STATES, PLAYER_ANIM_STATES, AnimState,
    load_character_from_config, SpritesheetPlayer, detect_bpm,
    ENEMY_STATS, PIXELS_PER_SEC, MISS_TOLERANCE_S,
    PERFECT_WINDOW, GOOD_WINDOW,
    OpponentState, NoteData, DIFFICULTY_TO_LANES, NOTE_SPRITES, CHAR_ASSETS,
)

import sys
GAME_DIR = os.path.dirname(os.path.abspath(__file__))
CHARTS_DIR = os.path.join(GAME_DIR, "charts")
os.makedirs(CHARTS_DIR, exist_ok=True)
PUP_MAROON    = (160,   0,  28)
PUP_MAROON_D  = ( 80,   0,  14)
PUP_MAROON_L  = (200,  40,  60)
PUP_GOLD      = (255, 215,   0)
PUP_GOLD_D    = (180, 140,   0)
PUP_CREAM     = (255, 245, 220)
PUP_DARK      = ( 18,   6,  10)
PUP_PANEL     = ( 28,   8,  14)

DIFF_COLS = {
    "Easy":   (100, 255, 150),
    "Medium": (255, 220,  50),
    "Hard":   (255,  80,  80),
    "Insane": (220,  60, 220),
}

ensure_mixer()
pygame.init()
try:
    pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=1024 if IS_WEB else 256)
except pygame.error as _e:  # no audio device / browser blocked it: run silent
    print(f"[audio] mixer init failed, running silent: {_e}")


class _BgCache:
    _inst = None
    def __new__(cls):
        if cls._inst is None:
            cls._inst = super().__new__(cls)
            cls._inst._d: dict = {}
        return cls._inst
    def get(self, k, default=None): return self._d.get(k, default)
    def __setitem__(self, k, v):    self._d[k] = v
    def __contains__(self, k):      return k in self._d
    def __getitem__(self, k):       return self._d[k]

_BG = _BgCache()
_loading_grad: "pygame.Surface | None" = None
_picker_ov: "pygame.Surface | None" = None

_FC: dict[int, pygame.font.Font] = {}

def px_font(size: int) -> pygame.font.Font:
    if size not in _FC:
        f = None
        _bundled = bundled_font_path() if IS_WEB else None
        if _bundled:
            try: f = pygame.font.Font(_bundled, size)
            except Exception: f = None
        for name in (() if f else ("couriernew", "lucidaconsole", "monospace")):
            try: f = pygame.font.SysFont(name, size, bold=True); break
            except Exception: pass
        _FC[size] = f or pygame.font.Font(None, size)
    return _FC[size]

def preload_fonts() -> None:
    for s in (11,12,13,14,15,16,17,18,20,22,24,26,28,32,36,40,52,76,96):
        px_font(s)

from collections import OrderedDict
_TC: OrderedDict = OrderedDict()
_TC_MAX = 256

def px(surf, text: str, size: int, color: tuple,
       x: int, y: int, center: bool = False) -> None:
    if not text:
        return
    key = (text, size, color)
    try:
        sh, s, sw = _TC[key]
        _TC.move_to_end(key)
    except KeyError:
        if len(_TC) >= _TC_MAX:
            _TC.popitem(last=False)
        f  = px_font(size)
        sh = f.render(text, False, (0, 0, 0)).convert()
        s = f.render(text, False, color).convert()
        _TC[key] = (sh, s, s.get_width())
    sh, s, sw = _TC[key]
    ox = x - sw // 2 if center else x
    surf.blit(sh, (ox + 1, y + 1))
    surf.blit(s, (ox, y))


_sprite_cache: dict = {}

def load_sprite(path: str, w: int, h: int):
    key = f"{path}:{w}:{h}"
    if key in _sprite_cache: return _sprite_cache[key]
    try:
        img = pygame.image.load(path).convert_alpha()
        img = pygame.transform.scale(img, (w, h))
        _sprite_cache[key] = img; return img
    except Exception:
        m = pygame.Surface((w,h)); m.fill((255,0,255))
        _sprite_cache[key] = m; return m

def _load_bg(names=("story_bg","background"), size=(BASE_W,BASE_H)):
    for n in names:
        for ext in (".png",".jpg",".jpeg"):
            p = os.path.join(GAME_DIR, "assets", n+ext)
            if os.path.isfile(p):
                try:
                    img = pygame.image.load(p).convert()
                    return pygame.transform.scale(img, size)
                except Exception: pass
    return None

def _load_pup_logo(size: int = 44):
    for n in ("pup_logo","pup","logo","pup_seal"):
        for ext in (".png",".jpg",".jpeg"):
            p = os.path.join(GAME_DIR, "assets", n+ext)
            if os.path.isfile(p):
                try:
                    img = pygame.image.load(p).convert_alpha()
                    return pygame.transform.smoothscale(img, (size,size))
                except Exception: pass
    return None

def _prime_bg_cache() -> None:
    _BG["story"]   = _load_bg(("story_bg","background"))
    _BG["menu"]    = _load_bg(("menu_bg","menu","background"))
    _BG["chart"]   = _load_bg(("chart_bg","background"))
    _BG["creator"] = _load_bg(("creator_bg","background"))
    _BG["result"]  = _load_bg(("result_bg","background"))
    _BG["profile"] = _load_bg(("profile_bg","background"))
    _BG["training"]= _load_bg(("training_bg","background"))
    _BG["pup_logo"]= _load_pup_logo()

def _scan_audio_files(limit: int = 400) -> list[str]:
    exts  = {".mp3",".wav",".ogg",".flac"}
    seen:  set[str]  = set()
    files: list[str] = []
    dirs = [GAME_DIR,
            os.path.expanduser("~/Music"),
            os.path.expanduser("~/Downloads"),
            os.path.expanduser("~/Desktop")]
    for root_d in dirs:
        if not os.path.isdir(root_d): continue
        try:
            for root, subdirs, fnames in os.walk(root_d):
                if root[len(root_d):].count(os.sep) > 3:
                    subdirs.clear(); continue
                subdirs[:] = [d for d in sorted(subdirs) if not d.startswith(".")]
                for fn in sorted(fnames):
                    if os.path.splitext(fn)[1].lower() in exts:
                        fp = os.path.join(root, fn)
                        if fp not in seen:
                            files.append(fp); seen.add(fp)
                if len(files) >= limit: return files
        except (OSError, PermissionError): continue
    return files

_STORY_PATTERNS = [
    "steady",
    "alt",
    "steady",
    "burst",
    "alt",
    "chaos",
    "burst",
    "chaos",
    "burst",
    "chaos",
]

def _diff_pattern(d, story=False, story_idx=0) -> str:
    if story and 0 <= story_idx < len(_STORY_PATTERNS):
        return _STORY_PATTERNS[story_idx]
    return {"Easy": "steady", "Medium": "burst", "Hard": "chaos", "Insane": "chaos"}.get(d, "steady")


class DisplayManager:
    def __init__(self) -> None:
        self.fullscreen = not IS_WEB
        if IS_WEB:
            # The browser canvas is sized by the page; render at the base size.
            self.screen = pygame.display.set_mode((BASE_W, BASE_H))
        else:
            info = pygame.display.Info()
            self.screen = pygame.display.set_mode(
                (info.current_w, info.current_h), pygame.FULLSCREEN)
        pygame.display.set_caption("BeatStrike")
        self._canvas = pygame.Surface((BASE_W, BASE_H))
        info = pygame.display.Info()
        self._scaled_surf = pygame.Surface(
            (info.current_w, info.current_h)).convert()

    def toggle_fullscreen(self) -> None:
        if IS_WEB:
            return
        self.fullscreen = not self.fullscreen
        if self.fullscreen:
            info = pygame.display.Info()
            self.screen = pygame.display.set_mode(
                (info.current_w, info.current_h), pygame.FULLSCREEN)
        else:
            self.screen = pygame.display.set_mode((BASE_W, BASE_H), pygame.RESIZABLE)
        info = pygame.display.Info()
        self._scaled_surf = pygame.Surface(
            (info.current_w, info.current_h)).convert()

    def flip(self) -> None:
        sw, sh = self.screen.get_size()
        if (sw, sh) == (BASE_W, BASE_H):
            self.screen.blit(self._canvas, (0, 0))
        else:
            scale = min(sw / BASE_W, sh / BASE_H)
            scaled_w = int(BASE_W * scale)
            scaled_h = int(BASE_H * scale)
            offset_x = (sw - scaled_w) // 2
            offset_y = (sh - scaled_h) // 2
            if (self._scaled_surf is None
                    or self._scaled_surf.get_size() != (scaled_w, scaled_h)):
                self._scaled_surf = pygame.Surface(
                    (scaled_w, scaled_h)).convert()
            pygame.transform.scale(
                self._canvas, (scaled_w, scaled_h), self._scaled_surf)
            self.screen.fill((0, 0, 0))
            self.screen.blit(self._scaled_surf, (offset_x, offset_y))
        pygame.display.flip()

    @property
    def surf(self) -> pygame.Surface: return self._canvas

    def to_canvas(self, pos: tuple) -> tuple:
        sw, sh = self.screen.get_size()
        if (sw, sh) == (BASE_W, BASE_H):
            return (int(pos[0]), int(pos[1]))

        scale = min(sw / BASE_W, sh / BASE_H)
        offset_x = (sw - BASE_W * scale) / 2
        offset_y = (sh - BASE_H * scale) / 2
        cx = (pos[0] - offset_x) / scale
        cy = (pos[1] - offset_y) / scale
        return (int(cx), int(cy))


class HitFeedback:
    _CACHE: dict = {}
    _CACHE_MAX: int = 256
    _REF_FPS: float = 60.0
    LANE_KEY_MAP = {
        0: "A", 1: "S", 2: "D", 3: "F",
        4: "G", 5: "H", 6: "J", 7: "K"
    }

    def __init__(self):
        self._entries: list[dict] = []

    LANE_KEY_MAP = {
        0: "A", 1: "S", 2: "D", 3: "F",
        4: "G", 5: "H", 6: "J", 7: "K"
    }

    def add(self, text, color, x, y, lane=0):
        if text == "SICK!": color = LANE_COLORS[lane % len(LANE_COLORS)]
        if len(self._entries) >= 8:
            self._entries.pop(0)
        lane_key = self.LANE_KEY_MAP.get(lane, "?")
        display_text = f"{text} [{lane_key}]"
        self._entries.append({
            "text": display_text, "color": color,
            "x": float(x), "y": float(y),
            "life": 44, "max_life": 44, "lane": lane})

    def update(self, dt=1/60):
        s = dt * self._REF_FPS
        for e in self._entries:
            e["life"] -= s
            e["y"]    -= s
        if any(e["life"] <= 0 for e in self._entries):
            self._entries = [e for e in self._entries if e["life"] > 0]

    def draw(self, surf):
        for e in self._entries:
            a = max(0, int(255 * e["life"] / e["max_life"]))
            if a <= 10:
                continue
            size = 36 if e["text"] == "SICK!" else 28
            key = (e["text"], e["color"], size)

            if key not in self._CACHE:
                if len(self._CACHE) >= self._CACHE_MAX:
                    self._CACHE.pop(next(iter(self._CACHE)))
                f = px_font(size)

                self._CACHE[key] = (
                    f.render(e["text"], False, (0, 0, 0)).convert(),
                    f.render(e["text"], False, e["color"]).convert(),
                )

            base_sh, base_s = self._CACHE[key]
            tw, th = base_s.get_width(), base_s.get_height()
            bx = int(e["x"] - tw // 2)
            by = int(e["y"] - th // 2)

            base_sh.set_alpha(a // 2)
            base_s.set_alpha(a)
            surf.blit(base_sh, (bx + 2, by + 2))
            surf.blit(base_s, (bx, by))

_HEART_GRID = [
    "01100110",
    "11111111",
    "11111111",
    "01111110",
    "00111100",
    "00011000",
    "00001000",
]
_HW, _HH = 8, 7
_heart_cache: dict = {}


def draw_heart(surf, cx, cy, size, color, outline=False):
    scale = max(2, size // _HW)
    key   = (scale, color, outline)
    if key not in _heart_cache:
        if len(_heart_cache) > 128:
            for _ in range(32):
                if _heart_cache:
                    _heart_cache.pop(next(iter(_heart_cache)))
        pw = _HW * scale
        ph = _HH * scale
        hs = pygame.Surface((pw + 2, ph + 2), pygame.SRCALPHA).convert_alpha()
        if outline:
            for gy, line in enumerate(_HEART_GRID):
                for gx, cell in enumerate(line):
                    if cell == '1':
                        pygame.draw.rect(hs, (0, 0, 0),
                            (gx * scale, 1 + gy * scale,
                             scale + 2,  scale + 2))
        for gy, line in enumerate(_HEART_GRID):
            for gx, cell in enumerate(line):
                if cell == '1':
                    pygame.draw.rect(hs, color,
                        (1 + gx * scale, 1 + gy * scale,
                         scale,          scale))
        _heart_cache[key] = hs
    cached = _heart_cache[key]
    pw = _HW * scale
    ph = _HH * scale
    surf.blit(cached, (cx - pw // 2 - 1, cy - ph // 2 - 1))

class BaseView(ABC):
    def __init__(self, sound) -> None:
        self._sound = sound
        self._tick  = 0

    @_am
    def handle_keydown(self, key: int, uc: str = ""): pass

    def update(self, dt: float) -> None:
        self._tick += 1
        self._on_update(dt)

    def _on_update(self, dt: float) -> None: pass

    # -- "add a song from this device" (browser build) ----------------------
    def _web_add_song(self) -> str:
        """Open the browser's file chooser. Returns a message for the status line."""
        ok, msg = web_pick_audio_start()
        self._web_adding = ok
        return msg

    def _web_poll_song(self):
        """Call every frame. Returns None while nothing has happened, else
        (status, value) where status is "ok" (value = saved path), "cancel"
        or "error" (value = message)."""
        if not getattr(self, "_web_adding", False):
            return None
        status, value = web_pick_audio_poll(MUSIC_DIR)
        if status in ("waiting",):
            return None
        self._web_adding = False
        return None if status == "idle" else (status, value)

    @_am
    def draw(self, surf: pygame.Surface) -> None: pass

    def _draw_header(self, surf, title: str, color: tuple) -> None:
        pygame.draw.rect(surf, (18, 6, 10), (0, 0, BASE_W, 68))
        pygame.draw.line(surf, PUP_GOLD, (0, 0), (BASE_W, 0), 3)
        logo = _BG.get("pup_logo_scaled")
        if logo is None:
            raw = _BG.get("pup_logo")
            if raw:
                s = max(1, int(raw.get_width() * 52 / max(raw.get_height(), 1)))
                logo = pygame.transform.smoothscale(raw, (s, 52))
                _BG["pup_logo_scaled"] = logo
            else:
                _BG["pup_logo_scaled"] = "MISSING"
                logo = None
        elif logo == "MISSING":
            logo = None
        if logo and logo != "MISSING":
            surf.blit(logo, (10, 8))
            pygame.draw.circle(surf, PUP_GOLD, (10 + logo.get_width() // 2, 34), 29, 1)
        else:
            pygame.draw.rect(surf,PUP_MAROON,(14,8,52,52),border_radius=4)
            px(surf,"PUP",14,PUP_GOLD,40,22,center=True)
        px(surf,title,30,color,BASE_W//2,16,center=True)
        pygame.draw.line(surf,PUP_GOLD,(60,58),(BASE_W-60,58),2)
        pygame.draw.line(surf,PUP_MAROON,(60,61),(BASE_W-60,61),1)

    def _draw_footer(self, surf, hint: str, color=(80,65,100)) -> None:
        pygame.draw.rect(surf, (18, 6, 10), (0, BASE_H - 44, BASE_W, 44))
        pygame.draw.line(surf,PUP_GOLD,(0,BASE_H-44),(BASE_W,BASE_H-44),2)
        pygame.draw.line(surf,PUP_MAROON,(0,BASE_H-41),(BASE_W,BASE_H-41),1)
        px(surf,hint,12,PUP_CREAM,BASE_W//2,BASE_H-18,center=True)

    def _draw_panel(self, surf, x,y,w,h, border=(60,120,220)) -> None:
        p = pygame.Surface((w,h),pygame.SRCALPHA)
        p.fill((16,10,28,220)); surf.blit(p,(x,y))
        pygame.draw.rect(surf,border,(x,y,w,h),1,border_radius=8)

    def _draw_status(self, surf, status: str, t: int, color=PUP_GOLD) -> None:
        if t > 0 and status:
            px(surf, status[:80], 14, color, BASE_W//2, BASE_H-42, center=True)

    def _draw_list_row(self, surf, x,y,w,h, selected: bool,
                       accent=(180,120,255)) -> None:
        row = pygame.Surface((w,h),pygame.SRCALPHA)
        row.fill((30,20,50,220) if selected else (14,10,22,180))
        surf.blit(row,(x,y))
        if selected:
            pygame.draw.rect(surf,accent,(x,y,w,h),2,border_radius=8)
            pygame.draw.rect(surf,accent,(x,y,4,h))


def _draw_loading(surf: pygame.Surface, label: str = "initializing...") -> None:
    global _loading_grad
    t = pygame.time.get_ticks()


    if _loading_grad is None:
        _loading_grad = pygame.Surface((BASE_W, BASE_H))
        for y in range(BASE_H):
            frac = y / BASE_H
            pygame.draw.line(_loading_grad,
                (int(8 + 12 * frac), int(4 + 8 * frac), int(22 + 28 * frac)),
                (0, y), (BASE_W, y))
    surf.blit(_loading_grad, (0, 0))

    f_big  = _FC.get(76) or px_font(76)
    f_sub  = _FC.get(26) or px_font(26)
    f_hint = _FC.get(18) or px_font(18)

    cx = BASE_W // 2


    LOGO_Y   = 32
    LOGO_H   = 64
    logo     = _BG.get("pup_logo")
    if logo:
        lw = max(1, int(logo.get_width() * LOGO_H / max(logo.get_height(), 1)))
        _logo_key = f"loading_logo:{lw}:{LOGO_H}"
        if _BG.get(_logo_key) is None:
            _BG[_logo_key] = pygame.transform.smoothscale(logo, (lw, LOGO_H))
        ls = _BG.get(_logo_key)
        surf.blit(ls, (cx - lw // 2, LOGO_Y))
        pygame.draw.circle(surf, (255, 215, 0),
                           (cx, LOGO_Y + LOGO_H // 2), LOGO_H // 2 + 6, 2)


    HEART_Y  = LOGO_Y + LOGO_H + 24
    pulse    = 0.5 + 0.5 * abs(math.sin(t * 0.003))
    hr       = int(26 * pulse)
    for col, off in (((120, 20, 40), 3), ((255, 60, 90), 0)):
        ox, oy = off, off
        pygame.draw.circle(surf, col, (cx + ox - hr // 2, HEART_Y + oy - hr // 4), hr // 2)
        pygame.draw.circle(surf, col, (cx + ox + hr // 2, HEART_Y + oy - hr // 4), hr // 2)
        pygame.draw.polygon(surf, col, [
            (cx + ox - hr, HEART_Y + oy - hr // 4),
            (cx + ox + hr, HEART_Y + oy - hr // 4),
            (cx + ox,      HEART_Y + oy + hr),
        ])


    TITLE_Y  = HEART_Y + hr * 2 + 16
    ts       = f_big.render("BEATSTRIKE", True, (255, 220, 50))
    tx       = cx - ts.get_width() // 2
    surf.blit(f_big.render("BEATSTRIKE", True, (0, 0, 0)), (tx + 4, TITLE_Y + 4))
    surf.blit(ts, (tx, TITLE_Y))


    SUB_Y    = TITLE_Y + ts.get_height() + 6
    sub      = f_sub.render("rhythm game", True, (180, 150, 230))
    surf.blit(sub, (cx - sub.get_width() // 2, SUB_Y))


    BAR_Y    = SUB_Y + sub.get_height() + 20
    bw, bh   = 360, 10
    bx       = cx - bw // 2
    fill     = int(abs(math.sin(t * 0.0014)) * bw)

    pygame.draw.rect(surf, (20, 14, 36), (bx - 3, BAR_Y - 3, bw + 6, bh + 6), border_radius=8)
    pygame.draw.rect(surf, (35, 24, 58), (bx, BAR_Y, bw, bh), border_radius=5)
    if fill > 0:
        pygame.draw.rect(surf, (160, 90, 255), (bx, BAR_Y, fill, bh), border_radius=5)
        pygame.draw.circle(surf, (255, 255, 255), (bx + fill, BAR_Y + bh // 2), 5)
    pygame.draw.rect(surf, (120, 70, 200), (bx - 3, BAR_Y - 3, bw + 6, bh + 6), 2, border_radius=8)


    HINT_Y   = BAR_Y + bh + 16
    blink    = (t // 480) % 2 == 0
    hint     = f_hint.render(label, True,
                             (180, 150, 230) if blink else (100, 80, 140))
    surf.blit(hint, (cx - hint.get_width() // 2, HINT_Y))

class CharacterSprite:
    DISPLAY = (160, 220)
    POSE_HOLD_FRAMES = 1.0
    ANIM_FPS = 1.0
    IDLE_FPS = 1.0

    def __init__(self, character_key: str) -> None:
        self._key = character_key
        self._all_frames: list[pygame.Surface] = []
        self._state = "idle"
        self._frame = 0.0
        self._pose_timer = 0.0
        self._cached_placeholder = None
        self._cur_anim_frames: list[int] = [0, 1]
        self._cur_fps: float = 8.0
        self._scale_cache: dict[tuple, pygame.Surface] = {}

        from bp import _make_rival_surface, _RIVAL_COLORS
        try:
            from character import CHAR_ASSETS as _CHAR_ASSETS
        except (ImportError, ModuleNotFoundError):
            _CHAR_ASSETS = {}

        char_cfg = _CHAR_ASSETS.get(self._key, {})

        from bp import _load_frames_from_data, _load_single_image
        frame_data = char_cfg.get("frame_data", [])
        idle_path = char_cfg.get("asset", char_cfg.get("idle", ""))
        pose_path = char_cfg.get("asset_pose", char_cfg.get("pose", ""))

        if idle_path and not os.path.isabs(idle_path):
            idle_path = os.path.join(GAME_DIR, idle_path)
        if pose_path and not os.path.isabs(pose_path):
            pose_path = os.path.join(GAME_DIR, pose_path)

        if frame_data:
            idle_frames = _load_frames_from_data(idle_path, frame_data, 220)
            pose_frames = _load_frames_from_data(pose_path, frame_data, 220)
        else:
            idle_frames = _load_single_image(idle_path, 220)
            pose_frames = _load_single_image(pose_path, 220)



        self._idle_frames = idle_frames
        self._pose_frames = pose_frames

        self._anims = char_cfg.get("animations", {
            "idle": {"frames": [0, 1], "fps": 8},
            "singLEFT": {"frames": [2, 3], "fps": 24},
            "singDOWN": {"frames": [2, 3], "fps": 24},
            "singUP": {"frames": [3, 4], "fps": 24},
            "singRIGHT": {"frames": [4, 3], "fps": 24},
        })

        self._cur_anim_name: str = "idle"
        self._set_anim("idle")

        self._rival_surf: "pygame.Surface | None" = None
        rival_keys = set(_RIVAL_COLORS.keys()) | {
            "Easy Rival", "Medium Rival", "Hard Rival",
            "Insane Rival", "Chart Rival",
            "???", "Itadori", "Jotaro", "Dio", "Kira",
        }
        if not self._idle_frames:
            col = _RIVAL_COLORS.get(self._key, (120, 80, 180))
            self._rival_surf = _make_rival_surface(self._key, w=160, h=220)

    def _set_anim(self, name: str) -> None:
        anim = self._anims.get(name, self._anims.get("idle", {}))
        self._cur_anim_frames = anim.get("frames", [0, 1])
        self._cur_fps = float(anim.get("fps", 8))
        self._frame = 0.0
        self._cur_anim_name = name

    def play_pose(self, lane: int) -> None:

        lane_to_anim = {
            0: "singLEFT",
            1: "singDOWN",
            2: "singUP",
            3: "singRIGHT",
            4: "singLEFT",
            5: "singDOWN",
            6: "singUP",
            7: "singRIGHT",
        }
        anim_name = lane_to_anim.get(lane % 8, "singLEFT")
        self._state = "pose"
        self._pose_timer = self.POSE_HOLD_FRAMES
        self._set_anim(anim_name)

    def set_idle(self) -> None:
        if self._state == "idle":
            return
        self._state = "idle"
        self._pose_timer = 0.0
        self._frame = 0.0
        self._set_anim("idle")

    def update(self, dt: float = 1.0 / 60) -> None:
        if self._state == "pose":
            self._pose_timer -= dt
            if self._pose_timer <= 0.0:
                self.set_idle()
                return

        n = len(self._cur_anim_frames)
        if n > 0:
            self._frame = (self._frame + self._cur_fps * dt)

            anim = self._anims.get(
                getattr(self, "_cur_anim_name", "idle"), {})
            do_loop = anim.get("loop", True)
            if do_loop:
                self._frame %= n
            else:
                self._frame = min(self._frame, n - 0.001)

    @property
    def current_surface(self) -> "pygame.Surface | None":
        if self._state == "pose":
            frames = self._pose_frames if self._pose_frames else self._idle_frames
        else:
            frames = self._idle_frames

        if not frames:
            if self._rival_surf is not None:
                return self._rival_surf
            return self._make_placeholder()

        n = len(self._cur_anim_frames)
        if n == 0:
            return frames[0] if frames else self._make_placeholder()

        anim_idx = int(self._frame) % n
        frame_idx = self._cur_anim_frames[anim_idx]
        frame_idx = min(frame_idx, len(frames) - 1)
        return frames[frame_idx]

    def _make_placeholder(self) -> pygame.Surface:
        if self._cached_placeholder is not None:
            return self._cached_placeholder
        s = pygame.Surface(self.DISPLAY, pygame.SRCALPHA)
        self._cached_placeholder = s
        return s


def _resolve_game_path(path: str) -> str:
    if not path:
        return path
    if os.path.isabs(path) and os.path.exists(path):
        return path
    candidates = [path, os.path.join(GAME_DIR, path)]
    for c in candidates:
        if os.path.exists(c):
            return c
    target_name = os.path.basename(path).replace("_", " ").lower()
    search_dirs: list[str] = []
    for parent in (os.path.dirname(os.path.join(GAME_DIR, path)),
                   os.path.join(GAME_DIR, os.path.dirname(path)),
                   GAME_DIR):
        if parent and parent not in search_dirs and os.path.isdir(parent):
            search_dirs.append(parent)
    for parent in search_dirs:
        try:
            for entry in os.scandir(parent):
                if entry.name.replace("_", " ").lower() == target_name:
                    return entry.path
        except OSError:
            continue
    return os.path.join(GAME_DIR, path) if not os.path.isabs(path) else path


def _diagnose_assets_frontend() -> list[str]:
    cwd = os.getcwd()
    report: list[str] = [f"[main] Asset check — cwd: {cwd}"]
    try:
        cwd_files = sorted(os.listdir(cwd))
        snippet = ", ".join(cwd_files[:30]) + ("…" if len(cwd_files) > 30 else "")
        report.append(f"  cwd files ({len(cwd_files)}): {snippet}")
    except OSError as e:
        report.append(f"  Could not list cwd: {e}")

    bg_candidates = ["Bg.jpeg", "Bg.jpg", "menu inspo.png", "menu_bg.jpg",
                     "background.png", "background.jpg", "bg.png", "menu.png"]
    bg_found = next((p for p in bg_candidates if os.path.isfile(p)), None)
    report.append(f"  [{'OK' if bg_found else '--'}] BG image: "
                  + (bg_found if bg_found else f"not found (tried {', '.join(bg_candidates)})"))

    char_json = _resolve_game_path("characters.json")
    if os.path.isfile(char_json):
        report.append(f"  [OK] characters.json")
        try:
            import json as _json
            with open(char_json, encoding="utf-8") as f:
                char_data = _json.load(f)
            for char_key, paths in char_data.items():
                idle_ok = bool(paths.get("idle")) and os.path.isfile(
                    _resolve_game_path(paths.get("idle", "")))
                pose_ok = bool(paths.get("pose")) and os.path.isfile(
                    _resolve_game_path(paths.get("pose", "")))
                if paths.get("idle") and not idle_ok:
                    report.append(f"  [--] {char_key}: idle missing ({paths['idle']})")
                if paths.get("pose") and not pose_ok:
                    report.append(f"  [--] {char_key}: pose missing ({paths['pose']})")
        except Exception as e:
            report.append(f"  [--] characters.json parse error: {e}")
    else:
        report.append(f"  [--] characters.json not found")

    for jf in ("mat.json", "dialogue.json"):
        exists = os.path.isfile(_resolve_game_path(jf))
        report.append(f"  [{'OK' if exists else '--'}] {jf}")

    story_candidates = ["story_bg.png", "story_bg.jpg", "story_mode.png", "story_mode.jpg"]
    story_found = next((p for p in story_candidates if os.path.isfile(p)), None)
    report.append(f"  [{'OK' if story_found else '--'}] Story mode image: "
                  + (story_found if story_found
                     else f"not found (tried {', '.join(story_candidates)})"))

    for line in report:
        print(line)
    return report


def _run_loading_screen(display: "DisplayManager",
                        asset_report: list[str] | None = None) -> None:
    surf = display.surf
    _draw_loading(surf, "loading assets...")
    display.flip()
    preload_fonts()
    pygame.event.pump()

    _dummy = pygame.Surface((NOTE_W + 4, NOTE_W + 4), pygame.SRCALPHA)
    for lane in range(MAX_LANES):
        r, g, b = LANE_COLORS[lane % len(LANE_COLORS)]
        draw_heart(_dummy, NOTE_W // 2 + 2, NOTE_W // 2 + 2, NOTE_W, (r, g, b))
        draw_heart(_dummy, NOTE_W // 2 + 2, NOTE_W // 2 + 2, NOTE_W, (r, g, b), outline=True)

        draw_heart(_dummy, NOTE_W // 2 + 2, NOTE_W // 2 + 2, 34, (r, g, b))
    for path in (SPRITE_PLAYER_IDLE, SPRITE_PLAYER_WIN, SPRITE_PLAYER_LOSE):
        if path:
            load_sprite(path, 200, 280)





def bpm_idle_frame(bpm: float = 120.0, offset: float = 0.0) -> int:
    ms = pygame.mixer.music.get_pos()
    if ms >= 0:
        beat = (ms * bpm) / 60000.0
    else:
        ms = pygame.time.get_ticks()
        beat = (ms * bpm) / 60000.0
    bob = abs(math.sin(beat * math.pi + offset))
    return 1 if bob > 0.5 else 0


def bpm_bob_px(bpm: float = 120.0, amplitude: int = 4, offset: float = 0.0) -> int:
    ms = pygame.mixer.music.get_pos()
    if ms < 0:
        ms = pygame.time.get_ticks()
    beat = (ms * bpm) / 60000.0
    return -int(abs(math.sin(beat * math.pi + offset)) * amplitude)




def _surface_has_alpha(surf: pygame.Surface) -> bool:
    return surf.get_masks()[3] != 0


_bs_char_cache: dict[str, "pygame.Surface | None"] = {}
class BasePanel(ABC):
    ACCENT_COL = (120,120,200)
    def __init__(self):
        self._draw_cache: dict = {}

    def _draw_frame(self,surf,x,y,w,h,col=None):
        c = col or self.ACCENT_COL
        pygame.draw.rect(surf,(0,0,0),(x-3,y-3,w+6,h+6))
        pygame.draw.rect(surf,(12,8,22),(x,y,w,h))
        pygame.draw.rect(surf,c,(x-3,y-3,w+6,h+6),2,border_radius=4)

    def _draw_lane_tints(self,surf,x,y,w,h,num_lanes):
        lw = w//max(num_lanes,1)
        key = ("tints",num_lanes,lw)
        if key not in self._draw_cache:
            tints=[]
            for lane in range(num_lanes):
                r, g, b = LANE_COLORS[lane % len(LANE_COLORS)]
                t = pygame.Surface((lw, h)).convert()
                t.fill((r, g, b))
                t.set_alpha(12)
                tints.append(t)
            self._draw_cache[key]=tints
        for i,t in enumerate(self._draw_cache[key]):
            surf.blit(t,(x+i*lw,y))

    def _draw_hp_bar(self,surf,x,y,w,h,ratio,color):
        pygame.draw.rect(surf,(40,20,20),(x,y,w,h))
        fw=max(0,int(w*ratio))
        if fw: pygame.draw.rect(surf,color,(x,y,fw,h))

    def update(self): pass

    def reset(self):
        self._draw_cache.clear()
        self._on_reset()

    @_am
    def _on_reset(self):
        pass

    @_am
    def draw(self,surf,*a,**kw): pass


class PlayerPanel:


    PW = 200
    PH = 220
    PX = 6
    PY = 50
    HIT_Y_FRAC = 0.80
    PLAYER_COL = (100, 160, 220)

    LANE_KEY_MAP = {
        0: ("A", (255, 80, 80)),
        1: ("S", (80, 200, 255)),
        2: ("D", (255, 220, 50)),
        3: ("F", (100, 255, 150)),
        4: ("G", (180, 100, 255)),
        5: ("H", (255, 150, 50)),
        6: ("J", (255, 100, 200)),
        7: ("K", (100, 255, 255)),
    }

    def __init__(self):
        self._char_sprite: "CharacterSprite | None" = None
        self._particles = []
        self._combo_pop = 0.0
        self._last_combo = 0
        self._draw_cache: dict = {}
        self._lane_tints: list = []

    def _ensure_char_sprite(self) -> None:
        if self._char_sprite is None:
            self._char_sprite = CharacterSprite("player")

    def notify_hit(self, lane: int) -> None:
        self._ensure_char_sprite()
        if self._char_sprite:
            self._char_sprite.play_pose(lane)

    def notify_miss(self) -> None:
        self._ensure_char_sprite()
        if self._char_sprite:
            self._char_sprite.set_idle()

    def update(self) -> None:
        self._ensure_char_sprite()
        if self._char_sprite:
            self._char_sprite.update(1.0 / FPS)

    def reset(self) -> None:
        self._draw_cache.clear()
        if hasattr(self, "_lane_tints"):
            self._lane_tints = []
        if self._char_sprite:
            self._char_sprite.set_idle()

    def draw(self, surf: pygame.Surface, player, dt: float = 1 / 60) -> None:
        x, y, w, h = self.PX, self.PY, self.PW, self.PH


        pygame.draw.rect(surf, (0, 0, 0), (x - 3, y - 3, w + 6, h + 6))
        pygame.draw.rect(surf, (12, 8, 22), (x, y, w, h))

        import bp as _bp_mod
        num_lanes = _bp_mod.LANES
        lane_w = w // max(num_lanes, 1)
        if not hasattr(self, "_lane_tints") or len(self._lane_tints) != num_lanes or (
                self._lane_tints and self._lane_tints[0].get_width() != lane_w):
            self._lane_tints = []
            for lane in range(num_lanes):
                r, g, b = LANE_COLORS[lane % len(LANE_COLORS)]
                t = pygame.Surface((lane_w, h)).convert()
                t.fill((r, g, b))
                t.set_alpha(12)
                self._lane_tints.append(t)
        for lane in range(num_lanes):
            surf.blit(self._lane_tints[lane], (x + lane * lane_w, y))


        hit_y = y + int(h * self.HIT_Y_FRAC)
        pygame.draw.line(surf, (200, 200, 200), (x, hit_y), (x + w, hit_y), 2)


        slot_h = int(h * self.HIT_Y_FRAC) - 4
        self._ensure_char_sprite()
        drawn = False
        if self._char_sprite is not None:
            img = self._char_sprite.current_surface
            if img is not None:
                iw, ih = img.get_size()
                scale = min((w - 4) / max(iw, 1), slot_h / max(ih, 1))
                nw = max(1, int(iw * scale))
                nh = max(1, int(ih * scale))
                cache_key = (id(img), nw, nh)

                if cache_key not in self._draw_cache:
                    self._draw_cache[cache_key] = pygame.transform.scale(img, (nw, nh))
                    if len(self._draw_cache) > 6:
                        self._draw_cache.pop(next(iter(self._draw_cache)))
                img = self._draw_cache[cache_key]
                blit_x = x + (w - nw) // 2
                blit_y = max(y, hit_y - nh)
                clip_rect = pygame.Rect(x, y, w, h - 28)
                old_clip = surf.get_clip()
                surf.set_clip(clip_rect)
                surf.blit(img, (blit_x, blit_y))
                surf.set_clip(old_clip)
                drawn = True
        if not drawn:
            pass


        if player.combo > 1:
            combo_col = (255, 255, 100)
            px(surf, f"{player.combo}x", 14, combo_col, x + w // 2, hit_y + 4, center=True)


        bar_y = y + h - 28
        pygame.draw.rect(surf, (0, 0, 0), (x, bar_y, w, 28))
        acc = getattr(player, "accuracy", 1.0)
        acc_col = (int(255 * (1 - acc)), int(220 * acc), 40)
        fw = max(0, int((w - 4) * acc))
        pygame.draw.rect(surf, (30, 20, 40), (x + 2, bar_y + 8, w - 4, 12))
        if fw > 0:
            pygame.draw.rect(surf, acc_col, (x + 2, bar_y + 8, fw, 12))
        pygame.draw.rect(surf, self.PLAYER_COL, (x - 3, y - 3, w + 6, h + 6), 2, border_radius=4)

        player_name = getattr(player, "name", "YOU")[:8]
        px(surf, player_name, 11, self.PLAYER_COL, x + w // 2, bar_y + 2, center=True)


class OpponentPanel:
    PW = 300
    PH = 280
    PY = 50
    CHART_X_OFFSET = 90
    LANE_W = 44
    HIT_Y_FRAC = 0.80

    ENEMY_COLS = {
        "Mat": (220, 80, 80), "Fin and Jake": (80, 190, 230),
        "Dio": (190, 80, 220), "Jotaro": (80, 230, 200),
        "Dusty": (220, 170, 80), "Jazz": (90, 130, 220),
        "Bolt": (230, 230, 80), "Kira": (220, 80, 210),
        "Vex": (80, 210, 170), "MAESTRO": (240, 110, 60),
        "Scott": (220, 160, 60), "Gojo": (180, 180, 255),
        "Itadori": (220, 100, 80), "Vox": (100, 180, 240),
        "???": (180, 100, 220),
    }

    def __init__(self):
        self._bg_off = 0.0
        self._particles = []
        self._char_sprite: "CharacterSprite | None" = None
        self._char_sprite_name: str = ""
        self._opp_tints_cache: dict = {}
        self._draw_cache: dict = {}

    def _ensure_char_sprite(self, enemy_name: str) -> None:
        if self._char_sprite is None or self._char_sprite_name != enemy_name:
            self._char_sprite = CharacterSprite(enemy_name)
            self._char_sprite_name = enemy_name

    def notify_hit(self, lane: int) -> None:
        if self._char_sprite:
            self._char_sprite.play_pose(lane)

    def _update_char_sprite(self, enemy_name: str) -> None:
        self._ensure_char_sprite(enemy_name)
        if self._char_sprite:
            self._char_sprite.update(1.0 / FPS)

    def update(self):
        self._bg_off = (self._bg_off + 1.0) % 24

    def reset(self) -> None:
        self._draw_cache.clear()
        self._opp_tints_cache.clear()
        self._char_sprite = None
        self._char_sprite_name = ""

    def draw(self, surf, enemy, opponent, hide=False):
        px_ = BASE_W - self.PW - 6
        py_ = self.PY
        w = self.PW
        h = self.PH
        chart_x = px_ + self.CHART_X_OFFSET
        chart_w = w - self.CHART_X_OFFSET
        hit_y = py_ + int(h * self.HIT_Y_FRAC)

        if hide:
            return
        if opponent is None:
            return

        pygame.draw.rect(surf, (0, 0, 0), (px_ - 3, py_ - 3, w + 6, h + 6))
        pygame.draw.rect(surf, (12, 8, 22), (px_, py_, w, h))

        if opponent.combo > 0:
            px(surf, f"{opponent.combo}x", 12, (255, 230, 50),
               px_ + w // 2, py_ + 6, center=True)

        bar_y = py_ + h - 32
        col = self.ENEMY_COLS.get(enemy.name, (160, 120, 180))
        pygame.draw.rect(surf, (0, 0, 0), (px_, bar_y, w, 32))
        px(surf, enemy.name, 13, col,
           px_ + (self.CHART_X_OFFSET // 2), bar_y + 4, center=True)

        hp_bx, hp_by, hp_bw, hp_bh = px_ + 6, bar_y + 20, w - 12, 6
        pygame.draw.rect(surf, (30, 20, 40), (hp_bx, hp_by, hp_bw, hp_bh))
        opp_combo_ratio = min(1.0, opponent.combo / 50.0)
        if opp_combo_ratio > 0:
            pygame.draw.rect(surf, (180, 60, 220),
                             (hp_bx, hp_by, int(hp_bw * opp_combo_ratio), hp_bh))


        self._update_char_sprite(enemy.name)
        drawn = False
        if self._char_sprite is not None:
            img = self._char_sprite.current_surface
            if img is not None and img.get_width() > 0 and img.get_height() > 0:
                slot_w2 = self.PW - 8
                slot_h2 = self.PH - 10
                iw, ih = img.get_size()
                scale = min(slot_w2 / max(iw, 1), slot_h2 / max(ih, 1))
                nw = max(1, int(iw * scale))
                nh = max(1, int(ih * scale))

                from character import CHAR_ASSETS as _CA
                cfg = _CA.get(enemy.name, {})
                do_flip = not cfg.get("flip_x", False)
                cache_key = (id(img), nw, nh, do_flip)

                if cache_key not in self._draw_cache:
                    scaled = pygame.transform.scale(img, (nw, nh))
                    if do_flip:
                        scaled = pygame.transform.flip(scaled, True, False)
                    self._draw_cache[cache_key] = scaled
                    if len(self._draw_cache) > 6:
                        self._draw_cache.pop(next(iter(self._draw_cache)))
                img = self._draw_cache[cache_key]
                blit_x = px_ + (self.PW - nw) // 2
                blit_y = py_ + (self.PH - nh - 32) // 2

                clip_rect = pygame.Rect(px_, py_, w, h)
                old_clip = surf.get_clip()
                surf.set_clip(clip_rect)
                surf.blit(img, (blit_x, blit_y))
                surf.set_clip(old_clip)
            pygame.draw.rect(surf, (255, 255, 255), (px_ - 3, py_ - 3, self.PW + 6, self.PH - 28), 3)
            pygame.draw.rect(surf, (0, 0, 0), (px_ - 6, py_ - 6, self.PW + 12, self.PH - 22), 3)
            drawn = True

        if not drawn:

            pygame.draw.rect(surf, col,
                             (px_ + 5, py_ + 5, self.CHART_X_OFFSET - 10, h - 40), 2)
            px(surf, "?", 24, col, px_ + (self.CHART_X_OFFSET - 10) // 2 + 5,
               py_ + (h - 40) // 2, center=True)

        pygame.draw.rect(surf, col, (px_ - 3, py_ - 3, w + 6, h + 6), 2)


class NoteRenderer:
    _HEART_CACHE_MAX = 64
    _LANE_KEY_MAP = {
        0: "A", 1: "S", 2: "D", 3: "F",
        4: "G", 5: "H", 6: "J", 7: "K"
    }

    def __init__(self):
        self._glow_cache: dict = {}
        self._ghost_cache: dict = {}
        self._trail_pos: dict = {}
        self._heart_sprite_cache: dict = {}
        self._hold_tail_cache: dict = {}
        self._heart_label_cache: dict = {}
        self._baked_note: dict[int, pygame.Surface] = {}
        self._prebake_all_lanes()

        self._sprite_sheet: "pygame.Surface | None" = None
        _sprite_path = os.path.join(GAME_DIR, "heart_note.png")
        if os.path.isfile(_sprite_path):
            try:
                raw = pygame.image.load(_sprite_path).convert_alpha()
                self._sprite_sheet = raw
            except Exception:
                self._sprite_sheet = None

    def _prebake_all_lanes(self) -> None:
        from bp import MAX_LANES, NOTE_W, LANE_COLORS
        for lane in range(MAX_LANES):
            r, g, b = LANE_COLORS[lane % len(LANE_COLORS)]
            _size = NOTE_W + 8
            _bn = pygame.Surface((_size, _size), pygame.SRCALPHA).convert_alpha()
            draw_heart(_bn, _size // 2, _size // 2, NOTE_W, (r, g, b))
            _lbl = px_font(12).render(
                self._LANE_KEY_MAP.get(lane, str(lane + 1)), False, (255, 255, 255))
            _bn.blit(_lbl, (
                _size // 2 - _lbl.get_width() // 2,
                _size // 2 - _lbl.get_height() // 2))
            self._baked_note[lane] = _bn




    def _trim_heart_cache(self):
        if len(self._heart_label_cache) > self._HEART_CACHE_MAX:
            remove_count = len(self._heart_label_cache) // 4
            for _ in range(remove_count):
                if self._heart_label_cache:
                    self._heart_label_cache.pop(next(iter(self._heart_label_cache)))

    def _render_key_label(self, lane: int, color: tuple) -> pygame.Surface:
        cache_key = (lane, color)
        if cache_key in self._heart_label_cache:
            return self._heart_label_cache[cache_key]
        self._trim_heart_cache()
        label_surf = pygame.Surface((NOTE_W, NOTE_H), pygame.SRCALPHA).convert_alpha()
        key_label = self._LANE_KEY_MAP.get(lane, str(lane + 1))
        f = px_font(12)
        text_surf = f.render(key_label, False, (255, 255, 255))
        tx = (NOTE_W - text_surf.get_width()) // 2
        ty = (NOTE_H - text_surf.get_height()) // 2
        label_surf.blit(text_surf, (tx, ty))
        self._heart_label_cache[cache_key] = label_surf
        return label_surf

    def draw(self, surf, note, draw_w=BASE_W, music_pos_s: float = 0.0):
        if note.hit or note.missed:
            return
        ny = int(note.y)
        if ny > BASE_H + NOTE_H or ny < 0:
            return


        r, g, b = LANE_COLORS[note.lane % len(LANE_COLORS)]
        import bp as _bp_mod
        bw = draw_w // _bp_mod.LANES
        cx = note.lane * bw + bw // 2
        cy = ny + NOTE_H // 2


        if note.note_type == "hold" and note.hold_duration > 0:
            th = max(12, min(
                int(note.hold_duration * PIXELS_PER_SEC * note.speed), BASE_H))
            if note.hold_active:
                elapsed = getattr(note, '_hold_elapsed',
                                  music_pos_s - note._hold_start_s)
                ratio = min(1.0, max(0.0, elapsed / max(note.hold_duration, 0.01)))
                th = max(4, int(th * (1.0 - ratio)))
            tail_x = cx - (NOTE_W - 10) // 2
            tw = NOTE_W - 10
            tail_key = (r, g, b, tw, th)
            if tail_key not in self._hold_tail_cache:
                if len(self._hold_tail_cache) > 8:
                    for _ in range(8):
                        if self._hold_tail_cache:
                            self._hold_tail_cache.pop(next(iter(self._hold_tail_cache)))
                ts = pygame.Surface((tw, th), pygame.SRCALPHA).convert_alpha()
                pygame.draw.rect(ts, (r // 2, g // 2, b // 2), (0, 0, tw, th), border_radius=4)
                pygame.draw.rect(ts, (r, g, b), (0, 0, tw, th), 2, border_radius=4)
                pygame.draw.rect(ts, (r, g, b), (0, th - 6, tw, 6), border_radius=4)
                self._hold_tail_cache[tail_key] = ts
            surf.blit(self._hold_tail_cache[tail_key], (tail_x, ny + NOTE_H))

        bk = note.lane % MAX_LANES
        _bn = self._baked_note.get(bk)
        if _bn is None:
            return
        _size = _bn.get_width()
        surf.blit(_bn, (cx - _size // 2, ny - _size // 2))


        if note.note_type == "hold" and note.hold_active:
            pygame.draw.rect(surf, (255, 255, 255),
                             (int(cx - NOTE_W // 2), int(cy - NOTE_H // 2),
                              NOTE_W, NOTE_H), 2, border_radius=4)



class LaneButtons:
    def __init__(self):

        self._glow_cache: dict={}
        self._hold_glow_cache: dict={}


    def update(self, dt=1 / 60):
        s = dt * 60.0



    def draw(self, surf, lane_pressed, columns=None, draw_w=None):
        if draw_w is None:
            draw_w = BASE_W
        import bp as _bp_mod
        cols = columns or COLUMNS
        bw = draw_w // _bp_mod.LANES
        bh = 56
        by = HIT_LINE_Y - 28
        _lane_map = {c.lane: c for c in cols.values()}
        for i in range(_bp_mod.LANES):
            ci = _lane_map.get(i)
            x = i * bw
            r, g, b = (ci.color if ci else LANE_COLORS[i % len(LANE_COLORS)])
            pressed = (i < len(lane_pressed) and lane_pressed[i])
            cx2 = ci.x if ci else x + bw // 2
            cy2 = by + bh // 2
            br = 6
            pygame.draw.rect(surf, (28, 8, 14), (x + 2, by - 2, bw - 4, bh + 6), border_radius=br)
            if pressed:
                key = (bw, bh)
                if key not in self._glow_cache:
                    if len(self._glow_cache) > 16:
                        self._glow_cache.clear()
                    gs = pygame.Surface((bw, bh + 10), pygame.SRCALPHA)
                    pygame.draw.rect(gs, (255, 215, 0, 55), (0, 0, bw, bh + 10), border_radius=br + 2)
                    self._glow_cache[key] = gs
                surf.blit(self._glow_cache[key], (x, by - 5))
                pygame.draw.rect(surf, PUP_MAROON, (x + 3, by, bw - 6, bh), border_radius=br)
                pygame.draw.rect(surf, PUP_GOLD, (x + 3, by, bw - 6, bh), 2, border_radius=br)
                draw_heart(surf, cx2, by + (bh - 14) // 2 - 4, bh - 14, (r, g, b))
                px(surf, LANE_KEY_LABELS[i], 13, PUP_CREAM, cx2, by + bh - 14, center=True)
                if hasattr(self, '_level_ref') and self._level_ref:
                    for note in getattr(self._level_ref, 'notes', []):
                        if (note.lane == i and note.hold_active
                                and not note.hit and not note.missed):
                            pulse = 80 + int(50 * abs(
                                math.sin(pygame.time.get_ticks() * 0.006)))
                            hk = (bw, bh)
                            if hk not in self._hold_glow_cache:
                                self._hold_glow_cache[hk] = pygame.Surface(
                                    (bw - 4, bh + 20)).convert()
                            hgs = self._hold_glow_cache[hk]
                            hgs.fill(LANE_COLORS[i % len(LANE_COLORS)])
                            hgs.set_alpha(pulse)
                            surf.blit(hgs, (x + 2, by - 10))
                            break
            else:
                _uck = ("unpressed", bw, bh, i)
                if _uck not in self._glow_cache:
                    _us = pygame.Surface((bw - 6, bh), pygame.SRCALPHA)
                    pygame.draw.rect(_us, (28, 8, 14), (0, 0, bw - 6, bh), border_radius=br)
                    pygame.draw.rect(_us, PUP_MAROON_D, (0, 0, bw - 6, bh), 1, border_radius=br)
                    draw_heart(_us, (bw - 6) // 2, bh // 2 - 8, 28, (r, g, b))
                    _lbl2 = px_font(13).render(LANE_KEY_LABELS[i], False,
                                               (r // 2 + 60, g // 2 + 60, b // 2 + 60))
                    _us.blit(_lbl2, ((bw - 6) // 2 - _lbl2.get_width() // 2, bh - 14))
                    self._glow_cache[_uck] = _us
                surf.blit(self._glow_cache[_uck], (x + 3, by))

class DialogueBox:
    BOX_H=130; PAD=16
    SPEAKER_COLS={
        "You":(100,200,255),"Mat":(180,220,120),"Fin and Jake":(80,200,240),
        "Scott":(220,180,80),"Gojo":(200,200,255),"Itadori":(220,100,80),
        "Jotaro":(80,100,200),"Dio":(220,200,60),"Kira":(220,100,200),
        "Vox":(100,180,240),"???":(180,100,220),
    }
    def draw(self,surf,dialogue,player_col=(100,160,220),enemy_col=TEAL,enemy_name=""):
        bx,by,bw,bh=0,BASE_H-self.BOX_H,BASE_W,self.BOX_H
        line=dialogue.current_line; speaker=""; text=dialogue.revealed
        if ":" in line:
            speaker=line.split(":")[0].strip()
            full=line[len(speaker)+1:].lstrip()
            text=full[:max(0,len(dialogue.revealed)-len(speaker)-1)]
        spk_col=self.SPEAKER_COLS.get(speaker,TEAL)
        if not hasattr(DialogueBox, '_bg_cache'):
            _db = pygame.Surface((bw, bh), pygame.SRCALPHA)
            for y in range(bh):
                frac = y / max(bh - 1, 1)
                _db.fill((int(8 + 6 * frac), int(5 + 4 * frac), int(18 + 10 * frac), 235), (0, y, bw, 1))
            DialogueBox._bg_cache = _db
        surf.blit(DialogueBox._bg_cache, (bx, by))
        pygame.draw.line(surf,spk_col,(bx,by),(bx+bw,by),3)
        if speaker:
            if not hasattr(DialogueBox, '_bw2_cache'):
                DialogueBox._bw2_cache = {}
            if speaker not in DialogueBox._bw2_cache:
                DialogueBox._bw2_cache[speaker] = px_font(15).size(f"  {speaker}  ")[0] + 16
            bw2 = DialogueBox._bw2_cache[speaker]
            pygame.draw.rect(surf, (*spk_col, 220), (bx + self.PAD, by - 25, bw2, 28))
            pygame.draw.rect(surf, spk_col, (bx + self.PAD, by - 25, bw2, 28), 2, border_radius=4)
            px(surf,speaker,15,(10,8,20),bx+self.PAD+bw2//2,by-19,center=True)
        pw=72; px_p=bx+bw-pw-self.PAD; py_p=by+8; ph=bh-20
        pygame.draw.rect(surf, (*spk_col[:3], 18), (px_p, py_p, pw, ph))
        pygame.draw.rect(surf, (*spk_col, 180), (px_p, py_p, pw, ph), 1, border_radius=6)
        init=px_font(32).render(speaker[:1].upper() if speaker else "?",False,spk_col)
        surf.blit(init,(px_p+pw//2-init.get_width()//2,py_p+ph//2-init.get_height()//2))
        words=text.split(); lines_out=[]; cur=""
        for word in words:
            test=(cur+" "+word).strip()
            if len(test)>48:
                if cur: lines_out.append(cur)
                cur=word
            else: cur=test
        if cur: lines_out.append(cur)
        for li,ln in enumerate(lines_out[:3]):
            px(surf,ln,18,WHITE,self.PAD,by+22+li*28)
        if dialogue.fully_revealed and not dialogue.done:
            if (pygame.time.get_ticks()//350)%2==0:
                arr=px_font(22).render("▼",False,spk_col)
                surf.blit(arr,(px_p-arr.get_width()-4,by+bh-28))
        hint=px_font(11).render("Z / ENTER  to continue",False,(70,58,95))
        surf.blit(hint,(bw//2-hint.get_width()//2,by+bh-15))


class LevelView:
    def __init__(self):
        self._feedback=HitFeedback()
        self._buttons = LaneButtons()
        self._buttons._level_ref = None
        self._note_r=NoteRenderer()
        self._opp=OpponentPanel()
        self._plr=PlayerPanel()
        self._bg_off=0.0
        self._shake_frames = self._shake_mag = self._sx = self._sy = 0
        self._shake_surf: "pygame.Surface | None" = None
        self._last_combo=0; self._combo_pop=0.0
        self._prev_health=50.0; self._dt=1/FPS
        self._grad_surf=None; self._grad_bg=(-1,-1,-1); self._grad_lanes=-1
        self._lane_tint_cache: dict={}





        self._key_bar=pygame.Surface((BASE_W,4),pygame.SRCALPHA)
        self._key_bar.fill((255,215,0,30))
        self._lane_glow_surf: "pygame.Surface | None" = None
        self._tick_strip: "pygame.Surface | None" = None
        self._lane_glow_surf: "pygame.Surface | None" = None
        self._score_panel_surf = pygame.Surface((180, 74), pygame.SRCALPHA).convert_alpha()
        self._score_cache_key = None



        self._last_state = None
        self._beat_bump = False
        self._note_draw_limit = 128
        self._visible_notes_cache: list = []
        self._cache_tick = 0
        self._last_note_count = 0

    def sync_events(self,state:LevelState)->None:
        self._last_state = state
        missed = False
        for ev in state.feedback_events:
            lane = ev["lane"];
            import bp as _bp_mod
            bw = BASE_W // _bp_mod.LANES;
            cx = lane * bw + bw // 2
            self._feedback.add(ev["text"], ev["color"], cx, HIT_LINE_Y - 55, lane=lane)

            if ev["text"] == "MISS":
                missed = True
                e_anim = getattr(state.enemy, "_animator", None)
                p_anim = getattr(state.player, "_animator", None)
                if e_anim: e_anim.play("idle")
                if p_anim: p_anim.play("miss")
            elif  ev["text"] in ("SICK!", "GOOD"):
                    self._plr.notify_hit(lane)
                    self._opp.notify_hit(lane)
        if missed and state.health_bar.value < 20:
            self._shake_frames = 4
            self._shake_mag = 3
            self._prev_health = state.health_bar.value
        if state.player.combo > self._last_combo and state.player.combo > 1:
            self._combo_pop = 1.0
        self._last_combo = state.player.combo


    def update(self, dt: float = 1 / 60) -> None:
        self._dt     = dt
        if len(_TC) > _TC_MAX:
            for _ in range(16):
                if _TC:
                    _TC.popitem(last=False)
        self._bg_off = (self._bg_off + 72 * dt) % 32.0
        self._beat_bump = (
            self._last_state is not None
            and getattr(getattr(self._last_state, "sync", None), "bump", False)
        )
        self._feedback.update(dt)
        self._buttons.update(dt)
        self._opp.update()
        self._plr.update()
        if self._shake_frames > 0:
            self._shake_frames -= 1
            mag = int(self._shake_mag * (self._shake_frames / 10))
            self._sx = random.randint(-mag, mag) if mag else 0
            self._sy = random.randint(-mag, mag) if mag else 0
        else:
            self._sx = self._sy = 0
        if self._combo_pop > 0:
            self._combo_pop = max(0.0, self._combo_pop - 0.18 * dt * 60)

    def draw(self, surf, state: LevelState) -> None:
        bpm    = getattr(state.song, "bpm", 120) if state.song else 120
        bg_raw = getattr(state, "bg_color", None)
        bg     = (tuple(int(v) for v in bg_raw[:3])
                  if isinstance(bg_raw, (list, tuple)) and len(bg_raw) >= 3
                  else (0, 0, 0))
        target = surf
        if self._sx or self._sy:
            if not hasattr(self, "_shake_surf"):
                self._shake_surf = pygame.Surface((BASE_W, BASE_H))
            target = self._shake_surf
        self._draw_bg(target, bg)


        _music_pos_s = pygame.mixer.music.get_pos() / 1000.0

        self._cache_tick += 1
        note_count = len(state.notes)
        if self._cache_tick >= 2 or note_count != self._last_note_count:
            self._cache_tick = 0
            self._last_note_count = note_count
            _lo = -NOTE_H * 2
            _hi = BASE_H + NOTE_H
            _visible = []
            _notes = state.notes
            _lim = self._note_draw_limit
            for n in _notes:
                if n.hit or n.missed:
                    continue
                _ny = n.y
                if _ny > _hi:
                    continue
                if _ny < _lo:
                    continue
                _visible.append(n)
                if len(_visible) >= _lim:
                    break
            self._visible_notes_cache = _visible

        _draw_note = self._note_r.draw
        _music = _music_pos_s
        _bw = BASE_W
        for note in self._visible_notes_cache:
            _draw_note(target, note, _bw, _music)

        self._buttons._level_ref = state
        self._buttons.draw(target, state.lane_pressed,
                           columns=state.columns, draw_w=BASE_W)
        self._feedback.draw(target)
        self._plr.draw(target, state.player, dt=self._dt)
        self._opp.draw(target, state.enemy, state.opponent,
                       hide=state.training_mode or state.custom_mode)
        self._draw_hud(target, state, bpm)

        if not state.countdown_done:
            n = state.get_countdown_number()
            if n > 0:
                cs = px_font(96).render(str(n), False, (255, 220, 50))
                cs.set_alpha(200)
                target.blit(cs, (BASE_W // 2 - cs.get_width() // 2,
                                 BASE_H // 2 - cs.get_height() // 2))
        elif state.grace_active:
            gr = px_font(28).render("GET READY", False, (255, 230, 80))
            gr.set_alpha(min(255, int(state.grace_timer * 80)))
            target.blit(gr, (BASE_W // 2 - gr.get_width() // 2, BASE_H // 2 - 60))

        if state.taunt_alpha > 0:
            ts = px_font(17).render(state.taunt_text, False, (255, 175, 90))
            ts.set_alpha(state.taunt_alpha)
            target.blit(ts, (BASE_W // 2 - ts.get_width() // 2,
                             BASE_H - OpponentPanel.PH - 50))






        if self._sx or self._sy:
            surf.fill((0, 0, 0))
            surf.blit(target, (self._sx, self._sy))

    def _draw_hud(self, surf, state, bpm) -> None:
        bump=state.sync.bump
        self._draw_score_panel(surf,state.player)
        self._draw_health_bar(surf,state,bump)
        self._draw_combo(surf,state.player,bump)
        self._draw_song_progress(surf,state)

    def _draw_bg(self, surf, bg_color) -> None:
        r, g, b = bg_color
        key = (r, g, b)
        import bp as _bp_mod
        _active_lanes = _bp_mod.LANES
        if key != self._grad_bg or self._grad_surf is None or getattr(self, '_grad_lanes', -1) != _active_lanes:
            self._grad_lanes = _active_lanes
            self._grad_bg = key
            try:
                gs = pygame.Surface((BASE_W, BASE_H)).convert()
                for y in range(BASE_H):
                    frac = y / BASE_H
                    gs.fill((max(0, min(255, int(r + 10 * frac))),
                             max(0, min(255, int(g + 8  * frac))),
                             max(0, min(255, int(b + 20 * frac)))),
                            (0, y, BASE_W, 1))
                bw = BASE_W // max(_active_lanes, 1)
                for i in range(_active_lanes):
                    pygame.draw.line(gs, (30, 20, 40),
                                     (i * bw, 0), (i * bw, BASE_H), 1)
                self._grad_surf = gs.convert()
            except Exception:
                self._grad_surf = None
                self._grad_bg = (-1, -1, -1)
                return
        if self._grad_surf is None:
            surf.fill((r, g, b))
            return
        surf.blit(self._grad_surf, (0, 0))


        pygame.draw.line(surf, (160, 160, 160),
                         (0, HIT_LINE_Y), (BASE_W, HIT_LINE_Y), 2)
        pygame.draw.line(surf, (80, 80, 80),
                         (0, HIT_LINE_Y + 2), (BASE_W, HIT_LINE_Y + 2), 1)

    def _draw_score_panel(self, surf, player) -> None:
        cache_key = (player.score, player.perfect_count,
                     player.good_count, player.miss_count,
                     round(player.accuracy, 3))
        if self._score_cache_key != cache_key:
            self._score_cache_key = cache_key
            sc = self._score_panel_surf
            sc.fill((18, 6, 10))
            pygame.draw.rect(sc, PUP_GOLD, (0, 0, 180, 74), 1, border_radius=6)
            pygame.draw.rect(sc, PUP_MAROON, (0, 0, 4, 74))

            def _px_on(t, sz, col, x, y):
                sc.blit(px_font(sz).render(t, False, col), (x, y))


            _px_on("SCORE", 10, PUP_GOLD, 10, 3)
            _px_on(f"{player.score:,}", 22, PUP_CREAM, 10, 14)


            acc_w = 160
            acc_fill = int(acc_w * player.accuracy)
            pygame.draw.rect(sc, (30, 20, 40), (10, 38, acc_w, 6), border_radius=3)
            if acc_fill > 0:
                acc_col = (
                    int(255 * (1 - player.accuracy)),
                    int(220 * player.accuracy),
                    80
                )
                pygame.draw.rect(sc, acc_col, (10, 38, acc_fill, 6), border_radius=3)
            _px_on(f"ACC {player.accuracy * 100:.1f}%", 11, (220, 200, 160), 10, 46)


            for i, (lbl, val, col) in enumerate([
                ("✦", str(player.perfect_count), PUP_GOLD),
                ("●", str(player.good_count), (200, 220, 180)),
                ("✕", str(player.miss_count), PUP_MAROON_L)
            ]):
                _px_on(f"{lbl}{val}", 11, col, 10 + i * 56, 60)

        surf.blit(self._score_panel_surf, (4, BASE_H - 82))

    def _draw_health_bar(self,surf,state,bump)->None:
        BX, BY, BW, BH = BASE_W // 2 - 180, BASE_H - 38, 360, 14
        by=BY+(-2 if bump else 0)
        hbar=state.health_bar

        pygame.draw.rect(surf,(8,3,5),(BX-3,by-3,BW+6,BH+6),border_radius=10)
        pygame.draw.rect(surf,(40,10,16),(BX,by,BW,BH),border_radius=8)
        if state.training_mode:
            pygame.draw.rect(surf,(40,200,80),(BX,by,BW,BH),border_radius=8)
        else:
            pr=max(0.0,min(1.0,hbar.player_ratio))
            pw_=int(BW*pr); ew_=int(BW*(1-pr))
            if ew_>0: pygame.draw.rect(surf,PUP_MAROON_D,(BX+BW-ew_,by,ew_,BH),border_radius=8)
            if pw_>0:
                pygame.draw.rect(surf,PUP_MAROON,(BX,by,pw_,BH),border_radius=8)


            mid=BX+BW//2
            pygame.draw.rect(surf,PUP_GOLD,(mid-2,by-3,4,BH+6))
            boundary=BX+pw_
            pygame.draw.circle(surf,PUP_CREAM,(boundary,by+BH//2),5)
            pygame.draw.circle(surf,PUP_GOLD,(boundary,by+BH//2),5,2)
        bc=PUP_GOLD if bump else PUP_GOLD_D
        pygame.draw.rect(surf,bc,(BX-3,by-3,BW+6,BH+6),2,border_radius=10)

        if state.story_level is not None:
            px(surf, f"LV {state.story_level + 1}/{len(STORY_LEVELS)}", 11,
               PUP_GOLD, BX + BW // 2, BY - 12, center=True)



    def _draw_combo(self, surf, player, bump) -> None:
        if player.combo > 1:
            pop = 1.0 + self._combo_pop * 0.45
            rsz = max(13, int(min(34, 16 + player.combo // 4) * pop))
            ccol = PUP_GOLD if self._combo_pop > 0.5 else PUP_GOLD_D
            _combo_text = f"{player.combo}x COMBO"
            _combo_key = (_combo_text, rsz, ccol)
            if not hasattr(self, "_combo_render_cache"):
                self._combo_render_cache = {}
            if _combo_key not in self._combo_render_cache:
                if len(self._combo_render_cache) > 32:
                    self._combo_render_cache.clear()
                self._combo_render_cache[_combo_key] = (
                    px_font(rsz).render(_combo_text, False, ccol),
                    px_font(rsz).render(_combo_text, False, PUP_MAROON_D),
                )
            cs, sh = self._combo_render_cache[_combo_key]
            combo_cx = BASE_W // 2
            surf.blit(sh, (combo_cx - cs.get_width() // 2 + 2, BASE_H - 110))
            surf.blit(cs, (combo_cx - cs.get_width() // 2, BASE_H - 112))

    def _draw_song_progress(self, surf, state) -> None:
        if state.song_duration_s <= 0:
            return
        ms = pygame.mixer.music.get_pos()
        pos_s = ms / 1000.0 if ms >= 0 else 0.0


        if state.training_mode and state.song_duration_s > 0:
            pos_s = pos_s % state.song_duration_s

        prog      = min(1.0, pos_s / state.song_duration_s)
        remaining = max(0.0, state.song_duration_s - pos_s)

        pb_y = 0
        pb_h = 8
        pygame.draw.rect(surf, (18, 6, 10), (0, pb_y, BASE_W, pb_h))

        if   prog < 0.75: bc = PUP_MAROON
        elif prog < 0.9:
            t_ = (prog - 0.75) / 0.15
            bc = (int(160 + 95 * t_), int(215 * t_), int(28 * (1 - t_)))
        else: bc = PUP_GOLD

        fw2 = int(BASE_W * prog)
        if fw2:
            pygame.draw.rect(surf, bc, (0, pb_y, fw2, pb_h))
        pygame.draw.circle(surf, PUP_GOLD, (fw2, pb_y + pb_h // 2), 4)
        pygame.draw.line(surf, PUP_GOLD, (0, pb_y), (BASE_W, pb_y), 1)

        m, s2 = int(remaining) // 60, int(remaining) % 60


        if state.training_mode:
            px(surf, f"↺  {m}:{s2:02d}", 11, PUP_GOLD, BASE_W - 52, pb_y - 1)
        else:
            px(surf, f"{m}:{s2:02d}", 11, PUP_GOLD, BASE_W - 42, pb_y - 1)






class DialogueScreen:
    ENEMY_COLS={
        "Mat":(180,220,120),"Fin and Jake":(80,200,240),"Scott":(220,180,80),
        "Gojo":(200,200,255),"Itadori":(220,100,80),"Jotaro":(80,100,200),
        "Dio":(220,200,60),"Kira":(220,100,200),"Vox":(100,180,240),"???":(180,100,220),
    }
    def __init__(self,level_data,lines,enemy,sound,bg_color=(20,10,20)):
        self._lv=level_data; self._dlg=DialogueState(lines)
        self._enemy=enemy; self._sound=sound
        self._bg=tuple(int(v)for v in bg_color[:3])
        self._box=DialogueBox(); self._tick=0
        self._enemy_col=self.ENEMY_COLS.get(enemy.name,(160,120,180))
        self._dlg_bg=None; self._dlg_bg_col=(-1,-1,-1)
        self._anim_t=0.0; self._anim_frame=0
        _pcfg=CHAR_ASSETS.get("player",{}); _ecfg=CHAR_ASSETS.get(enemy.name,{})
        self._pl_idle, self._pl_pose = load_character_from_config(_pcfg, 160)
        self._en_idle, self._en_pose = load_character_from_config(_ecfg, 160)
        if not self._pl_idle:
            _psp = SpritesheetPlayer("player", 160)
            self._pl_idle = _psp.idle_frames or []
            self._pl_pose = _psp.pose_frames or []

        CH_W = CH_H = 240

        def _prepare(idle, pose, flip):
            """Scale and align a character's frames so the head stays put.

            The sprite frames are tight crops, so their widths differ by a few
            pixels (more when a prop such as a hand or book is in shot).
            Scaling and centering every frame on its own outline made the body
            slide left and right with each animation frame. Instead: one scale
            for the whole character, and every frame is placed on a canvas of
            the same size with the head (top half of the sprite) at the same x.
            Fully transparent frames are dropped so the character can't blink
            out of view.
            """
            def _opaque(frames):
                return [f for f in frames if pygame.mask.from_surface(f).count() > 0]
            idle, pose = _opaque(idle), _opaque(pose)
            every = idle + pose
            if not every:
                return [], []
            sc = min(min(CH_W / max(f.get_width(), 1), CH_H / max(f.get_height(), 1))
                     for f in every)

            def _scaled(frames):
                out = []
                for f in frames:
                    w = max(1, int(f.get_width() * sc)); h = max(1, int(f.get_height() * sc))
                    out.append(pygame.transform.smoothscale(f, (w, h)))
                return out

            def _head_x(sp):
                """x of the head: centroid of the opaque pixels in the top half."""
                top = sp.subsurface((0, 0, sp.get_width(), max(1, sp.get_height() // 2)))
                m = pygame.mask.from_surface(top)
                return m.centroid()[0] if m.count() else sp.get_width() // 2

            idle_s, pose_s = _scaled(idle), _scaled(pose)
            anchors = {id(sp): _head_x(sp) for sp in idle_s + pose_s}
            half = max(max(anchors[id(sp)], sp.get_width() - anchors[id(sp)])
                       for sp in idle_s + pose_s)
            cw = max(CH_W, int(half) * 2 + 2)

            def _canvas(frames):
                out = []
                for sp in frames:
                    c = pygame.Surface((cw, CH_H), pygame.SRCALPHA)
                    c.blit(sp, (cw // 2 - int(anchors[id(sp)]), CH_H - sp.get_height()))
                    if flip: c = pygame.transform.flip(c, True, False)
                    out.append(c)
                return out

            return _canvas(idle_s), _canvas(pose_s)

        self._pl_idle, self._pl_pose = _prepare(self._pl_idle, self._pl_pose, False)
        self._en_idle, self._en_pose = _prepare(self._en_idle, self._en_pose, True)
    @property
    def done(self): return self._dlg.done

    def handle_key(self,key):
        if key in (pygame.K_RETURN,pygame.K_SPACE,pygame.K_z):
            self._dlg.advance()
            if not self._dlg.done: self._sound.play("blip")

    def update(self,dt):
        self._tick+=1; self._dlg.update(dt); self._anim_t+=dt
        if self._anim_t>=0.25: self._anim_t-=0.25; self._anim_frame+=1

    def draw(self,surf):
        r0,g0,b0=self._bg
        if self._dlg_bg is None or self._dlg_bg_col!=self._bg:
            self._dlg_bg_col=self._bg
            self._dlg_bg=pygame.Surface((BASE_W,BASE_H-DialogueBox.BOX_H))
            for y in range(BASE_H-DialogueBox.BOX_H):
                frac=y/max(1,BASE_H-DialogueBox.BOX_H-1)
                pygame.draw.line(self._dlg_bg,
                    (max(0,min(255,int(r0*(1-frac*0.5)))),
                     max(0,min(255,int(g0*(1-frac*0.5)+5*frac))),
                     max(0,min(255,int(b0*(1-frac*0.5)+20*frac)))),(0,y),(BASE_W,y))
        surf.blit(self._dlg_bg,(0,0))
        CH_W=CH_H=240; CH_Y=BASE_H-DialogueBox.BOX_H-CH_H-10
        line=self._dlg.current_line; speaker=line.split(":")[0].strip() if ":" in line else ""
        pl_speak = (speaker == "You");
        en_speak = (speaker != "You" and speaker != "")

        def _blit(frames, cx, cy, mw, mh, flip, dim):
            if frames:
                sp = frames[self._anim_frame % len(frames)]
                sw2, sh2 = sp.get_width(), sp.get_height()
                if dim < 255: sp.set_alpha(dim)
                surf.blit(sp, (cx - sw2 // 2, cy - sh2))
                if dim < 255: sp.set_alpha(255)
            else:
                pygame.draw.rect(surf, (40, 30, 60), (cx - mw // 2, cy - mh, mw, mh), border_radius=12)

        ch_bot = CH_Y + CH_H
        _blit(self._pl_pose if pl_speak and self._pl_pose else self._pl_idle,
              30 + CH_W // 2, ch_bot, CH_W, CH_H, False, 80 if en_speak else 255)
        _blit(self._en_pose if en_speak and self._en_pose else self._en_idle,
              BASE_W - CH_W // 2 - 30, ch_bot, CH_W, CH_H, True, 80 if pl_speak else 255)
        if self._tick<60:
            vs=px_font(int(52*min(1.0,self._tick/30))).render("VS",False,(255,60,60))
            vs.set_alpha(int(255*min(1.0,self._tick/30)))
            surf.blit(vs,(BASE_W//2-vs.get_width()//2,BASE_H//2-120))
        lns=px_font(22).render(self._lv["name"].upper(),False,WHITE)
        lns.set_alpha(min(255,self._tick*6)); surf.blit(lns,(BASE_W//2-lns.get_width()//2,18))
        self._box.draw(surf,self._dlg,enemy_name=self._enemy.name)


class ResultView(BaseView):
    GRADE_COLS={
        "S":(255,215,0),"A":TEAL,"B":(80,200,255),
        "C":(255,220,50),"D":(255,140,50),"F":(200,60,60)}
    RANK_MSG={
        "S":"Summa Cum Laude ng BeatStrike!","A":"Dean's Lister ka na, Iskolar!",
        "B":"Magaling! Patuloy lang.","C":"Kaya pa natin ito, Iskolar.",
        "D":"Huwag susuko — subukan ulit.","F":"Aralin pa natin ito, Iskolar."}

    def __init__(self,player,sound=None,difficulty="Medium",alive=True,
                 story_mode=False,story_level=0,next_unlocked=False):
        super().__init__(sound or SoundManager.__new__(SoundManager))
        self._player=player; self._rank=player.grade(); self._score=player.score
        self._acc=player.accuracy; self._difficulty=difficulty; self._alive=alive
        self._story_mode=story_mode; self._story_level=story_level
        self._next_unlocked = next_unlocked
        self._pl_sprite = CharacterSprite("player")

    def handle_keydown(self, key, uc=""):
        if key == pygame.K_RETURN: return "back"
        if key == pygame.K_r:      return "retry"
        if key == pygame.K_n:      return "next"
        return None

    def _on_update(self, dt):
        self._tick += 1

    def draw(self, surf):
        if not hasattr(self, "_result_cache"):
            self._result_cache = {}
        bg = _BG.get("result")
        if bg:
            surf.blit(bg, (0, 0))
            if "ov" not in self._result_cache:
                _ov = pygame.Surface((BASE_W, BASE_H), pygame.SRCALPHA)
                _ov.fill((18, 6, 10, 190))
                self._result_cache["ov"] = _ov
            surf.blit(self._result_cache["ov"], (0, 0))
        else:
            surf.fill(PUP_DARK)

        if "banner" not in self._result_cache:
            _banner = pygame.Surface((BASE_W, 92), pygame.SRCALPHA)
            _banner.fill((*(PUP_MAROON if self._alive else PUP_MAROON_D), 245))
            self._result_cache["banner"] = _banner
        banner = self._result_cache["banner"]
        surf.blit(banner, (0, 0))
        pygame.draw.line(surf, PUP_GOLD, (0, 92), (BASE_W, 92), 3)
        pygame.draw.rect(surf, PUP_GOLD, (0, 0, 6, 92))
        px(surf, "VICTORY!" if self._alive else "GAME OVER", 48,
           PUP_GOLD if self._alive else PUP_CREAM, BASE_W // 2, 18, center=True)
        msg = self.RANK_MSG.get(self._rank, "Well played!")
        if not self._alive:
            msg = "Huwag susuko, Iskolar! Subukan ulit."
        px(surf, msg[:60], 14, PUP_CREAM, BASE_W // 2, 64, center=True)

        gc = self.GRADE_COLS.get(self._rank, WHITE)
        cx, cy, cr = BASE_W // 2, 160, 52
        if "glows" not in self._result_cache:
            _glows = []
            for gr, ga in ((cr + 18, 18), (cr + 9, 32), (cr, 55)):
                gs = pygame.Surface((gr * 2 + 4, gr * 2 + 4), pygame.SRCALPHA)
                pygame.draw.circle(gs, (*gc, ga), (gr + 2, gr + 2), gr)
                _glows.append((gs, gr))
            self._result_cache["glows"] = _glows
        for gs, gr in self._result_cache["glows"]:
            surf.blit(gs, (cx - gr - 2, cy - gr - 2))
        pygame.draw.circle(surf, PUP_PANEL, (cx, cy), cr)
        pygame.draw.circle(surf, PUP_MAROON, (cx, cy), cr, 4)
        pygame.draw.circle(surf, PUP_GOLD, (cx, cy), cr - 4, 2)
        px(surf, self._rank, 80, gc, cx, cy - 42, center=True)

        pw, ph = 560, 248
        px_p = max(10, BASE_W // 2 - pw // 2)
        py_p = 224
        if "pan" not in self._result_cache:
            _pan = pygame.Surface((pw, ph), pygame.SRCALPHA)
            _pan.fill((28, 8, 14, 235))
            self._result_cache["pan"] = _pan
        surf.blit(self._result_cache["pan"], (px_p, py_p))
        pygame.draw.rect(surf, PUP_GOLD, (px_p, py_p, pw, ph), 2, border_radius=10)
        pygame.draw.rect(surf, PUP_MAROON, (px_p, py_p, pw, 28), border_radius=10)
        px(surf, "PERFORMANCE SUMMARY", 13, PUP_GOLD, px_p + pw // 2, py_p + 7, center=True)

        stats = [
            ("SCORE", f"{self._score:,}", PUP_GOLD),
            ("ACCURACY", f"{self._acc * 100:.1f}%", PUP_CREAM),
            ("MAX COMBO", f"{self._player.max_combo}x", PUP_GOLD_D),
            ("PERFECT ✦", str(self._player.perfect_count), PUP_GOLD),
            ("GOOD   ●", str(self._player.good_count), (180, 220, 180)),
            ("MISS   ✕", str(self._player.miss_count), PUP_MAROON_L),
            ("DIFFICULTY", self._difficulty, PUP_CREAM),
        ]
        for i, (lbl, val, vc) in enumerate(stats):
            ry = py_p + 36 + i * 30
            a = max(0, min(255, (self._tick - i * 4) * 14))
            if a == 0:
                continue

            if i % 2 == 0:
                pygame.draw.rect(surf, (40, 20, 30), (px_p + 2, ry - 2, pw - 4, 26))
            ls = px_font(12).render(lbl, False, (200, 160, 160))
            vs = px_font(16).render(val, False, vc)
            ls.set_alpha(a)
            vs.set_alpha(a)
            surf.blit(ls, (px_p + 18, ry))
            surf.blit(vs, (px_p + pw - 130, ry))

            pygame.draw.line(surf, (60, 30, 50),
                             (px_p + 10, ry + 24), (px_p + pw - 10, ry + 24), 1)


        self._pl_sprite.update(1.0 / FPS)
        SW, SH = 150, 210
        pl_surf = self._pl_sprite.current_surface
        if pl_surf:
            scale = min(SW / max(pl_surf.get_width(), 1), SH / max(pl_surf.get_height(), 1))
            scaled = pygame.transform.scale(
                pl_surf, (max(1, int(pl_surf.get_width() * scale)),
                          max(1, int(pl_surf.get_height() * scale))))
            blit_x = max(10, px_p - 160)
            surf.blit(scaled, (blit_x, py_p + (248 - scaled.get_height()) // 2))


        if self._next_unlocked and self._tick > 40:
            ul = px_font(15).render("★  NEXT STAGE UNLOCKED!", False, PUP_GOLD)
            ul.set_alpha(int(200 + 55 * math.sin(self._tick * 0.1)))
            surf.blit(ul, (BASE_W // 2 - ul.get_width() // 2, py_p + ph + 14))

        if "foot" not in self._result_cache:
            _foot = pygame.Surface((BASE_W, 44), pygame.SRCALPHA)
            _foot.fill((18, 6, 10, 235))
            self._result_cache["foot"] = _foot
        surf.blit(self._result_cache["foot"], (0, BASE_H - 44))
        pygame.draw.line(surf, PUP_GOLD, (0, BASE_H - 44), (BASE_W, BASE_H - 44), 2)
        if self._tick % 60 < 42:
            parts = ["ENTER  menu"]
            if self._story_mode and self._alive:
                parts.append("N  next stage")
            parts.append("R  retry")
            px(surf, "    ".join(parts), 13, PUP_CREAM, BASE_W // 2, BASE_H - 26, center=True)

def draw_picker_overlay(surf, title, files, pick_idx, pick_scroll, preview_path, status="", status_t=0):
    global _picker_ov
    if _picker_ov is None:
        _picker_ov = pygame.Surface((BASE_W, BASE_H), pygame.SRCALPHA)
        _picker_ov.fill((0, 0, 0, 180))
    surf.blit(_picker_ov, (0, 0))
    pw, ph = 600, 380
    ppx = (BASE_W - pw) // 2
    ppy = (BASE_H - ph) // 2
    pygame.draw.rect(surf, (18, 12, 28), (ppx, ppy, pw, ph))
    pygame.draw.rect(surf, (200, 140, 30), (ppx - 4, ppy - 4, pw + 8, ph + 8), 4)
    px(surf, title, 16, (200, 140, 30), BASE_W // 2, ppy + 8, center=True)
    if not files:
        px(surf, "No songs yet. Press U to add one from your device." if IS_WEB
           else "No audio files found.", 16, (160, 100, 50), BASE_W // 2, ppy + ph // 2, center=True)
    else:
        vis = 14
        ry0 = ppy + 36
        for vi in range(vis):
            fi = pick_scroll + vi
            if fi >= len(files): break
            path = files[fi]
            name = os.path.basename(path)
            is_sel = (fi == pick_idx)
            ry = ry0 + vi * 24
            if is_sel:
                pygame.draw.rect(surf, (50, 32, 76), (ppx + 8, ry - 1, pw - 16, 22))
                pygame.draw.rect(surf, (200, 140, 30), (ppx + 8, ry - 1, pw - 16, 22), 2)
            icon = "► " if path == preview_path else "  "
            px(surf, icon + name[:62], 13, WHITE if is_sel else (160, 140, 120), ppx + 16, ry + 3)
    if status and status_t > 0:
        ss = px_font(13).render(status, False, (255, 200, 80))
        ss.set_alpha(min(255, status_t * 6))
        surf.blit(ss, (BASE_W // 2 - ss.get_width() // 2, ppy + ph - 38))
    px(surf, ("U=add song from device  " if IS_WEB else "") + "UP/DOWN  ENTER=assign  P=preview  X=clear  ESC=cancel", 13, (100, 80, 50),
       BASE_W // 2, ppy + ph - 20, center=True)

def draw_load_picker_overlay(surf, title, charts, load_idx, load_scroll, status="", status_t=0):
    global _picker_ov
    if _picker_ov is None:
        _picker_ov = pygame.Surface((BASE_W, BASE_H), pygame.SRCALPHA)
        _picker_ov.fill((0, 0, 0, 180))
    surf.blit(_picker_ov, (0, 0))
    pw, ph = 600, 380
    ppx = (BASE_W - pw) // 2
    ppy = (BASE_H - ph) // 2
    pygame.draw.rect(surf, (18, 12, 28), (ppx, ppy, pw, ph))
    pygame.draw.rect(surf, (80, 220, 200), (ppx - 4, ppy - 4, pw + 8, ph + 8), 4)
    px(surf, title, 16, (80, 220, 200), BASE_W // 2, ppy + 8, center=True)
    if not charts:
        px(surf, "No charts found.", 16, (160, 100, 50), BASE_W // 2, ppy + ph // 2, center=True)
    else:
        vis = 14
        ry0 = ppy + 36
        for vi in range(vis):
            fi = load_scroll + vi
            if fi >= len(charts):
                break
            name = os.path.basename(charts[fi])
            is_sel = (fi == load_idx)
            ry = ry0 + vi * 24
            if is_sel:
                pygame.draw.rect(surf, (50, 32, 76), (ppx + 8, ry - 1, pw - 16, 22))
                pygame.draw.rect(surf, (80, 220, 200), (ppx + 8, ry - 1, pw - 16, 22), 2)
            px(surf, name[:62], 13, WHITE if is_sel else (160, 140, 120), ppx + 16, ry + 3)
    if status and status_t > 0:
        ss = px_font(13).render(status, False, (255, 200, 80))
        ss.set_alpha(min(255, status_t * 6))
        surf.blit(ss, (BASE_W // 2 - ss.get_width() // 2, ppy + ph - 38))
    px(surf, "UP/DOWN  ENTER=load  ESC=cancel", 13, (100, 80, 50), BASE_W // 2, ppy + ph - 20, center=True)


class MenuView(BaseView):
    OPTIONS=["STORY","TRAINING","CHARTS","CREATE","PROFILE","MUSIC","SETTINGS","CREDITS"]
    DIFF_LIST=["Easy","Medium","Hard"]
    def __init__(self,sound):
        super().__init__(sound)
        self.selected_option="STORY"; self.selected_diff="Medium"
        rng=random.Random(42)
        self._stars=[(rng.randint(20,BASE_W-20),rng.randint(10,BASE_H-60),
                      rng.uniform(0.03,0.12),rng.uniform(0,6.28),
                      rng.choice([1,1,1,2,2])) for _ in range(55)]
        self._bg_surf = None
        self._static_bg = None

    def handle_keydown(self,key,uc=""):
        opts=self.OPTIONS; idx=opts.index(self.selected_option)
        if key in (pygame.K_UP,pygame.K_w):
            self.selected_option=opts[(idx-1)%len(opts)]; self._sound.play("blip")
        elif key in (pygame.K_DOWN,pygame.K_s):
            self.selected_option=opts[(idx+1)%len(opts)]; self._sound.play("blip")
        elif key==pygame.K_LEFT and self.selected_option=="TRAINING":
            di=self.DIFF_LIST.index(self.selected_diff)
            self.selected_diff=self.DIFF_LIST[(di-1)%3]; self._sound.play("blip")
        elif key==pygame.K_RIGHT and self.selected_option=="TRAINING":
            di=self.DIFF_LIST.index(self.selected_diff)
            self.selected_diff=self.DIFF_LIST[(di+1)%3]; self._sound.play("blip")
        elif key==pygame.K_RETURN: return self.selected_option
        return None

    def handle_click(self,pos):
        mx,my=pos; bx,bw,bh,bg2,fy=8,240,46,8,165
        for i,opt in enumerate(self.OPTIONS):
            by2=fy+i*(bh+bg2)
            if bx<=mx<=bx+bw and by2<=my<=by2+bh:
                if self.selected_option==opt: return opt
                self.selected_option=opt; self._sound.play("blip"); return None
        if self.selected_option=="TRAINING":
            ti=self.OPTIONS.index("TRAINING"); dy=fy+ti*(bh+bg2)+bh+6
            for di,diff in enumerate(self.DIFF_LIST):
                rx2=bx+4+di*76
                if rx2<=mx<=rx2+72 and dy<=my<=dy+24:
                    if self.selected_diff == diff: return "TRAINING"
                    self.selected_diff = diff;
                    self._sound.play("blip");
                    return "TRAINING"
        return None

    def _draw_stars(self,surf):
        if not hasattr(self,'_star_surfs'):
            self._star_surfs={}
            for sz in (1,2):
                s=pygame.Surface((sz,sz)).convert()
                self._star_surfs[sz]=s
        for sx,sy,speed,phase,size in self._stars:
            bright=0.4+0.6*abs(math.sin(self._tick*speed+phase))
            c=((int(255*bright),int(220*bright),0)
               if int(phase*10)%3==0
               else (int(200*bright),int(200*bright),int(200*bright)))
            s=self._star_surfs.get(size,self._star_surfs[1])
            s.fill(c)
            s.set_alpha(int(220*bright))
            surf.blit(s,(sx,sy))

    def _draw_palm_trees(self,surf):
        rng=random.Random(7)
        for i in range(18):
            cx2=rng.randint(40,BASE_W-40); h2=rng.randint(30,100)
            w2=rng.randint(8,22)
            sway=int(math.sin(self._tick*0.018+i)*2)
            pts=[(cx2-w2+sway,0),(cx2+w2+sway,0),(cx2+sway//2,h2)]
            shade=rng.choice([(20,14,10),(35,25,18),(55,40,28)])
            pygame.draw.polygon(surf,shade,pts)
            pygame.draw.polygon(surf,(40,40,40),pts,1)
        for rx in range(0,BASE_W,6):
            rh=8+int(math.sin(rx*0.08)*4)
            shade=(35,25,18) if (rx//6)%2==0 else (55,40,28)
            pygame.draw.rect(surf,shade,(rx,BASE_H-rh-20,6,rh+20))

    def _draw_fire(self,surf):
        base_x, base_y = BASE_W - 92, BASE_H - 44
        for i in range(5):
            phase = self._tick * 0.08 + i * 1.7
            height = 18 + int((math.sin(phase) + 1.0) * 8)
            width = 10 + (i % 2) * 4
            x = base_x + i * 14
            pygame.draw.polygon(
                surf,
                (180 + i * 12, 35 + i * 8, 18),
                [(x, base_y), (x + width // 2, base_y - height),
                 (x + width, base_y),],
            )

    def _draw_music_notes(self,surf):
        positions=[(640,400,0.0),(720,340,1.4),(810,420,0.9),
                   (680,470,2.2),(760,380,1.1)]
        for fx, fy, phase in positions:
            float_y = fy + int(math.sin(self._tick * 0.04 + phase) * 5)
            pygame.draw.rect(surf, (0, 180, 0), (fx - 2, float_y + 2, 4, 16))
            pygame.draw.rect(surf, (255, 220, 0), (fx - 3, float_y - 5, 6, 6))

    def _draw_guitar(self,surf):
        t=self._tick; bx=BASE_W//2-160; by=BASE_H//2-80; bw=320; bh=160
        pygame.draw.rect(surf,(0,0,0),(bx,by,bw,bh))
        pygame.draw.rect(surf,(255,255,255),(bx,by,bw,bh),4)
        hx=bx+bw//2+int(math.sin(t*0.04)*60)
        hy=by+bh//2+int(math.cos(t*0.03)*30)
        hr=int(10+math.sin(t*0.06)*2)
        pygame.draw.circle(surf,(255,50,50),(hx-hr//2,hy-hr//4),hr//2)
        pygame.draw.circle(surf,(255,50,50),(hx+hr//2,hy-hr//4),hr//2)
        pygame.draw.polygon(surf,(255,50,50),
                            [(hx-hr,hy-hr//4),(hx+hr,hy-hr//4),(hx,hy+hr)])
        btn_y=by+bh+16
        btns=["FIGHT","ACT","ITEM","MERCY"]
        btn_cols=[(255,50,50),(255,255,0),(0,200,0),(0,255,255)]
        sel=(t//60)%4
        for i,(label,col) in enumerate(zip(btns,btn_cols)):
            bx2=bx+i*(bw//4); bw2=bw//4-4
            if i==sel:
                pygame.draw.rect(surf,col,(bx2,btn_y,bw2,28)); tc=(0,0,0)
            else:
                pygame.draw.rect(surf,(0,0,0),(bx2,btn_y,bw2,28))
                pygame.draw.rect(surf,col,(bx2,btn_y,bw2,28),2); tc=col
            lbl_s=px_font(14).render(label,False,tc)
            surf.blit(lbl_s,(bx2+bw2//2-lbl_s.get_width()//2,btn_y+6))

    def _draw_hooded_char(self,surf):
        t=self._tick; cx=118; cy=110; bob=int(math.sin(t*0.05)*3)
        pygame.draw.rect(surf,(0,160,0),(cx-3,cy+bob,6,50))
        pygame.draw.ellipse(surf,(0,140,0),(cx-18,cy+20+bob,16,8))
        pygame.draw.ellipse(surf,(0,140,0),(cx+2,cy+25+bob,16,8))
        pr=10
        for a in range(5):
            ang=math.radians(a*72-90+t*0.8)
            px2=cx+int(math.cos(ang)*18); py2=cy-4+bob+int(math.sin(ang)*18)
            pygame.draw.circle(surf,(255,255,0),(px2,py2),pr)
        pygame.draw.circle(surf,(255,255,255),(cx,cy+bob),14)
        evil=abs(math.sin(t*0.03))>0.6
        if evil:
            pygame.draw.line(surf,(0,0,0),(cx-8,cy-4+bob),(cx-4,cy+bob),2)
            pygame.draw.line(surf,(0,0,0),(cx-4,cy+bob),(cx-1,cy-4+bob),2)
            pygame.draw.line(surf,(0,0,0),(cx+1,cy-4+bob),(cx+5,cy+bob),2)
            pygame.draw.line(surf,(0,0,0),(cx+5,cy+bob),(cx+8,cy-4+bob),2)
            pygame.draw.arc(surf,(0,0,0),
                            pygame.Rect(cx-9,cy+2+bob,18,10),math.pi,2*math.pi,2)
        else:
            pygame.draw.circle(surf,(0,0,0),(cx-5,cy-2+bob),2)
            pygame.draw.circle(surf,(0,0,0),(cx+5,cy-2+bob),2)
            pygame.draw.arc(surf,(0,0,0),
                            pygame.Rect(cx-6,cy+1+bob,12,8),math.pi,2*math.pi,2)

    def _draw_small_char_bottom(self,surf):
        t=self._tick; cx=800; cy=510; bob=int(math.sin(t*0.04)*2); blink=(t%120)<5
        pygame.draw.rect(surf,(30,60,160),(cx-10,cy-20+bob,20,22))
        pygame.draw.ellipse(surf,(220,220,220),(cx-12,cy-36+bob,24,20))
        pygame.draw.ellipse(surf,(255,255,255),(cx-9,cy-34+bob,18,16))
        if not blink:
            pygame.draw.circle(surf,(0,200,255),(cx-4,cy-28+bob),3)
            pygame.draw.circle(surf,(0,200,255),(cx+4,cy-28+bob),3)
        for sx2 in range(-5,6,2):
            pygame.draw.rect(surf,(0,0,0),(cx+sx2,cy-22+bob,2,2))
        pygame.draw.rect(surf,(30,60,160),(cx-18,cy-18+bob,8,14))
        pygame.draw.rect(surf,(30,60,160),(cx+10,cy-18+bob,8,14))
        pygame.draw.circle(surf,(255,255,255),(cx-14,cy-4+bob),4)
        pygame.draw.circle(surf,(255,255,255),(cx+14,cy-4+bob),4)
        pygame.draw.rect(surf,(20,20,80),(cx-8,cy+2+bob,7,12))
        pygame.draw.rect(surf,(20,20,80),(cx+1,cy+2+bob,7,12))
        pygame.draw.ellipse(surf,(160,140,200),(cx-12,cy+12+bob,12,6))
        pygame.draw.ellipse(surf,(160,140,200),(cx,cy+12+bob,12,6))
        if (t//90)%3==0:
            bub_x,bub_y=cx+18,cy-40+bob
            pygame.draw.rect(surf,(255,255,255),(bub_x,bub_y,28,14))
            pygame.draw.polygon(surf,(255,255,255),
                [(bub_x+2,bub_y+14),(bub_x-4,bub_y+20),(bub_x+10,bub_y+14)])
            ts=px_font(10).render("heh",False,(0,0,0))
            surf.blit(ts,(bub_x+2,bub_y+2))

    def draw(self, surf: pygame.Surface) -> None:
        bx, bw, bh, bg2, fy = 8, 240, 46, 8, 165
        if self._bg_surf is None: self._bg_surf = _BG.get("menu") or False
        if self._bg_surf:
            surf.blit(self._bg_surf, (0, 0))
        else:
            if self._static_bg is None:
                self._static_bg = pygame.Surface((BASE_W, BASE_H))
                self._static_bg.fill((0, 0, 0))
                self._draw_palm_trees(self._static_bg)
                self._draw_hooded_char(self._static_bg)
                self._draw_small_char_bottom(self._static_bg)
            surf.blit(self._static_bg, (0, 0))
            self._draw_stars(surf)

            self._draw_music_notes(surf)
            self._draw_guitar(surf)
        self._draw_fire(surf)
        if not hasattr(self, '_panel_cache'):
            _ph = len(self.OPTIONS) * (bh + bg2) + 72 + 40
            self._panel_cache = pygame.Surface((bw + 16, _ph), pygame.SRCALPHA)
            self._panel_cache.fill((10, 6, 20, 210))
        surf.blit(self._panel_cache, (bx - 8, fy - 62))
        pygame.draw.rect(surf, PUP_GOLD, (bx - 8, fy - 62, bw + 16, len(self.OPTIONS) * (bh + bg2) + 72 + 40), 3, border_radius=12)
        px(surf, "BEATSTRIKE", 28, PUP_GOLD, bx + bw // 2, fy - 52, center=True)
        px(surf, "rhythm game", 12, (140, 110, 180), bx + bw // 2, fy - 26, center=True)
        pygame.draw.line(surf, PUP_GOLD, (bx, fy - 10), (bx + bw, fy - 10), 1)
        pygame.draw.line(surf, PUP_MAROON, (bx, fy - 7), (bx + bw, fy - 7), 1)
        for i, opt in enumerate(self.OPTIONS):
            extra = 40 if (self.selected_option == "TRAINING" and i > self.OPTIONS.index("TRAINING")) else 0
            by2 = fy + i * (bh + bg2) + extra
            is_sel = (opt == self.selected_option)
            br2 = pygame.Rect(bx, by2, bw, bh)
            if is_sel:
                pygame.draw.rect(surf, (55, 20, 80), br2, border_radius=8)
                pygame.draw.rect(surf, PUP_GOLD, br2, 2, border_radius=8)
                pygame.draw.rect(surf, PUP_GOLD, (bx, by2 + 4, 4, bh - 8), border_radius=2)
                lbl_col = (255, 230, 100)
            else:
                pygame.draw.rect(surf, (22, 16, 36), br2, border_radius=8)
                pygame.draw.rect(surf, (90, 70, 120), br2, 1, border_radius=8)
                pygame.draw.rect(surf, (80, 60, 110), (bx, by2 + 4, 3, bh - 8), border_radius=2)
                lbl_col = (210, 200, 230)
            px(surf, opt, 18, lbl_col, bx + bw // 2, by2 + 12, center=True)
            if opt == "TRAINING" and is_sel:
                dy = by2 + bh + 6
                for di, diff in enumerate(self.DIFF_LIST):
                    rx2 = bx + 4 + di * 76
                    is_d = (diff == self.selected_diff)
                    r3, g3, b3 = DIFF_COLS[diff]
                    d_rect = pygame.Rect(rx2, dy, 72, 28)
                    if is_d:
                        pygame.draw.rect(surf, (r3 // 2, g3 // 2, b3 // 2), d_rect, border_radius=6)
                        pygame.draw.rect(surf, (r3, g3, b3), d_rect, 2, border_radius=6)
                        px(surf, diff, 13, (255, 255, 255), rx2 + 36, dy + 7, center=True)
                    else:
                        pygame.draw.rect(surf, (20, 15, 30), d_rect, border_radius=6)
                        pygame.draw.rect(surf, (r3, g3, b3), d_rect, 1, border_radius=6)
                        px(surf, diff, 12, (r3, g3, b3), rx2 + 36, dy + 7, center=True)



class StorySelectView(BaseView):
    def __init__(self,profile,sound,music):
        super().__init__(sound); self._profile=profile; self._music=music
        self.selected=0; self._scroll=0
        self._picking=False; self._pick_files=[]; self._pick_idx=0
        self._pick_scroll=0; self._pick_status=""; self._pick_status_t=0
        self._pick_preview=None
        for i,lv in enumerate(STORY_LEVELS):
            saved=profile.story_audio.get(str(i),"")
            if saved: lv["audio_file"]=saved
        self.story_bg = _BG.get("story")
        self._previews = {}

    def _open_picker(self):
        self._pick_files=_scan_audio_files()
        self._pick_idx=self._pick_scroll=0; self._picking=True
        self._pick_status=(f"{len(self._pick_files)} file(s) found"
                           if self._pick_files else "No audio files found.")
        self._pick_status_t=160

    def _close_picker(self):
        pygame.mixer.music.stop(); self._pick_preview=None; self._picking=False

    def _picker_clamp(self):
        vis=14
        if self._pick_idx<self._pick_scroll: self._pick_scroll=self._pick_idx
        elif self._pick_idx>=self._pick_scroll+vis: self._pick_scroll=self._pick_idx-vis+1

    def _picker_assign(self):
        if not self._pick_files: return
        pygame.mixer.music.stop(); path=self._pick_files[self._pick_idx]
        self._profile.set_story_audio(self.selected,path)
        self._pick_status=f"Assigned: {os.path.basename(path)}"
        self._pick_status_t=160; self._sound.play("blip"); self._close_picker()

    def _clamp_scroll(self):
        H_=68; F_=44; I_=88; LY=H_+8; LB=BASE_H-F_-I_-8
        CH=60; CG=6
        vis=min(7,(LB-LY)//(CH+CG))
        if self.selected<self._scroll: self._scroll=self.selected
        elif self.selected>=self._scroll+vis: self._scroll=self.selected-vis+1
        self._scroll=min(self._scroll,max(0,len(STORY_LEVELS)-vis))

    def handle_keydown(self,key,uc=""):
        if self._picking:
            if key in (pygame.K_UP,pygame.K_w):
                self._pick_idx=max(0,self._pick_idx-1); self._picker_clamp()
            elif key in (pygame.K_DOWN,pygame.K_s):
                self._pick_idx=min(len(self._pick_files)-1,self._pick_idx+1); self._picker_clamp()
            elif key==pygame.K_RETURN: self._picker_assign()
            elif key==pygame.K_p:
                path=self._pick_files[self._pick_idx]
                try: pygame.mixer.music.load(path); pygame.mixer.music.play(); self._pick_preview=path
                except pygame.error as e: self._pick_status=str(e); self._pick_status_t=160
            elif key==pygame.K_x:
                self._profile.set_story_audio(self.selected,""); self._close_picker()
            elif key==pygame.K_u and IS_WEB:
                self._pick_status=self._web_add_song(); self._pick_status_t=400
            elif key in (pygame.K_ESCAPE,pygame.K_BACKSPACE): self._close_picker()
            return None
        unlocked=self._profile.story_progress
        if key in (pygame.K_UP,pygame.K_w):
            self.selected=max(0,self.selected-1); self._sound.play("blip"); self._clamp_scroll()
        elif key in (pygame.K_DOWN,pygame.K_s):
            self.selected=min(len(STORY_LEVELS)-1,self.selected+1); self._sound.play("blip"); self._clamp_scroll()
        elif key==pygame.K_a:
            if self.selected<=unlocked: self._open_picker()
        elif key==pygame.K_RETURN:
            if self.selected<=unlocked: return self.selected
        elif key in (pygame.K_ESCAPE,pygame.K_BACKSPACE): return "back"
        return None

    def handle_click(self,pos):
        mx,my=pos; H_=68; F_=44; I_=88; LY=H_+8; LB=BASE_H-F_-I_-8
        CH=54; CG=5; CX=14; CW=BASE_W-28
        vis=min(7,(LB-LY)//(CH+CG)); unlocked=self._profile.story_progress
        for vi in range(vis):
            i=self._scroll+vi
            if i>=len(STORY_LEVELS): break
            ry=LY+vi*(CH+CG)
            if ry<=my<=ry+CH and CX<=mx<=CX+CW:
                if i>unlocked: return None
                if self.selected==i: return i
                self.selected=i; self._clamp_scroll(); self._sound.play("blip"); return None
        return None

    def handle_scroll(self,dy):
        if self._picking:
            self._pick_idx=max(0,min(len(self._pick_files)-1,self._pick_idx-dy)); self._picker_clamp()
        else:
            self._scroll=max(0,min(max(0,len(STORY_LEVELS)-7),self._scroll-dy))
            self._clamp_scroll()

    def _on_update(self,dt):
        if self._pick_status_t>0: self._pick_status_t-=1
        got=self._web_poll_song()
        if got:
            status,value=got
            if status=="ok":
                self._pick_files=_scan_audio_files()
                if value in self._pick_files: self._pick_idx=self._pick_files.index(value)
                else: self._pick_files.append(value); self._pick_idx=len(self._pick_files)-1
                self._picker_clamp(); self._picker_assign()
            else:
                self._pick_status=value or "No file chosen."; self._pick_status_t=240

    def draw(self, surf):
        self._draw_gradient_bg(surf)
        self._draw_header(surf, "STORY  MODE", PUP_GOLD)
        self._draw_level_list(surf)
        self._draw_progress_bar(surf)
        self._draw_info_panel(surf)
        self._draw_footer(surf, "↑↓ select    ENTER play    A assign music    ESC back", (100, 80, 20))
        if self._picking:
            draw_picker_overlay(surf, "ASSIGN MUSIC TO LEVEL", self._pick_files,
                                self._pick_idx, self._pick_scroll, self._pick_preview,
                                self._pick_status, self._pick_status_t)

    def _draw_gradient_bg(self, surf):
        if self.story_bg:
            surf.blit(self.story_bg, (0, 0))
            if not hasattr(self, '_story_ov'):
                self._story_ov = pygame.Surface((BASE_W, BASE_H), pygame.SRCALPHA)
                self._story_ov.fill((0, 0, 0, 140))
            surf.blit(self._story_ov, (0, 0))
        else:
            for y in range(BASE_H):
                frac=y/BASE_H
                pygame.draw.line(surf,
                                 (int(10+14*frac),int(4+6*frac),int(22+26*frac)),
                                 (0,y),(BASE_W,y))

    def _draw_level_list(self, surf):
        H_=68; F_=44; I_=88; LY=H_+8; LB=BASE_H-F_-I_-8
        CH=60; CG=6; CX=14; CW=BASE_W-28
        vis=min(7,(LB-LY)//(CH+CG))
        unlocked=self._profile.story_progress
        for vi in range(vis):
            i=self._scroll+vi
            if i>=len(STORY_LEVELS): break
            lv=STORY_LEVELS[i]; ry=LY+vi*(CH+CG)
            self._draw_level_card(surf,i,lv,ry,CX,CW,CH,unlocked)

    def _draw_level_card(self, surf, i, lv, ry, CX, CW, CH, unlocked):
        is_sel = (i == self.selected)
        is_lock = (i > unlocked)
        dc = DIFF_COLS.get(lv["diff"], WHITE)
        stars = self._profile.song_stars.get(lv["name"], 0)


        bg_col = (50, 15, 75) if is_sel else ((8, 5, 14) if is_lock else (20, 10, 32))
        pygame.draw.rect(surf, bg_col, (CX, ry, CW, CH))


        bar_col = PUP_GOLD if is_sel else (dc if not is_lock else (40, 30, 55))
        pygame.draw.rect(surf, bar_col, (CX, ry, 4, CH))


        border_col = PUP_GOLD if is_sel else ((55, 35, 80) if not is_lock else (30, 20, 45))
        pygame.draw.rect(surf, border_col, (CX, ry, CW, CH), 1)


        if is_sel:
            pygame.draw.rect(surf, PUP_GOLD, (CX, ry, CW, 2))

        cy = ry + CH // 2

        badge_col = (40, 15, 60) if is_sel else (14, 8, 22)
        pygame.draw.circle(surf, badge_col, (CX + 28, cy), 18)
        pygame.draw.circle(surf, bar_col, (CX + 28, cy), 18, 1)
        px(surf, f"{i + 1:02d}", 13,
           PUP_GOLD if is_sel else ((55, 42, 70) if is_lock else (180, 150, 210)),
           CX + 28, cy - 8, center=True)


        title = "???" if is_lock else lv["name"]
        name_col = WHITE if is_sel else ((50, 38, 65) if is_lock else (210, 195, 225))
        px(surf, title, 18, name_col, CX + 56, cy - 12)

        if not is_lock and lv.get("enemy"):
            px(surf, f"vs  {lv['enemy']}", 11, (130, 100, 165), CX + 58, cy + 5)


        if not is_lock:
            dbx = CX + CW - 330
            pygame.draw.rect(surf, (dc[0] // 4, dc[1] // 4, dc[2] // 4),
                             (dbx, cy - 11, 86, 22), border_radius=4)
            pygame.draw.rect(surf, dc, (dbx, cy - 11, 86, 22), 1, border_radius=4)
            px(surf, lv["diff"], 12, dc, dbx + 43, cy - 4, center=True)


        sx = CX + CW - 220
        if is_lock:
            px(surf, "LOCKED", 11, (55, 42, 65), sx + 10, cy - 5)
        else:
            for si in range(3):
                col = PUP_GOLD if si < stars else (45, 30, 60)
                px(surf, "★", 15, col, sx + si * 24, cy - 8)
            if stars >= 3:
                pygame.draw.rect(surf, (60, 45, 0),
                                 (sx - 2, cy + 8, 76, 13), border_radius=3)
                px(surf, "ISKOLAR ✦", 9, PUP_GOLD, sx + 36, cy + 10, center=True)


        bw2, bh2 = 80, 28
        bx3 = CX + CW - bw2 - 10
        by3 = cy - bh2 // 2
        if is_sel and not is_lock:
            pygame.draw.rect(surf, PUP_MAROON, (bx3, by3, bw2, bh2), border_radius=6)
            pygame.draw.rect(surf, PUP_GOLD, (bx3, by3, bw2, bh2), 2, border_radius=6)
            px(surf, "▶ PLAY", 13, PUP_GOLD, bx3 + bw2 // 2, by3 + 7, center=True)
        elif not is_lock:
            pygame.draw.rect(surf, (22, 12, 35), (bx3, by3, bw2, bh2), border_radius=6)
            pygame.draw.rect(surf, (60, 45, 80), (bx3, by3, bw2, bh2), 1, border_radius=6)
            px(surf, "▶ PLAY", 12, (80, 65, 100), bx3 + bw2 // 2, by3 + 8, center=True)

    def _draw_progress_bar(self, surf):
        H_=68; F_=44; I_=88
        LY=H_+8; LB=BASE_H-F_-I_-8; CX=14; CW=BASE_W-28
        CH=60; CG=6; vis=min(7,(LB-LY)//(CH+CG))
        pb_y=LY+vis*(CH+CG)+4
        unlocked=self._profile.story_progress
        pygame.draw.rect(surf,(14,6,24),(CX,pb_y,CW,10),border_radius=5)
        fw=int(CW*min(1.0,unlocked/max(len(STORY_LEVELS),1)))
        if fw: pygame.draw.rect(surf,PUP_MAROON,(CX,pb_y,fw,10),border_radius=5)
        pygame.draw.rect(surf,PUP_GOLD,(CX,pb_y,CW,10),1,border_radius=5)
        px(surf,f"Progress  {unlocked} / {len(STORY_LEVELS)}",11,PUP_GOLD,BASE_W//2,pb_y-14,center=True)

    def _draw_info_panel(self, surf):
        F_=44; I_=88; iy=BASE_H-F_-I_
        if not hasattr(self, "_info_panel_bg") or self._info_panel_bg.get_height() != I_:
            self._info_panel_bg = pygame.Surface((BASE_W, I_), pygame.SRCALPHA)
            self._info_panel_bg.fill((10, 4, 18, 245))
        surf.blit(self._info_panel_bg, (0, iy))
        pygame.draw.line(surf,PUP_GOLD,(0,iy),(BASE_W,iy),3)
        pygame.draw.line(surf,PUP_MAROON,(0,iy+3),(BASE_W,iy+3),1)
        pygame.draw.rect(surf,PUP_MAROON,(0,iy,6,I_))
        if self.selected>=len(STORY_LEVELS): return
        sel=STORY_LEVELS[self.selected]
        is_lock=(self.selected>self._profile.story_progress)
        if is_lock:
            px(surf,"Complete previous stages to unlock.",15,PUP_MAROON_L,BASE_W//2,iy+I_//2-8,center=True)
        else:
            dc2 = DIFF_COLS.get(sel["diff"], WHITE)
            af = sel.get("audio_file", "")

            px(surf, sel["name"].upper(), 18, PUP_GOLD, BASE_W // 2, iy + 8, center=True)
            px(surf, f"[ {sel['diff']} ]", 12, dc2, BASE_W // 2, iy + 28, center=True)
            px(surf, sel.get("flavor", "")[:80], 11, PUP_CREAM, BASE_W // 2, iy + 46, center=True)
            px(surf, f"♪  {os.path.basename(af) if af else 'No music assigned'}", 11,
               (100, 255, 150) if af else PUP_MAROON_L, BASE_W // 2, iy + 62, center=True)


class ChartLibraryView(BaseView):
    DIFFS=["Easy","Medium","Hard","Insane"]
    def __init__(self,sound):
        super().__init__(sound); self._charts=[]; self._selected=0; self._scroll=0
        self._status=""; self._status_t=0; self._bg_surf=_BG.get("chart"); self.refresh()

    def refresh(self):
        self._charts=[]
        try:
            for e in sorted(os.scandir(CHARTS_DIR), key=lambda e: e.name.lower()):
                if not(e.is_file() and e.name.endswith(".json")): continue
                try:
                    with open(e.path,encoding="utf-8") as f: d=json.load(f)
                    if "notes" not in d: continue
                    self._charts.append({"path":e.path,"title":d.get("title","Untitled"),
                        "note_count":len(d.get("notes",[])),"audio_file":d.get("audio_file",""),
                        "bpm":d.get("bpm",120),"lanes":d.get("lanes",4),
                        "scroll_speed":d.get("scroll_speed",6),"diff_idx":1})
                except Exception: pass
        except OSError: pass
        self._selected=min(self._selected,max(0,len(self._charts)-1))
        self._status=(f"{len(self._charts)} chart(s) loaded" if self._charts
                      else f"No .json charts in: {GAME_DIR}")
        self._status_t=200

    def _clamp(self):
        vis=9
        if self._selected<self._scroll: self._scroll=self._selected
        elif self._selected>=self._scroll+vis: self._scroll=self._selected-vis+1

    def handle_keydown(self,key,uc=""):
        if not self._charts:
            if key in (pygame.K_ESCAPE,pygame.K_BACKSPACE): return "back"
            return None
        if key in (pygame.K_UP,pygame.K_w):
            self._selected=max(0,self._selected-1); self._clamp(); self._sound.play("blip")
        elif key in (pygame.K_DOWN,pygame.K_s):
            self._selected=min(len(self._charts)-1,self._selected+1); self._clamp(); self._sound.play("blip")
        elif key==pygame.K_LEFT:
            self._charts[self._selected]["diff_idx"]=(self._charts[self._selected]["diff_idx"]-1)%4; self._sound.play("blip")
        elif key==pygame.K_RIGHT:
            self._charts[self._selected]["diff_idx"]=(self._charts[self._selected]["diff_idx"]+1)%4; self._sound.play("blip")
        elif key==pygame.K_r: self.refresh(); self._sound.play("blip")
        elif key == pygame.K_i:
            self._import_external()
        elif key==pygame.K_RETURN: return self._launch()
        elif key in (pygame.K_ESCAPE,pygame.K_BACKSPACE): return "back"
        return None

    def _import_external(self):
        if IS_WEB:
            return  # no native file dialog in the browser
        try:
            import tkinter as tk
            from tkinter import filedialog
        except ImportError:
            return
        try:
            root = tk.Tk()
            root.withdraw()
            root.wm_attributes('-topmost', True)
            path = filedialog.askopenfilename(
                title="Import Chart JSON",
                filetypes=[("JSON Chart", "*.json"), ("All Files", "*.*")],
                initialdir=os.path.expanduser("~")
            )
            root.destroy()
            if not path or not os.path.isfile(path):
                return
            import shutil
            dest = os.path.join(CHARTS_DIR, os.path.basename(path))
            if os.path.abspath(path) != os.path.abspath(dest):
                shutil.copy2(path, dest)
            self.refresh()
            for i, c in enumerate(self._charts):
                if os.path.basename(c["path"]) == os.path.basename(path):
                    self._selected = i
                    self._clamp()
                    break
            self._status = f"Imported: {os.path.basename(path)}"
            self._status_t = 200
            self._sound.play("blip")
        except Exception as e:
            self._status = f"Import failed: {e}"
            self._status_t = 200

    def handle_click(self,pos):
        if not self._charts: return None
        mx,my=pos; rh=50; ly=96; vis=9
        for vi in range(vis):
            i=self._scroll+vi
            if i>=len(self._charts): break
            c=self._charts[i]; ry=ly+vi*rh
            if ry+rh>BASE_H-52: break
            larr=pygame.Rect(620,ry+11,24,28); rarr=pygame.Rect(708,ry+11,24,28)
            play=pygame.Rect(BASE_W-88,ry+6,68,34); row=pygame.Rect(48,ry,BASE_W-136,rh-4)
            if larr.collidepoint(pos): c["diff_idx"]=(c["diff_idx"]-1)%4; self._sound.play("blip"); return None
            if rarr.collidepoint(pos): c["diff_idx"]=(c["diff_idx"]+1)%4; self._sound.play("blip"); return None
            if play.collidepoint(pos):
                self._selected = i
                result = self._launch()
                return result if result else None
            if row.collidepoint(pos):
                if self._selected==i: return self._launch()
                self._selected=i; self._sound.play("blip"); return None
        return None

    def handle_scroll(self,dy):
        self._scroll=max(0,min(max(0,len(self._charts)-9),self._scroll-dy))

    def _launch(self):
        if not self._charts: return None
        c=self._charts[self._selected]; diff=self.DIFFS[c["diff_idx"]]
        return {"path":c["path"],"title":c["title"],"audio_file":c["audio_file"],
                "diff":diff,"bpm":c["bpm"],"scroll_speed":c["scroll_speed"],"lanes":c["lanes"]}

    def _on_update(self,dt):
        if self._status_t>0: self._status_t-=1

    def draw(self,surf):
        if self._bg_surf:
            surf.blit(self._bg_surf,(0,0))
            if not hasattr(self, "_bg_ov"):
                self._bg_ov = pygame.Surface((BASE_W,BASE_H),pygame.SRCALPHA)
                self._bg_ov.fill((0,0,0,140))
            surf.blit(self._bg_ov,(0,0))
        else: surf.fill((8,5,18))
        self._draw_header(surf,"CUSTOM CHARTS",(255,160,40))
        if not self._charts:
            px(surf,"No charts found.",18,(160,120,60),BASE_W//2,BASE_H//2-12,center=True)
            px(surf,"Use CREATE to make one, then press R to refresh.",13,(100,80,50),BASE_W//2,BASE_H//2+16,center=True)
        else:
            rh=50; ly=96; vis=9
            for vi in range(vis):
                i=self._scroll+vi
                if i>=len(self._charts): break
                c=self._charts[i]; ry=ly+vi*rh; is_sel=(i==self._selected)
                if ry+rh>BASE_H-52: break
                if not hasattr(self, "_row_cache"):
                    self._row_cache = {}
                _rk = ("sel" if is_sel else "norm", BASE_W - 40, rh - 4)
                if _rk not in self._row_cache:
                    _rs = pygame.Surface((BASE_W - 40, rh - 4), pygame.SRCALPHA)
                    _rs.fill((50, 10, 18, 220) if is_sel else (18, 5, 8, 180))
                    self._row_cache[_rk] = _rs
                surf.blit(self._row_cache[_rk], (20, ry))
                if is_sel:
                    pygame.draw.rect(surf,PUP_GOLD,(20,ry,BASE_W-40,rh-4),2,border_radius=6)
                    pygame.draw.rect(surf,PUP_MAROON,(20,ry,6,rh-4))
                cy=ry+(rh-4)//2
                px(surf,str(i+1),12,(200,130,30) if is_sel else (60,50,40),30,cy-7)
                px(surf, c["title"][:18], 15, WHITE if is_sel else (200, 185, 170), 70, cy - 8)
                px(surf, f"BPM {int(c['bpm'])}", 11, (120, 110, 90), 70, cy + 8)
                af = os.path.basename(c["audio_file"]) if c["audio_file"] else "—"
                px(surf, af[:16], 12, (100, 220, 140) if c["audio_file"] else (100, 70, 70), 340, cy - 4)
                diff = self.DIFFS[c["diff_idx"]];
                dc = DIFF_COLS[diff]
                pygame.draw.rect(surf, dc, (620, cy - 12, 110, 24), 1, border_radius=12)
                px(surf, "◄", 12, dc, 628, cy - 4)
                px(surf, diff, 13, dc, 675, cy - 4, center=True)
                px(surf, "►", 12, dc, 718, cy - 4)
                btn=pygame.Rect(BASE_W-88,cy-17,68,34)
                pygame.draw.rect(surf,(200,90,10) if is_sel else (40,28,10),btn,border_radius=10)
                pygame.draw.rect(surf,(255,140,30) if is_sel else (80,55,20),btn,2,border_radius=10)
                px(surf,"▶ PLAY",12,WHITE,btn.x+btn.width//2,cy-4,center=True)
        self._draw_status(surf,self._status,self._status_t,(255,200,80))
        self._draw_footer(surf,"↑↓ select    ◄► difficulty    ENTER launch    R refresh    I import    ESC back",(100,70,20))


class ChartCreatorView(BaseView):
    GX0=80; CW=160; CH=28; HH=64; PH=22; RY=86; LH=18; GY0=RY+LH; CBH=80; VR=14
    AUDIO_EXTS={".mp3",".wav",".ogg",".flac"}

    def __init__(self,sound):
        super().__init__(sound)
        self._chart=Chart(bpm=120,scroll_speed=6); self._modified=False
        self._title="Untitled Chart"; self._audio_file=""
        self._grid_scroll=0; self._note_type="tap"; self._total_beats=256
        self._bpm=120.0; self._speed=6.0; import bp as _bp_mod
        self._lanes = _bp_mod.LANES
        self._param_edit=None; self._param_buf=""
        self._recording=False; self._rec_start=0.0; self._rec_notes=[]; self._rec_use_music_clock=False
        self._picking=False; self._pick_files=[]; self._pick_idx=0
        self._pick_scroll=0; self._pick_preview=None; self._live_flash=[0]*8
        self._loading = False;
        self._load_charts = [];
        self._load_idx = 0;
        self._load_scroll = 0
        self._status = "I=title  M=music  B=BPM  V=speed  N=lanes  T=type  S=save  L=load  SPACE=record  ESC=back"
        self._status_t=400; self._bg_surf=_BG.get("creator")
        self._chart.lanes=self._lanes

    def _beat_s(self) -> float:
        return 60.0 / max(self._bpm, 1.0)

    def _cell_w(self): return (BASE_W-self.GX0*2)//max(1,min(self._lanes,8))

    def _note_at(self,beat,lane):
        if not hasattr(self,"_note_lookup_dirty"):
            self._note_lookup_dirty=True
            self._note_lookup:dict={}
        if self._note_lookup_dirty:
            beat_s=self._beat_s()
            self._note_lookup={(round(n.time_stamp/beat_s),n.lane):n for n in self._chart.notes}
            self._note_lookup_dirty=False
        return self._note_lookup.get((beat,lane))
    def _set_status(self,msg,dur=140): self._status=msg; self._status_t=dur
    def _apply_params(self):
        self._chart.bpm=self._bpm; self._chart.scroll_speed=self._speed; self._chart.lanes=self._lanes
        self._set_status(f"BPM={int(self._bpm)}  Speed={self._speed}  Lanes={self._lanes}")
    @property
    def _grid_y0(self): return self.GY0+(self.PH if self._param_edit else 0)

    def _screen_to_cell(self,mx,my):
        eff=min(self._lanes,8); cw=self._cell_w(); gy0=self._grid_y0; gb=BASE_H-self.CBH
        gx=mx-self.GX0; gy=my-gy0
        if gx<0 or gx>=eff*cw: return None
        if gy<0: return None
        lane=gx//cw; row=gy//self.CH
        if lane>=eff or row>=self.VR: return None
        if gy0+row*self.CH+self.CH>gb: return None
        return self._grid_scroll+row,lane

    def _place_note(self,beat,lane):
        if not(0<=lane<self._lanes): return
        if beat>=self._total_beats: self._total_beats=beat+16
        if not self._note_at(beat,lane):
            ts = beat * self._beat_s()
            self._chart.add_note(ts,lane,self._note_type)
            self._note_lookup_dirty=True
            self._modified=True; self._sound.play("blip")

    def _erase_note(self,beat,lane):
        beat_s=self._beat_s()
        before=len(self._chart.notes)
        self._chart.notes=[n for n in self._chart.notes if not(n.lane==lane and round(n.time_stamp/beat_s)==beat)]
        if len(self._chart.notes)<before:
            self._note_lookup_dirty=True
            self._modified=True; self._sound.play("miss")

    def save(self):
        if not self._chart.notes:
            self._set_status("Cannot save empty chart — add notes first.", 300)
            return None
        safe=re.sub(r"[^\w\-]","_",self._title)[:40] or "chart"
        path = os.path.join(CHARTS_DIR, safe + ".json")
        try:
            self._chart.save_chart(path,title=self._title,audio_file=self._audio_file)
            self._modified=False; self._set_status(f"Saved: {path}",600); self._sound.play("blip")
        except Exception as e: self._set_status(f"SAVE FAILED: {e}",600)
        return path

    @property
    def chart(self):
        return self._chart

    @property
    def audio_file(self):
        return self._audio_file

    @property
    def chart_title(self):
        return self._title

    def _open_load_picker(self):
        self._load_charts = []
        try:
            for e in sorted(os.scandir(CHARTS_DIR), key=lambda e: e.name.lower()):
                if e.is_file() and e.name.endswith(".json"):
                    self._load_charts.append(e.path)
        except OSError:
            pass
        self._load_idx = self._load_scroll = 0
        self._loading = True
        self._set_status(f"{len(self._load_charts)} chart(s) found" if self._load_charts
                         else f"No charts found in {CHARTS_DIR}", 200)

    def _load_selected_chart(self):
        if not self._load_charts: return
        path = self._load_charts[self._load_idx]
        new_chart = Chart()
        try:
            title, audio = new_chart.load_chart(path)
        except Exception as e:
            self._set_status(f"LOAD FAILED: {e}", 400);
            self._loading = False;
            return
        self._chart = new_chart
        self._title = title or "Untitled Chart"
        self._audio_file = audio or ""
        self._bpm = self._chart.bpm
        self._speed = self._chart.scroll_speed
        self._lanes = max(1, min(self._chart.lanes, MAX_LANES))
        beat_s = self._beat_s()
        if self._chart.notes:
            max_row = max(round(n.time_stamp / beat_s) for n in self._chart.notes)
            self._total_beats = max_row + 16
            self._grid_scroll = max(0, max_row - 12)
        else:
            self._total_beats = 256;
            self._grid_scroll = 0
        self._modified = False
        self._note_lookup_dirty = True
        self._loading = False
        self._set_status(f"Loaded: {os.path.basename(path)}", 300)
        self._sound.play("blip")

    def _open_music_picker(self):
        self._pick_files=_scan_audio_files()
        self._pick_idx=self._pick_scroll=0; self._picking=True
        self._set_status(f"{len(self._pick_files)} file(s) found" if self._pick_files else "No audio files.",200)

    def _picker_clamp(self):
        vis=14
        if self._pick_idx<self._pick_scroll: self._pick_scroll=self._pick_idx
        elif self._pick_idx>=self._pick_scroll+vis: self._pick_scroll=self._pick_idx-vis+1

    def _start_record(self):
        self._rec_notes=[]; self._recording=True; self._rec_start=pygame.time.get_ticks()/1000.0
        self._rec_use_music_clock=False
        if self._audio_file and os.path.isfile(self._audio_file):
            try:
                pygame.mixer.music.stop()
                pygame.mixer.music.load(self._audio_file)
                pygame.mixer.music.play()
                self._rec_start=pygame.time.get_ticks()/1000.0
                self._rec_use_music_clock=True
            except Exception as e:
                self._set_status(f"Music error: {e}",200)
        self._set_status("RECORDING — tap A-H — SPACE=stop",9999)

    def _stop_record(self):
        self._recording=False; pygame.mixer.music.stop(); self._pick_preview=None
        beat_s=60.0/max(self._bpm,1); added=0
        for raw_s,lane,ntype in self._rec_notes:
            if 0<=lane<self._lanes:
                self._chart.add_note(int(round(raw_s/beat_s))*beat_s,lane,ntype); added+=1
        self._rec_notes=[]; self._note_lookup_dirty=True; self._modified=True
        self._set_status(f"{added} notes recorded. S to save.",300)
        if self._chart.notes:
            self._total_beats=int(max(n.time_stamp/beat_s for n in self._chart.notes))+16
            self._grid_scroll=max(0,self._total_beats-12)

    def handle_keydown(self,key,uc=""):
        if self._param_edit=="title":
            if key==pygame.K_RETURN:
                self._title=self._param_buf.strip() or "Untitled Chart"
                self._set_status(f"Title: {self._title}",160); self._param_edit=None; self._param_buf=""
            elif key==pygame.K_ESCAPE: self._param_edit=None; self._param_buf=""
            elif key==pygame.K_BACKSPACE: self._param_buf=self._param_buf[:-1]
            elif uc and uc.isprintable() and len(self._param_buf)<48: self._param_buf+=uc
            return None
        if self._recording:
            if key in LANE_KEYS:
                lane = LANE_KEYS.index(key)
                if lane < self._lanes:
                    if getattr(self, '_rec_use_music_clock', False):
                        pos = pygame.mixer.music.get_pos()
                        raw_t = pos / 1000.0 if pos >= 0 else pygame.time.get_ticks() / 1000.0 - self._rec_start
                    else:
                        raw_t = pygame.time.get_ticks() / 1000.0 - self._rec_start
                    self._rec_notes.append((raw_t, lane, self._note_type))
                    self._live_flash[lane]=8; self._sound.play_note(lane,"good")
            if key==pygame.K_t: self._note_type="hold" if self._note_type=="tap" else "tap"
            if key==pygame.K_SPACE: self._stop_record()
            return None
        if self._loading:
            if not self._load_charts:
                if key in (pygame.K_ESCAPE, pygame.K_BACKSPACE, pygame.K_l): self._loading = False
                return None
            if key in (pygame.K_UP, pygame.K_w):
                self._load_idx = max(0, self._load_idx - 1)
                if self._load_idx < self._load_scroll: self._load_scroll = self._load_idx
            elif key in (pygame.K_DOWN, pygame.K_s):
                self._load_idx = min(len(self._load_charts) - 1, self._load_idx + 1)
                if self._load_idx >= self._load_scroll + 14: self._load_scroll = self._load_idx - 13
            elif key == pygame.K_RETURN:
                self._load_selected_chart()
            elif key in (pygame.K_ESCAPE, pygame.K_BACKSPACE, pygame.K_l):
                self._loading = False
            return None
        if self._picking:
            if key in (pygame.K_UP, pygame.K_w):
                self._pick_idx = max(0, self._pick_idx - 1); self._picker_clamp()
            elif key in (pygame.K_DOWN, pygame.K_s):
                self._pick_idx = min(len(self._pick_files) - 1, self._pick_idx + 1); self._picker_clamp()
            elif key == pygame.K_RETURN:
                pygame.mixer.music.stop();
                self._audio_file = self._pick_files[self._pick_idx]
                self._set_status(f"Music: {os.path.basename(self._audio_file)}", 200);
                self._sound.play("blip");
                self._picking = False;
                self._modified = True
            elif key == pygame.K_p:
                path = self._pick_files[self._pick_idx]
                try:
                    pygame.mixer.music.load(path); pygame.mixer.music.play(); self._pick_preview = path
                except pygame.error as e:
                    self._set_status(str(e), 180)
            elif key == pygame.K_x:
                pygame.mixer.music.stop(); self._pick_preview = None; self._audio_file = ""; self._picking = False; self._modified = True
            elif key == pygame.K_u and IS_WEB:
                self._set_status(self._web_add_song(), 400)
            elif key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                pygame.mixer.music.stop(); self._picking = False
            return None
        if key == pygame.K_SPACE:
            self._start_record() if not self._recording else self._stop_record()
        elif key == pygame.K_i:
            self._param_edit = "title"; self._param_buf = self._title
        elif key == pygame.K_m:
            self._open_music_picker()
        elif key == pygame.K_l:
            self._open_load_picker()
        elif key == pygame.K_b:
            self._bpm = max(60, min(300, self._bpm + 5));
            self._apply_params()
        elif key == pygame.K_g:
            self._bpm = max(60, min(300, self._bpm - 5));
            self._apply_params()
        elif key == pygame.K_v:
            self._speed = round(max(1, min(20, self._speed + 0.5)), 1);
            self._apply_params()
        elif key == pygame.K_x:
            self._speed = round(max(1, min(20, self._speed - 0.5)), 1);
            self._apply_params()
        elif key == pygame.K_n:
            self._lanes = self._lanes % MAX_LANES + 1;
            self._apply_params()
        elif key == pygame.K_t:
            self._note_type = "hold" if self._note_type == "tap" else "tap"; self._set_status(
                f"Note type: {self._note_type}", 120)
        elif key==pygame.K_s: self.save()
        elif key==pygame.K_c: self._chart.notes=[]; self._modified=True; self._set_status("Chart cleared.",120)
        elif key==pygame.K_UP: self._grid_scroll=max(0,self._grid_scroll-1)
        elif key==pygame.K_DOWN: self._grid_scroll=min(self._total_beats-1,self._grid_scroll+1)
        elif key in (pygame.K_ESCAPE,pygame.K_BACKSPACE): return "back"
        return None

    def handle_mousedown(self,pos,button):
        if self._picking: return
        mx,my=int(pos[0]),int(pos[1])
        cell=self._screen_to_cell(mx,my)
        if cell is None: return
        beat,lane=cell
        if button==1: self._place_note(beat,lane)
        elif button==3: self._erase_note(beat,lane)

    def handle_scroll(self,dy):
        if self._picking:
            self._pick_idx=max(0,min(len(self._pick_files)-1,self._pick_idx-dy)); self._picker_clamp()
        else: self._grid_scroll=max(0,self._grid_scroll-dy)

    def _on_update(self,dt):
        if self._status_t>0: self._status_t-=1
        got=self._web_poll_song()
        if got:
            status,value=got
            if status=="ok" and self._picking:
                self._audio_file=value; self._picking=False; self._modified=True
                self._set_status(f"Music: {os.path.basename(value)}",200); self._sound.play("blip")
            elif status!="cancel":
                self._set_status(value or "No file chosen.",240)

    def draw(self,surf):
        if self._bg_surf: surf.blit(self._bg_surf,(0,0))
        else: surf.fill((8,8,18))
        if not hasattr(self, "_hdr_cache"):
            self._hdr_cache = pygame.Surface((BASE_W, self.HH), pygame.SRCALPHA)
            self._hdr_cache.fill((0, 0, 0, 210))
        surf.blit(self._hdr_cache, (0, 0))
        tc=(255,60,60) if self._recording else (80,220,200)
        ts2="● RECORDING — tap A-H — SPACE to stop" if self._recording else "CHART CREATOR"
        px(surf,ts2,28,tc,BASE_W//2,12,center=True)
        pygame.draw.line(surf,tc,(40,46),(BASE_W-40,46),2)
        af=os.path.basename(self._audio_file) if self._audio_file else "no music"
        info_items=[(f'"{self._title}"',(255,215,0)),(f"♪ {af}",(100,255,150) if self._audio_file else (180,80,60)),
                    (f"BPM {int(self._bpm)}",(180,160,220)),(f"SPD {self._speed}",(160,180,220)),
                    (f"LANES {self._lanes}",(140,200,220)),(f"TYPE {self._note_type[0].upper()}",(200,180,140)),
                    (f"NOTES {len(self._chart.notes)}"+("*" if self._modified else ""),(220,200,160))]
        gap=(BASE_W-20)//len(info_items)
        for idx,(txt,col) in enumerate(info_items): px(surf,txt[:14],12,col,10+idx*gap,52)
        if self._param_edit:
            if not hasattr(self, "_param_bar_cache"):
                self._param_bar_cache = pygame.Surface((BASE_W, 22), pygame.SRCALPHA)
                self._param_bar_cache.fill((40, 20, 70, 220))
            surf.blit(self._param_bar_cache, (0, 64))
            pygame.draw.line(surf,(120,80,200),(0,86),(BASE_W,86),1)
            px(surf,f"  {self._param_edit.upper()}: {self._param_buf}_   ENTER=ok  ESC=cancel",13,(255,200,60),8,68)
        pygame.draw.line(surf,(30,25,50),(0,self.RY),(BASE_W,self.RY),1)
        eff=min(self._lanes,8); cw=self._cell_w()
        lry=self.GY0+(self.PH if self._param_edit else 0)-self.LH
        for lane in range(eff):
            lbl=LANE_KEY_LABELS[lane] if lane<len(LANE_KEY_LABELS) else str(lane+1)
            px(surf,f"L{lane+1}[{lbl}]",13,LANE_COLORS[lane%len(LANE_COLORS)],self.GX0+lane*cw+cw//2,lry+2,center=True)
        gb=BASE_H-self.CBH; gy0=self.GY0+(self.PH if self._param_edit else 0)
        for row in range(self.VR):
            beat=self._grid_scroll+row; ry=gy0+row*self.CH
            if ry+self.CH>gb: break
            bn=px_font(13).render(str(beat),False,(60,60,90)); surf.blit(bn,(self.GX0-38,ry+6))
            if beat%16==0 and beat>0: pygame.draw.line(surf,(90,70,110),(self.GX0,ry),(self.GX0+eff*cw,ry),2)
            elif beat%4==0: pygame.draw.line(surf,(55,55,80),(self.GX0,ry),(self.GX0+eff*cw,ry),1)
            for lane in range(eff):
                cx=self.GX0+lane*cw; nd=self._note_at(beat,lane)
                bg2=(22,20,34) if beat%2==0 else (17,15,28)
                pygame.draw.rect(surf,bg2,(cx+1,ry+1,cw-2,self.CH-2))
                pygame.draw.rect(surf,(44,40,62),(cx,ry,cw,self.CH),1)
                if nd:
                    r,g,b=LANE_COLORS[lane%len(LANE_COLORS)]
                    if nd.note_type=="hold":
                        pygame.draw.rect(surf,(r//3,g//3+100,b//3+100),(cx+3,ry+1,cw-6,self.CH-2),border_radius=2)
                    else:
                        pygame.draw.rect(surf,(r,g,b),(cx+3,ry+3,cw-6,self.CH-6),border_radius=4)
        if self._recording:
            if not hasattr(self, "_rec_strip_cache"):
                self._rec_strip_cache = pygame.Surface((BASE_W, 20), pygame.SRCALPHA)
                self._rec_strip_cache.fill((180, 20, 20, 120))
            surf.blit(self._rec_strip_cache, (0, gy0))
            px(surf,f"● REC  {len(self._rec_notes)} notes  |  T=type:{self._note_type.upper()}  |  SPACE=stop",14,(255,80,80),BASE_W//2,gy0+2,center=True)
            bw2=BASE_W//max(self._lanes,1)
            if not hasattr(self, "_flash_surf_cache"):
                self._flash_surf_cache = {}
            for li in range(self._lanes):
                if self._live_flash[li] > 0:
                    r, g, b = LANE_COLORS[li % len(LANE_COLORS)]
                    _fk = (bw2 - 4, li)
                    if _fk not in self._flash_surf_cache:
                        self._flash_surf_cache[_fk] = pygame.Surface((bw2 - 4, 10), pygame.SRCALPHA)
                    fl = self._flash_surf_cache[_fk]
                    fl.fill((r, g, b, int(200 * self._live_flash[li] / 8)))
                    surf.blit(fl, (li * bw2 + 2, gy0 + 20))
                    self._live_flash[li] = max(0, self._live_flash[li] - 1)
        cby=gb
        pygame.draw.line(surf,(60,50,90),(0,cby),(BASE_W,cby),2)
        pygame.draw.rect(surf,(12,10,22),(0,cby+2,BASE_W,self.CBH-2))
        hints=[("I","Title"),("M","Music"),("L","Load"),("B","BPM+"),("G","BPM-"),("V","Spd+"),("X","Spd-"),("N","Lanes"),("T","Type"),("S","Save"),("C","Clear"),("SPACE","Record"),("ESC","Back")]
        gap2=6; row_y=cby+8; x0=20
        for ks,lbl in hints:
            kw=px_font(11).size(ks)[0]+12; pw2=kw+px_font(11).size(lbl)[0]+10
            pygame.draw.rect(surf,(22,18,38),(x0,row_y,pw2,22),border_radius=4)
            pygame.draw.rect(surf,(60,50,90),(x0,row_y,pw2,22),1,border_radius=4)
            ks_s=px_font(11).render(ks,False,(255,220,60)); ls_s=px_font(11).render(lbl,False,(200,190,215))
            surf.blit(ks_s,(x0+kw//2-ks_s.get_width()//2,row_y+5)); surf.blit(ls_s,(x0+kw+4,row_y+5))
            x0+=pw2+gap2
            if x0>BASE_W-80: x0=20; row_y+=28
        self._draw_status(surf,self._status,self._status_t,(255,210,100))
        if self._picking:
            draw_picker_overlay(surf, "SELECT MUSIC FILE", self._pick_files, self._pick_idx, self._pick_scroll,
                                self._pick_preview, self._status, self._status_t)
        if self._loading:
            draw_load_picker_overlay(surf, "LOAD CHART", self._load_charts, self._load_idx, self._load_scroll,
                                     self._status, self._status_t)


class ProfileView(BaseView):
    def __init__(self,profile,sound):
        super().__init__(sound); self._p=profile; self._editing=False; self._buf=profile.name
        self._ach_scroll=0; self._scroll=0

    def handle_keydown(self,key,uc=""):
        if self._editing:
            if key==pygame.K_RETURN: self._p.name=self._buf.strip() or "Player 1"; self._p.save(); self._editing=False; self._sound.play("blip")
            elif key==pygame.K_ESCAPE: self._buf=self._p.name; self._editing=False
            elif key==pygame.K_BACKSPACE: self._buf=self._buf[:-1]
            elif uc and uc.isprintable() and len(self._buf)<18: self._buf+=uc
            return None
        if key==pygame.K_e: self._editing=True; self._buf=self._p.name; self._sound.play("blip")
        elif key in (pygame.K_UP, pygame.K_w): self._scroll=max(0, self._scroll-18)
        elif key in (pygame.K_DOWN, pygame.K_s): self._scroll+=18
        elif key in (pygame.K_ESCAPE,pygame.K_BACKSPACE): return "back"
        return None

    def draw(self, surf):
        bg = _BG.get("profile")
        if bg:
            surf.blit(bg, (0, 0))
            if not hasattr(self, "_profile_ov"):
                self._profile_ov = pygame.Surface((BASE_W, BASE_H), pygame.SRCALPHA)
                self._profile_ov.fill((0, 0, 0, 160))
            surf.blit(self._profile_ov, (0, 0))
        else:
            surf.fill(PUP_DARK)
        self._draw_header(surf, "PROFILE", PUP_GOLD)
        if not hasattr(self, "_scroll"): self._scroll = 0
        if not hasattr(self, "_ach_scroll"): self._ach_scroll = 0
        if not hasattr(self, '_canvas') or self._canvas is None:
            self._canvas = pygame.Surface((BASE_W, 1200), pygame.SRCALPHA)
        canvas = self._canvas
        canvas.fill((0, 0, 0, 0))
        sy = -self._scroll

        C = canvas;
        o = sy
        if not hasattr(self, "_name_card_cache"):
            self._name_card_cache = pygame.Surface((BASE_W - 80, 68), pygame.SRCALPHA)
            self._name_card_cache.fill((22, 10, 36, 230))
        C.blit(self._name_card_cache, (40, 76 + o))
        pygame.draw.rect(C, PUP_GOLD, (40, 76 + o, BASE_W - 80, 68), 2, border_radius=8)
        pygame.draw.rect(C, PUP_MAROON, (40, 76 + o, 5, 68))
        px(C, "PLAYER NAME", 11, PUP_GOLD, 56, 84 + o)
        if self._editing:
            pygame.draw.rect(C, (20, 14, 40), (56, 98 + o, 300, 28), border_radius=4)
            pygame.draw.rect(C, PUP_GOLD, (56, 98 + o, 300, 28), 2, border_radius=4)
            px(C, self._buf + ("_" if self._tick % 30 < 15 else " "), 18, WHITE, 64, 104 + o)
        else:
            px(C, self._p.name, 22, PUP_CREAM, 56, 98 + o)
        px(C, "E = edit name", 11, (120, 100, 160), 56, 132 + o)

        sw2 = (BASE_W - 80) // 3
        stat_items = [
            ("GAMES PLAYED", str(self._p.total_games), (180, 160, 220), PUP_MAROON),
            ("STORY PROGRESS", f"{self._p.story_progress}/{len(STORY_LEVELS)}", (120, 200, 255), (40, 80, 160)),
            ("BEST SCORE", str(self._p.high_scores.get("Hard", 0)), PUP_GOLD, (100, 70, 0)),
        ]
        if not hasattr(self, "_stat_card_cache"):
            self._stat_card_cache = {}
        for i, (lbl, val, col, accent) in enumerate(stat_items):
            sx2 = 40 + i * sw2
            _sc_key = (sw2 - 8, 72)
            if _sc_key not in self._stat_card_cache:
                _sc2 = pygame.Surface((sw2 - 8, 72), pygame.SRCALPHA)
                _sc2.fill((22, 10, 36, 230))
                self._stat_card_cache[_sc_key] = _sc2
            C.blit(self._stat_card_cache[_sc_key], (sx2, 152 + o))
            pygame.draw.rect(C, col, (sx2, 152 + o, sw2 - 8, 72), 2, border_radius=8)
            pygame.draw.rect(C, col, (sx2, 152 + o, sw2 - 8, 5), border_radius=8)
            px(C, lbl, 10, col, sx2 + (sw2 - 8) // 2, 162 + o, center=True)
            px(C, val, 20, WHITE, sx2 + (sw2 - 8) // 2, 178 + o, center=True)
        pygame.draw.line(C, PUP_GOLD, (40, 236 + o), (BASE_W - 40, 236 + o), 1)
        px(C, "HIGH SCORES", 12, PUP_GOLD, 56, 242 + o)
        dc = {"Easy": (100, 255, 150), "Medium": (255, 220, 50), "Hard": (255, 80, 80), "Insane": (200, 60, 220)}
        for i, (d, sc3) in enumerate(self._p.high_scores.items()):
            ry = 260 + i * 28 + o
            pygame.draw.rect(C, (22, 10, 36), (40, ry, BASE_W - 80, 24))
            pygame.draw.rect(C, dc.get(d, WHITE), (40, ry, 4, 24))
            px(C, d, 13, dc.get(d, WHITE), 56, ry + 5)
            px(C, f"{sc3:,}", 14, WHITE, 220, ry + 5)
        pygame.draw.line(C, PUP_GOLD, (40, 380 + o), (BASE_W - 40, 380 + o), 1)
        px(C, "RECENT RESULTS", 12, PUP_GOLD, 56, 386 + o)
        rank_cols = {"S": (255, 215, 0), "A": (80, 220, 200), "B": (80, 200, 255),
                     "C": (255, 220, 50), "D": (255, 140, 50), "F": (200, 60, 60)}
        for i, rec in enumerate(reversed(self._p.history[-6:])):
            ry = 404 + i * 26 + o
            pygame.draw.rect(C, (28, 12, 40) if i % 2 == 0 else (18, 8, 28), (40, ry, BASE_W - 80, 22))
            rc = rank_cols.get(rec["rank"], WHITE)
            pygame.draw.rect(C, rc, (40, ry, 4, 22))
            px(C, rec["rank"], 14, rc, 56, ry + 3)
            px(C, f"{rec['score']:>10,}", 12, WHITE, 90, ry + 4)
            px(C, f"{rec['accuracy']:>5.1f}%", 12, (180, 220, 180), 260, ry + 4)
            px(C, rec["difficulty"], 12, dc.get(rec["difficulty"], WHITE), 360, ry + 4)
            px(C, rec.get("song", "")[:24], 11, (160, 140, 180), 460, ry + 4)
        ach_y = 404 + min(6, len(self._p.history)) * 26 + 20 + o
        pygame.draw.line(C, PUP_GOLD, (40, ach_y), (BASE_W - 40, ach_y), 1)
        px(C, "ACHIEVEMENTS", 12, PUP_GOLD, 56, ach_y + 8)
        ach = getattr(self._p, "achievements", [])
        ach_row_h = 22
        for ai, ach_item in enumerate(ach):
            row_y = ach_y + 24 + ai * ach_row_h
            if ai % 2 == 0:
                pygame.draw.rect(C, (28, 12, 40), (40, row_y, BASE_W - 80, ach_row_h - 2))
            pygame.draw.rect(C, (80, 180, 80), (40, row_y, 4, ach_row_h - 2))
            px(C, f"★ {ach_item}", 11, (180, 230, 180), 56, row_y + 4)
        if not ach:
            px(C, "None yet", 12, (120, 100, 140), 56, ach_y + 24)
        clip_rect = pygame.Rect(0, 68, BASE_W, BASE_H - 68 - 44)
        old_clip = surf.get_clip()
        surf.set_clip(clip_rect)
        surf.blit(canvas, (0, 0))
        surf.set_clip(old_clip)
        self._draw_footer(surf, "↑↓ / scroll to navigate    E = edit name    ESC back", (80, 65, 100))

class MusicLibraryView(BaseView):
    def __init__(self,sound,music):
        super().__init__(sound); self._music=music; self._files=[]; self._sel=0
        self._scroll=0; self._preview=None; self._status=""; self._status_t=0; self.refresh()

    def refresh(self):
        seen=set(); self._files=[]
        for f in self._music.scan_music_dir():
            if f not in seen: self._files.append(f); seen.add(f)
        for f in _scan_audio_files():
            if f not in seen: self._files.append(f); seen.add(f)
        self._sel=min(self._sel,max(0,len(self._files)-1))
        self._status=f"{len(self._files)} track(s) found"; self._status_t=120

    def _clamp(self):
        vis=14
        if self._sel<self._scroll: self._scroll=self._sel
        elif self._sel>=self._scroll+vis: self._scroll=self._sel-vis+1

    def handle_keydown(self,key,uc=""):
        if key in (pygame.K_UP,pygame.K_w): self._sel=max(0,self._sel-1); self._clamp(); self._sound.play("blip")
        elif key in (pygame.K_DOWN,pygame.K_s): self._sel=min(len(self._files)-1,self._sel+1); self._clamp(); self._sound.play("blip")
        elif key==pygame.K_RETURN: self._play()
        elif key==pygame.K_r: self.refresh()
        elif key==pygame.K_u and IS_WEB: self._status=self._web_add_song(); self._status_t=400
        elif key==pygame.K_x: self._music.stop(); self._preview=None; self._status="Stopped."; self._status_t=80
        elif key in (pygame.K_ESCAPE,pygame.K_BACKSPACE): self._music.stop(); return "back"
        return None

    def _play(self):
        if not self._files: return
        path=self._files[self._sel]
        if self._music.load_file(path): self._music.play(0); self._preview=path; self._status=f"Playing: {os.path.basename(path)}"; self._status_t=180

    def _on_update(self,dt):
        if self._status_t>0: self._status_t-=1
        got=self._web_poll_song()
        if got:
            status,value=got
            if status=="ok":
                self.refresh()
                if value in self._files: self._sel=self._files.index(value); self._clamp()
                self._status=f"Added: {os.path.basename(value)}  (ENTER to play)"; self._status_t=240
            elif status!="cancel":
                self._status=value or "No file chosen."; self._status_t=240

    def draw(self,surf):
        surf.fill((8,5,18)); self._draw_header(surf,"MUSIC LIBRARY",UI_ACCENT_LITE)
        if not self._files:
            px(surf,"No songs yet. Press U to add one from your device." if IS_WEB else "No audio files found.",15,(130,100,80),BASE_W//2,BASE_H//2,center=True)
        else:
            rh=36; ly=72; vis=14
            for vi in range(vis):
                fi=self._scroll+vi
                if fi>=len(self._files): break
                path=self._files[fi]; name=os.path.basename(path); is_sel=(fi==self._sel); ry=ly+vi*rh
                if not hasattr(self, "_row_cache"): self._row_cache = {}
                _rk = ("sel" if is_sel else "norm", BASE_W - 80, rh - 4)
                if _rk not in self._row_cache:
                    _rs = pygame.Surface((BASE_W - 80, rh - 4), pygame.SRCALPHA)
                    _rs.fill((50, 10, 18, 220) if is_sel else (18, 5, 8, 180))
                    self._row_cache[_rk] = _rs
                surf.blit(self._row_cache[_rk], (40, ry))
                if is_sel:
                    pygame.draw.rect(surf,PUP_GOLD,(40,ry,BASE_W-80,rh-4),2,border_radius=6)
                    pygame.draw.rect(surf,PUP_MAROON,(40,ry,6,rh-4))
                px(surf,("♪ " if path==self._preview else "  ")+name[:60],15,UI_ACCENT_LITE if is_sel else (180,170,200),56,ry+8)
        self._draw_status(surf,self._status,self._status_t,UI_ACCENT_LITE)
        self._draw_footer(surf,("U add song from device    " if IS_WEB else "")+"↑↓ select    ENTER play    X stop    R refresh    ESC back",(60,50,100))

class SettingsView(BaseView):
    OPTIONS = [("Fullscreen", "fullscreen", "toggle"), ("Master Volume", "volume", "slider"),
               ("Scroll Speed", "scroll_speed", "slider"), ("Note Speed Mult", "note_speed", "slider"),
               ("Lanes (gameplay)", "lanes", "slider")]
    def __init__(self,profile,sound,display):
        super().__init__(sound); self._p=profile; self._d=display
        self._sel=0; self._fs=display.fullscreen
        self._vol=getattr(profile,"volume",80); self._spd=getattr(profile,"scroll_speed",1)
        self._nspd = getattr(profile, "note_speed", 1.0)
        self._lanes = getattr(profile, "lanes", 6)

    def _save(self):
        self._p.volume = self._vol;
        self._p.scroll_speed = self._spd
        self._p.note_speed = self._nspd;
        self._p.lanes = self._lanes
        self._p.save();
        pygame.mixer.music.set_volume(self._vol / 100)

    def handle_keydown(self,key,uc=""):
        if key in (pygame.K_UP,pygame.K_w): self._sel=(self._sel-1)%len(self.OPTIONS); self._sound.play("blip")
        elif key in (pygame.K_DOWN,pygame.K_s): self._sel=(self._sel+1)%len(self.OPTIONS); self._sound.play("blip")
        elif key==pygame.K_LEFT: self._adjust(-1); self._sound.play("blip")
        elif key==pygame.K_RIGHT: self._adjust(1); self._sound.play("blip")
        elif key==pygame.K_RETURN: self._adjust(1); self._sound.play("blip")
        elif key in (pygame.K_ESCAPE,pygame.K_BACKSPACE): self._save(); return "back"
        return None

    def _adjust(self,d):
        _,name,_k=self.OPTIONS[self._sel]
        if name=="fullscreen": self._d.toggle_fullscreen(); self._fs=self._d.fullscreen
        elif name=="volume": self._vol=max(0,min(100,self._vol+d*5)); pygame.mixer.music.set_volume(self._vol/100); self._p.volume=self._vol; return
        elif name=="scroll_speed": self._spd=max(1,min(20,self._spd+d)); self._p.scroll_speed=self._spd
        elif name == "note_speed":
            self._nspd = round(max(0.5, min(2.0, self._nspd + d * 0.1)), 1); self._p.note_speed = self._nspd
        elif name == "lanes":
            self._lanes = max(1, min(8, self._lanes + d))
            self._p.lanes = self._lanes
            import bp as _bp_mod
            _bp_mod.LANES = self._lanes
            _bp_mod.COLUMNS = _bp_mod._build_columns(self._lanes)
            _bp_mod.DIFFICULTY_TO_LANES = {k: self._lanes for k in _bp_mod.DIFFICULTY_TO_LANES}
        self._p.save()

    def handle_click(self,pos,screen_size=None):
        mx,my=pos
        if screen_size: mx=int(round(mx*BASE_W/max(screen_size[0],1))); my=int(round(my*BASE_H/max(screen_size[1],1)))
        rh=64; ly=90
        for i in range(len(self.OPTIONS)):
            ry=ly+i*rh
            if ry<=my<=ry+rh:
                if self._sel!=i: self._sel=i; self._sound.play("blip"); return None
                self._adjust(-1 if mx<BASE_W//2 else 1); return None
        return None

    def draw(self,surf):
        surf.fill(PUP_DARK); self._draw_header(surf,"SETTINGS",PUP_GOLD)
        rh=64; ly=90
        for i,(label,name,_k) in enumerate(self.OPTIONS):
            ry=ly+i*rh; is_sel=(i==self._sel)
            if not hasattr(self, "_row_cache"): self._row_cache = {}
            _rk = ("sel" if is_sel else "norm", BASE_W - 80, rh - 6)
            if _rk not in self._row_cache:
                _rs = pygame.Surface((BASE_W - 80, rh - 6), pygame.SRCALPHA)
                _rs.fill((50, 10, 18, 220) if is_sel else (18, 5, 8, 180))
                self._row_cache[_rk] = _rs
            surf.blit(self._row_cache[_rk], (40, ry))
            if is_sel:
                pygame.draw.rect(surf,PUP_GOLD,(40,ry,BASE_W-80,rh-6),2,border_radius=8)
                pygame.draw.rect(surf,PUP_MAROON,(40,ry,6,rh-6))
            px(surf,label,20,PUP_GOLD if is_sel else (180,160,160),70,ry+10)
            val_map = {"fullscreen": ("ON", (100, 255, 150)) if self._fs else ("OFF", (255, 100, 100)),
                       "volume": (f"{self._vol}%", (255, 220, 100)), "scroll_speed": (str(self._spd), (100, 200, 255)),
                       "note_speed": (f"{self._nspd:.1f}x", (180, 255, 150)),
                       "lanes": (str(self._lanes), (255, 200, 100))}
            val_str,val_col=val_map.get(name,("",WHITE))
            if is_sel:
                px(surf,"◄",16,(180,180,255),BASE_W-280,ry+18)
                px(surf,val_str,20,val_col,BASE_W-200,ry+10,center=True)
                px(surf,"►",16,(180,180,255),BASE_W-130,ry+18)
            else: px(surf,val_str,20,val_col,BASE_W-200,ry+10,center=True)
        self._draw_footer(surf,"↑↓ select    ◄► adjust    ESC save & back",(80,65,100))

TUTORIAL_STEPS = [
    {"title": "WELCOME TO BEATSTRIKE",
     "body": "A rhythm game where you hit notes as they reach the line.\nPress ENTER or SPACE to continue.",
     "highlight": None},
    {"title": "THE LANES",
     "body": "6 lanes fall from the top.\nEach lane has a key: A  S  D  F  G  H",
     "highlight": "lanes"},
    {"title": "HIT THE NOTE",
     "body": "Press the key when the note reaches\nthe glowing line at the bottom.",
     "highlight": "hitline"},
    {"title": "TIMING",
     "body": "SICK! = perfect timing  (+400 pts)\nGOOD  = close enough   (+100 pts)\nMISS  = too early/late  (health -)",
     "highlight": "timing"},
    {"title": "HEALTH BAR",
     "body": "The bar at the top shows your health.\nHit notes to gain health.\nMiss notes and it drains. Reach 0 = game over.",
     "highlight": "health"},
    {"title": "THE TUG-OF-WAR BAR",
     "body": "One bar. Two sides pulling.\nHit notes to drag it LEFT toward you.\nMiss or wait and the enemy drags it RIGHT.\nFill your side completely to win!",
     "highlight": "health"},
    {"title": "COMBO STRATEGY",
     "body": "Every SICK! hit earns 400 pts x your combo.\nA 50x combo triples your score rate.\nOne miss resets it to zero — stay focused, Iskolar!",
     "highlight": "combo"},
    {"title": "STORY MODE",
     "body": "In Story, you fight enemies.\nDepleting the enemy HP bar wins the stage.\nYour HP drains on misses — don't lose it all!",
     "highlight": "health"},
    {"title": "READY, ISKOLAR!",
     "body": "Ikaw na ang bahala.\nGood luck — press ENTER to start playing!\nMabuhay ang mga Iskolar ng Bayan!",
     "highlight": None},
]

class TutorialView(BaseView):
    def __init__(self,sound):
        super().__init__(sound); self._step=0; self._done=False
        self._note_y=float(BASE_H); self._note_lane=0

    @property
    def done(self): return self._done

    def handle_keydown(self,key,uc=""):
        if key in (pygame.K_RETURN,pygame.K_SPACE,pygame.K_z): self._advance()
        elif key in (pygame.K_ESCAPE,pygame.K_BACKSPACE): self._done=True

    def _advance(self):
        self._sound.play("blip"); self._step+=1; self._tick=0; self._note_y=float(-NOTE_H)
        if self._step>=len(TUTORIAL_STEPS): self._done=True

    def _on_update(self,dt):
        self._note_y+=3.5
        if self._note_y>BASE_H+NOTE_H: self._note_y=float(-NOTE_H); self._note_lane=(self._note_lane+1)%LANES

    def draw(self,surf):
        if self._step>=len(TUTORIAL_STEPS): return
        step=TUTORIAL_STEPS[self._step]; bw=BASE_W//LANES; surf.fill((10,6,20))
        if not hasattr(self,"_lane_tints"):
            self._lane_tints=[]
            for i in range(LANES):
                r,g,b=LANE_COLORS[i]; t=pygame.Surface((bw,BASE_H),pygame.SRCALPHA); t.fill((r,g,b,8)); self._lane_tints.append(t)
        for i,t in enumerate(self._lane_tints): surf.blit(t,(i*bw,0)); pygame.draw.line(surf,(40,35,55),(i*bw,0),(i*bw,BASE_H),1)
        hl=UI_ACCENT if step["highlight"]=="hitline" else (80,70,100)
        pygame.draw.line(surf,hl,(0,HIT_LINE_Y),(BASE_W,HIT_LINE_Y),3)
        r,g,b=LANE_COLORS[self._note_lane]; cx=self._note_lane*bw+bw//2
        draw_heart(surf,cx,int(self._note_y),NOTE_W,(r,g,b))
        for i in range(LANES):
            r2,g2,b2=LANE_COLORS[i]; cx2=i*bw+bw//2
            px(surf,LANE_KEY_LABELS[i],18,(r2,g2,b2) if step["highlight"]=="lanes" else (r2//2+60,g2//2+60,b2//2+60),cx2,HIT_LINE_Y+10,center=True)
        tot=len(TUTORIAL_STEPS); ds=20; dx0=BASE_W//2-(tot*ds)//2
        for i in range(tot): pygame.draw.circle(surf,UI_ACCENT if i==self._step else (50,40,70),(dx0+i*ds,30),5)
        cw2,ch2=700,240; cx2=(BASE_W-cw2)//2; cy2=BASE_H//2-ch2//2-20
        card=pygame.Surface((cw2,ch2),pygame.SRCALPHA); card.fill((14,10,28,220)); surf.blit(card,(cx2,cy2))
        pygame.draw.rect(surf,UI_ACCENT,(cx2,cy2,cw2,ch2),2,border_radius=10)
        sl=px_font(12).render(f"Step {self._step+1} of {tot}",False,(100,90,130)); surf.blit(sl,(BASE_W//2-sl.get_width()//2,cy2+4))
        px(surf,step["title"],22,UI_ACCENT,BASE_W//2,cy2+22,center=True)
        pygame.draw.line(surf,UI_ACCENT,(cx2+20,cy2+52),(cx2+cw2-20,cy2+52),1)
        for li,line in enumerate(step["body"].split("\n")):
            px(surf,line,18,WHITE,BASE_W//2,cy2+68+li*32,center=True)
        if (self._tick//30)%2==0:
            hint="ENTER / SPACE  to continue" if self._step<tot-1 else "ENTER  to play!"
            px(surf,hint,14,UI_ACCENT_LITE,BASE_W//2,cy2+ch2-22,center=True)
        self._draw_footer(surf,"ESC = skip tutorial",(60,50,80))





class PrePlayView(BaseView):
    def __init__(self,sound,difficulty="Medium"):
        super().__init__(sound); self.difficulty=difficulty; self._files=[]; self._sel=0
        self._scroll=0; self._preview=None; self.imported_path=None
        self._status=""; self._status_t=0; self._refresh()

    def _refresh(self):
        self._files=_scan_audio_files()
        self._sel=min(self._sel,max(0,len(self._files)-1))
        self._status=f"{len(self._files)} audio file(s) found" if self._files else "No audio files found."
        self._status_t=200

    def _clamp(self):
        vis=12
        if self._sel<self._scroll: self._scroll=self._sel
        elif self._sel>=self._scroll+vis: self._scroll=self._sel-vis+1

    def handle_keydown(self,key,uc=""):
        n=len(self._files)
        if key in (pygame.K_UP,pygame.K_w): self._sel=max(0,self._sel-1); self._clamp(); self._sound.play("blip")
        elif key in (pygame.K_DOWN,pygame.K_s): self._sel=min(max(0,n-1),self._sel+1); self._clamp(); self._sound.play("blip")
        elif key==pygame.K_RETURN:
            if self._files:
                path=self._files[self._sel]
                try: pygame.mixer.music.load(path); self.imported_path=path; self._sound.play("blip"); return path
                except pygame.error as e: self._status=f"Failed: {e}"; self._status_t=200
        elif key==pygame.K_p:
            if self._files:
                try: pygame.mixer.music.load(self._files[self._sel]); pygame.mixer.music.play(); self._preview=self._files[self._sel]
                except pygame.error: pass
        elif key==pygame.K_s: pygame.mixer.music.stop(); self._preview=None
        elif key==pygame.K_r: self._refresh(); self._status="Refreshed."; self._status_t=120
        elif key==pygame.K_u and IS_WEB: self._status=self._web_add_song(); self._status_t=400
        elif key in (pygame.K_ESCAPE,pygame.K_BACKSPACE): pygame.mixer.music.stop(); return "back"
        return None

    def handle_click(self,pos):
        mx,my=pos; ly=142; rh=28; vis=12; ry0=ly+30
        for vi in range(vis):
            fi=self._scroll+vi
            if fi>=len(self._files): break
            ry=ry0+vi*rh
            if ry<=my<=ry+rh and 48<=mx<=BASE_W-48:
                if self._sel==fi:
                    r=self.handle_keydown(pygame.K_RETURN)
                    if r and r!="back": return r
                else: self._sel=fi; self._clamp(); self._sound.play("blip")
                return None
        return None

    def handle_scroll(self,dy):
        self._sel=max(0,min(max(0,len(self._files)-1),self._sel-dy)); self._clamp()

    def _on_update(self,dt):
        if self._status_t>0: self._status_t-=1
        got=self._web_poll_song()
        if got:
            status,value=got
            if status=="ok":
                self._refresh()
                if value in self._files: self._sel=self._files.index(value); self._clamp()
                self._status=f"Added: {os.path.basename(value)}  (ENTER to use)"; self._status_t=240
            elif status!="cancel":
                self._status=value or "No file chosen."; self._status_t=240

    def draw(self,surf):
        bg = _BG.get("training")
        if bg:
            surf.blit(bg, (0, 0))
            if not hasattr(self, "_bg_ov"):
                self._bg_ov = pygame.Surface((BASE_W, BASE_H), pygame.SRCALPHA)
                self._bg_ov.fill((0, 0, 0, 140))
            surf.blit(self._bg_ov, (0, 0))
        else:
            surf.fill(PUP_DARK)
        dc=DIFF_COLS.get(self.difficulty,(180,180,180))
        self._draw_header(surf,"TRAINING MODE",dc)
        if not hasattr(self, "_badge_cache"):
            self._badge_cache = pygame.Surface((340, 56), pygame.SRCALPHA);
            self._badge_cache.fill((28, 8, 14, 220))
        surf.blit(self._badge_cache, (40, 76))
        pygame.draw.rect(surf,PUP_GOLD,(40,76,340,56),2,border_radius=8)
        px(surf,"DIFFICULTY",11,PUP_GOLD,56,84); px(surf,self.difficulty.upper(),22,dc,56,98)
        px(surf,"∞  Infinite health",12,(120,200,120),220,98)
        ly = 142;
        lh = BASE_H - ly - 44
        if not hasattr(self, "_lp_cache") or self._lp_cache.get_height() != lh:
            _lp = pygame.Surface((BASE_W - 80, lh), pygame.SRCALPHA);
            _lp.fill((28, 8, 14, 220))
            self._lp_cache = _lp
        surf.blit(self._lp_cache, (40, ly))
        pygame.draw.rect(surf, PUP_GOLD, (40, ly, BASE_W - 80, lh), 2, border_radius=8)
        px(surf,"SELECT A SONG",13,PUP_GOLD,56,ly+8)
        pygame.draw.line(surf,PUP_GOLD,(56,ly+24),(BASE_W-56,ly+24),1)
        if not self._files:
            px(surf,"No audio files found.",14,PUP_MAROON_L,BASE_W//2,ly+lh//2,center=True)
        else:
            ry0=ly+30; rh=28; vis=(lh-36)//rh
            for vi in range(vis):
                fi=self._scroll+vi
                if fi>=len(self._files): break
                path=self._files[fi]; name=os.path.basename(path); is_sel=(fi==self._sel); ry=ry0+vi*rh
                if ry+rh>ly+lh-4: break
                if not hasattr(self, "_row_cache"): self._row_cache = {}
                _rk = ("sel" if is_sel else "norm", BASE_W - 96, rh - 2)
                if _rk not in self._row_cache:
                    _rs = pygame.Surface((BASE_W - 96, rh - 2), pygame.SRCALPHA)
                    _rs.fill((50, 10, 18, 200) if is_sel else (18, 5, 8, 160))
                    self._row_cache[_rk] = _rs
                surf.blit(self._row_cache[_rk], (48, ry))
                if is_sel:
                    pygame.draw.rect(surf,PUP_GOLD,(48,ry,BASE_W-96,rh-2),1,border_radius=4)
                    pygame.draw.rect(surf,PUP_MAROON,(48,ry,4,rh-2))
                icon="► " if path==self._preview else ("✔ " if path==self.imported_path else "  ")
                px(surf,icon+name,13,PUP_GOLD if is_sel else PUP_CREAM,60,ry+7)
        self._draw_status(surf,self._status,self._status_t,PUP_GOLD)
        self._draw_footer(surf,("U add song from device    " if IS_WEB else "")+"↑↓ select    ENTER import    P preview    S stop    SPACE skip & play    ESC back",(100,80,20))

class CreditsView(BaseView):
    TEAM = [
        ("BEATSTRIKE", "rhythm game", PUP_GOLD),
        ("", "", None),
        ("DEVELOPED BY", "", (180, 160, 220)),
        ("Jaron Aldrrie Dandan", "Team Leader", PUP_GOLD),
        ("Angel Murillon", "QA", (100, 200, 255)),
        ("Ashlee Gabriel", "Developer", (100, 200, 255)),
        ("Junysza Masarate", "Project Manager", (100, 200, 255)),
        ("Xanthe Garcia", "Arts & Sprites", (100, 200, 255)),
        ("Ralph Matthew M. Medina", "Wildcard / Developer", (100, 200, 255)),
        ("", "", None),
        ("PRESENTED TO", "", (180, 160, 220)),
        ("Miss Julie An Adio", "", PUP_GOLD),
        ("", "", None),
        ("Polytechnic University", "of the Philippines Paranaque", PUP_GOLD),
        ("", "", None),
        ("Mula sa yo", "Para sa bayan!", PUP_MAROON_L),
    ]

    def __init__(self, sound, music=None, audio_file=""):
        super().__init__(sound)
        self._scroll = 0.0
        self._auto_scroll = True
        if music and audio_file and os.path.isfile(audio_file):
            try:
                music.load_file(audio_file)
                music.play(loops=-1)
            except Exception:
                pass

    def handle_keydown(self, key, uc=""):
        if key in (pygame.K_ESCAPE, pygame.K_BACKSPACE, pygame.K_RETURN):
            return "back"
        if key in (pygame.K_UP, pygame.K_w):
            self._scroll = max(0, self._scroll - 20)
            self._auto_scroll = False
        if key in (pygame.K_DOWN, pygame.K_s):
            self._scroll += 20
            self._auto_scroll = False
        return None

    def _on_update(self, dt):
        if self._auto_scroll:
            self._scroll += 30 * dt

    def draw(self, surf):
        surf.fill(PUP_DARK)
        self._draw_header(surf, "CREDITS", PUP_GOLD)

        cy = 90 - int(self._scroll)

        for name, role, col in self.TEAM:
            if col is None:
                cy += 24
                continue
            if name == "" and role == "":
                cy += 24
                continue

            if cy > BASE_H - 44:
                break
            if cy < 60:
                if role:
                    cy += 52
                else:
                    cy += 34
                continue

            if not role:
                is_special = (name == "Miss Julie An Adio")
                font_size = 32 if is_special else 14
                if not is_special:
                    pygame.draw.line(surf, PUP_GOLD,
                                     (BASE_W // 2 - 200, cy + 8),
                                     (BASE_W // 2 + 200, cy + 8), 1)
                px(surf, name, font_size, col, BASE_W // 2, cy - 6, center=True)
                if not is_special:
                    pygame.draw.line(surf, PUP_GOLD,
                                     (BASE_W // 2 - 200, cy + 10),
                                     (BASE_W // 2 + 200, cy + 10), 1)
                cy += 52 if is_special else 34
            else:

                px(surf, name, 20, col, BASE_W // 2, cy, center=True)

                px(surf, role, 13, (160, 140, 180), BASE_W // 2, cy + 24, center=True)
                cy += 52

        total_h = len(self.TEAM) * 52 + BASE_H
        if self._scroll >= total_h - BASE_H + 90:
            self._auto_scroll = False
            if (self._tick // 30) % 2 == 0:
                px(surf, "ENTER / ESC  to go back", 14, PUP_GOLD,
                   BASE_W // 2, BASE_H - 60, center=True)

        pass


class Game:
    def __init__(self):
        self.display = DisplayManager()
        self._running = True
        self._paused = False
        _prime_bg_cache(); preload_fonts()
        surf=self.display.surf; _draw_loading(surf); self.display.flip(); pygame.event.pump()
        self.clock=pygame.time.Clock()
        self.music=MusicEngine(); self.sound=SoundManager(); self.profile=Profile()
        import bp as _bp
        _bp.AUDIO_OFFSET_MS = getattr(self.profile, "audio_offset_ms", 0)
        _bp.SyncManager._OFFSET_PRECOMPUTED = _bp.AUDIO_OFFSET_MS / 1000.0
        _bp.LANES = max(1, min(8, getattr(self.profile, "lanes", 6)))
        _bp.COLUMNS = _bp._build_columns(_bp.LANES)
        _bp.DIFFICULTY_TO_LANES = {k: _bp.LANES for k in _bp.DIFFICULTY_TO_LANES}
        pygame.mixer.music.set_volume(getattr(self.profile,"volume",80)/100.0)
        self._level_starting = False
        self.state = "menu";
        self.diff = "Medium"
        self._level = None;
        self._result = None;
        self._level_view = LevelView()
        self._menu=MenuView(self.sound)
        self._profile_v=ProfileView(self.profile,self.sound)
        self._story_v=None; self._library=ChartLibraryView(self.sound)
        self._creator=ChartCreatorView(self.sound)
        self._preplay_v=PrePlayView(self.sound,difficulty=self.diff)
        self._dialogue_v=None; self._story_mode=False; self._story_idx=0
        self._tutorial_v=None; self._music_lib_v=None
        self._settings_v=None; self._credits_v=None
        self._pending_story_idx=None; self._loading_done=False
        self._loading_start_t=None; self._loading_frames=0; self._post_load_state="menu"
        self._level_starting=False
        if not self.profile.tutorial_done:
            self._tutorial_v=TutorialView(self.sound); self.state="tutorial"


    def _frame(self)->None:
        dt=self.clock.tick(FPS)/1000.0
        self._handle_events()
        self._update_with_dt(dt)
        self._draw()
        self.display.flip()

    def run(self)->None:
        while self._running:
            self._frame()
        pygame.quit()

    async def run_async(self)->None:
        """Same loop as run(), but yields to the browser every frame (pygbag)."""
        import asyncio
        while self._running:
            self._frame()
            await asyncio.sleep(0)
        pygame.quit()


    def _start_level(self, story_idx=None) -> None:
        if getattr(self, "_level_starting", False):
            return
        self._level_starting = True
        _idx = story_idx
        self._pending_story_idx = None
        try:
            pygame.mixer.music.stop()
            if _idx is not None:
                self._start_story_level(_idx)
            else:
                self._start_training_level()
            self._level_view = LevelView()
            self._maybe_show_pre_dialogue(_idx)
        except Exception as e:
            import traceback
            traceback.print_exc()
            self.state = "menu"
        finally:
            self._level_starting = False



    def _start_story_level(self,idx:int)->None:
        self._story_mode=True; self._story_idx=idx
        self._level=self._make_level("story",idx)
        if self._level is None: raise RuntimeError(f"_make_level returned None idx={idx}")
        self._level.health_bar.value = 80.0
        self._level._story_miss_scale = 0.4
        self._level._cached_miss_cost = (
                self._level.health_bar.effective_miss_cost * 0.4)

    def _start_training_level(self)->None:
        self._story_mode=False; self._level=self._make_level("training")

    def _make_level(self,mode:str,story_idx:int=0)->"LevelState":
        _spd_mult=getattr(self.profile,"note_speed",1.0)
        _lane_count = max(1, min(8, getattr(self.profile, "lanes", 6)))
        _owned=getattr(self.profile,"owned_upgrades",[])
        if mode == "story":
            if story_idx >= len(STORY_LEVELS):
                raise RuntimeError(f"story_idx {story_idx} out of range")
            lv = STORY_LEVELS[story_idx]
            bg=self._parse_bg(lv.get("bg"))
            from bp import STORY_LEVEL_GENS as _SLG
            _per_level_strategy = (_SLG[story_idx]["strategy"]
                                   if 0 <= story_idx < len(_SLG)
                                   else _diff_pattern(lv["diff"]))
            enemy = Enemy(name=lv["enemy"], difficulty=lv["diff"],
                          pattern_style=_per_level_strategy)
            audio=self.profile.story_audio.get(str(story_idx),lv.get("audio_file",""))
            # BPM: prefer a value authored in dialogue.json; otherwise detect it
            # (cached, and a cheap no-op without librosa/audio). Detecting in a
            # background thread with a 150 ms wait made the result a race, and
            # threads don't exist in the browser.
            _bpm = lv.get("bpm") or (
                120.0 if IS_WEB else detect_bpm(audio, default=120.0))
            song = Song(title=lv["name"], bpm=float(_bpm), audio_file=audio, difficulty=lv["diff"])
            _scroll = getattr(self.profile, "scroll_speed", 6)
            song.chart.scroll_speed = round(_scroll * _spd_mult, 2)
            import bp as _bp_mod
            _bp_mod.LANES = _lane_count
            _bp_mod.COLUMNS = _bp_mod._build_columns(_lane_count)
            _bp_mod.DIFFICULTY_TO_LANES = {k: _lane_count for k in _bp_mod.DIFFICULTY_TO_LANES}
            lvl = LevelState(difficulty=lv["diff"], sound=self.sound, music=self.music,
                             level_name=lv["name"], enemy=enemy, song=song, audio_file=audio,
                             story_level=story_idx, bg_color=bg,
                             pattern_style=_diff_pattern(lv["diff"], story=True, story_idx=story_idx))
            lvl._setup_sprites()
            lvl.notes.sort(key=lambda n: n.data.time_stamp)
            lvl.player.name = self.profile.name
            return lvl
        else:
            imported=getattr(self._preplay_v,"imported_path",None) or ""
            chars={"Easy":"Mat","Medium":"Scott","Hard":"Vox","Insane":"???"}
            enemy=Enemy(name=chars.get(self.diff,"Mat"),difficulty=self.diff,
                        pattern_style=_diff_pattern(self.diff))
            empty = Chart(bpm=120, scroll_speed=3.0, lanes=_lane_count);
            empty.notes = []
            _scroll=getattr(self.profile,"scroll_speed",6)
            song=Song(title=f"{self.diff} Training",bpm=120,audio_file=imported,difficulty=self.diff)
            song.chart=empty; song.chart.scroll_speed=round(_scroll*_spd_mult,2)
            import bp as _bp_mod
            _bp_mod.LANES = _lane_count
            _bp_mod.COLUMNS = _bp_mod._build_columns(_lane_count)
            _bp_mod.DIFFICULTY_TO_LANES = {k: _lane_count for k in _bp_mod.DIFFICULTY_TO_LANES}
            lvl = LevelState(difficulty=self.diff, sound=self.sound, music=self.music,
                           level_name=f"{self.diff} Training",enemy=enemy,song=song,
                           audio_file=imported,custom_mode=True,training_mode=True)
            lvl._setup_sprites()
            lvl.notes.sort(key=lambda n: n.data.time_stamp)
            lvl.player.name = self.profile.name
            return lvl

    def _parse_bg(self,raw,default=(0,0,0))->tuple:
        if isinstance(raw,(list,tuple)) and len(raw)>=3:
            return tuple(int(v)for v in raw[:3])
        return default

    def _maybe_show_pre_dialogue(self,story_idx)->None:
        if story_idx is None: self.state="play"; return
        lv=STORY_LEVELS[story_idx]; lines=lv.get("dialogue_pre",[])
        if lines:
            self._dialogue_v=DialogueScreen(lv,lines,self._level.enemy,self.sound,
                                            bg_color=self._parse_bg(lv.get("bg"),(20,10,20)))
            self.state="dialogue_pre"
        else: self.state="play"

    def _show_post_dialogue(self)->None:
        if not self._story_mode or self._level is None: return
        lv=STORY_LEVELS[self._story_idx]; alive=self._level.check_victory()
        lines=(lv.get("dialogue_post_win",[]) if alive else lv.get("dialogue_post_lose",[]))
        if lines:
            self._dialogue_v=DialogueScreen(lv,lines,self._level.enemy,self.sound,
                                            bg_color=self._parse_bg(lv.get("bg"),(20,10,20)))
            self.state="dialogue_post"
        else: self._go_to_results()

    def _go_to_results(self)->None:
        if not self._level: return
        alive=self._level.check_victory()
        nu=(self._story_mode and alive and self._story_idx+1<len(STORY_LEVELS))
        self._result = ResultView(self._level.player, self.sound, difficulty=self.diff,
                                  alive=alive, story_mode=self._story_mode,
                                  story_level=self._story_idx, next_unlocked=nu)
        self._result._tick = 0
        self.profile.record_result(self._level.player.score,self._level.player.grade(),
                                   self.diff,self._level.player.accuracy,
                                   song_title=self._level.level_name,
                                   miss_count=self._level.player.miss_count)
        if self._story_mode and alive:
            self.profile.unlock_story_level(self._story_idx); self.sound.play("unlock")
        self.state="results"

    def _start_from_chart(self, info: dict) -> None:
        self._story_mode = False
        self.diff = info["diff"]
        pygame.mixer.music.stop()
        import bp as _bp_mod
        _lane_count = max(1, min(8, getattr(self.profile, "lanes", 6)))
        _bp_mod.LANES = _lane_count
        _bp_mod.COLUMNS = _bp_mod._build_columns(_lane_count)
        _bp_mod.DIFFICULTY_TO_LANES = {k: _lane_count for k in _bp_mod.DIFFICULTY_TO_LANES}
        _scroll = getattr(self.profile, "scroll_speed", 6)
        _nspd = getattr(self.profile, "note_speed", 1.0)
        chart = Chart(bpm=info.get("bpm", 120), scroll_speed=info.get("scroll_speed", 6))
        title, audio = chart.load_chart(info["path"])


        if not chart.notes or len(chart.notes) == 0:
            print(f"[WARNING] Chart empty after load: {info['path']}")
            print(f"[INFO] Generating fallback chart with 100 notes")
            chart.generate_pattern(note_count=100)

        assert len(chart.notes) > 0, "Chart must have notes!"
        chart.lanes = _lane_count
        _bp_mod.LANES = _lane_count
        _bp_mod.COLUMNS = _bp_mod._build_columns(_lane_count)
        song = Song(title=info["title"], bpm=info["bpm"], audio_file=info.get("audio_file", ""), difficulty=self.diff)
        song.chart = chart
        song.chart.scroll_speed = round(info.get("scroll_speed", 6) * _nspd, 2)
        enemy = Enemy(name="Chart Rival", difficulty=self.diff, pattern_style=_diff_pattern(self.diff))
        self._level = LevelState(difficulty=self.diff, sound=self.sound, music=self.music,
                                 level_name=info["title"], enemy=enemy, song=song,
                                 audio_file=info.get("audio_file", ""), custom_mode=True)
        self._level._setup_sprites()
        self._level.notes.sort(key=lambda n: n.data.time_stamp)
        self._level_view = LevelView()
        self._level.player.name = self.profile.name
        self.state = "play"


    def _back_to_menu(self)->None:
        if self.state=="settings" and self._settings_v: self._settings_v._save()
        pygame.mixer.music.stop(); self.music.unload()
        if self._library: self._library.refresh()
        lv = getattr(self, "_level_view", None)
        if lv:
            for attr in ("_plr", "_opp"):
                p = getattr(lv, attr, None)
                if p and hasattr(p, "reset"):
                    p.reset()
        self._level_view=LevelView(); self._level=None
        self._tutorial_v=self._music_lib_v=self._credits_v=None
        self._menu=MenuView(self.sound); self.state="menu"

    @property
    def _active_view(self):
        return {"menu": self._menu, "story_select": self._story_v, "profile": self._profile_v,
                "charts": self._library, "create": self._creator, "pre_play": self._preplay_v,
                "tutorial": self._tutorial_v, "music_library": self._music_lib_v,
                "settings": self._settings_v, "results": self._result}.get(self.state)



    def _update_with_dt(self, dt: float) -> None:
        s = self.state
        if s == "loading":
            now = pygame.time.get_ticks() / 1000.0
            if self._loading_start_t is None:
                self._loading_start_t = now
                self._loading_frames = 0
                self._loading_done = False
            self._loading_frames += 1
            idx = getattr(self, "_pending_story_idx", None)
            if idx is not None and not self._loading_done and self._loading_frames >= 2:
                self._pending_story_idx = None
                try:
                    self._start_level(story_idx=idx)
                except Exception as _e:
                    print(f"[loading] _start_level failed: {_e} - fp.py:3308")
                    self.state = "menu"
                finally:
                    self._loading_done = True
                self._post_load_state = self.state
                self.state = "loading"
                return
            if self._loading_done and (now - self._loading_start_t) >= 0.45:
                self.state = getattr(self, "_post_load_state", "menu")
                self._loading_start_t = None
                self._loading_done = False
                self._loading_frames = 0
            return
        if s in ("dialogue_pre", "dialogue_post") and self._dialogue_v:
            self._dialogue_v.update(dt)
            if self._dialogue_v.done:
                if s == "dialogue_pre":
                    self.state = "play"
                else:
                    self._go_to_results()
            return

        if s == "tutorial" and self._tutorial_v:
            self._tutorial_v.update(dt)
            if self._tutorial_v.done:
                self.profile.tutorial_done = True
                self.profile.save()
                self.state = "menu"
            return
        if s == "play" and self._level:
            if not self._paused:
                if not self._level.countdown_done:
                    self._level.tick_countdown(dt)
                    self._level.clear_frame_events()
                else:
                    self._level.update(dt)
                    if self._level._ts_cache_dirty:
                        self._level.notes.sort(key=lambda n: n.data.time_stamp)
                        self._level._ts_cache_dirty = False
                    import bp as _bp_mod
                    pressed = pygame.key.get_pressed()
                    for i, k in enumerate(LANE_KEYS[:_bp_mod.LANES]):
                        if i < len(self._level.lane_pressed) and pressed[k]:
                            self._level.lane_pressed[i] = True
                            self._level.handle_key_held(i, dt)
                    self._level_view.sync_events(self._level)
                    self._level.clear_frame_events()
                    if not self._level.done:
                        self._level_view.update(dt)
            if self._level.done:
                pygame.mixer.music.stop()
                if self._story_mode:
                    self._show_post_dialogue()
                else:
                    self._go_to_results()
            return

        view = self._active_view
        if view is not None and hasattr(view, "update"):
            view.update(dt)



    def _draw(self) -> None:
        s = self.state
        surf = self.display.surf
        if s == "loading":
            _draw_loading(surf)
            return
        if s in ("dialogue_pre", "dialogue_post") and self._dialogue_v:
            self._dialogue_v.draw(surf)
            return
        if s == "play" and self._level:
            if self._paused:
                self._level_view._feedback._entries.clear()
            self._level_view.draw(surf, self._level)
            if self._paused:
                if not hasattr(self, "_pause_ov"):
                    self._pause_ov = pygame.Surface((BASE_W, BASE_H), pygame.SRCALPHA)
                    self._pause_ov.fill((0, 0, 0, 140))
                surf.blit(self._pause_ov, (0, 0))
                px(surf, "PAUSED", 52, PUP_GOLD, BASE_W // 2, BASE_H // 2 - 30, center=True)
                px(surf, "ESC = resume    Q = quit", 18, PUP_CREAM, BASE_W // 2,
                   BASE_H // 2 + 30, center=True)
            return

        if s == "tutorial" and self._tutorial_v:
            self._tutorial_v.draw(surf)
            return
        if s == "results" and self._result:
            self._result.draw(surf)
            return
        if s == "menu":
            self._menu.draw(surf)
            return
        if s == "story_select" and self._story_v:
            self._story_v.draw(surf)
            return
        if s == "pre_play" and self._preplay_v:
            self._preplay_v.draw(surf)
            return
        if s == "charts":
            self._library.draw(surf)
            return
        if s == "create":
            self._creator.draw(surf)
            return
        if s == "profile":
            self._profile_v.draw(surf)
            return
        if s == "music_library" and self._music_lib_v:
            self._music_lib_v.draw(surf)
            return
        if s == "credits" and self._credits_v:
            self._credits_v.draw(surf)
            return
        if s == "settings" and self._settings_v:
            self._settings_v.draw(surf)
            return

        surf.fill(PUP_DARK)


    def _handle_events(self) -> None:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                self._running = False
            elif ev.type == pygame.VIDEORESIZE:
                if not self.display.fullscreen:
                    self.display.screen = pygame.display.set_mode(
                        (ev.w, ev.h), pygame.RESIZABLE)
            elif self.state == "loading":
                continue
            elif ev.type == pygame.MOUSEBUTTONDOWN:
                canvas_pos = self.display.to_canvas(ev.pos)
                if ev.button == 1:
                    self._dispatch_click(canvas_pos)
                elif ev.button == 3 and self.state == "create":
                    self._creator.handle_mousedown(canvas_pos, 3)
            elif ev.type == pygame.MOUSEWHEEL:
                self._dispatch_scroll(-ev.y)
            elif ev.type == pygame.KEYDOWN:
                self._dispatch_key(ev.key, ev.unicode)
            elif ev.type == pygame.KEYUP:
                if self.state == "play" and self._level and not self._level.done:
                    if ev.key in LANE_KEYS:
                        import bp as _bp_mod
                        idx = LANE_KEYS.index(ev.key)
                        if idx < _bp_mod.LANES:
                            self._level.handle_key_up(idx)
                        else:
                            pass


    def _dispatch_key(self,key,uc)->None:
        pressed=pygame.key.get_pressed()
        if key == pygame.K_F11:
            self.display.toggle_fullscreen()
            return
        if key == pygame.K_ESCAPE:
            s = self.state
            if s == "play":
                self._paused = not self._paused
                self.music.pause() if self._paused else self.music.resume()
                if self._level is not None:
                    # keep the wall-clock song timer (audio-less levels) in step
                    (self._level.sync.pause if self._paused else self._level.sync.resume)()
                return
            if s in ("dialogue_pre", "dialogue_post"):
                self._show_post_dialogue() if s == "dialogue_post" else self._go_to_results()
                return
            if s != "menu":
                self._back_to_menu()
            else:
                self._running = False
            return
        s=self.state
        if s=="menu":
            r=self._menu.handle_keydown(key)
            if r: self._handle_menu_action(r)
        elif s=="story_select":
            if self._story_v is None: self._back_to_menu(); return
            r=self._story_v.handle_keydown(key)
            if r=="back": self._back_to_menu()
            elif r is not None: self._show_transition("LOADING STAGE",(180,120,255)); self._pending_story_idx=r; self.state="loading"
        elif s in ("dialogue_pre","dialogue_post") and self._dialogue_v:
            self._dialogue_v.handle_key(key)
        elif s=="play" and self._level:
            if key==pygame.K_q: pygame.mixer.music.stop(); self._back_to_menu(); return
            if key==pygame.K_r and self._level.training_mode: self.music.stop(); self._start_level(); return
            if key==pygame.K_F1:
                self.profile.volume=max(0,self.profile.volume-5); pygame.mixer.music.set_volume(self.profile.volume/100)
            elif key==pygame.K_F2:
                self.profile.volume=min(100,self.profile.volume+5); pygame.mixer.music.set_volume(self.profile.volume/100)
            elif key in COLUMNS: self._level.handle_game_input(key)
            elif key in LANE_KEYS:
                import bp as _bp_mod
                idx = LANE_KEYS.index(key)
                if idx < _bp_mod.LANES:
                    self._level.handle_key_down(idx)
        elif s=="results" and self._result:
            r=self._result.handle_keydown(key)
            if r=="back":
                self._back_to_menu()
            elif r=="retry":
                self._show_transition("RETRYING...",(255,180,50))
                if self._story_mode: self._start_level(story_idx=self._story_idx)
                else: self._story_mode=False; self._start_level()
            elif r=="next" and self._story_mode:
                if self._level and self._level.check_victory():
                    nxt=self._story_idx+1
                    if nxt<len(STORY_LEVELS) and nxt<=self.profile.story_progress:
                        self._show_transition("NEXT STAGE",(180,120,255))
                        self._start_level(story_idx=nxt)
                    else:
                        self._back_to_menu()
        elif s=="charts":
            r=self._library.handle_keydown(key)
            if r=="back": self._back_to_menu()
            elif isinstance(r,dict): self._show_transition("LOADING CHART",(255,160,40)); self._start_from_chart(r)
        elif s=="create":
            r=self._creator.handle_keydown(key,uc)
            if r=="back": self._back_to_menu()
        elif s=="profile":
            r=self._profile_v.handle_keydown(key,uc)
            if r=="back": self._back_to_menu()
        elif s=="tutorial" and self._tutorial_v:
            self._tutorial_v.handle_keydown(key)

        elif s=="music_library" and self._music_lib_v:
            r=self._music_lib_v.handle_keydown(key)
            if r=="back": self._back_to_menu()
        elif s=="settings" and self._settings_v:
            r=self._settings_v.handle_keydown(key)
            if r=="back": self._back_to_menu()
        elif s == "credits" and self._credits_v:
            r = self._credits_v.handle_keydown(key)
            if r == "back": self._back_to_menu()
        elif s=="pre_play" and self._preplay_v:
            if key==pygame.K_SPACE:
                if not getattr(self._preplay_v,"imported_path",None):
                    self._preplay_v._status="Select a song first (ENTER), or it will play silent."
                    self._preplay_v._status_t=220
                else:
                    self._show_transition("TRAINING MODE",(100,180,255))
                    self._start_level()
            else:
                r=self._preplay_v.handle_keydown(key)
                if r=="back":
                    self._back_to_menu()
                elif r and r!="back":
                    self._show_transition("LOADING SONG",(100,180,255)); self._start_level()

    def _dispatch_click(self,pos)->None:
        s=self.state
        if s=="menu":
            r=self._menu.handle_click(pos)
            if r: self._handle_menu_action(r)
        elif s == "create":
            self._creator.handle_mousedown(pos, 1)
        elif s=="charts":
            r=self._library.handle_click(pos)
            if isinstance(r,dict): self._show_transition("LOADING CHART",(255,160,40)); self._start_from_chart(r)
        elif s=="story_select" and self._story_v:
            r=self._story_v.handle_click(pos)
            if r=="back": self._back_to_menu()
            elif r is not None: self._show_transition("LOADING STAGE",(180,120,255)); self._pending_story_idx=r; self.state="loading"
        elif s=="pre_play" and self._preplay_v:
            r=self._preplay_v.handle_click(pos)
            if r and r!="back": self._show_transition("LOADING SONG",(100,180,255)); self._start_level()
        elif s=="music_library" and self._music_lib_v: self._music_lib_v.handle_keydown(pygame.K_RETURN)
        elif s=="results": self._back_to_menu()
        elif s=="tutorial" and self._tutorial_v: self._tutorial_v.handle_keydown(pygame.K_RETURN)
        elif s=="settings" and self._settings_v: self._settings_v.handle_click(pos,screen_size=self.display.screen.get_size())
        elif s in ("dialogue_pre","dialogue_post") and self._dialogue_v: self._dialogue_v.handle_key(pygame.K_RETURN)

    def _dispatch_scroll(self,dy)->None:
        s=self.state
        if s=="story_select" and self._story_v: self._story_v.handle_scroll(dy)
        elif s=="charts": self._library.handle_scroll(dy)
        elif s=="create": self._creator.handle_scroll(dy)
        elif s=="pre_play" and self._preplay_v: self._preplay_v.handle_scroll(dy)
        elif s=="settings" and self._settings_v: self._settings_v.handle_scroll(dy)
        elif s == "profile" and self._profile_v:
            self._profile_v._scroll = max(0, getattr(self._profile_v, "_scroll", 0) + dy * 18)
        elif s == "music_library" and self._music_lib_v:
            self._music_lib_v._sel = max(0, min(max(0, len(self._music_lib_v._files) - 1), self._music_lib_v._sel - dy))
            self._music_lib_v._clamp()

    def _handle_menu_action(self, action) -> None:
        A = action
        if A == "STORY":
            self._show_transition("STORY MODE", (180, 120, 255)); self._story_v = StorySelectView(self.profile,
                                                                                                  self.sound,
                                                                                                  self.music); self.state = "story_select"
        elif A == "TRAINING":
            self._show_transition("TRAINING MODE", (100, 180, 255))
            self.diff = self._menu.selected_diff
            self._preplay_v = PrePlayView(self.sound, difficulty=self.diff)
            self.state = "pre_play"
        elif A == "CHARTS":
            self._show_transition("CUSTOM CHARTS", (255, 160, 40)); self._library = ChartLibraryView(
                self.sound); self.state = "charts"
        elif A == "CREATE":
            self._show_transition("CHART CREATOR", (80, 220, 200)); self._creator = ChartCreatorView(
                self.sound); self.state = "create"
        elif A == "PROFILE":
            self._show_transition("PROFILE", (100, 180, 255)); self._profile_v = ProfileView(self.profile,
                                                                                             self.sound); self.state = "profile"
        elif A in ("MUSIC_LIBRARY", "MUSIC"):
            self._show_transition("MUSIC LIBRARY", UI_ACCENT_LITE); self._music_lib_v = MusicLibraryView(self.sound,
                                                                                                         self.music); self.state = "music_library"
        elif A == "SETTINGS":
            if self._settings_v: self._settings_v._save()
            self._show_transition("SETTINGS", (140, 180, 255));
            self._settings_v = SettingsView(self.profile, self.sound, self.display);
            self.state = "settings"
        elif A == "CREDITS":
            self._show_transition("CREDITS", PUP_GOLD)
            audio = os.path.join(GAME_DIR,"music", "credits.mp3")
            self._credits_v = CreditsView(self.sound, music=self.music, audio_file=audio)
            self.state = "credits"

    def _init_transition_fonts(self):
        if self._TF is None:
            self._TF = {
                role: pygame.font.Font(None, size)
                for role, size in {
                    "icon": 72, "label": 56, "sub": 24, "sym": 20, "hint": 16, "brand": 48,
                }.items()
            }
        return self._TF

    @staticmethod
    def _make_transition_particles(center, color):
        cx, cy = center
        r, g, b = color
        particles = []
        for _ in range(40):
            angle = random.uniform(0, 2 * math.pi)
            speed = random.uniform(0.8, 4.5)
            ring  = random.uniform(8, 32)
            particles.append({
                "x":    cx + math.cos(angle) * ring,
                "y":    cy + math.sin(angle) * ring,
                "vx":   math.cos(angle) * speed,
                "vy":   math.sin(angle) * speed - 2.0,
                "life": random.randint(30, 55),
                "max_life": 55,
                "size": random.choice([2, 2, 3, 3, 4, 5]),
                "col":  (
                    max(0, min(255, r + random.randint(-30, 60))),
                    max(0, min(255, g + random.randint(-30, 60))),
                    max(0, min(255, b + random.randint(-30, 60))),
                ),
            })
        return particles

    @staticmethod
    def _update_transition_particles(particles):
        for p in particles:
            if p["life"] > 0:
                p["x"]  += p["vx"]
                p["y"]  += p["vy"]
                p["vy"] += 0.14
                p["vx"] *= 0.98
                p["life"] -= 1

    def _show_transition(self, label, color, duration_ms=680):
        # This is a blocking animation loop; browsers can't run those because
        # the page never gets control back to paint a frame.
        if duration_ms <= 0 or IS_WEB:
            return

        surf = self.display.surf
        bg = _BG.get("menu")

        _META = {
            "STORY MODE": {"icon": "♦", "sub": "Story Battle"},
            "TRAINING MODE": {"icon": "∞", "sub": "Infinite Practice"},
            "CUSTOM CHARTS": {"icon": "♪", "sub": "Custom Play"},
            "CHART CREATOR": {"icon": "✦", "sub": "Create Mode"},
            "PROFILE": {"icon": "★", "sub": "Your Stats"},
            "MUSIC LIBRARY": {"icon": "♪", "sub": "Browse Tracks"},
            "SETTINGS": {"icon": "≡", "sub": "Preferences"},
            "LOADING STAGE": {"icon": "♦", "sub": "Preparing Stage"},
            "LOADING CHART": {"icon": "♪", "sub": "Loading Notes"},
            "LOADING SONG": {"icon": "♪", "sub": "Loading Audio"},
            "RETRYING...": {"icon": "↺", "sub": "Try Again"},
            "NEXT STAGE": {"icon": "★", "sub": "Stage Clear!"},
        }
        meta = _META.get(label, {"icon": "♦", "sub": "Loading..."})


        f_big = px_font(52)
        f_sub = px_font(18)
        f_icon = px_font(36)
        f_brand = px_font(14)
        f_hint = px_font(12)

        lbl_s = f_big.render(label, False, PUP_GOLD)
        lbl_sh = f_big.render(label, False, PUP_MAROON_D)
        icon_s = f_icon.render(meta["icon"], False, PUP_CREAM)
        sub_s = f_sub.render(meta["sub"], False, PUP_CREAM)
        brand_s = f_brand.render("HAWAK MO ANG BEAT", False, PUP_GOLD_D)
        hint_s = f_hint.render("loading...", False, (80, 60, 40))


        CW, CH = 580, 130
        CX = BASE_W // 2 - CW // 2
        CY = BASE_H // 2 - CH // 2


        STRIP_W = 72
        BAR_Y = CY + CH + 16
        BAR_W = CW
        BAR_H = 6

        card_bg = pygame.Surface((CW, CH))
        card_bg.fill(PUP_PANEL)
        pygame.draw.rect(card_bg, PUP_MAROON, (0, 0, STRIP_W, CH))
        pygame.draw.rect(card_bg, PUP_MAROON_D, (STRIP_W, 0, 2, CH))


        for ox, oy in ((0, 0), (CW - 8, 0), (0, CH - 8), (CW - 8, CH - 8)):
            pygame.draw.rect(card_bg, PUP_GOLD, (ox, oy, 8, 8))


        heart_row = pygame.Surface((CW, 14), pygame.SRCALPHA)
        for hx in range(10, CW - 10, 22):
            draw_heart(heart_row, hx, 7, 10, PUP_MAROON)


        dimmer = pygame.Surface((BASE_W, BASE_H))
        dimmer.fill((0, 0, 0))


        bar_fill = pygame.Surface((BAR_W, BAR_H))
        bar_fill.fill(PUP_MAROON)

        start = pygame.time.get_ticks()

        while True:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    pygame.event.post(pygame.event.Event(pygame.QUIT))
                    return

            now = pygame.time.get_ticks()
            elapsed = now - start
            if elapsed >= duration_ms:
                break

            prog = min(1.0, elapsed / duration_ms)

            ease = 1.0 - (1.0 - prog) ** 3
            alpha = int(255 * min(1.0, ease * 2.2))


            slide = int((1.0 - ease) * 48)
            cy = CY + slide


            if bg:
                surf.blit(bg, (0, 0))
            else:
                surf.fill(PUP_DARK)

            dimmer.set_alpha(min(200, int(200 * ease)))
            surf.blit(dimmer, (0, 0))


            card_bg.set_alpha(alpha)
            surf.blit(card_bg, (CX, cy))


            pygame.draw.rect(surf, PUP_GOLD, (CX, cy, CW, CH), 2)
            pygame.draw.rect(surf, PUP_MAROON, (CX, cy, CW, 4))
            pygame.draw.rect(surf, PUP_MAROON, (CX, cy + CH - 4, CW, 4))


            heart_row.set_alpha(min(255, int(180 * ease)))
            surf.blit(heart_row, (CX, cy))


            ix = CX + STRIP_W // 2 - icon_s.get_width() // 2
            iy = cy + CH // 2 - icon_s.get_height() // 2
            icon_s.set_alpha(alpha)
            surf.blit(icon_s, (ix, iy))


            tx = CX + STRIP_W + 18
            ty = cy + 22

            lbl_sh.set_alpha(alpha // 2)
            lbl_s.set_alpha(alpha)
            surf.blit(lbl_sh, (tx + 2, ty + 2))
            surf.blit(lbl_s, (tx, ty))

            sub_s.set_alpha(min(255, int(200 * max(0.0, ease - 0.2) / 0.8)))
            surf.blit(sub_s, (tx, ty + lbl_s.get_height() + 4))

            brand_s.set_alpha(min(255, int(160 * ease)))
            surf.blit(brand_s, (CX + CW - brand_s.get_width() - 10,
                                cy + CH - brand_s.get_height() - 6))


            bar_cy = cy + CH + 14
            pygame.draw.rect(surf, (20, 8, 12), (CX - 2, bar_cy - 2, BAR_W + 4, BAR_H + 4))
            pygame.draw.rect(surf, (40, 15, 20), (CX, bar_cy, BAR_W, BAR_H))
            fw = int(BAR_W * ease)
            if fw > 0:
                pygame.draw.rect(surf, PUP_MAROON, (CX, bar_cy, fw, BAR_H))

                pygame.draw.rect(surf, PUP_GOLD, (CX + fw - 3, bar_cy, 3, BAR_H))
            pygame.draw.rect(surf, PUP_GOLD, (CX - 2, bar_cy - 2, BAR_W + 4, BAR_H + 4), 1)


            hint_s.set_alpha(min(200, int(200 * ease)))
            surf.blit(hint_s, (CX + BAR_W // 2 - hint_s.get_width() // 2,
                               bar_cy + BAR_H + 6))

            self.display.flip()
            pygame.event.pump()
            self.clock.tick(FPS)

if __name__ == "__main__":
    Game().run()