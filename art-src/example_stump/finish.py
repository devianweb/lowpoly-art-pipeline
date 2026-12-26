"""Example organic prop: a weathered mossy tree stump (~0.55 m tall).

Run from the repo root:
  blender -b --factory-startup -P tools/asset_finish.py -- clean example_stump
  blender -b --factory-startup -P tools/asset_finish.py -- paint example_stump
  blender -b --factory-startup -P tools/asset_finish.py -- export example_stump
"""
from asset_shapes import Model

RAMPS = {
    "bark": "3a2a1e 4f3826 6b4a32",
    "heartwood": "6b4a32 8a6444 b8a88e",
    "moss": "1f2a1a 2e3c22 40522c 5a6a38",
}


def make_stump():
    m = Model(seed=12)
    path = [(0, 0, 0.0), (0.02, -0.01, 0.20), (-0.01, 0.01, 0.42), (0.0, 0.0, 0.55)]
    radii = [0.34, 0.25, 0.22, 0.23]
    m.trunk("bark", path, radii, roots=5, reach=0.62, sides=9, twist=14.0, root="bark", cap="cut")
    m.rest()
    return m


def paint_stump(f):
    if f.part == "cut" or (f.z > 0.50 and f.up > 0.6):
        return "heartwood"
    if f.up > 0.35 and (f.z < 0.14 or f.noise(0.18, seed=3) > 0.22):
        return "moss"
    return "bark"


MODELS = {
    "example_stump": dict(
        build=make_stump,
        triangles=1200,
        paint=paint_stump,
    ),
}
