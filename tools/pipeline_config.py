"""Shared configuration loader for the low-poly art & animation pipeline.

Reads pipeline.json from the repository root (or PIPELINE_CONFIG env var).
Plain Python standard library so it works inside Blender's Python and standalone Python alike.
"""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "pipeline.json"


def config_path():
    env = os.environ.get("PIPELINE_CONFIG")
    return Path(env).resolve() if env else DEFAULT_CONFIG


def load_config():
    path = config_path()
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def project():
    cfg = load_config().get("project", {})
    return {
        "name": cfg.get("name", "My Game"),
        "engine": cfg.get("engine", "generic").lower(),
        "blender": cfg.get("blender", "blender"),
        "art_src_dir": cfg.get("art_src_dir", "art-src"),
        "export_dir": cfg.get("export_dir", "assets"),
        "animations_dir": cfg.get("animations_dir", "assets/animations"),
        "default_props_dir": cfg.get("default_props_dir", "assets/props"),
    }


def art_src_dir():
    return ROOT / project()["art_src_dir"]


def export_dir():
    return ROOT / project()["export_dir"]


def animations_dir():
    return ROOT / project()["animations_dir"]


def default_props_dir():
    return project()["default_props_dir"]


def engine():
    return project()["engine"]


def palette_ramps():
    """Return {ramp_name: [hex6, ...]} from pipeline.json."""
    raw = load_config().get("palette", {})
    ramps = {}
    for name, colours in raw.items():
        if isinstance(colours, str):
            ramps[name] = [c.lstrip("#").lower() for c in colours.split()]
        else:
            ramps[name] = [str(c).lstrip("#").lower() for c in colours]
    return ramps


def palette_hexes():
    """Return set of all allowed 6-char lowercase hex strings."""
    return {c for steps in palette_ramps().values() for c in steps}


def palette_rgb():
    """Return list of (r, g, b) tuples (0..255) for all colours in pipeline.json."""
    seen = []
    for h in sorted(palette_hexes()):
        if len(h) == 6:
            seen.append((int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)))
    return seen


def rig_config():
    """Return rig configuration from pipeline.json with Quaternius UAL defaults."""
    cfg = load_config().get("rig", {})
    default_bones = {
        "root": "root",
        "pelvis": "pelvis",
        "spine": ["spine_01", "spine_02", "spine_03"],
        "neck": "neck_01",
        "head": "head",
        "clavicle_l": "clavicle_l",
        "upperarm_l": "upperarm_l",
        "lowerarm_l": "lowerarm_l",
        "hand_l": "hand_l",
        "clavicle_r": "clavicle_r",
        "upperarm_r": "upperarm_r",
        "lowerarm_r": "lowerarm_r",
        "hand_r": "hand_r",
        "thigh_l": "thigh_l",
        "calf_l": "calf_l",
        "foot_l": "foot_l",
        "thigh_r": "thigh_r",
        "calf_r": "calf_r",
        "foot_r": "foot_r",
    }
    bones = {**default_bones, **cfg.get("bones", {})}
    return {
        "preset": cfg.get("preset", "ual"),
        "body_glb": cfg.get("body_glb", ""),
        "outfit_glb": cfg.get("outfit_glb", ""),
        "fps": int(cfg.get("fps", 30)),
        "bones": bones,
        "trunk_bounds": tuple(cfg.get("trunk_bounds", [0.245, 0.215, 0.98, 1.50])),
    }
