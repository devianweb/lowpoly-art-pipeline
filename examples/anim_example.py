"""Minimal example move-set file for tools/anim_solver.py.

Requires a rigged humanoid GLB configured in pipeline.json -> rig.body_glb (Quaternius UAL bone names by default).

Run from the repo root:
  blender -b --factory-startup -P tools/anim_solver.py -- examples/anim_example.py measure
  blender -b --factory-startup -P tools/anim_solver.py -- examples/anim_example.py export
"""
from anim_keys import at

SET_NAME = "ExampleWeapon"

SPEC = {
    "model": "",       # optional: path to weapon GLB relative to repo root (for look previews)
    "head": 0.72,      # metres from grip to striking head
    "butt": -0.25,     # metres from grip to pommel/butt
    "held": "two",     # "two" (two-handed haft) or "one"
    "clips": {
        "Example_Carry_Loop": {
            "loop": True,
            "keys": [
                {"t": 0.0, "pel": (0, 0, 0), "hips": 8, "chest": -6, "lean": 4, "grip": at(0.32, 0.18, 0.96), "haft": (25, 42), "left": -0.24},
                {"t": 0.5, "pel": (0, 0, -0.02), "hips": 8, "chest": -6, "lean": 5, "grip": at(0.32, 0.18, 0.94), "haft": (25, 40), "left": -0.24},
                {"t": 1.0, "pel": (0, 0, 0), "hips": 8, "chest": -6, "lean": 4, "grip": at(0.32, 0.18, 0.96), "haft": (25, 42), "left": -0.24},
            ],
        },
        "Example_Overhead_Slam": {
            "after": "Example_Carry_Loop",
            "into": "Example_Carry_Loop",
            "keys": [
                {"t": 0.00, "pel": (0, 0, 0), "hips": 8, "chest": -6, "lean": 4, "grip": at(0.32, 0.18, 0.96), "haft": (25, 42), "left": -0.24},
                {"t": 0.32, "pel": (0, 0.04, -0.05), "hips": 28, "chest": 22, "lean": -14, "grip": at(0.08, 0.24, 1.72), "haft": (165, 35), "left": -0.22},
                {"t": 0.48, "pel": (0, -0.10, -0.14), "hips": -24, "chest": -18, "lean": 38, "grip": at(0.62, 0.04, 0.82), "haft": (-8, -32), "left": -0.22},
                {"t": 0.65, "pel": (0, -0.08, -0.12), "hips": -20, "chest": -15, "lean": 34, "grip": at(0.60, 0.02, 0.78), "haft": (-8, -35), "left": -0.22},
                {"t": 0.95, "pel": (0, 0, 0), "hips": 8, "chest": -6, "lean": 4, "grip": at(0.32, 0.18, 0.96), "haft": (25, 42), "left": -0.24},
            ],
        },
    },
}
