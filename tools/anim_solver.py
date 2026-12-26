"""Procedural humanoid animation solver: converts compact Python keyframes into exported GLB clips.

Key each move from a reference video, not from imagination (see .claude/skills/animate/SKILL.md).

A move is a list of keys: where the pelvis, hips, chest, and feet are, where the right hand grips
the weapon, and which way the weapon points. Everything between is solved here: smooth curves,
two-handed arm IK, planted-foot travel matching, and wrist-roll optimization.

  blender -b --factory-startup -P tools/anim_solver.py -- <moves.py> export
  blender -b --factory-startup -P tools/anim_solver.py -- <moves.py> measure
  blender -b --factory-startup -P tools/anim_solver.py -- <moves.py> look <Clip> OUT.png [t,t,..]

Blender's axes: character faces -Y, right is -X, up is +Z. Angles round him are 0 ahead, + to his right.
Requires rig.body_glb in pipeline.json (Quaternius UAL bone names by default).
"""
import contextlib
import io
import json
import math
import os
import runpy
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Quaternion, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
import pipeline_config as cfg  # noqa: E402

_RIG = cfg.rig_config()
REPO = str(cfg.ROOT)
ANIM_DIR = str(cfg.animations_dir())
BODY = os.path.join(REPO, _RIG["body_glb"]) if _RIG["body_glb"] else ""
OUTFIT = os.path.join(REPO, _RIG["outfit_glb"]) if _RIG["outfit_glb"] else ""
SETS = {}
FPS = _RIG["fps"]
SPINE = list(_RIG["bones"].get("spine", ["spine_01", "spine_02", "spine_03"]))
AHEAD, UP = Vector((0, -1, 0)), Vector((0, 0, 1))
ROLLS = 72                                          # how many ways round the haft a hand's tried
SWINGS = [math.radians(d) for d in range(-30, 61, 15)]   # and how far out an elbow can swing
LOOSE = [math.radians(d) for d in range(-105, 106, 15)]    # a "loose" clip's, whose arms hang nearly straight: they turn from the shoulder
LEGS = ("thigh_l", "calf_l", "foot_l", "thigh_r", "calf_r", "foot_r")
ARMS = [b + s for b in ('upperarm_', 'lowerarm_', 'hand_') for s in 'rl']
WRIST_BEND, WRIST_TURN = 65.0, 95.0                 # degrees, for a real one. A clip's "wrists" lets them bend further
TRUNK = _RIG["trunk_bounds"]                        # body bounds (half-W, half-D, z-low, z-high) for arm clearance
ON_SHOULDER = Vector((0.01, 0.0, 0.127))            # where a haft lies on his shoulder, from the joint
KNEES_OUT = 0.12                                    # how far out to the sides his knees point, for one ahead: a stance's. A clip's own "knees" can bring them in
APART = 0.12                                        # hands closer than this along the haft would be in the same place: one goes over the other

PALM_LEANS, PALM_OUT = 25.0, -0.022                   # an open hand on a blade: its fingers lean out from straight up this far; and its palm's this much further out than a fist's (-: further in, behind it)
PALM_SQUARE = 3.0                                    # and how strictly the blade's flat is kept to the front of him
STRAIGHT = 0.985                                    # as straight as an arm goes
# In a "flows" clip his body goes before his hands, and the blade trails them: how many seconds ahead of the keys each is.
FLOW = dict(hips=0.035, tilt=0.03, chest=0.02, lean=0.02, side=0.01, haft=-0.012)

WRIST_DROPS = 32.0                                   # how far a loose hand hangs from its wrist, its arm held out level: degrees
HANGS_WITH = 0.35                                    # how much of his chest's turn an arm that just hangs from it takes
HEAD_LATE, HEAD_TURNS = 0.04, 0.3                    # a head that rides on his chest: how many seconds behind it, and how much of its turn it takes

# A key says only what changes from the one before. Lengths in metres, angles in degrees.
START = dict(
    pel=(0.0, 0.04, 0.80), hips=0.0, tilt=0.0, drop=0.0,      # the pelvis: where, turned (+ right), tipped forward, its right side dropped
    chest=0.0, lean=8.0, side=0.0,                  # the chest: turned, tipped forward, tipped to his right
    look=0.0, nod=0.0,                              # the head
    round=0.0,                                      # all of him but his feet, turned this far (+ right): for a spin. The rest of the key's as if he hadn't
    mid=(0.0, 0.04),                                # and what his grip's measured round, moved when he turns about one foot
    grip=(35.0, 0.30, 1.20),                        # the right hand's grip: round him, how far out, how high
    haft=(130.0, 50.0),                             # which way the weapon points: round him, and up
    out=0.0,                                        # how nearly straight his arms are: 1 pushes the grip away from his shoulders, or pulls it in, till one is
    wrist=(0.0, 0.0, 0.0, 0.0),                     # in a "wristed" clip, instead of haft: how far his right forearm's rolled (+ palm up), his wrist folded to his palm and to his thumb, and his elbow swung out. The weapon goes where that takes it
    left=-0.25,                                     # where the left hand holds it, along the haft from the right: - below it, + above
    palm=0.0,                                       # his left hand open, its palm to the back of a blade held flat across him: how much, against gripping it
    other=(-40.0, 0.35, 1.10), fist=(0.0, 60.0),    # a "one_handed" clip's left hand instead: where it is, as grip is, and which way its thumb's end points
    lets=0.0,                                       # in any other clip, his left hand come off the weapon to there, open and in line with his arm: how much
    free=(0.0, 90.0, 10.0, 10.0),                   # or, in a "swung" clip, swinging loose: its upper arm this far ahead of hanging straight down, its elbow bent this much, that elbow out from his side, and the hand in across him
    points=(0.0, -90.0, 0.0, 0.0),            # or, in a "pointed" one, which way that upper arm and forearm point, whatever his chest does: round him and up, and the same again. For an arm flung out level, or above it
    free_r=(0.0, 90.0, 10.0, 10.0),                 # and his right the same, in an "empty" clip, nothing in either
    arm=(0.0, 60.0, 0.32, 0.30),                    # and his right, in a "carried" clip, the weapon in it: the same two, then how far out from his middle his elbow and his fist stay
    shield=(0.13, -0.29, 1.15, -25.0, 5.0),         # in a "shielded" clip, the shield on his left arm: where its middle is (x, y, z), and which way it faces
    tuck=0.0, tucked=(-4.0, 0.23, 1.35, 90.0, 60.0),  # or held to his chest, which carries it: how much, and where it is and points were he stood straight
    fl=(0.12, -0.38, 15.0, 0.0, 0.0), fr=(-0.16, 0.45, -50.0, 0.0, 0.0),   # each foot: x, y, turned out, lifted, heel up
    theirs=0.0, when=0.0,                           # in a clip with an "over", a library's ("UAL2/Idle_Shield_Break"): how much of all but his arms is that one's, and how many seconds into it
    second=0.0, when2=0.0,                          # where "over" is a pair of them: how much of it's the second one, and how many seconds into that
    trails=0.0, ours=1.0,                           # with "their_arms" too: how many seconds into it his right arm is, if that "hangs" from his shoulder (it "swings": with the rest of him, as theirs does); and how much his left's the key's (its shield), not theirs
    raised=0.0,                                     # and that arm lifted this far from the shoulder, whichever way it's pointing, the weapon with it
    aimed=0.0,                                      # and that arm turned this much further round him (+ right) than "twist" turns his chest
    clear=(0.0, 0.0),                               # and that hand turned this far out to his right, and the weapon's end down, clear of what's in his other
    rise=0.0,                                       # with "our_feet": his hips this much higher than theirs
    chin=0.0,                                       # his head tipped this much further forward than theirs
    upright=0.0,                                    # his chest brought this much of the way from their lean, whichever way that is, to straight up
    twist=(0.0, 0.0, 0.0),                          # and his chest turned further than theirs: round to his right, tipped forward and to his right
    elbows=0.0,                                     # + lifts them out to the sides (a clip's "lifts": only this one)
)


def compass(degrees, up=0.0):
    a, e = math.radians(degrees), math.radians(up)
    return Vector((-math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))


def flat(v):
    return list(v) if isinstance(v, (tuple, list)) else [v]


