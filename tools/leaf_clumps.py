"""Build leafy crowns and bushes as a few big clumps of shingled leaves.

  blender -b --factory-startup -P tools/leaf_clumps.py -- <name> [--only <model>] [--sheets some/folder]

Each clump is a dark lump shingled with big leaves, and every leaf takes the colour and the light of the clump where it
lies, whole. So the inside of a clump is calm, in a few broad shades from its lit top to its dark underside, and single
leaves show only round its edge.

The recipe is art-src/<name>/clumps.py:

  GAME = "assets/env/nature"
  MATERIAL = "leafy_tree_clumps"             # .tres made in GAME when engine is godot
  RAMPS = {"green": "1f2a1a 2e3c22 40522c 5a6a38"}      # dark to light
  MODELS = {"leafy_tree_1": dict(seed=1, bark=("leafy_tree/leafy_tree_1_bark.blend", "leafy_tree_bark"),
                                clumps=[clump((0, 0, 5), 1.2, 0.8)], leaf=0.6)}

clump(at, wide, high, deep=wide, ramp="green"): its middle and half sizes. leaf is how long a leaf is; cover how thickly
they're laid (1); bits a function given (add, rng) to add berries, twigs: add(points, faces, hex colour, normal or None).
"""
import argparse
import importlib.util
import math
import random
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from mathutils.noise import noise

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.dont_write_bytecode = True
import pipeline_config as cfg

UP = Vector((0, 0, 1))
SUN = Vector((0.18, -0.18, 0.97)).normalized()      # nearly overhead: every copy's turned its own way
TRES = """[gd_resource type="StandardMaterial3D" format=3]

[resource]
resource_name = "%s"
transparency = 2
vertex_color_use_as_albedo = true
roughness = 0.9
"""


def clump(at, wide, high, deep=None, ramp="green"):
    return dict(at=Vector(at), size=Vector((wide, deep or wide, high)), ramp=ramp)


class Mesh:
    def __init__(self):
        self.points, self.faces, self.colours, self.normals, self.slots = [], [], [], [], []

    def add(self, points, faces, colour, normal=None, slot=0):
        """Faces over their own points. colour is hex, or one linear colour a corner; normal is one for all, or one a corner."""
        start = len(self.points)
        self.points += [tuple(p) for p in points]
        for f in faces:
            self.faces.append(tuple(start + i for i in f))
            flat = None
            if normal is None:
                flat = (Vector(points[f[1]]) - Vector(points[f[0]])).cross(Vector(points[f[2]]) - Vector(points[f[0]])).normalized()
            self.normals += [tuple(flat or normal)] * len(f)
            self.colours += [linear(colour)] * len(f)
            self.slots.append(slot)


