---
name: animate
description: Making, changing, checking, or filming character or creature animations using the video-referenced, code-keyed Blender workflow. Use before keying or re-timing any clip, planning a weapon or enemy moveset, inspecting a character rig, or writing video reference prompts.
---

# Animation Workflow

**Read first:** `STYLE.md`, `pipeline.json`, and `references/motion-principles.md`.

## The order

Do one move, or one small combo set, at a time. **STOP** means end your turn and wait for the user.

1. **Agree the moves:** what each move does, when the hit/action lands, how it flows into the next, and whether it loops. **STOP** unless already agreed.
2. **Choose the source**, in this order:
   1. A CC0 / licensed library clip (e.g. Quaternius UAL) that already fits as-is.
   2. A library clip's body with only the action arm keyed on top (best for quick flinches, blocks, or sudden knocks).
   3. **Keyed in code, traced from a reference video** (Google Flow or self-filmed).
   
   **Never animate from imagination** (except multi-legged insects/spiders solved procedurally). Made-up swings and runs almost always lack weight, hip tilt, and timing.
3. **Get a reference video:**
   - Render a clean start-frame still of the actual character with `tools/inspect_rig.py -- <model> --start-frame art-src/<name>/reference/start_side.png --view side` (and `front` for twisting moves).
   - Give the user a short prompt (one move per clip, locked-off camera, whole body in frame, plain background, real-time speed, no cuts, alone in the scene) and tell them what to name the saved `.mp4` in `art-src/<name>/reference/`. **STOP** for the video.
   - For combos, use a frame from the end of the previous clip as the start frame of the next.
4. **Key it in code:**
   - Body first (pelvis travel/drop, hip turn & tilt, chest twist & lean, head follow-through), then feet (planted feet move backwards at exact ground/travel speed), then hands/weapon last.
   - For humanoid weapon clips, use `tools/anim_solver.py` + `tools/anim_keys.py` (with `pipeline.json`'s `rig` config). For custom creatures, use the creature's own `art-src/<name>/rig.py`.
5. **Measure & inspect yourself:**
   - Run `tools/clip_check.py -- <rigged.glb/.blend> measure` (or `anim_solver.py -- measure ...`) to catch loop gaps, floor penetration, foot sliding, self-intersection, and wrist/arm spin.
   - Render pose sheets (`poses`) against the reference video (`--ref`) and a side-by-side preview video (`video ... --beside ref.mp4`).
   - Check the result against every item in `references/motion-principles.md` and the traps below.
6. **Show the film / pose sheet. STOP.** The user decides when it feels right—numbers catch bugs, eyes judge feel.

## What people notice first (common traps)

- **Too small / stiff:** At game camera distance, realistic motion reads as robotic. Copy the video's timing, then push the trunk further: more lean, more twist, more sink, more hip tilt.
- **Weapon rolling in the hands mid-swing:** Any turnover happens slowly in the wind-up; from the drop through impact the grip stays steady. Measure spin along the *whole arm* from shoulder to wrist—a straight arm can flip 180° between two good poses.
- **Bent arm on a big swing:** Reach out in the wind-up and be nearly straight at impact.
- **The arm doing all the work:** Feet push -> hips turn -> chest winds up and whips through -> shoulder, arm, hand follow. Check the off-hand after twisting the chest.
- **An empty hand looking stiff or "like a paddle":** Drop the wrist, curl the fingers, bend the elbow, let the elbow lead, and keep it to the side/front—never pinned straight behind the back.
- **Scuttling feet:** Quick tiny steps to cover distance look comical. Use one long stride, and let the game's root travel carry any extra leap while both feet are airborne.
- **Constant speed:** Slow wind-up, fast strike, slow settle. Even speed everywhere looks floaty and mechanical.
- **Adapting one weapon's run to another:** A run carries its weapon's weight; trace a fresh run for a different weight class.
- **Stiff, level hips in a run/walk:** The hip on the lifted leg's side drops, weight shifts over the planted foot, and shoulders tilt the opposite way.
- **Bending the weapon's path to save a wrist:** Get the weapon's arc right first (e.g. a flat horizontal cut); slightly exceeding anatomical wrist limits is invisible at game distance, whereas a crooked swing path is obvious.

## Commands

Run from the repo root. Replace `blender` with `project.blender` from `pipeline.json`.

| Goal | Command |
|---|---|
| Inspect rig & bone map | `blender -b --factory-startup -P tools/inspect_rig.py -- <character.glb>` |
| Render start frame for video gen | `blender -b --factory-startup -P tools/inspect_rig.py -- <character.glb> --start-frame ref_side.png --view side` |
| Measure clips (loops, feet, collisions) | `blender -b --factory-startup -P tools/clip_check.py -- <rigged.glb> measure [--speed Run=4.5,Walk=1.6]` |
| Pose sheet beside reference frames | `blender -b --factory-startup -P tools/clip_check.py -- <rigged.glb> poses out.png Run:side --ref ref.mp4 --frames 10,16,22 --at 0,.33,.66` |
| Side-by-side preview video | `blender -b --factory-startup -P tools/clip_check.py -- <rigged.glb> video out.mp4 Run:side --beside ref.mp4 --pace 30` |
| Check rig skinning reach | `python tools/asset_check.py --rig <rigged.glb>` |
| Solve / measure / export humanoid moves | `blender -b --factory-startup -P tools/anim_solver.py -- <moves_file.py> [measure\|export]` |