def track(keys, name, t):
    """A cubic through every key, slowing at a key only where the value turns round."""
    pts = [(k["t"], flat(k[name])) for k in keys]
    if t <= pts[0][0]:
        out = pts[0][1]
    elif t >= pts[-1][0]:
        out = pts[-1][1]
    else:
        i = next(n for n in range(len(pts) - 1) if t < pts[n + 1][0])
        (t0, a), (t1, b) = pts[i], pts[i + 1]
        h = t1 - t0
        u = (t - t0) / h

        def slope(n, c):
            if n == 0 or n == len(pts) - 1:
                return 0.0
            (ta, va), (tb, vb), (tc, vc) = pts[n - 1], pts[n], pts[n + 1]
            l, r = (vb[c] - va[c]) / (tb - ta), (vc[c] - vb[c]) / (tc - tb)
            if l * r <= 0:
                return 0.0
            wl, wr = 2 * (tc - tb) + (tb - ta), (tc - tb) + 2 * (tb - ta)
            return (wl + wr) / (wl / l + wr / r)       # never past a key, so a hand doesn't swing out and back
        out = []
        for c in range(len(a)):
            m0, m1 = slope(i, c) * h, slope(i + 1, c) * h
            out.append((2 * u ** 3 - 3 * u * u + 1) * a[c] + (u ** 3 - 2 * u * u + u) * m0 + (-2 * u ** 3 + 3 * u * u) * b[c] + (u ** 3 - u * u) * m1)
    return out[0] if len(out) == 1 else out


def travel(clip, t):
    """How far ahead the game has carried him by now: the clip's step (its end speed too) and follow (and how long after the hit it waits)."""
    def leg(distance, seconds, end, at):
        if seconds <= 0 or at <= 0:
            return 0.0
        u = min(1.0, at / seconds)
        fast = 2 * distance / (1 + end)               # from this speed (times 1/seconds) evenly to end times it
        return fast * (u - (1 - end) * u * u / 2)
    hit = clip.get("hit", 0.0)
    gone = 0.0
    if "step" in clip:
        d, s, e = clip["step"]
        gone += leg(d, s, e, t - (hit - s))
    if "follow" in clip:
        d, s, e, wait = clip["follow"]
        gone += leg(d, s, e, t - hit - wait)
    return gone


def frame(along, bend):
    """A turn whose X is along a bone and Y the way it bends."""
    x = along.normalized()
    y = (bend - x * bend.dot(x)).normalized()
    return Matrix((x, y, x.cross(y))).transposed()


