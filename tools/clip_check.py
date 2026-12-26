"""Check a rigged character or creature's clips: measure them, and render pose sheets or side-by-side videos.

  blender -b --factory-startup -P tools/clip_check.py -- <rigged .blend or .glb> <job> ...

  measure [CLIP ...]                      every clip, or those named: loops, feet, floor, stretched skin, arms through head or each other
  poses OUT.png CLIP[:VIEW[:N]] ...       a row of N poses for each; VIEW is side, front, tq (three-quarter) or back
  poses OUT.png CLIP:VIEW --ref VIDEO --frames 34,37,39 --at 0,.1,.2
                                          those frames of the video, over the clip at those moments (0 to 1)
  video OUT.mp4 CLIP[:VIEW]               the clip, its loop repeated to fill --seconds (4)
        --beside FILE                     next to a reference video, or the same clip from another .blend or .glb
        --pace N                          frames a second (30), to match a video's pace

  --speed Run=4.5,Walk=1.6                how fast the ground goes by, for a rig that doesn't store it
  --force                                 overwrite OUT

Changes nothing but OUT. The model faces -Y in Blender and its clips are NLA tracks. A rig script can leave a "clips" note on
its armature: {"Run": {"loop": true, "speed": 4.5}, "Lunge": {"travel": [0, .1, ...]}}; without one, Idle, Walk, Run and Rest
are taken to loop. In measure, ERROR exits 1; warn is for a person to inspect. Neither replaces watching the video.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

FPS, SIZE = 30, 720
VIEWS = {"side": (-1, -.05, .12), "front": (0, -1, .1), "tq": (-.75, -.8, .45), "back": (.7, .7, .6)}
LOOPS = ("Idle", "Walk", "Run", "Rest")
DOWN = .012                                                      # a sole lower than this is on the ground
GAP, UNDER, SLIDE = .001, .005, .05                              # metres, and metres a second
STRETCH = .12                                                    # edge stretch warning threshold (metres)


class Rig:
    def __init__(self, path, speeds):
        path = os.path.abspath(path)
        if not os.path.isfile(path):
            sys.exit("[clips] no such file: " + path)
        if path.lower().endswith(".blend"):
            bpy.ops.wm.open_mainfile(filepath=path)
        else:
            bpy.ops.wm.read_factory_settings(use_empty=True)
            bpy.context.scene.render.fps = FPS
            bpy.ops.import_scene.gltf(filepath=path)
        self.scene = bpy.context.scene
        self.mesh = next((o for o in bpy.data.objects if o.type == "MESH" and any(m.type == "ARMATURE" and m.object for m in o.modifiers)), None)
        if not self.mesh:
            sys.exit("[clips] nothing in it is skinned to a skeleton")
        self.arm = next(m.object for m in self.mesh.modifiers if m.type == "ARMATURE" and m.object)
        self.tracks = {t.name: t for t in (self.arm.animation_data.nla_tracks if self.arm.animation_data else ()) if t.strips}
        if not self.tracks:
            sys.exit("[clips] it has no clips (NLA tracks)")
        self.arm.animation_data.action = None
        self.notes = json.loads(self.arm.get("clips", "{}"))
        self.speeds = speeds
        self.arm.data.pose_position = "REST"
        self.rest = self.points()
        self.arm.data.pose_position = "POSE"
        low, high = self.rest.min(0), self.rest.max(0)
        self.tall, self.mid = high[2] - low[2], Vector((0, (low[1] + high[1]) / 2, low[2] + (high[2] - low[2]) * .47))

    def points(self):
        bpy.context.view_layer.update()
        o = self.mesh.evaluated_get(bpy.context.evaluated_depsgraph_get())
        a = np.empty(len(o.data.vertices) * 3)
        o.data.vertices.foreach_get("co", a)
        m = np.array(o.matrix_world)
        return a.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]

    def solo(self, clip):
        """Play only this clip. Returns its first frame and how many it lasts."""
        if clip not in self.tracks:
            sys.exit("[clips] no clip %s. It has %s" % (clip, ", ".join(self.tracks)))
        s, ad = self.tracks[clip].strips[0], self.arm.animation_data
        ad.use_nla = False
        ad.action, ad.action_slot = s.action, s.action_slot
        return round(s.action_frame_start), round(s.action_frame_end - s.action_frame_start)

    def loops(self, clip):
        return self.notes.get(clip, {}).get("loop", clip in LOOPS)

    def speed(self, clip):
        return self.speeds.get(clip, self.notes.get(clip, {}).get("speed"))

    def travel(self, clip, n):
        """How far the ground has gone by at each frame."""
        far = self.notes.get(clip, {}).get("travel")
        if far and clip not in self.speeds:
            return np.array((far + [far[-1]] * (n + 1))[:n + 1])
        return np.arange(n + 1) * (self.speed(clip) or 0) / FPS


def parts(rig):
    """Faces of the head and each forearm/hand, by dominant bone."""
    names = {g.index: g.name for g in rig.mesh.vertex_groups}
    own = [names[max(v.groups, key=lambda g: g.weight).group] if v.groups else "" for v in rig.mesh.data.vertices]
    head, arms = [], {"left": [], "right": []}
    for p in rig.mesh.data.polygons:
        on = [own[i] for i in p.vertices]
        if all(re.search(r"head|jaw|snout", n, re.I) for n in on):
            head.append(tuple(p.vertices))
        elif all(re.search(r"fore_?arm|lower_?arm|hand|finger|claw|thumb", n, re.I) for n in on):
            arms["left" if rig.rest[p.vertices[0], 0] > 0 else "right"].append(tuple(p.vertices))
    return head, arms


def measure(rig, clips):
    me, bad = rig.mesh.data, 0
    edges = np.empty(len(me.edges) * 2, dtype=np.int64)
    me.edges.foreach_get("vertices", edges)
    edges = edges.reshape(-1, 2)
    long = np.linalg.norm(rig.rest[edges[:, 0]] - rig.rest[edges[:, 1]], axis=1)
    loose = sum(1 for v in me.vertices if sum(g.weight for g in v.groups) < .5)
    if loose:
        print("ERROR %d vertices have no bone to move them" % loose)
        bad += 1
    names = {g.index: g.name for g in rig.mesh.vertex_groups}
    soles = {side: np.where((rig.rest[:, 2] - rig.rest[:, 2].min() < .03) & (rig.rest[:, 0] * s > .02))[0] for side, s in (("left", 1), ("right", -1))}
    head, arms = parts(rig)
    for clip in clips or rig.tracks:
        start, n = rig.solo(clip)
        frames = []
        for f in range(n + 1):
            rig.scene.frame_set(start + f)
            frames.append(rig.points())
        P = np.array(frames)
        errors, warns, facts = [], [], ["%.2f s" % (n / FPS)]
        if np.ptp(P, axis=0).max() < .001:
            print("ERROR %-16s nothing moves" % clip)
            bad += 1
            continue
        if rig.loops(clip):
            gap = np.linalg.norm(P[0] - P[-1], axis=1).max()
            facts.append("loops")
            if gap > GAP:
                errors.append("end is %.0f mm from start, so it jumps as it loops" % (gap * 1000))
        low = P[:, :, 2].min()
        if low < -UNDER:
            errors.append("goes %.0f mm under the floor, at frame %d" % (-low * 1000, P[:, :, 2].min(1).argmin()))
        speed = rig.speed(clip)
        if speed is None and clip in ("Walk", "Run"):
            warns.append("feet not measured: give its speed, --speed %s=..." % clip)
        else:
            ground = np.diff(rig.travel(clip, n)) * FPS
            for side, ids in soles.items():
                q = P[:, ids]
                v = np.diff(q, axis=0) * FPS
                down = (q[:-1, :, 2] < DOWN) & (q[1:, :, 2] < DOWN)
                if not down.any():
                    warns.append("%s foot never on the ground" % side)
                    continue
                slide = np.hypot(v[:, :, 0], v[:, :, 1] - ground[:, None])[down]
                facts.append("%s foot slides %.0f cm/s (worst %.0f)" % (side, slide.mean() * 100, slide.max() * 100))
                if slide.mean() > SLIDE:
                    (errors if ground.any() else warns).append("%s foot slides %.0f cm/s on average while down" % (side, slide.mean() * 100))
        fine = []
        for k in range(4 * n + 1 if any(arms.values()) else 0):
            rig.scene.frame_set(start + k // 4, subframe=k % 4 / 4)
            fine.append(rig.points().tolist())
        left, right = arms["left"], arms["right"]
        for what, one, other in (("left arm goes through head", head, left), ("right arm goes through head", head, right), ("arms go through each other", left, right)):
            if one and other:
                through = sorted({k // 4 for k, q in enumerate(fine) if BVHTree.FromPolygons(q, one).overlap(BVHTree.FromPolygons(q, other))})
                if through:
                    errors.append("%s at frame %s" % (what, ", ".join(map(str, through))))
        more = np.linalg.norm(P[:, edges[:, 0]] - P[:, edges[:, 1]], axis=2) - long
        f, e = np.unravel_index(more.argmax(), more.shape)
        if more[f, e] > STRETCH:
            by = max(me.vertices[edges[e, 0]].groups, key=lambda g: g.weight, default=None)
            warns.append("skin stretches %.0f cm at frame %d, by %s" % (more[f, e] * 100, f, names[by.group] if by else "no bone"))
        print("%s %-16s %s" % ("ERROR" if errors else "warn " if warns else "ok   ", clip, ", ".join(facts)))
        for kind, lines in (("ERROR", errors), ("warn ", warns)):
            for line in lines:
                print("        %s %s" % (kind, line))
        bad += len(errors)
    return bad


def stage(rig, size):
    sc = rig.scene
    for o in bpy.data.objects:
        o.hide_render = o is not rig.mesh
    sc.render.engine = "BLENDER_WORKBENCH"
    sh = sc.display.shading
    sh.color_type, sh.light, sh.background_type = "VERTEX" if rig.mesh.data.color_attributes else "MATERIAL", "STUDIO", "WORLD"
    sc.view_settings.view_transform = "Standard"
    sc.world = bpy.data.worlds.new("clips")
    sc.world.color = (.6, .6, .62)
    if rig.mesh.data.color_attributes:
        rig.mesh.data.color_attributes.active_color_index = rig.mesh.data.color_attributes.render_color_index = 0
    sc.render.resolution_x = sc.render.resolution_y = size
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    cam = bpy.data.objects.new("clips", bpy.data.cameras.new("clips"))
    cam.data.type, cam.data.ortho_scale, cam.data.clip_end = "ORTHO", rig.tall * 1.21, 200
    sc.collection.objects.link(cam)
    sc.camera = cam


def floor(rig, stripe):
    """Alternating stripes along travel path so sliding feet show."""
    wide, n = rig.tall * 1.3, int(rig.tall * 6 / stripe)
    points, faces, shades = [], [], []
    for i in range(-n, n):
        k = len(points)
        points += [(x, y * stripe, -.004) for x, y in ((-wide, i), (wide, i), (wide, i + 1), (-wide, i + 1))]
        faces.append((k, k + 1, k + 2, k + 3))
        shades.append(.33 if i % 2 else .40)
    m = bpy.data.meshes.new("floor")
    m.from_pydata(points, [], faces)
    col = m.color_attributes.new("Col", "FLOAT_COLOR", "CORNER")
    for p in m.polygons:
        for c in p.loop_indices:
            col.data[c].color = (shades[p.index],) * 3 + (1,)
    o = bpy.data.objects.new("floor", m)
    rig.scene.collection.objects.link(o)
    return o


def shoot(rig, view, frame, path):
    if view not in VIEWS:
        sys.exit("[clips] no view %s: %s" % (view, ", ".join(VIEWS)))
    d, cam = Vector(VIEWS[view]).normalized(), rig.scene.camera
    cam.location, cam.rotation_euler = rig.mid + d * 50, d.to_track_quat("Z", "Y").to_euler()
    rig.scene.frame_set(frame)
    rig.scene.render.filepath = path
    bpy.ops.render.render(write_still=True)


def pixels(path):
    i = bpy.data.images.load(path)
    i.colorspace_settings.name = "Non-Color"
    a = np.empty(i.size[0] * i.size[1] * 4, dtype=np.float32)
    i.pixels.foreach_get(a)
    a = a.reshape(i.size[1], i.size[0], 4)
    bpy.data.images.remove(i)
    return a


def save(a, path):
    i = bpy.data.images.new("out", a.shape[1], a.shape[0])
    i.colorspace_settings.name = "Non-Color"
    i.pixels.foreach_set(np.ascontiguousarray(a, dtype=np.float32).ravel())
    i.filepath_raw, i.file_format = path, "PNG"
    i.save()


def ffmpeg(*args):
    if not shutil.which("ffmpeg"):
        sys.exit("[clips] this needs ffmpeg on the PATH")
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], capture_output=True, text=True)
    if r.returncode:
        sys.exit("[clips] ffmpeg: " + r.stderr.strip())


def numbers(text, kind):
    return [kind(x) for x in text.split(",")]


def poses(rig, out, specs, args, tmp):
    size = 400
    stage(rig, size)
    rows = []
    if args.ref:
        if len(specs) != 1 or not args.frames or not args.at or len(numbers(args.frames, int)) != len(numbers(args.at, float)):
            sys.exit("[clips] --ref needs one CLIP:VIEW, and as many --frames as --at")
        row = []
        for k, f in enumerate(numbers(args.frames, int)):
            path = os.path.join(tmp, "ref%d.png" % k)
            ffmpeg("-i", args.ref, "-vf", "select=eq(n\\,%d),crop='min(iw,ih)':'min(iw,ih)',scale=%d:%d" % (f, size, size), "-frames:v", 1, path)
            if not os.path.isfile(path):
                sys.exit("[clips] the video has no frame %d" % f)
            row.append(pixels(path))
        rows.append(np.concatenate(row, 1))
    floor(rig, rig.tall / 5)
    for spec in specs:
        clip, view, count = (spec.split(":") + ["side", "6"][len(spec.split(":")) - 1:])[:3]
        start, n = rig.solo(clip)
        count = int(count)
        at = numbers(args.at, float) if args.at else [k / count if rig.loops(clip) else k / max(1, count - 1) for k in range(count)]
        row = []
        for t in at:
            path = os.path.join(tmp, "pose.png")
            shoot(rig, view, start + round(t * n), path)
            row.append(pixels(path))
        rows.append(np.concatenate(row, 1))
    wide = max(r.shape[1] for r in rows)
    save(np.concatenate([np.pad(r, ((0, 0), (0, wide - r.shape[1]), (0, 0)), constant_values=1) for r in rows][::-1]), out)


def film(rig, clip, view, folder):
    """Render one pass of a clip over a moving striped floor."""
    os.makedirs(folder)
    stage(rig, SIZE)
    start, n = rig.solo(clip)
    speed, far = rig.speed(clip) or 0, rig.travel(clip, n)
    stripe = speed * n / FPS / 4 if speed else rig.tall / 5
    ground = floor(rig, stripe)
    for i in range(n if rig.loops(clip) else n + 1):
        ground.location.y = far[i] % (2 * stripe)
        shoot(rig, view, start + i, os.path.join(folder, "%04d.png" % i))
    return os.path.join(folder, "%04d.png")


def video(rig, out, spec, args, tmp):
    clip, view = (spec.split(":") + ["side"])[:2]
    sides = [(["-stream_loop", -1, "-framerate", args.pace, "-i", film(rig, clip, view, os.path.join(tmp, "a"))], clip)]
    if args.beside and args.beside.lower().endswith((".blend", ".glb")):
        other = Rig(args.beside, rig.speeds)
        sides.insert(0, (["-stream_loop", -1, "-framerate", args.pace, "-i", film(other, clip, view, os.path.join(tmp, "b"))], os.path.basename(args.beside)))
    elif args.beside:
        sides.insert(0, (["-stream_loop", -1, "-i", os.path.abspath(args.beside)], os.path.basename(args.beside)))
    font = next((f for f in ("C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/System/Library/Fonts/Helvetica.ttc") if os.path.isfile(f)), "")
    chains = []
    for k, (_, label) in enumerate(sides):
        text = ",drawtext=fontfile='%s':fontsize=28:x=20:y=18:text='%s'" % (font.replace(":", "\\:"), label.replace("'", "").replace(":", " ")) if font else ""
        chains.append("[%d:v]crop='min(iw,ih)':'min(iw,ih)',scale=%d:%d,setsar=1,fps=48%s[v%d]" % (k, SIZE, SIZE, text, k))
    chains.append("[v0][v1]hstack[v]" if len(sides) == 2 else "[v0]null[v]")
    ffmpeg(*[a for s in sides for a in s[0]], "-filter_complex", ";".join(chains), "-map", "[v]", "-t", args.seconds, "-c:v", "libx264", "-crf", 19, "-pix_fmt", "yuv420p", out)


def main():
    ap = argparse.ArgumentParser(prog="clip_check.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model")
    ap.add_argument("job", choices=("measure", "poses", "video"))
    ap.add_argument("rest", nargs="*")
    ap.add_argument("--ref")
    ap.add_argument("--frames")
    ap.add_argument("--at")
    ap.add_argument("--beside")
    ap.add_argument("--pace", type=float, default=FPS)
    ap.add_argument("--seconds", type=float, default=4)
    ap.add_argument("--speed", default="")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else ["-h"])
    for f in (args.ref, args.beside):
        if f and not os.path.isfile(f):
            sys.exit("[clips] no such file: " + f)
    speeds = {k: float(v) for k, v in (x.split("=") for x in args.speed.split(",") if x)}
    if args.job != "measure":
        if len(args.rest) < 2 or args.job == "video" and len(args.rest) != 2:
            sys.exit("[clips] %s needs OUT and %s" % (args.job, "one CLIP" if args.job == "video" else "a CLIP"))
        out = os.path.abspath(args.rest[0])
        if not out.lower().endswith(".png" if args.job == "poses" else ".mp4"):
            sys.exit("[clips] OUT for %s is a %s" % (args.job, ".png" if args.job == "poses" else ".mp4"))
        if os.path.exists(out) and not args.force:
            sys.exit("[clips] %s is there already: --force to write over it" % out)
    rig = Rig(args.model, speeds)
    if args.job == "measure":
        sys.exit(1 if measure(rig, args.rest) else 0)
    with tempfile.TemporaryDirectory() as tmp:
        if args.job == "poses":
            poses(rig, out, args.rest[1:], args, tmp)
        else:
            video(rig, out, args.rest[1], args, tmp)
    print("[clips] " + out)


if __name__ == "__main__":
    main()
