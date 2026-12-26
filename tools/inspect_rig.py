"""Inspect a rigged character (.glb, .gltf, .blend) and optionally render a start-frame reference image.

  blender -b --factory-startup -P tools/inspect_rig.py -- path/to/character.glb
  blender -b --factory-startup -P tools/inspect_rig.py -- path/to/character.glb --start-frame ref_side.png --view side

Prints:
  - Mesh bounding box in metres (width x depth x height)
  - Full bone list (name, parent, head Z)
  - Best-guess pipeline.json "rig.bones" mapping (auto-detects UAL, Mixamo, and Rigify names)

With --start-frame OUT.png, renders a clean orthographic still of the character on a neutral grey
background, ready to drop into a video generator's start-frame slot (e.g. Google Flow).
"""
import argparse
import json
import os
import re
import sys

import bpy
from mathutils import Vector

VIEWS = {
    "side": (-1.0, -0.05, 0.08),
    "front": (0.0, -1.0, 0.08),
    "tq": (-0.75, -0.75, 0.20),
    "back": (0.0, 1.0, 0.08),
}

PATTERNS = {
    "root": [r"^root$"],
    "pelvis": [r"^pelvis$", r"hips?$"],
    "neck": [r"^neck(_01)?$", r"mixamorig:?neck$"],
    "head": [r"^head$", r"mixamorig:?head$"],
    "clavicle_l": [r"clavicle[_.]?l$", r"leftshoulder$", r"shoulder\.l$"],
    "upperarm_l": [r"upperarm[_.]?l$", r"leftarm$", r"upper_arm\.l$"],
    "lowerarm_l": [r"lowerarm[_.]?l$", r"leftforearm$", r"forearm\.l$"],
    "hand_l": [r"hand[_.]?l$", r"lefthand$"],
    "clavicle_r": [r"clavicle[_.]?r$", r"rightshoulder$", r"shoulder\.r$"],
    "upperarm_r": [r"upperarm[_.]?r$", r"rightarm$", r"upper_arm\.r$"],
    "lowerarm_r": [r"lowerarm[_.]?r$", r"rightforearm$", r"forearm\.r$"],
    "hand_r": [r"hand[_.]?r$", r"righthand$"],
    "thigh_l": [r"thigh[_.]?l$", r"leftupleg$"],
    "calf_l": [r"(calf|shin)[_.]?l$", r"leftleg$"],
    "foot_l": [r"foot[_.]?l$", r"leftfoot$"],
    "thigh_r": [r"thigh[_.]?r$", r"rightupleg$"],
    "calf_r": [r"(calf|shin)[_.]?r$", r"rightleg$"],
    "foot_r": [r"foot[_.]?r$", r"rightfoot$"],
}


def load_model(path):
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        sys.exit(f"[inspect_rig] file not found: {path}")
    if path.lower().endswith(".blend"):
        bpy.ops.wm.open_mainfile(filepath=path)
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=path)
    arm = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    return arm, meshes


def guess_bones(names):
    found = {}
    for slot, regexes in PATTERNS.items():
        for rx in regexes:
            hit = next((n for n in names if re.search(rx, n, re.I)), None)
            if hit:
                found[slot] = hit
                break
    spines = [n for n in names if re.search(r"spine", n, re.I) and not re.search(r"fk|ik|mch|def", n, re.I)]
    if spines:
        found["spine"] = spines
    return found


def render_start_frame(meshes, out_path, view, res=1024):
    if view not in VIEWS:
        sys.exit(f"[inspect_rig] unknown view '{view}'; choose from {', '.join(VIEWS)}")
    pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
    low = Vector([min(p[i] for p in pts) for i in range(3)])
    high = Vector([max(p[i] for p in pts) for i in range(3)])
    mid = (low + high) / 2
    tall = max(high.z - low.z, 0.5)

    sc = bpy.context.scene
    sc.render.engine = "BLENDER_WORKBENCH"
    sc.display.shading.light = "STUDIO"
    sc.display.shading.color_type = "VERTEX" if any(m.data.color_attributes for m in meshes) else "MATERIAL"
    sc.display.shading.background_type = "WORLD"
    sc.view_settings.view_transform = "Standard"
    sc.world = bpy.data.worlds.new("StartFrame")
    sc.world.color = (0.72, 0.72, 0.74)
    sc.render.resolution_x = res if view != "side" else int(res * 16 / 9)
    sc.render.resolution_y = res
    sc.render.image_settings.file_format = "PNG"

    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = tall * 1.45
    cam.data.clip_end = 200
    d = Vector(VIEWS[view]).normalized()
    cam.location = mid + d * 40
    cam.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    sc.collection.objects.link(cam)
    sc.camera = cam

    out_path = os.path.abspath(out_path)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    sc.render.filepath = out_path
    bpy.ops.render.render(write_still=True)
    print(f"[inspect_rig] saved start frame: {out_path}")


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else ["-h"]
    ap = argparse.ArgumentParser(prog="inspect_rig.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model", help="path to rigged .glb, .gltf, or .blend")
    ap.add_argument("--start-frame", metavar="OUT.png", help="render a start-frame reference image")
    ap.add_argument("--view", default="side", choices=tuple(VIEWS), help="camera angle for --start-frame (default: side)")
    args = ap.parse_args(argv)

    arm, meshes = load_model(args.model)
    if meshes:
        pts = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
        low = [min(p[i] for p in pts) for i in range(3)]
        high = [max(p[i] for p in pts) for i in range(3)]
        print(f"Bounds (m): {high[0]-low[0]:.2f} W x {high[1]-low[1]:.2f} D x {high[2]-low[2]:.2f} H  (Z: {low[2]:.3f}..{high[2]:.3f})")
    if not arm:
        print("No armature found.")
    else:
        bones = list(arm.data.bones)
        print(f"Armature '{arm.name}': {len(bones)} bones")
        for b in bones:
            parent = b.parent.name if b.parent else "-"
            h = arm.matrix_world @ b.head_local
            print(f"  {b.name:<24} parent={parent:<20} head_z={h.z:.3f} m")
        print("\nSuggested pipeline.json rig.bones:")
        print(json.dumps(guess_bones([b.name for b in bones]), indent=2))
    if args.start_frame:
        if not meshes:
            sys.exit("[inspect_rig] no mesh to render")
        render_start_frame(meshes, args.start_frame, args.view)


if __name__ == "__main__":
    main()
