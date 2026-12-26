"""Example joinery prop: a reinforced wooden supply crate (~0.8 m cube).

Run from the repo root:
  blender -b --factory-startup -P tools/asset_finish.py -- clean example_crate
  blender -b --factory-startup -P tools/asset_finish.py -- preview example_crate
  blender -b --factory-startup -P tools/asset_finish.py -- paint example_crate
  blender -b --factory-startup -P tools/asset_finish.py -- export example_crate
"""
from asset_shapes import Model

RAMPS = {
    "wood": "3a2a1e 4f3826 6b4a32 8a6444",
    "iron": "2e3136 464a50 6a6e74 93969a",
}


def make_crate():
    m = Model(seed=7)
    w, d, h = 0.80, 0.80, 0.76
    inset = 0.05

    # Inner body (recessed slightly inside the corner frame)
    m.box("plank", (w - inset * 2, d - inset * 2, h - 0.06), at=(0, 0, h / 2), bevel=0.008, wobble=0.003)

    # Four corner posts standing flat on Z=0
    for sx in (-1, 1):
        for sy in (-1, 1):
            m.box("frame", (0.10, 0.10, h), at=(sx * (w / 2 - 0.05), sy * (d / 2 - 0.05), h / 2), bevel=0.012, wobble=0.002)

    # Top and bottom perimeter rails
    for sz in (0.05, h - 0.05):
        for sy in (-1, 1):
            m.box("frame", (w - 0.14, 0.08, 0.09), at=(0, sy * (d / 2 - 0.04), sz), bevel=0.010, wobble=0.002)
        for sx in (-1, 1):
            m.box("frame", (0.08, d - 0.14, 0.09), at=(sx * (w / 2 - 0.04), 0, sz), bevel=0.010, wobble=0.002)

    # Diagonal cross-braces on front and back
    for sy in (-1, 1):
        y = sy * (d / 2 - 0.045)
        m.beam("frame", (-w / 2 + 0.09, y, 0.09), (w / 2 - 0.09, y, h - 0.09), 0.075, 0.04, bevel=0.008)

    # Top lid planks
    for i in range(-1, 2):
        m.box("lid", (w - 0.04, 0.22, 0.045), at=(0, i * 0.24, h - 0.01), bevel=0.008, wobble=0.003, cuts=1)

    # Iron corner straps
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (0.06, h - 0.06):
                m.box("iron", (0.12, 0.12, 0.045), at=(sx * (w / 2 - 0.048), sy * (d / 2 - 0.048), sz), bevel=0.004)

    m.rest()
    return m


def paint_crate(f):
    return "iron" if f.part == "iron" else "wood"


MODELS = {
    "example_crate": dict(
        build=make_crate,
        triangles=1500,
        paint=paint_crate,
        panels=True,
        open=("lid",),
    ),
}