def linear(hexed):
    v = [int(hexed[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in v) + (1.0,)


def ball():
    """A round of 42 points and 80 faces."""
    import bmesh
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1)
    found = [v.co.normalized() for v in bm.verts], [[v.index for v in f.verts] for f in bm.faces]
    bm.free()
    return found


def leaves(mesh, r, ramps, slot):
    """All the clumps, shingled."""
    rng = random.Random(r["seed"])
    clumps, long = r["clumps"], r["leaf"]
    weight = sum(c["size"].x * c["size"].y for c in clumps)
    heart = sum((c["at"] * (c["size"].x * c["size"].y) for c in clumps), Vector()) / weight
    low, high = min(c["at"].z - c["size"].z for c in clumps), max(c["at"].z + c["size"].z for c in clumps)
    heart.z = low + 0.35 * (high - low)
    round_, faces = ball()
    for n, c in enumerate(clumps):
        at, size, steps = c["at"], c["size"], ramps[c["ramp"]]

        def surface(d):
            lump = 1 + 0.16 * noise(d * 1.6 + Vector((n * 7.3 + r["seed"], 0, 0)))
            p = at + Vector((d.x * size.x, d.y * size.y, d.z * size.z)) * lump
            p.z = max(p.z, r.get("ground", -1e9))
            return p

        def light(p, d):
            """The clump's own roundness, and the whole crown's. Its direction, and its shade, 0-1."""
            own = Vector((d.x / size.x, d.y / size.y, d.z / size.z)).normalized()
            whole = p - heart
            way = (own + 0.9 * whole.normalized() + 0.3 * UP).normalized()
            up = (p.z - low) / max(high - low, 0.01)
            return own, way, 0.5 + 0.5 * way.dot(SUN) - 0.20 * (1 - up)

        def colour(shade):
            return steps[max(0, min(len(steps) - 1, int(shade * len(steps))))]

        for f in faces:
            points = [surface(round_[i]) * 0.93 + at * 0.07 for i in f]
            d = sum((round_[i] for i in f), Vector()).normalized()
            _, way, shade = light(at + d, d)
            mesh.add(points, [(0, 1, 2)], colour(shade - 0.22), way, slot)
        area = 4 * math.pi * ((size.x * size.y) ** 1.6 / 3 + 2 * (size.x * size.z) ** 1.6 / 3) ** (1 / 1.6)
        count = int(area / (long * long * 0.30) * r.get("cover", 1.0))
        for k in range(count):
            z = 1 - 2 * (k + 0.5) / count
            a = k * 2.399963 + rng.uniform(-0.25, 0.25)
            d = Vector((math.cos(a) * math.sqrt(1 - z * z), math.sin(a) * math.sqrt(1 - z * z), z))
            p = surface(d)
            own, way, shade = light(p, d)
            if any(m is not c and sum(((p - m["at"])[i] / m["size"][i]) ** 2 for i in range(3)) < 0.62 for m in clumps):
                continue
            fall = Vector((rng.uniform(-0.55, 0.55), rng.uniform(-0.55, 0.55), -1.0)) + 0.8 * Vector((d.x, d.y, 0))
            along = fall - own * fall.dot(own)
            along = along.normalized() if along.length > 0.05 else Vector((1, 0, 0))
            if rng.random() < 0.13:     # a few stand off it, for a ragged edge
                along = (along + own * rng.uniform(0.7, 1.3)).normalized()
            side = own.cross(along).normalized()
            s = long * rng.uniform(0.80, 1.20)
            w = s * rng.uniform(0.24, 0.31)
            foot, tip = p - along * s * 0.40, p + along * s * 0.60 + own * s * 0.04
            if tip.z < r.get("ground", -1e9):
                tip.z = r["ground"]
            shoulder = p - along * s * 0.02 + own * s * 0.06
            hexed = colour(shade + rng.uniform(-0.018, 0.018))
            mesh.add([foot, shoulder + side * w, tip, shoulder - side * w], [(0, 3, 2, 1)], hexed, way, slot)


def take_bark(mesh, path, slot):
    """A painted model's faces, as they are."""
    with bpy.data.libraries.load(str(path)) as (there, into):
        into.objects = [path.stem]
    old = into.objects[0].data
    col = old.color_attributes["Col"]
    start = len(mesh.points)
    mesh.points += [tuple(v.co) for v in old.vertices]
    for p in old.polygons:
        mesh.faces.append(tuple(start + i for i in p.vertices))
        mesh.normals += [tuple(old.corner_normals[i].vector) for i in p.loop_indices]
        mesh.colours += [tuple(col.data[i].color) for i in p.loop_indices]
        mesh.slots.append(slot)
    return len(old.polygons)


def build(name, r, recipe, home):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mesh, names = Mesh(), []
    bark = 0
    if "bark" in r:
        source, material = r["bark"]
        bark = take_bark(mesh, cfg.art_src_dir() / source, 0)
        names.append(material)
    names.append(recipe.MATERIAL)
    ramps = {k: v.split() for k, v in recipe.RAMPS.items()}
    leaves(mesh, r, ramps, len(names) - 1)
    if "bits" in r:
        r["bits"](lambda *a: mesh.add(*a, slot=len(names) - 1), random.Random(r["seed"] + 1))
    if "ground" in r:
        low = min(p[2] for p in mesh.points)
        mesh.points = [(x, y, 0.0 if z == low else max(z, 0.0)) for x, y, z in mesh.points]
    data = bpy.data.meshes.new(name)
    data.from_pydata(mesh.points, [], mesh.faces)
    for n in names:
        m = bpy.data.materials.new(n)
        m.use_nodes = True
        data.materials.append(m)
    data.polygons.foreach_set("material_index", mesh.slots)
    layer = data.color_attributes.new("Col", "FLOAT_COLOR", "CORNER")
    layer.data.foreach_set("color", np.array(mesh.colours, dtype=np.float32).ravel())
    data.color_attributes.active_color = layer
    data.color_attributes.render_color_index = 0
    data.normals_split_custom_set(mesh.normals)
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    game = ROOT / getattr(recipe, "GAME", f"{cfg.default_props_dir()}/{home.name}")
    game.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(game / f"{name}.glb"), export_format="GLB", use_selection=True, export_yup=True, export_apply=True,
                              export_vertex_color="ACTIVE", export_all_vertex_colors=False, export_texcoords=False, export_animations=False)
    if cfg.engine() == "godot" and not (game / f"{recipe.MATERIAL}.tres").exists():
        (game / f"{recipe.MATERIAL}.tres").write_text(TRES % recipe.MATERIAL, encoding="utf-8", newline="\n")
    for library in list(bpy.data.libraries):
        bpy.data.libraries.remove(library)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(home / f"{name}.blend"))
    size = [round(v, 2) for v in obj.dimensions]
    print(f"[clumps] {name}: {bark:,} bark + {sum(len(f) - 2 for f in mesh.faces) - bark:,} leaves, {size[0]} x {size[1]} x {size[2]} m")
    return obj


def main():
    parser = argparse.ArgumentParser(prog="leaf_clumps.py")
    parser.add_argument("asset")
    parser.add_argument("--only")
    parser.add_argument("--sheets")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    home = cfg.art_src_dir() / args.asset
    if not home.is_dir():
        home = Path(args.asset).resolve()
    spec = importlib.util.spec_from_file_location("clumps", home / "clumps.py")
    recipe = importlib.util.module_from_spec(spec)
    sys.modules["leaf_clumps"] = sys.modules[__name__]
    sys.dont_write_bytecode = True
    spec.loader.exec_module(recipe)
    for name, r in recipe.MODELS.items():
        if args.only and name != args.only:
            continue
        obj = build(name, r, recipe, home)
        if args.sheets:
            from asset_finish import compare
            compare(obj, home.parent / r["concept"] if "concept" in r else None, Path(args.sheets) / f"{name}.png")


if __name__ == "__main__":
    main()