class Body:
    def __init__(self, arm):
        self.arm = arm
        self.rest = {b.name: b.matrix_local.copy() for b in arm.data.bones}
        self.parent = {b.name: b.parent.name if b.parent else None for b in arm.data.bones}
        self.order = [b.name for b in arm.data.bones]
        self.at = {n: m.translation.copy() for n, m in self.rest.items()}
        # Where a held weapon sits (player_view.tscn's Sword under hand_r): its grip, its haft and its face, at rest.
        self.held, self.libraries = {}, {}
        for s, side in (("r", -1), ("l", 1)):
            face = Vector((side * 0.985, 0, -0.172)).normalized()
            m = Matrix((face, AHEAD.cross(face), AHEAD)).transposed().to_4x4()
            m.translation = Vector((side * 0.803, 0.0459, 1.4125))
            self.held[s] = m

    def clavicle(self, chest, s, aim):
        """The chest's turn, and a shrug toward where the hand's going."""
        name = f"clavicle_{s}"
        was = chest.to_3x3() @ (self.at[f"upperarm_{s}"] - self.at[name])
        root = chest @ self.at[name]
        q = was.rotation_difference(aim - root)
        axis, angle = q.to_axis_angle()
        return Quaternion(axis, max(-0.42, min(0.42, angle * 0.40))).to_matrix() @ chest.to_3x3()

    def limb(self, root, end, a, b, pole):
        """Where the elbow or knee goes, and how far short the limb falls."""
        d = end - root
        far = d.length
        reach = min(far, (a + b) * 0.998)
        x = d.normalized()
        y = (pole - x * pole.dot(x)).normalized()
        c = (a * a + reach * reach - b * b) / (2 * a * reach)
        return root + x * (a * c) + y * (a * math.sqrt(max(0, 1 - c * c))), root + x * reach, far - reach

    def arm_for(self, chest, s, hand, lift, swing=0.0, elbow_at=None, limp=0.0):
        """One arm to a hand's place: turns by bone, the shortfall, and how bent and turned its wrist is. elbow_at: where its elbow's to be, if that's been settled. limp: how much the elbow just hangs, however he's leaning."""
        wrist = hand @ self.at[f"hand_{s}"]
        clav = self.clavicle(chest, s, wrist)
        root = chest @ self.at[f"clavicle_{s}"]
        shoulder = root + clav @ (self.at[f"upperarm_{s}"] - self.at[f"clavicle_{s}"])
        side = -1 if s == "r" else 1
        high = max(0.0, min(1.0, (wrist.z - shoulder.z + 0.1) / 0.5))
        pole = chest.to_3x3() @ Vector((side * (0.55 + lift), 0.45 - 1.1 * high, -0.8 + 0.3 * high + lift))
        a = (self.at[f"lowerarm_{s}"] - self.at[f"upperarm_{s}"]).length
        b = (self.at[f"hand_{s}"] - self.at[f"lowerarm_{s}"]).length
        pole = Quaternion((wrist - shoulder).normalized(), side * swing) @ pole     # + lifts the elbow out from his side
        pole = pole.normalized().lerp(UP * -0.85 - AHEAD * 0.5, limp)
        if elbow_at is not None:
            pole = elbow_at - shoulder
        elbow, end, short = self.limb(shoulder, wrist, a, b, pole)
        out0 = (self.at[f"lowerarm_{s}"] - self.at[f"upperarm_{s}"])
        fore0 = (self.at[f"hand_{s}"] - self.at[f"lowerarm_{s}"])
        up_d, fo_d = elbow - shoulder, end - elbow
        crease = end - shoulder
        crease = crease - up_d.normalized() * crease.dot(up_d.normalized())
        if crease.length < 1e-4:
            crease = -pole
        upper = frame(up_d, crease) @ frame(out0, AHEAD).inverted()
        # The crook of the elbow stays on the same side of the forearm.
        side_v = up_d.cross(crease)
        fore = frame(fo_d, side_v.cross(fo_d)) @ frame(fore0, AHEAD).inverted()
        rel = fore.inverted() @ hand.to_3x3()          # the hand's turn from straight on the forearm
        axis0 = fore0.normalized()
        bend = math.degrees((rel @ axis0).angle(axis0))
        q = rel.to_quaternion()
        turn = 2 * math.atan2(Vector((q.x, q.y, q.z)).dot(axis0), q.w)
        turn = (turn + math.pi) % (2 * math.pi) - math.pi
        fore = fore @ Quaternion(axis0, turn * 0.6).to_matrix()
        deep = self.deep(chest, shoulder, elbow, end)
        return dict(clav=clav, upper=upper, fore=fore, crook=(elbow - shoulder).cross((end - shoulder).normalized()).length), short, bend, math.degrees(turn), deep

    def deep(self, chest, shoulder, elbow, end):
        """How deep the elbow, or the arm to either side of it, is in his body."""
        still, deep = chest.inverted(), 0.0
        for p in (shoulder.lerp(elbow, 0.6), shoulder.lerp(elbow, 0.8), elbow, elbow.lerp(end, 0.35), elbow.lerp(end, 0.7), end):
            q = still @ p
            if TRUNK[2] < q.z < TRUNK[3]:
                deep = max(deep, (1 - math.hypot(q.x / TRUNK[0], q.y / TRUNK[1])) * TRUNK[1])
        return deep

    def palm(self, s):
        """Which way his palm faces as he's modelled: down."""
        n = (self.at[f"index_01_{s}"] - self.at[f"hand_{s}"]).cross(self.at[f"pinky_01_{s}"] - self.at[f"hand_{s}"]).normalized()
        return n if n.z < 0 else -n

    def swung(self, chest, s, how, lane=False, pointed=False):
        """An arm swinging from the shoulder, as a runner's does: its hand goes where the arm takes it, the wrist straight. It's steered by his chest, unless it
        keeps to a lane: then the last two of how are how far out from his middle his elbow and his fist stay, whatever his chest and shoulders do.
        pointed: how is which way its two halves point instead ("points")."""
        side = 1 if s == "l" else -1
        fore_up, bend = (math.radians(v) for v in how[:2])
        out, over = (0.0, 0.0) if lane else (math.radians(v) * side for v in how[2:])
        ahead = chest.to_3x3() @ AHEAD
        facing = frame(Vector((ahead.x, ahead.y, 0)), UP)                                   # which way his chest's turned, upright
        way = lambda angle, side: (facing @ Vector((math.sin(angle) * math.cos(side), -math.cos(angle) * math.cos(side), math.sin(side)))).normalized()
        a = (self.at[f"lowerarm_{s}"] - self.at[f"upperarm_{s}"])
        b = (self.at[f"hand_{s}"] - self.at[f"lowerarm_{s}"])
        up_d, fo_d = (compass(*how[:2]), compass(*how[2:])) if pointed else (way(fore_up, -out), way(fore_up + bend, over))
        root = chest @ self.at[f"clavicle_{s}"]
        clav = self.clavicle(chest, s, root + up_d)
        shoulder = root + clav @ (self.at[f"upperarm_{s}"] - self.at[f"clavicle_{s}"])
        if lane:
            hand = (self.held[s].translation - self.at[f"hand_{s}"]).length
            def along(angle, across):
                """A way that goes this much of its length to the side, at this angle forward of straight down seen from his side."""
                across = max(-0.9, min(0.9, across))
                return (Vector((0, 0, -math.cos(angle))) + AHEAD * math.sin(angle)) * math.sqrt(1 - across * across) + Vector((across, 0, 0))
            up_d = along(fore_up, (how[2] * side - shoulder.x) / a.length)
            fo_d = along(fore_up + bend, (how[3] - how[2]) * side / (b.length + hand))
        elbow = shoulder + up_d * a.length
        end = elbow + fo_d * b.length
        crease = fo_d - up_d * fo_d.dot(up_d)
        side_v = up_d.cross(crease)
        fore = frame(fo_d, side_v.cross(fo_d)) @ frame(b, AHEAD).inverted()
        out = {f"clavicle_{s}": clav, f"upperarm_{s}": frame(up_d, crease) @ frame(a, AHEAD).inverted(), f"lowerarm_{s}": fore, f"hand_{s}": fore}
        if pointed:                                    # the nearer level it is, the more his palm's turned to the ground and his hand hangs from the wrist
            level = max(0.0, min(1.0, (math.degrees(math.asin(fo_d.z)) + 55) / 35))
            down = (-UP + fo_d * fo_d.z).normalized()
            palm = fore @ self.palm(s)
            palm = (palm - fo_d * palm.dot(fo_d)).normalized()
            rolls = math.atan2(palm.cross(down).dot(fo_d), palm.dot(down)) * level
            out[f"lowerarm_{s}"] = Quaternion(fo_d, rolls * 0.5).to_matrix() @ fore
            out[f"hand_{s}"] = (Quaternion(fo_d.cross(down), math.radians(WRIST_DROPS) * level) @ Quaternion(fo_d, rolls)).to_matrix() @ fore
        fist = end + fo_d * (self.held[s].translation - self.at[f"hand_{s}"]).length
        return dict(out=out, bend=0.0, turn=0.0, short=0.0, deep=self.deep(chest, shoulder, elbow, end), fist=fist, elbow=elbow)

    def strapped(self):
        """Where a shield on his left arm is, from that hand at rest: its middle, its face along Z (CharacterModel's _offHandOffset)."""
        def turned(x, y, z, at):
            m = Matrix((x, y, z)).transposed().to_4x4()
            m.translation = Vector(at)
            return m
        face, _, haft = self.held["l"].to_3x3().col
        fist = turned(Vector((-0.172, -0.985, 0)), Vector((0, 0, 1)), Vector((-0.985, 0.172, 0)), (0.043, 0.097, 0.020))      # that hand's grip, in the game's bone
        off = turned(Vector((0.047, 0.007, -0.999)), Vector((-0.118, -0.993, -0.012)), Vector((-0.992, 0.118, -0.046)), (-0.027, 0.094, 0.016))
        return turned(-face, haft, haft.cross(face), self.held["l"].translation) @ fist.inverted() @ off

    def wheeled(self, how, whole):
        """A shield's place, turned with the rest of him."""
        at = Quaternion(UP, -math.radians(whole)) @ Vector(how[:3])
        return (*at, how[3] + whole, how[4])

    def shielded(self, chest, how, swing=0.0):
        """His left arm behind a shield strapped to it: across the back of it, the wrist straight, wherever that puts his elbow."""
        middle, facing, strap = Vector(how[:3]), compass(*how[3:]).normalized(), self.strapped()
        along = Vector((-1, 0, 0))                     # which way his forearm goes: whichever keeps it flat against the shield
        for _ in range(6):
            along = (along - facing * along.dot(facing)).normalized()
            haft = along.cross(facing).normalized()
            hand = Matrix((along, haft.cross(along), haft)).transposed().to_4x4() @ self.held["l"].inverted()
            hand.translation += middle - (hand @ strap).translation
            parts, short, bend, turn, deep = self.arm_for(chest, "l", hand, 0.0, swing)
            along = parts["fore"] @ (self.at["hand_l"] - self.at["lowerarm_l"])
        out = dict(clavicle_l=parts["clav"], upperarm_l=parts["upper"], lowerarm_l=parts["fore"], hand_l=hand.to_3x3())
        through = max(0.0, (hand @ self.at["hand_l"] - along - middle).dot(facing) + 0.03)      # how far his elbow's out through the front of it
        return dict(out=out, bend=bend, turn=turn, short=short, deep=deep, cost=(bend / 60) ** 4 + (turn / 70) ** 4 + max(0.0, short) * 40 + 0.5 * swing * swing + (deep / 0.03) ** 2 + (through / 0.03) ** 2)

    def library(self, clip, at):
        """How he stands this far into a clip of a library's: each bone's turn from the T-pose, and where his pelvis is."""
        if clip not in self.libraries:
            lib, name = clip.split("/")
            objects, actions = set(bpy.data.objects), set(bpy.data.actions)
            bpy.ops.import_scene.gltf(filepath=os.path.join(ANIM_DIR, lib + ".glb"))
            act = next(a for a in bpy.data.actions if a not in actions and a.name.split(".")[0] == name)
            for o in [o for o in bpy.data.objects if o not in objects]:
                bpy.data.objects.remove(o, do_unlink=True)
            play(self.arm, act)
            frames, (first, last) = [], act.frame_range
            for f in range(round(last - first) + 1):
                bpy.context.scene.frame_set(round(first) + f)
                now = {b.name: b.matrix.copy() for b in self.arm.pose.bones}
                frames.append(({b: (m.to_3x3().normalized() @ self.rest[b].to_3x3().inverted()).to_quaternion() for b, m in now.items()}, now["pelvis"].translation.copy()))
            self.arm.animation_data_clear()
            for b in self.arm.pose.bones:
                b.matrix_basis = Matrix.Identity(4)
            for a in [a for a in bpy.data.actions if a not in actions]:
                bpy.data.actions.remove(a)
            self.libraries[clip] = frames
        frames = self.libraries[clip]
        f = max(0.0, min(len(frames) - 1.0, at * FPS))
        i = min(int(f), len(frames) - 2)
        (a, pa), (b, pb) = frames[i], frames[i + 1]
        return {n: a[n].slerp(b[n], f - i) for n in a}, pa.lerp(pb, f - i)

    def libraried(self, clip, when, second, when2):
        """A moment of the clip this one's over, or of the pair of them."""
        if isinstance(clip["over"], str):
            return self.library(clip["over"], when)
        (a, pa), (b, pb) = (self.library(c, at) for c, at in zip(clip["over"], (when, when2)))
        return {n: a[n].slerp(b[n], second) for n in a}, pa.lerp(pb, second)

    def hung(self, chest, s, now, clear=(0.0, 0.0), yaw=None, raised=0.0):
        """An arm as a library has it, hung from his shoulder as that is here, turning only a little with his chest; and where a weapon in it sits.
        yaw: turned just this far round instead, and not tipped, so a flat cut stays flat however much more upright he is than theirs."""
        on = Quaternion().slerp((chest.to_3x3() @ now["spine_03"].to_matrix().inverted()).to_quaternion(), HANGS_WITH).to_matrix() if yaw is None else Quaternion(UP, -math.radians(yaw)).to_matrix()
        reach = sum((on @ now[f"{b}_{s}"].to_matrix() @ (self.at[f"{e}_{s}"] - self.at[f"{b}_{s}"]) for b, e in (("upperarm", "lowerarm"), ("lowerarm", "hand"))), Vector())
        lift = Quaternion(Vector((reach.x, reach.y, 0)).cross(UP), math.radians(raised)).to_matrix() @ on
        out, at, last, above = {}, chest @ self.at[f"clavicle_{s}"], None, None
        for b in ("clavicle", "upperarm", "lowerarm", "hand"):
            b = f"{b}_{s}"
            if last:
                at = at + above @ (self.at[b] - self.at[last])
            out[b] = above = (on if last is None else lift) @ now[b].to_matrix()
            much = {"hand": 1.0, "lowerarm": 0.4}.get(b[:-2], 0.0)      # a wrist's turn is the forearm's too
            if much:
                out[b] = above = (Quaternion(UP, -math.radians(clear[0] * much)) @ Quaternion((1, 0, 0), math.radians(clear[1] * much))).to_matrix() @ above
            last = b
        hand = above.to_4x4()
        hand.translation = at - above @ self.at[last]
        return dict(out=out, bend=0.0, turn=0.0, short=0.0, deep=0.0, at=hand @ self.held[s])

    def reached(self, chest, grip, left):
        """A grip moved straight away from his shoulders, or to them, till the arm that has further to go is straight. left: from his right hand to his left."""
        def short(p):
            """How far the shorter of his arms falls."""
            gaps = []
            for s, hand in (("r", p), ("l", p + left)):
                shoulder = chest @ self.at[f"clavicle_{s}"] + self.clavicle(chest, s, hand) @ (self.at[f"upperarm_{s}"] - self.at[f"clavicle_{s}"])
                bones = [self.at[f"{b}_{s}"] for b in ("upperarm", "lowerarm", "hand")] + [self.held[s].translation]
                gaps.append((hand - shoulder).length - ((bones[1] - bones[0]).length + (bones[2] - bones[1]).length) * STRAIGHT - (bones[3] - bones[2]).length * 0.8)
            return max(gaps)
        middle = chest @ ((self.at["upperarm_r"] + self.at["upperarm_l"]) / 2)
        way, near, far = (grip - middle).normalized(), 0.1, 1.2
        for _ in range(14):
            half = (near + far) / 2
            near, far = (half, far) if short(middle + way * half) < 0 else (near, half)
        return middle + way * near

    def straight(self, keys, name, t):
        """A hand's place on a straight line from each key to the next, not round him."""
        right, ahead, z = track([dict(t=k["t"], at=(k[name][1] * math.sin(math.radians(k[name][0])), k[name][1] * math.cos(math.radians(k[name][0])), k[name][2])) for k in keys], "at", t)
        return Vector((-right, 0.04 - ahead, z))

    def pose(self, keys, clip, t):
        """What a moment asks for, but the arms: the turns of the trunk and legs, and the weapon's grip and line."""
        ends = min(1.0, t / 0.12, (keys[-1]["t"] - t) / 0.12) if clip.get("flows") else 0.0     # all of him together at each end, where it joins another clip
        g = lambda n: track(keys, n, t + FLOW.get(n, 0.0) * ends)
        whole = g("round")
        turn = lambda yaw, lean, side=0.0: (Quaternion(UP, -math.radians(yaw + whole)) @ Quaternion(Vector((1, 0, 0)), math.radians(lean)) @ Quaternion(Vector((0, 1, 0)), math.radians(-side))).to_matrix()
        hips = turn(g("hips"), g("tilt"), g("drop"))
        top = turn(g("chest"), g("lean"), g("side"))
        rides = clip.get("rides")
        if rides:                                      # his head goes with his chest, a moment behind it: tipped this much of the way it is, and turned a little
            late = lambda n: track(keys, n, max(0.0, t - HEAD_LATE))
            tipped = (turn(late("chest"), late("lean"), late("side")) @ UP)
            head = Quaternion().slerp(UP.rotation_difference(tipped), rides).to_matrix() @ turn(g("look") + HEAD_TURNS * (late("chest") - g("look")), g("nod"))
        else:
            head = turn(g("look"), g("nod") + g("lean") * 0.25)
        turns = {"pelvis": hips}
        place = {"pelvis": Vector(g("pel"))}
        qh, qc = hips.to_quaternion(), top.to_quaternion()
        at = place["pelvis"].copy()
        last = "pelvis"
        for i, b in enumerate(SPINE):
            at = at + turns[last] @ (self.at[b] - self.at[last])
            turns[b] = qh.slerp(qc, (i + 1) / 3).to_matrix()
            last = b
        chest = turns["spine_03"].to_4x4()
        chest.translation = at - turns["spine_03"] @ self.at["spine_03"]
        qk = head.to_quaternion()
        turns["neck_01"] = qc.slerp(qk, 0.5).to_matrix()
        turns["Head"] = head
        back = travel(clip, t)

        def leg(s, side):
            """One leg to where the keys have that foot, from wherever his hips are. How far short it falls."""
            stepped = clip.get("feet")                 # each foot at times of its own, not the keys'
            x, y, yaw, lift, heel = track([dict(t=k[0], at=k[1:]) for k in stepped["f" + s]], "at", t) if stepped else g("f" + s)
            hips = turns["pelvis"]
            foot = Quaternion(UP, math.radians(yaw)).to_matrix() @ Quaternion(Vector((1, 0, 0)), math.radians(heel)).to_matrix()
            ball0, ankle0 = self.at[f"ball_{s}"], self.at[f"foot_{s}"]
            ball = Vector((x, y + (back if "skids" not in clip else travel(clip, min(t, clip["skids"]))), ball0.z + lift))      # skids: from then on they slide along with him
            ankle = ball + foot @ (ankle0 - ball0)
            hip = place["pelvis"] + hips @ (self.at[f"thigh_{s}"] - self.at["pelvis"])
            thigh0, calf0 = self.at[f"calf_{s}"] - self.at[f"thigh_{s}"], ankle0 - self.at[f"calf_{s}"]
            forward = Quaternion(UP, math.radians((yaw + whole) * 0.7 - whole)).to_matrix() @ AHEAD
            knee, end, less = self.limb(hip, ankle, thigh0.length, calf0.length, forward + Quaternion(UP, -math.radians(whole)).to_matrix() @ Vector((side * clip.get("knees", KNEES_OUT), 0, 0)))
            hinge = forward.cross(UP)                  # the knee's, across him: not "ahead", which the shin itself points along with his heel up behind him
            turns[f"thigh_{s}"] = frame(knee - hip, hinge.cross(knee - hip)) @ frame(thigh0, AHEAD).inverted()
            turns[f"calf_{s}"] = frame(end - knee, hinge.cross(end - knee)) @ frame(calf0, AHEAD).inverted()
            turns[f"foot_{s}"] = foot
            turns[f"ball_{s}"] = Quaternion(UP, math.radians(yaw)).to_matrix()
            return less
        short = [leg("l", 1), leg("r", -1)]
        theirs, arms = g("theirs"), None
        if theirs > 0:
            now, pel = self.libraried(clip, g("when"), g("second"), g("when2"))
            if clip.get("mirrored"):                   # from his hips up it's the other way round: for a blow to his right arm, where theirs takes one to the left
                other = lambda b: b[:-1] + {"l": "r", "r": "l"}[b[-1]] if b[-2:] in ("_l", "_r") else b
                now = {b: now[b] if b in ("pelvis", *LEGS, "ball_l", "ball_r") else Quaternion((q.w, q.x, -q.y, -q.z)) for b, q in ((b, now[other(b)]) for b in now)}
            if whole:
                wheel = Quaternion(UP, -math.radians(whole))
                now, pel = {b: wheel @ q for b, q in now.items()}, wheel @ pel
            for b in ("pelvis", *SPINE, "neck_01", "Head", *LEGS, "ball_l", "ball_r"):
                turns[b] = turns[b].to_quaternion().slerp(now[b], theirs).to_matrix()
            facing = turns["spine_03"] @ AHEAD
            yaw, tip, over = g("twist")
            across = Vector((facing.x, facing.y, 0)).normalized().cross(UP)
            up = (turns["spine_03"] @ UP).rotation_difference(UP)
            further = lambda much: (Quaternion(UP, -math.radians(yaw * much)) @ Quaternion().slerp(up, g("upright") * much) @ Quaternion(across, -math.radians(tip * much)) @ Quaternion(across.cross(UP), math.radians(over * much))).to_matrix()
            for i, b in enumerate(SPINE):
                turns[b] = further((i + 1) / 3) @ turns[b]
            turns["neck_01"], turns["Head"] = further(0.6) @ turns["neck_01"], further(0.3) @ turns["Head"]
            for b, much in (("neck_01", 0.5), ("Head", 1.0)):
                turns[b] = Quaternion(across, -math.radians(g("chin") * much)).to_matrix() @ turns[b]
            place["pelvis"] = place["pelvis"].lerp(pel, theirs)
            place["pelvis"].z += g("rise")
            if clip.get("our_feet"):                   # his body theirs, but the steps the keys': the game carries him further than theirs goes
                short = [leg("l", 1), leg("r", -1)]
            at, last = place["pelvis"].copy(), "pelvis"
            for b in SPINE:
                at, last = at + turns[last] @ (self.at[b] - self.at[last]), b
            chest = turns["spine_03"].to_4x4()
            chest.translation = at - turns["spine_03"] @ self.at["spine_03"]
            if clip.get("their_arms"):
                hangs = clip["their_arms"] == "hangs"
                arms = {s: self.hung(chest, s, self.libraried(clip, g("trails" if hangs and s == "r" else "when"), g("second"), g("when2"))[0], g("clear") if s == "r" else (0.0, 0.0), None if hangs else yaw + whole + (g("aimed") if s == "r" else 0.0), g("raised") if s == "r" else 0.0) for s in "rl"}
        if clip.get("straight"):                       # his hands go over his head, not round him: straight from each grip to the next
            grip = self.straight(keys, "grip", t)
        else:
            az, r, z = g("grip")
            grip = compass(az + whole) * r + Vector((*g("mid"), z))
        way, rise = g("haft")
        haft, left = compass(way + whole, rise).normalized(), g("left")
        if clip.get("shouldered"):                     # it lies on his right shoulder, his hand this far down it: it goes where that goes, and turns with his chest only so much
            on = clip["shouldered"]
            haft = compass(*on["haft"])
            haft = haft.lerp(Quaternion(UP, -math.radians(g("chest"))) @ haft, on["follows"]).normalized()
            grip = chest @ (self.at["upperarm_r"] + ON_SHOULDER) - haft * on["down"]
        elbow = None
        if clip.get("carried"):                        # it hangs from his right arm, which swings: the grip's where that takes it
            arm = self.swung(chest, "r", g("arm"), lane=True)
            grip, elbow = arm["fist"], arm["elbow"]
        if clip.get("by") == "l":                      # the keys say where his left hand is, not his right
            grip = grip - haft * left
        if g("out") > 0:
            grip = grip.lerp(self.reached(chest, grip, haft * left), g("out"))
        free = None
        if clip.get("one_handed"):
            at, way, tuck = self.straight(keys, "other", t), compass(*g("fist")).normalized(), g("tuck")
            if tuck > 0:
                az, r, z, faz, fup = g("tucked")
                at, way = at.lerp(chest @ (compass(az) * r + Vector((0, 0, z))), tuck), way.slerp(chest.to_3x3() @ compass(faz, fup), tuck)
            if whole:                                  # round with the rest of him
                wheel = Quaternion(UP, -math.radians(whole))
                at, way = wheel @ at, wheel @ way
            left, free = 0.0, dict(grip=at, haft=way, left=0.0, off=Vector((0, 0, 0)))
        # low: the lower hand, which is always at the butt. off: the left hand's way round the right when they pass.
        off = chest.to_3x3() @ AHEAD
        off = (off - haft * off.dot(haft)).normalized() * math.sqrt(max(0.0, APART ** 2 - left ** 2))
        return dict(turns=turns, pel=place["pelvis"], chest=chest, grip=grip, elbow=elbow, haft=haft, left=left, low=min(left, 0.0), off=off, lift=g("elbows"), lifts=clip.get("lifts", "rl"), palm=g("palm"), wrist=g("wrist") if clip.get("wristed") else None, lets=g("lets"), own=self.straight(keys, "other", t), short=max(short), loose=clip.get("loose"), wrists=clip.get("wrists", WRIST_BEND), free=free, swung=g("points" if clip.get("pointed") else "free"), pointed=clip.get("pointed", False) if clip.get("swung") else None, empty=g("free_r") if clip.get("empty") else None,
                    shield=self.wheeled(g("shield"), whole) if clip.get("shielded") else None, arms=arms, ours=g("ours"))

    def face(self, p, roll):
        """Across the haft, this far round it (0: as near up as can be)."""
        up = UP if abs(p["haft"].z) < 0.95 else AHEAD
        return Quaternion(p["haft"], roll) @ (up - p["haft"] * up.dot(p["haft"])).normalized()

    def crook(self, p, parts):
        """How much an elbow out of its place shows: in a "loose" clip, less the straighter the arm."""
        return min(1.0, 0.1 + parts["crook"] / 0.16) if p.get("loose") else 1.0

    def hold(self, p, s, roll, swing=0.0):
        """One hand on the haft, turned this far round it, and the elbow swung this far out: the arm to it, how hard that is on it, and where a weapon in it sits."""
        face = self.face(p, roll)
        m = Matrix((face, p["haft"].cross(face), p["haft"])).transposed().to_4x4()
        m.translation = p["grip"] if s == "r" else p["grip"] + p["haft"] * p["left"] + p["off"]
        if s == "l" and p["palm"] > 0:
            m = self.palmed(p, m)
        if s == "l" and p["lets"] > 0:                 # on its way to a place of its own, straight on from his forearm, however his elbow has that
            shoulder = p["chest"] @ self.at["upperarm_l"]
            free = Matrix.Translation(p["own"]) @ (self.at["hand_l"] - self.at["upperarm_l"]).rotation_difference(p["own"] - shoulder).to_matrix().to_4x4() @ self.held["l"].to_3x3().to_4x4()
            for _ in range(3):
                parts, _, _, turn, _ = self.arm_for(p["chest"], "l", free @ self.held["l"].inverted(), p["lift"], swing, limp=p["lets"])
                fore = parts["fore"] @ Quaternion((self.at["hand_l"] - self.at["lowerarm_l"]).normalized(), -0.6 * math.radians(turn)).to_matrix()
                free = Matrix.Translation(p["own"]) @ (fore @ self.held["l"].to_3x3()).to_4x4()
            m = Matrix.Translation(m.translation.lerp(p["own"], p["lets"])) @ m.to_quaternion().slerp(free.to_quaternion(), p["lets"]).to_matrix().to_4x4()
        hand = m @ self.held[s].inverted()
        parts, short, bend, turn, deep = self.arm_for(p["chest"], s, hand, p["lift"] if s in p.get("lifts", "rl") else 0.0, swing, p["elbow"] if s == "r" else None, p["lets"] if s == "l" else 0.0)
        out = {f"clavicle_{s}": parts["clav"], f"upperarm_{s}": parts["upper"], f"lowerarm_{s}": parts["fore"], f"hand_{s}": hand.to_3x3()}
        more = p["wrists"] - WRIST_BEND
        cost = (bend / p["wrists"]) ** 4 + (turn / (WRIST_TURN + more)) ** 4 + max(0.0, short) * 40 + 0.8 * swing * swing * self.crook(p, parts) + (deep / 0.03) ** 2
        return dict(out=out, cost=cost, bend=bend, turn=turn, short=short, deep=deep, at=m)


    def wristed(self, p):
        """His right hand by its wrist, not by which way the weapon points: that's rigid in his fist, so when his forearm rolls it goes round with it."""
        turn, fold, side, swing = (math.radians(a) for a in p["wrist"])
        along = (self.at["hand_r"] - self.at["lowerarm_r"]).normalized()
        across = (AHEAD - along * AHEAD.dot(along)).normalized()       # the way his thumb is, at rest
        bent = across * fold + along.cross(across) * side
        rel = (Quaternion(along, turn) @ Quaternion(bent.normalized() if bent.length > 1e-6 else across, bent.length)).to_matrix()
        hand = Matrix.Translation(p["grip"]) @ self.held["r"].to_3x3().to_4x4() @ self.held["r"].inverted()
        for i in range(40):                            # where his wrist is depends on how the hand's turned, and that on where his wrist is
            parts, short, bend, turned, deep = self.arm_for(p["chest"], "r", hand, p["lift"], swing)
            fore = parts["fore"] @ Quaternion(along, -0.6 * math.radians(turned)).to_matrix()
            to = (fore @ rel).to_quaternion()
            if i > 5:                                  # it goes to and fro when his arm's folded up: half way each time
                to = hand.to_quaternion().slerp(to, 0.5)
            at = (to.to_matrix() @ self.held["r"].to_3x3()).to_4x4()
            at.translation = p["grip"]
            hand = at @ self.held["r"].inverted()
        parts, short, bend, turned, deep = self.arm_for(p["chest"], "r", hand, p["lift"], swing)
        out = {"clavicle_r": parts["clav"], "upperarm_r": parts["upper"], "lowerarm_r": parts["fore"], "hand_r": hand.to_3x3()}
        return dict(out=out, bend=bend, turn=turned, short=short, deep=deep, at=at)

    def palmed(self, p, gripped):
        """Where the left hand would be round a haft, for its palm flat on the back of the blade instead: pushing it out, its fingers up and a little outward."""
        up = self.face(p, 0.0)
        out = up.cross(p["haft"])
        out = out if out.dot(p["chest"].to_3x3() @ AHEAD) > 0 else -out
        fingers = Quaternion(out, math.radians(PALM_LEANS) * (1 if out.cross(up).dot(p["haft"]) > 0 else -1)) @ up
        m = Matrix((fingers, -out, out.cross(fingers))).transposed()
        q = gripped.to_quaternion().slerp(m.to_quaternion(), p["palm"])
        at = gripped.translation + out * (PALM_OUT * p["palm"])
        m = q.to_matrix().to_4x4()
        m.translation = at
        return m


