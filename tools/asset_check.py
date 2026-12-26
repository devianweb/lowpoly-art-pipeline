"""Check exported GLB models against the project's art specs (tools/asset_check.json & pipeline.json).

  python tools/asset_check.py                      every exported model
  python tools/asset_check.py crate stump          only names starting with these
  python tools/asset_check.py some/path/thing.glb  one file, wherever it is
  python tools/asset_check.py --rig some/rigged.glb   only its skeleton: for a rig still being made
  python tools/asset_check.py --accept example_stump_1 triangles "subdivided for blended bark"

Plain Python, no packages, and it never changes a model. Two kinds of finding:
  ERROR  always a mistake: no vertex colours, no usable material (when engine=godot), wrong origin,
         absurd size, a missing clip, a part with no bones near it (a tail). Any error exits 1.
  warn   a judgement call: triangles over the guide, colours off the palette. If deliberate,
         --accept records today's number and why in tools/asset_check.json; it stays quiet
         until the number changes.
"""
import argparse
import fnmatch
import json
import math
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
import pipeline_config as cfg

ROOT = cfg.ROOT
SETTINGS = ROOT / "tools" / "asset_check.json"

GROUND_SLACK = 0.02     # metres the lowest point may sit off the ground
COLOUR_SLACK = 3        # steps of 255 a channel may differ and still count as a palette colour
PALETTE_WARN = 1.0      # per cent of vertices off the palette before it's worth saying
RIG_REACH = 0.20        # how far the skin may be from the bones moving it, as a share of the model's longest side
RIG_TOUCH = 0.02        # a bone with less of a point's weight than this isn't moving it
ACCEPT_SLACK = {"triangles": 0, "palette": 1.0}    # how far an accepted number may drift

FORMATS = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}
WIDTHS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
IDENTITY = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]    # column by column, as glTF


class Glb:
    """Just enough of a glTF binary to measure it."""

    def __init__(self, path):
        data = path.read_bytes()
        if data[:4] != b"glTF":
            raise ValueError("not a GLB (is it a Git LFS pointer? run: git lfs pull)")
        length = struct.unpack_from("<I", data, 12)[0]
        self.json = json.loads(data[20:20 + length])
        self.bin = data[28 + length:]

    def list(self, key):
        return self.json.get(key, [])

    def read(self, index, whole=False):
        """Each element's numbers. whole leaves integers as they are (bone numbers), not as shares of 1."""
        a = self.json["accessors"][index]
        if "sparse" in a or "bufferView" not in a:
            raise ValueError("sparse accessors aren't supported")
        view = self.json["bufferViews"][a["bufferView"]]
        fmt, width = FORMATS[a["componentType"]], WIDTHS[a["type"]]
        size = struct.calcsize(fmt)
        stride = view.get("byteStride", width * size)
        start = view.get("byteOffset", 0) + a.get("byteOffset", 0)
        top = 1 if whole or fmt in "fI" else (1 << (8 * size - (fmt.islower()))) - 1
        for i in range(a["count"]):
            yield [v if top == 1 else v / top for v in struct.unpack_from(f"<{width}{fmt}", self.bin, start + i * stride)]

    def primitives(self):
        """Every (primitive, world matrix) the scene draws. A skinned mesh ignores its node's place."""
        nodes = self.list("nodes")
        children = {c for n in nodes for c in n.get("children", [])}
        stack = [(i, IDENTITY) for i in range(len(nodes)) if i not in children]
        while stack:
            i, parent = stack.pop()
            node, world = nodes[i], multiply(parent, local_matrix(nodes[i]))
            if "mesh" in node:
                for p in self.json["meshes"][node["mesh"]]["primitives"]:
                    yield p, IDENTITY if "skin" in node else world
            stack += [(c, world) for c in node.get("children", [])]


def local_matrix(node):
    if "matrix" in node:
        return node["matrix"]
    x, y, z, w = node.get("rotation", (0, 0, 0, 1))
    sx, sy, sz = node.get("scale", (1, 1, 1))
    tx, ty, tz = node.get("translation", (0, 0, 0))
    return [(1 - 2 * (y * y + z * z)) * sx, 2 * (x * y + z * w) * sx, 2 * (x * z - y * w) * sx, 0,
            2 * (x * y - z * w) * sy, (1 - 2 * (x * x + z * z)) * sy, 2 * (y * z + x * w) * sy, 0,
            2 * (x * z + y * w) * sz, 2 * (y * z - x * w) * sz, (1 - 2 * (x * x + y * y)) * sz, 0,
            tx, ty, tz, 1]


