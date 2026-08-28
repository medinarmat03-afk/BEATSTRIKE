import os

_HERE = os.path.dirname(os.path.abspath(__file__))


def _p(name: str) -> str:
    return os.path.join(_HERE, "assets", name)



_FRAME_W = 682
_FRAME_H = 690
_FRAME_COUNT = 6


def _sheet_frames(count: int = _FRAME_COUNT,
                  w: int = _FRAME_W,
                  h: int = _FRAME_H) -> list:
    """Generate frame_data for a uniform horizontal spritesheet."""
    return [{"x": i * w, "y": 0, "w": w, "h": h} for i in range(count)]


def _single_frame(w: int = _FRAME_W, h: int = _FRAME_H) -> list:
    """Single-image — loader will scale the whole image, no slicing."""
    return [{"x": 0, "y": 0, "w": 0, "h": 0}]



_BASE_ANIMS = {
    "idle": {"frames": [0, 1], "fps": 2, "loop": True},
    "singLEFT": {"frames": [2, 3], "fps": 2, "loop": False},
    "singDOWN": {"frames": [2, 3], "fps": 2, "loop": False},
    "singUP": {"frames": [3, 4], "fps": 2, "loop": False},
    "singRIGHT": {"frames": [4, 3], "fps": 2, "loop": False},
    "miss": {"frames": [2], "fps": 2, "loop": False},
    "win": {"frames": [4], "fps": 2, "loop": True},
    "lose": {"frames": [2], "fps": 2, "loop": True},
}



class CharacterDef:
    

    def __init__(self,
                 idle_file: str,
                 pose_file: str | None = None,
                 flip_x: bool = True,
                 frame_data: list | None = None,
                 animations: dict | None = None,
                 name: str = "") -> None:
        self._idle = _p(idle_file)
        self._pose = _p(pose_file) if pose_file else self._idle
        self.flip_x = flip_x
        self.frame_data = frame_data if frame_data is not None else _sheet_frames()
        self.animations = animations if animations is not None else dict(_BASE_ANIMS)
        self.name = name

    def build(self) -> dict:
        
        return {
            "name": self.name,
            "asset": self._idle,
            "asset_pose": self._pose,
            "idle": self._idle,  # legacy key — kept for old code paths
            "pose": self._pose,  # legacy key
            "flip_x": self.flip_x,
            "frame_data": self.frame_data,
            "animations": self.animations,
        }



class RivalDef(CharacterDef):
    

    
    _SOURCE_MAP: dict[str, tuple[str, str]] = {
        "Easy Rival": ("Mat idle.png", "Mat 2.png"),
        "Medium Rival": ("Scott idle.png", "Scott 2.png"),
        "Hard Rival": ("Vox idle.png", "Vox 2.png"),
        "Insane Rival": ("unknown idle.png", "unknown 2.png"),
        "Chart Rival": ("Mat idle.png", "Mat 2.png"),
    }

    def __init__(self, rival_name: str) -> None:
        idle_f, pose_f = self._SOURCE_MAP.get(
            rival_name, ("Mat idle.png", "Mat 2.png"))
        super().__init__(
            idle_file=idle_f,
            pose_file=pose_f,
            flip_x=True,
        )
        self.name = rival_name




def _build_assets() -> dict:
    
    defs: dict[str, CharacterDef] = {

       
        "player": CharacterDef(
            idle_file="mc animation.png",
            pose_file="mc animation.png",
            flip_x=False,
            name="Player",
        ),

        
        "Mat": CharacterDef(
            idle_file="Mat idle.png",
            pose_file="Mat 2.png",
            name="Mat",
        ),
        "Fin and Jake": CharacterDef(
            idle_file="Fin and Jake idle.png",
            pose_file="Fin and Jake 2.png",
            name="Fin and Jake",
        ),
        "Scott": CharacterDef(
            idle_file="Scott idle.png",
            pose_file="Scott 2.png",
            name="Scott",
        ),
        "Gojo": CharacterDef(
            idle_file="Gojo idle.png",
            pose_file="Gojo 2.png",
            name="Gojo",
        ),
        "Itadori": CharacterDef(
            idle_file="Itadori idle.png",
            pose_file="Itadori 2.png",
            name="Itadori",
        ),
        "Jotaro": CharacterDef(
            idle_file="Jotaro idle.png",
            pose_file="Jotaro 2.png",
            name="Jotaro",
        ),
        "Dio": CharacterDef(
            idle_file="Dio idle.png",
            pose_file="Dio 2.png",
            name="Dio",
        ),
        "Kira": CharacterDef(
            idle_file="Kira idle.png",
            pose_file="Kira 2.png",
            name="Kira",
        ),
        "Vox": CharacterDef(
            idle_file="Vox idle.png",
            pose_file="Vox 2.png",
            name="Vox",
        ),
        "???": CharacterDef(
            idle_file="unknown idle.png",
            pose_file="unknown 2.png",
            name="???",
        ),
    }

    
    for rival_name in ("Easy Rival", "Medium Rival", "Hard Rival",
                       "Insane Rival", "Chart Rival"):
        defs[rival_name] = RivalDef(rival_name)

    
    return {key: defn.build() for key, defn in defs.items()}


CHAR_ASSETS: dict = _build_assets()


print(f"[character] Loaded {len(CHAR_ASSETS)} characters: {list(CHAR_ASSETS.keys())} - character.py:176")
for k, v in CHAR_ASSETS.items():
    idle = v.get("asset", v.get("idle", ""))
    pose = v.get("asset_pose", v.get("pose", ""))
    idle_ok = "OK" if os.path.isfile(idle) else f"MISSING: {idle}"
    pose_ok = "OK" if os.path.isfile(pose) else f"MISSING: {pose}"
    print(f"{k}: idle={idle_ok}  |  pose={pose_ok} - character.py:182")