def rolls_for(body, poses, s, start=None, end=None, still=False, lead=None, swings=SWINGS, steady=()):
    """For every frame, how far round the haft a hand is and how far out its elbow's swung: chosen over the whole clip, to be easy on
    the wrist and smooth. lead: for the frames up to a hit, which way the weapon's moving and how much it matters, so that its face leads."""
    n, step, states = len(poses), 2 * math.pi / ROLLS, [(k, e) for e in range(len(swings)) for k in range(ROLLS)]

    # A roll's measured from "up", which swings round as the haft does: carry each one to the next frame by the least turn.
    def carried(i, roll):
        a, b = poses[i], poses[i + 1]
        fb = a["haft"].rotation_difference(b["haft"]) @ body.face(a, roll)
        base = body.face(b, 0.0)
        return math.atan2(base.cross(fb).dot(b["haft"]), base.dot(fb))

    def wrap(a, whole):
        return (a + whole / 2) % whole - whole / 2
    held = [[body.hold(p, s, k * step, swings[e]) for k, e in states] for p in poses]
    costs, turns = [[h["cost"] for h in row] for row in held], [[h["turn"] for h in row] for row in held]
    for i, (way, much) in (lead or {}).items():
        for q, (k, _) in enumerate(states):
            costs[i][q] += 28 * much * (1 - body.face(poses[i], k * step).dot(way) ** 2)      # a hammer has a face at both ends
    for which, at in ((0, start), (-1, end)):          # it carries on from another clip, or into one: the same way round
        if at is not None:
            costs[which] = [c + 1e3 * abs(wrap(k * step - at[0], 2 * math.pi)) + 1e3 * abs(swings[e] - at[1]) for c, (k, e) in zip(costs[which], states)]
    if still:                                          # hardly moves: hold it the one way round
        k, e = states[min(range(len(states)), key=lambda q: sum(c[q] for c in costs))]
        return [(k * step, swings[e])] * n
    best, back = costs[0][:], []
    for i in range(n - 1):
        to = [carried(i, k * step) / step for k in range(ROLLS)]
        row, came = [1e9] * len(states), [0] * len(states)
        stiff = 0.05 * (1 + 12 * (lead or {}).get(i + 1, (0, 0.0))[1])      # a heavy head doesn't twist over while it's flying
        stiff = max(stiff, 1.2) if i + 1 in steady else max(stiff, 0.3) if steady else stiff      # nor in a "steady" swing, all the way through it
        for j, (kj, ej) in enumerate(states):
            near = round(to[kj])
            for ks in range(near - 7, near + 8):
                off = ks - to[kj]
                for e in range(max(0, ej - 1), min(len(swings), ej + 2)):
                    v, q = best[j] + stiff * off * off + 0.4 * (e - ej) ** 2, e * ROLLS + ks % ROLLS
                    if v < row[q] and abs(turns[i + 1][q] - turns[i][j]) < 150:      # never round the back: a forearm would spin
                        row[q], came[q] = v, j
        best = [v + c for v, c in zip(row, costs[i + 1])]
        back.append(came)
    q = min(range(len(states)), key=lambda q: best[q])
    path = [q]
    for came in reversed(back):
        q = came[q]
        path.append(q)
    path = [states[q] for q in path[::-1]]
    # The steps smoothed out: what each roll has turned beyond being carried along with the haft, and the elbow.
    along, extra = [path[0][0] * step], [0.0]
    for i in range(1, n):
        along.append(carried(i - 1, along[-1]))
        extra.append(extra[-1] + wrap(path[i][0] * step - along[i] - extra[-1], 2 * math.pi))
    out = [swings[e] for _, e in path]

    def smooth(v):
        for _ in range(2):
            v = [v[0]] + [(v[i - 1] + 2 * v[i] + v[i + 1]) / 4 for i in range(1, n - 1)] + [v[-1]]
        return v
    return [(a + x, e) for a, x, e in zip(along, smooth(extra), smooth(out))]