def multiply(a, b):
    return [sum(a[k * 4 + r] * b[c * 4 + k] for k in range(4)) for c in range(4) for r in range(4)]


def joint_place(inverse_bind):
    """Where a bone's joint is on the unposed model: the point its inverse bind matrix takes to the origin."""
    a = [[inverse_bind[c * 4 + r] for c in range(3)] for r in range(3)]
    t = inverse_bind[12:15]

    def cofactor(i, j):
        return (a[(i + 1) % 3][(j + 1) % 3] * a[(i + 2) % 3][(j + 2) % 3]
                - a[(i + 1) % 3][(j + 2) % 3] * a[(i + 2) % 3][(j + 1) % 3])

    size = sum(a[0][j] * cofactor(0, j) for j in range(3))
    if abs(size) < 1e-12:
        raise ValueError("a bone's bind matrix is flat")
    return tuple(-sum(cofactor(k, r) * t[k] for k in range(3)) / size for r in range(3))


def to_segment(p, a, b):
    """How far p is from the line between a and b."""
    ab = [b[i] - a[i] for i in range(3)]
    length = sum(d * d for d in ab)
    t = max(0.0, min(1.0, sum((p[i] - a[i]) * ab[i] for i in range(3)) / length)) if length > 1e-12 else 0.0
    return math.dist(p, [a[i] + t * ab[i] for i in range(3)])


def rig(glb, reach=RIG_REACH):
    """(errors, facts) for the skeletons: is every part of the skin near the bones that move it?"""
    errors, worst, bones = [], None, 0
    low, high, skins = [1e9] * 3, [-1e9] * 3, []
    for node in glb.list("nodes"):
        if "skin" not in node or "mesh" not in node:
            continue
        skin = glb.json["skins"][node["skin"]]
        joints = skin["joints"]
        at = {j: joint_place(m) for j, m in zip(joints, glb.read(skin["inverseBindMatrices"]))}
        runs = {j: [(at[j], at[c]) for c in glb.json["nodes"][j].get("children", []) if c in at] or [(at[j], at[j])]
                for j in joints}
        bones = max(bones, len(joints))
        points = {}
        for prim in glb.json["meshes"][node["mesh"]]["primitives"]:
            a = prim["attributes"]
            if "JOINTS_0" not in a or "WEIGHTS_0" not in a:
                errors.append("has a surface no bone moves")
                continue
            for p, js, ws in zip(glb.read(a["POSITION"]), glb.read(a["JOINTS_0"], whole=True), glb.read(a["WEIGHTS_0"])):
                points.setdefault(tuple(p), [(joints[j], w) for j, w in zip(js, ws) if w > RIG_TOUCH])
        for p in points:
            low = [min(l, v) for l, v in zip(low, p)]
            high = [max(h, v) for h, v in zip(high, p)]
        skins.append((points, runs))

    if not skins or low[0] > high[0]:
        return errors or ["has no skeleton"], ""
    longest = max(h - l for l, h in zip(low, high))
    total = far = loose = 0
    for points, runs in skins:
        for p, movers in points.items():
            total += 1
            if not movers:
                loose += 1
                continue
            away = sum(w * min(to_segment(p, a, b) for a, b in runs[j]) for j, w in movers) / sum(w for _, w in movers)
            far += away > reach * longest
            if worst is None or away > worst[0]:
                worst = (away, p, glb.json["nodes"][max(movers, key=lambda m: m[1])[0]].get("name", "?"))
    if loose:
        errors.append(f"{loose:,} of its {total:,} points aren't moved by any bone")
    if far:
        away, p, mover = worst
        errors.append(f"{100 * far / total:.1f}% of its skin is too far from the bones that move it: at worst {away:.2f} m "
                      f"({away / longest:.0%} of its longest side, at most {reach:.0%}), at x {p[0]:.2f}, "
                      f"{p[1]:.2f} m up, z {p[2]:.2f}, moved by '{mover}'. Does that part need bones of its own?")
    reach_note = f", skin at most {worst[0] / longest:.0%} from them" if worst else ""
    return errors, f"{bones} bones{reach_note}"


def srgb(linear):
    c = max(0.0, min(1.0, linear))
    return 255 * (12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055)


def palette():
    """The colours in pipeline.json, the source of truth."""
    return cfg.palette_rgb()