def solve(body, name, clip):
    """Every frame of a clip: the poses, and each hand's roll round the haft. The weapon turns with his right; his left turns on it."""
    keys, now = [], dict(START)
    for key in clip["keys"]:
        now = {**now, **key}
        keys.append(now)
    n = int(round(keys[-1]["t"] * FPS)) + 1
    poses = [body.pose(keys, clip, i / FPS) for i in range(n)]
    starts, ends = clip.get("start_roll", (None, None)), clip.get("end_roll", (None, None))
    lead, hit = {}, clip.get("hit")
    faced = clip.get("faced", 1.0)                     # how much it matters that its face leads: 0 for a stab, less for a blade his wrists are crossed on
    if hit is not None and faced:                      # which way its head's going, across the haft
        heads = [p["grip"] + p["haft"] * (clip["head"] + p["low"] - clip["butt"]) for p in poses]
        ways = {i: heads[i + 1] - heads[i - 1] for i in range(max(1, round(hit * FPS) - 7), min(n - 1, round(max(hit, clip.get("cuts", 0.0)) * FPS) + 3))}      # cuts: till when, for a long sweep
        fast = max(w.length for w in ways.values())
        for i, way in ways.items():                    # the whole of the way in, and harder the faster it's going
            across = way - poses[i]["haft"] * way.dot(poses[i]["haft"])
            lead[i] = (across.normalized(), faced * (way.length / fast) ** 2)
        for i in range(round(hit * FPS), round(clip.get("planted", 0.0) * FPS) + 1):      # on the ground till then, face down
            lead[i] = ((UP - poses[i]["haft"] * poses[i]["haft"].z).normalized(), 1.0)
    for i in range(n) if clip.get("knuckles") else ():     # a stab: the back of his hand out to his side all through it, his thumb on top, this strictly.
        lead[i] = ((UP - poses[i]["haft"] * poses[i]["haft"].z).normalized(), clip["knuckles"])
    for i, p in enumerate(poses):     # and with his left palm on the back of a blade, its flat's kept square to what's ahead, as far as it's on it
        if p["palm"] > 0:
            lead[i] = ((UP - p["haft"] * p["haft"].z).normalized(), PALM_SQUARE * p["palm"] * (1 - p["lets"]))
    # What each hand's holding: the same haft, or his left's own, in a one-handed clip.
    each = {"r": poses, "l": [{**p, **p["free"]} if p["free"] else p for p in poses]}
    swings = LOOSE if clip.get("loose") else SWINGS
    # What's in his left hand kept from leaning over, for a bow: this many degrees round from straight up or down, as it sits in his fist.
    upright = {i: (Quaternion(p["haft"], math.radians(clip["plumb"])) @ (UP - p["haft"] * p["haft"].z).normalized(), 1.0) for i, p in enumerate(each["l"])} if "plumb" in clip else None
    steady = [i for i in range(n) if clip.get("steady") and clip["steady"][0] <= i / FPS <= clip["steady"][1]]
    both = []
    for i, s in enumerate("rl"):
        if s == "l" and clip.get("shielded"):          # its elbow as far out all through
            both.append([(0.0, min(SWINGS, key=lambda e: sum(body.shielded(p["chest"], p["shield"], e)["cost"] for p in poses)))] * n)
        elif clip.get("swung" if s == "l" else "empty") or s == "r" and (clip.get("their_arms") or clip.get("wristed")):
            both.append([(0.0, 0.0)] * n)
        elif s == "l" and "speed" in clip:               # a run's free arm swings: worked out for three times round and the middle one kept, so it closes
            round_ = rolls_for(body, each[s][:-1] * 3, s, lead=upright and {i: upright[i % (n - 1)] for i in range(3 * n - 3)}, swings=swings)[n - 1:2 * n - 2]
            both.append(round_ + round_[:1])
        else:
            both.append(rolls_for(body, each[s], s, starts[i], ends[i], name.endswith("_Loop"), lead if s == "r" else upright, swings, steady if s == "r" else ()))
    rolls = list(zip(*both))
    frames, worst, fist, flat = [], {"slides": (0, 0)}, fingers(body), open_hand(body)
    shut = {b: q for b, q in fingers(body, empty=True).items()}
    curls = {"index": 0.18, "middle": 0.28, "ring": 0.36, "pinky": 0.42, "thumb": 0.3}      # open and easy: each finger curled a little more than the one before
    spread = {b: Quaternion().slerp(q.to_quaternion(), curls[b.split("_")[0]]).to_matrix() for b, q in shut.items()}
    for i, (p, other, (r, l)) in enumerate(zip(poses, each["l"], rolls)):
        right = {**body.swung(p["chest"], "r", p["empty"]), "at": Matrix.Identity(4)} if p["empty"] else p["arms"]["r"] if p["arms"] else body.wristed(p) if p["wrist"] else body.hold(p, "r", *r)
        left = body.shielded(p["chest"], p["shield"], l[1]) if p["shield"] else body.swung(p["chest"], "l", p["swung"], pointed=p["pointed"]) if p["swung"] else body.hold(other, "l", *l)
        if p["arms"]:
            left["out"] = {b: p["arms"]["l"]["out"][b].to_quaternion().slerp(q.to_quaternion(), p["ours"]).to_matrix() for b, q in left["out"].items()}
        # The lower hand never leaves its place at the end of the haft: when that's his left, and the right slides, the weapon moves in the right.
        weapon = left["at"] if clip.get("held") == "l" else right["at"] @ Matrix.Translation((0, 0, p["low"] - clip["butt"]))
        turns = {**p["turns"], **right["out"], **left["out"]}
        opened = max(other["palm"], other["lets"])
        if opened > 0:                                 # his fingers opening off it
            for f in ("index", "middle", "ring", "pinky", "thumb"):
                above = turns["hand_l"]
                for j in (1, 2, 3):
                    b = f"{f}_0{j}_l"
                    above = turns[b] = above @ fist[b].to_quaternion().slerp(flat[b], opened).to_matrix()
        for s in [s for s, loose in (("l", p["swung"]), ("r", p["empty"])) if loose]:      # nothing in it: shut, or his left "spread" open, when he's balancing with it
            for f in ("index", "middle", "ring", "pinky", "thumb"):
                above = turns[f"hand_{s}"]
                for j in (1, 2, 3):
                    q = shut[f"{f}_0{j}_{s}"]
                    above = turns[f"{f}_0{j}_{s}"] = above @ (spread[f"{f}_0{j}_l"] if s == "l" and clip.get("spread") else q)
        frames.append((turns, p["pel"], weapon))
        for s, arm in (("right", right), ("left", left)):
            for what in ("bend", "turn", "short", "deep"):
                worst[s, what] = max(worst.get((s, what), (-1, 0)), (abs(arm[what]), i))
        worst["legs"] = max(worst.get("legs", (-1, 0)), (p["short"], i))
        for s in ("fl", "fr") if i else ():              # a foot on the ground stays where it is
            was, now = (track(keys, s, j / FPS) for j in (i - 1, i))
            slid = math.hypot(now[0] - was[0], now[1] - was[1] - clip.get("speed", 0.0) / FPS)      # a run's go back with the ground
            if max(was[3], now[3]) < 0.015:
                worst["slides"] = max(worst.get("slides", (0, 0)), (slid, i))
        if i in lead and lead[i][1] > 0.35:
            worst["face"] = max(worst.get("face", (-1, 0)), (math.degrees(math.acos(min(1, abs(body.face(p, r[0]).dot(lead[i][0]))))), i))
    say = lambda s: f"{s} wrist bends {worst[s, 'bend'][0]:.0f} (f{worst[s, 'bend'][1]}) turns {worst[s, 'turn'][0]:.0f} (f{worst[s, 'turn'][1]}) short {worst[s, 'short'][0] * 100:.0f} cm (f{worst[s, 'short'][1]}) in him {worst[s, 'deep'][0] * 100:.0f} cm (f{worst[s, 'deep'][1]})"
    print(f"MOVE {name}: {n} frames, {say('right')}, {say('left')}, legs {worst['legs'][0] * 100:.0f}@f{worst['legs'][1]} cm, a foot slides {worst['slides'][0] * 100:.0f} cm (f{worst['slides'][1]})"
          + (f", face {worst['face'][0]:.0f} off (f{worst['face'][1]})" if "face" in worst else ""))
    turned = lambda a, b: math.degrees(math.acos(min(1.0, abs(a.to_quaternion().dot(b.to_quaternion())))) * 2)
    quick, at, bone = max((abs(turned(m[0][b], c[0][b]) - turned(a[0][b], m[0][b])), i + 1, b) for i, (a, m, c) in enumerate(zip(frames, frames[1:], frames[2:])) for b in ARMS)
    print(f"     jerkiest: {bone} changes speed by {quick:.0f} degrees a frame (f{at})")
    spun, at, bone = max((turned(a[0][b], c[0][b]), i + 1, b) for i, (a, c) in enumerate(zip(frames, frames[1:])) for b in LEGS)
    if spun > 60:
        print(f"     LEG SPINS: {bone} turns {spun:.0f} degrees in a frame (f{at})")
    if hit is not None:
        over = [turned_over(a[2], b[2]) for a, b in zip(frames, frames[1:])]
        tip = lambda b: max((math.degrees((f[0][b] @ UP).angle(UP)), i) for i, f in enumerate(frames))
        before = max(range(min(len(over), round(hit * FPS) + 5)), key=lambda i: abs(over[i]))
        print(f"     turns over in his hands {abs(over[before]):.0f} degrees a frame at most (f{before}) up to the hit; chest tips {tip('spine_03')[0]:.0f} (f{tip('spine_03')[1]}), head {tip('Head')[0]:.0f} (f{tip('Head')[1]})")
        for i, (_, _, w) in enumerate(frames):
            head = w @ Vector((0, 0, clip["head"]))
            if abs(i - hit * FPS) < 8 and i % 2 == round(hit * FPS) % 2:
                print(f"     f{i}: head {math.degrees(math.atan2(-head.x, -(head.y))):.0f} deg, {math.hypot(head.x, head.y):.2f} m out, {head.z:.2f} up")
    return frames, rolls


SHUT_THUMB = ((0.85, -0.10, -0.50), (0.55, 0.60, -0.58), (-0.05, 0.99, 0.00))      # each of its bones' ways, for the left hand of a T-pose


def fingers(body, empty=False):
    """A fist round a haft, or shut on itself: each finger bone's own turn, from the T-pose's flat hand."""
    out = {}
    for s, side in (("r", -1), ("l", 1)):
        for f, (a, b, c) in {"index": (62, 82, 50), "middle": (66, 86, 52), "ring": (68, 88, 52), "pinky": (70, 88, 50)}.items():
            for i, deg in enumerate((a + 16, b + 12, c + 22) if empty else (a, b, c)):
                out[f"{f}_0{i + 1}_{s}"] = Quaternion(Vector((0, 1, 0)), math.radians(-side * -deg)).to_matrix()
        # The thumb goes the other way round the haft, over the fingertips; or folds across them.
        was = Quaternion()
        for i, way in enumerate(SHUT_THUMB if empty else ((0.45, -0.55, -0.70), (0.60, -0.05, -0.80), (0.80, 0.45, -0.35))):
            m = body.rest[f"thumb_0{i + 1}_{s}"]
            now = (m.to_3x3() @ Vector((0, 1, 0))).rotation_difference(Vector((side * way[0], way[1], way[2])).normalized())
            out[f"thumb_0{i + 1}_{s}"] = (was.inverted() @ now).to_matrix()
            was = now
    return out