def material_files(path, base, name):
    """Godot only: find the external .tres material for a surface."""
    for beside in (path.parent / f"{name}.tres", path.parent / f"{base}_mat.tres"):
        if beside.exists():
            return [beside]
    settings = Path(f"{path}.import")
    text = settings.read_text(encoding="utf-8") if settings.exists() else ""
    block = re.search(rf'"{re.escape(name)}": \{{(.*?)\}}', text, re.S)
    if block and '"use_external/enabled": true' in block.group(1):
        for key in ("path", "fallback_path"):
            m = re.search(rf'"use_external/{key}": "res://([^"]+)"', block.group(1))
            if m and (ROOT / m.group(1)).exists():
                return [ROOT / m.group(1)]
    return []


def check(path, kind, colours, home=None):
    """(errors, {check: (value, message)}, facts) for one model. home is where it will live, if not there yet."""
    errors, warnings = [], {}
    glb = Glb(path)
    base = re.sub(r"_\d+$", "", path.stem)
    names = [m.get("name", "") for m in glb.list("materials")]

    triangles = vertices = off = 0
    low, high, used, uncoloured = [1e9] * 3, [-1e9] * 3, set(), 0
    seen = {}
    for prim, world in glb.primitives():
        attributes = prim["attributes"]
        if prim.get("mode", 4) != 4:
            errors.append("has lines, points or strips, not plain triangles")
            continue
        triangles += glb.json["accessors"][prim.get("indices", attributes["POSITION"])]["count"] // 3
        used.add(prim.get("material"))
        for x, y, z in glb.read(attributes["POSITION"]):
            for r in range(3):
                v = world[r] * x + world[4 + r] * y + world[8 + r] * z + world[12 + r]
                low[r], high[r] = min(low[r], v), max(high[r], v)
        if "COLOR_0" not in attributes:
            uncoloured += 1
            continue
        if colours:
            for c in glb.read(attributes["COLOR_0"]):
                rgb = tuple(round(srgb(v)) for v in c[:3])
                if rgb not in seen:
                    seen[rgb] = any(all(abs(a - b) <= COLOUR_SLACK for a, b in zip(rgb, p)) for p in colours)
                vertices += 1
                off += not seen[rgb]
        if "JOINTS_1" in attributes:
            errors.append("more than 4 bone influences on a vertex")

    if not used:
        return errors + ["has no triangles"], warnings, "empty"
    size = [h - l for l, h in zip(low, high)]
    off_share = round(100 * off / vertices, 1) if vertices else 0.0

    if uncoloured:
        errors.append(f"{uncoloured} surface(s) without vertex colours (export with the active colour attribute)")
    if len(used) > kind["materials"]:
        errors.append(f"{len(used)} materials, at most {kind['materials']}")
    if cfg.engine() == "godot":
        for index in used:
            name = names[index] if index is not None else ""
            files = material_files(home or path, base, name)
            if not files:
                errors.append(f"material '{name}' has no .tres: it would draw white in Godot")
            for f in files:
                text = f.read_text(encoding="utf-8")
                if not re.search(r"vertex_color_use_as_albedo\s*=\s*true", text):
                    errors.append(f"{f.name}: Use as Albedo is off, so it would draw white")
                if re.search(r"vertex_color_is_srgb\s*=\s*true", text):
                    errors.append(f"{f.name}: Is sRGB is on, so it would draw too dark")

    shortest, longest = kind["size"]
    if not shortest <= max(size) <= longest:
        errors.append(f"{max(size):.2f} m at its longest, expected {shortest}-{longest} m (wrong scale?)")
    if kind["origin"] == "ground" and abs(low[1]) > GROUND_SLACK:
        errors.append(f"its lowest point is {low[1]:+.2f} m from the ground, not on it")
    for axis in ((0, 2) if kind["origin"] == "ground" else (0, 1, 2)):
        if not low[axis] <= 0 <= high[axis]:
            errors.append(f"its origin is outside the model along {'XYZ'[axis]}")

    if kind.get("clips"):
        clips = [a.get("name", "") for a in glb.list("animations")]
        if not glb.list("skins"):
            errors.append("has no skeleton")
        for need in kind["clips"]:
            if not any(c == need or c.startswith(need + "_") for c in clips):
                errors.append(f"has no {need} clip")

    bones = ""
    if glb.list("skins"):
        problems, bones = rig(glb, kind.get("reach", RIG_REACH))
        errors += problems

    if triangles > kind["triangles"]:
        warnings["triangles"] = (triangles, f"{triangles:,} triangles, guide {kind['triangles']:,}")
    if off_share > PALETTE_WARN:
        warnings["palette"] = (off_share, f"{off_share}% of its vertices are off the palette")
    facts = f"{triangles:>6,} tris  {size[0]:.2f} x {size[2]:.2f} x {size[1]:.2f} m" + (f"  {bones}" if bones else "")
    return errors, warnings, facts