def open_hand(body):
    """The left hand laid flat, as fingers() gives a fist: its palm flat, its fingers bent over the blade's edge, and its thumb up beside them."""
    out = {f"{f}_0{j}_l": Quaternion(Vector((0, 1, 0)), math.radians(deg))
           for f, bends in {"index": (18, 38, 28), "middle": (22, 44, 32), "ring": (26, 48, 34), "pinky": (30, 50, 34)}.items() for j, deg in enumerate(bends, 1)}
    was = Quaternion()
    for j, way in enumerate(((0.80, -0.50, 0.33), (0.80, -0.50, 0.25), (0.75, -0.35, -0.45)), 1):
        now = (body.rest[f"thumb_0{j}_l"].to_3x3() @ Vector((0, 1, 0))).rotation_difference(Vector(way).normalized())
        out[f"thumb_0{j}_l"] = was.inverted() @ now
        was = now
    return out


def turned_over(a, b):
    """How far a weapon rolls about its own haft from one frame to the next, beyond what swinging it does, in degrees."""
    along, across = Vector((0, 0, 1)), Vector((0, 1, 0))
    was, now = a.to_3x3() @ along, b.to_3x3() @ along
    carried, there = was.rotation_difference(now) @ (a.to_3x3() @ across), b.to_3x3() @ across
    return math.degrees(math.atan2(carried.cross(there).dot(now), carried.dot(there)))


def bake(body, name, frames):
    arm = body.arm
    act = bpy.data.actions.new(name)
    act.use_fake_user = True
    arm.animation_data_create()
    arm.animation_data.action = act
    fist = fingers(body)
    was = {}
    for i, (turns, pel, _) in enumerate(frames):
        done = {}
        for b in body.order:
            par = body.parent[b]
            above = done.get(par, Matrix.Identity(3))
            if b in turns:
                done[b] = turns[b]
            elif b in fist:
                done[b] = above @ fist[b]
            else:
                done[b] = above.copy()
            rest = body.rest[b].to_3x3()
            q = (rest.inverted() @ above.inverted() @ done[b] @ rest).to_quaternion()
            if b in was and q.dot(was[b]) < 0:
                q = -q
            was[b] = q
            pb = arm.pose.bones[b]
            pb.rotation_mode = "QUATERNION"
            if b in turns or b in fist:
                pb.rotation_quaternion = q
                pb.keyframe_insert("rotation_quaternion", frame=i)
        pb = arm.pose.bones["pelvis"]
        pb.location = body.rest["pelvis"].to_3x3().inverted() @ (pel - body.at["pelvis"])
        pb.keyframe_insert("location", frame=i)
    return act


def play(arm, act):
    arm.animation_data_create()
    arm.animation_data.action = act
    if act.slots:
        arm.animation_data.action_slot = act.slots[0]


def export(arm, acts, path):
    for tr in list(arm.animation_data.nla_tracks):
        arm.animation_data.nla_tracks.remove(tr)
    arm.animation_data.action = None
    for name, act in acts.items():
        tr = arm.animation_data.nla_tracks.new()
        tr.name = name
        strip = tr.strips.new(name, 0, act)
        strip.name = name
    bpy.ops.object.select_all(action="DESELECT")
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=True, export_yup=True, export_skins=True, export_animations=True,
                              export_animation_mode="NLA_TRACKS", export_nla_strips=True, export_nla_strips_merged_animation_name="")
    check(acts, path)
    print("MOVE wrote", path, os.path.getsize(path) // 1024, "KB")


def check(acts, path):
    """Every clip came out as long as it was keyed: a hit has to fall on the tick the game says it does."""
    with open(path, "rb") as f:
        data = f.read()
    head = json.loads(data[20:20 + int.from_bytes(data[12:16], "little")])
    long = {a["name"]: max(head["accessors"][s["input"]]["max"][0] for s in a["samplers"]) for a in head["animations"]}
    for name, act in acts.items():
        want = act.frame_range[1] / FPS
        assert abs(long[name] - want) < 0.01, f"{name} is {long[name]:.2f} s in the file, not {want:.2f}"


def dress(arm, act, model):
    """Load optional outfit and held weapon for preview renders."""
    def fetch(path):
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=path)
        return [o for o in bpy.data.objects if o not in before]
    other = None
    if OUTFIT and os.path.isfile(OUTFIT):
        other = next((o for o in fetch(OUTFIT) if o.type == "ARMATURE"), None)
        if other:
            play(other, act)
    held = None
    if model and os.path.isfile(os.path.join(REPO, model)):
        held = next((o for o in fetch(os.path.join(REPO, model)) if o.type == "MESH"), None)
        if held:
            held.rotation_mode = "QUATERNION"
    play(arm, act)
    return other, held


def look(arm, body, act, frames, model, path, times):
    """Rows: his right side, the front, and an isometric angle. Columns: moments."""
    _, held = dress(arm, act, model)
    bpy.ops.mesh.primitive_plane_add(size=6)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.light, scene.display.shading.color_type = "STUDIO", "MATERIAL"
    scene.display.shading.show_shadows = True
    scene.render.resolution_x = scene.render.resolution_y = 330
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam.data.type, cam.data.ortho_scale = "ORTHO", 2.9
    import numpy as np
    rows = []
    for k, place in enumerate(((-5, 0, 1.0), (0, -5, 1.0), (-3.2, -3.2, 5.2))):
        row = []
        for t in times:
            f = min(len(frames) - 1, int(round(t * FPS)))
            scene.frame_set(f)
            if held:
                held.matrix_world = frames[f][2]
            aim = Vector((0, -0.2, 0.95))
            cam.location = aim + Vector(place) - Vector((0, 0, 1.0 if k < 2 else 0.9))
            cam.rotation_euler = (aim - cam.location).to_track_quat("-Z", "Y").to_euler()
            scene.render.filepath = path + "_tmp.png"
            bpy.ops.render.render(write_still=True)
            img = bpy.data.images.load(path + "_tmp.png")
            row.append(np.array(img.pixels[:]).reshape(330, 330, 4))
            bpy.data.images.remove(img)
        rows.append(np.concatenate(row, axis=1))
    sheet = np.concatenate(rows[::-1], axis=0)
    img = bpy.data.images.new("sheet", sheet.shape[1], sheet.shape[0])
    img.pixels = sheet.ravel()
    img.filepath_raw, img.file_format = path, "PNG"
    img.save()
    os.remove(path + "_tmp.png")
    print("MOVE looked", path)


def common(spec):
    """What every clip of a set has the same."""
    return {k: v for k, v in spec.items() if k in ("head", "butt", "held")}


def him():
    """An empty scene with the configured character rig loaded."""
    if not BODY or not os.path.isfile(BODY):
        sys.exit("[anim_solver] Set rig.body_glb in pipeline.json to a valid rigged .glb/.gltf first.")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = FPS
    bpy.ops.import_scene.gltf(filepath=BODY)
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    if arm.animation_data:
        arm.animation_data_clear()
    for a in list(bpy.data.actions):
        bpy.data.actions.remove(a)
    return Body(arm), arm


def solve_set(body, which, names=None, quiet=False):
    """Solve a set's clips in order, chaining start/end wrist rolls across after/into links."""
    spec, done = SETS[which], {}
    need, todo = set(), list(names or spec["clips"])
    while todo:
        name = todo.pop()
        if name not in need:
            need.add(name)
            todo += [spec["clips"][name][k] for k in ("after", "into") if k in spec["clips"][name]]
    for name in (n for n in spec["clips"] if n in need):
        clip = {**common(spec), **spec["clips"][name]}
        if "after" in clip:
            clip["start_roll"] = done[clip["after"]][2][-1]
        if "into" in clip:
            clip["end_roll"] = done[clip["into"]][2][0]
        with contextlib.redirect_stdout(io.StringIO() if quiet else sys.stdout):
            done[name] = (clip, *solve(body, name, clip))
    return done


def load_moves_file(path):
    """Load a move-set .py file defining SPEC (and optional SET_NAME)."""
    path = Path(path).resolve()
    if not path.is_file():
        sys.exit(f"[anim_solver] Move file not found: {path}")
    mod = runpy.run_path(str(path))
    if "SPEC" not in mod:
        sys.exit(f"[anim_solver] {path} must define a SPEC dict")
    name = mod.get("SET_NAME", path.stem)
    SETS[name] = mod["SPEC"]
    return name


def main():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if len(args) < 2:
        print("Usage: blender -b --factory-startup -P tools/anim_solver.py -- <moves.py> <measure|export|look> [args...]")
        sys.exit(0)
    moves_path, cmd, *rest = args
    which = load_moves_file(moves_path)
    body, arm = him()
    if cmd == "look":
        clip, out, *more = rest
        spec = SETS[which]
        frames, _ = solve(body, clip, {**common(spec), **spec["clips"][clip]})
        times = [float(x) for x in more[0].split(",")] if more else [len(frames) / FPS * i / 7 for i in range(8)]
        look(arm, body, bake(body, clip, frames), frames, spec.get("model", ""), out, times)
        return
    done = solve_set(body, which)
    if cmd == "export":
        os.makedirs(ANIM_DIR, exist_ok=True)
        acts = {name: bake(body, name, frames) for name, (_, frames, _) in done.items()}
        export(arm, acts, os.path.join(ANIM_DIR, which + ".glb"))


if __name__ == "__main__":
    main()