def made_models():
    """Every GLB in export_dir except clip libraries in animations_dir."""
    export_dir = cfg.export_dir()
    anim_dir = cfg.animations_dir()
    if not export_dir.exists():
        return []
    return sorted(p for p in export_dir.rglob("*.glb") if anim_dir not in p.parents)


def kind_of(name, settings):
    for pattern, kind in settings["models"].items():
        if fnmatch.fnmatchcase(name, pattern):
            return kind
    return None


def report(path, settings, colours, home=None):
    """Check one model and print what was found. Returns its errors, and its (tag, message) notes."""
    name, notes = path.stem, []
    kind = kind_of(name, settings)
    accepted = settings["accepted"].get(name, {})
    try:
        if kind is None:
            raise ValueError(f"no kind for it in {SETTINGS.name}: add it under \"models\"")
        errors, warnings, facts = check(path, settings["kinds"][kind], colours, home)
    except (ValueError, KeyError, IndexError, OSError, struct.error) as e:
        errors, warnings, facts = [f"couldn't check it: {e}"], {}, ""
    for what, (value, message) in warnings.items():
        ok = accepted.get(what)
        if ok and abs(ok["value"] - value) <= ACCEPT_SLACK[what]:
            notes.append(("  ok ", f"{message}: {ok['why']}"))
        elif ok:
            notes.append(("warn ", f"{message}; it was {ok['value']:,} when accepted ({ok['why']})"))
        else:
            notes.append(("warn ", message))
    if facts:
        notes += [("warn ", f"accepted '{w}' no longer applies: take it out of {SETTINGS.name}")
                  for w in accepted if w not in warnings]
    state = "ERROR" if errors else "warn " if any(t == "warn " for t, _ in notes) else "ok   "
    print(f"{state} {name:<20} {kind or '?':<12} {facts}")
    for e in errors:
        print(f"        ERROR {e}")
    for tag, message in notes:
        print(f"        {tag} {message}")
    return errors, notes


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("models", nargs="*", help="names (or the start of them), or paths to .glb files")
    parser.add_argument("--accept", nargs=3, metavar=("MODEL", "CHECK", "WHY"),
                        help="record a warning (triangles or palette) as deliberate")
    parser.add_argument("--rig", metavar="GLB", help="check only the skeleton of this file")
    args = parser.parse_args()

    if args.rig:
        try:
            errors, facts = rig(Glb(Path(args.rig)))
        except (ValueError, KeyError, IndexError, OSError, struct.error) as e:
            errors, facts = [f"couldn't check it: {e}"], ""
        print(f"{'ERROR' if errors else 'ok   '} {Path(args.rig).stem:<20} {facts}")
        for e in errors:
            print(f"        ERROR {e}")
        return 1 if errors else 0

    settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
    colours = palette()
    made = made_models()

    if args.accept:
        name, what, why = args.accept
        path = next((p for p in made if p.stem == name), None)
        kind = kind_of(name, settings)
        if not path or not kind:
            raise SystemExit(f"No exported model called '{name}' with a kind in {SETTINGS.name}")
        if not why.strip():
            raise SystemExit("Say why it's deliberate")
        found = check(path, settings["kinds"][kind], colours)[1].get(what)
        if not found:
            raise SystemExit(f"{name} has no '{what}' warning to accept")
        settings["accepted"].setdefault(name, {})[what] = {"value": found[0], "why": why}
        SETTINGS.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        print(f"Accepted: {name}, {found[1]} ({why})")
        return 0

    if args.models:
        paths = []
        for wanted in args.models:
            hits = [Path(wanted)] if wanted.endswith(".glb") else [p for p in made if p.stem.startswith(wanted)]
            if not hits:
                raise SystemExit(f"No exported model starts with '{wanted}'")
            paths += [p for p in hits if p not in paths]
    else:
        paths = made

    failed = warned = 0
    for path in paths:
        errors, notes = report(path, settings, colours)
        failed += bool(errors)
        warned += any(tag == "warn " for tag, _ in notes)
    print(f"\n{len(paths)} checked: {failed} with errors, {warned} with warnings")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
