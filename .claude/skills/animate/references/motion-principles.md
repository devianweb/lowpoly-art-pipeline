# Motion Principles & Video Reference Guide

## 1. What makes a move look right

Check every new clip against this list before showing it to the user:

- **Weight:** Effort goes in before anything moves; heavy objects start slowly and are hard to stop; landing sinks the body. If you can't tell how heavy the character or weapon is, it isn't done.
- **Whole-body chain:** An arm never moves alone. Feet push -> hips turn -> chest follows -> shoulder, arm, and hand whip through, each slightly after the last. Still hips or a stiff torso look robotic.
- **Head follows the chest:** Tips roughly two-thirds as far as the chest, arriving slightly late. Keeping the head level makes it look bolted on. "Eyes on target" means *turning* the head, not locking it upright.
- **Anticipation -> Action -> Overshoot -> Settle:** Gather the other way first, execute, go slightly past, then settle. Missing any stage feels like a machine switching on and off.
- **Timing contrast (slow -> fast -> slow):** Spend most frames on wind-up and recovery, very few on the strike itself. Uniform speed looks floaty.
- **Overlapping action:** Nothing starts or stops on the exact same frame. Head, hands, cloth, and tails arrive late and settle late.
- **Balance:** Weight stays over the planted foot, or steps to catch itself; the body leans away from heavy swings.
- **Reach & bend:** Elbows and knees are rarely locked straight, *except* a big strike or grab reaches right out instead of staying tucked near the belly.
- **No interpenetration:** Arms clear the body and head, feet stay above the floor (`clip_check.py measure` checks this).
- **Exaggerate for camera distance:** Copy the video's *timing*, then push trunk lean, twist, hip drop, and sink further than real life—especially for isometric or distant cameras.
- **Few well-placed keys:** Key the moments that matter and interpolate cleanly between them. Keying every frame causes jitter.

## 2. Working from reference video

Never animate swings, runs, or hits from imagination (procedural multi-legged insect/spider gaits are the exception).

### Capturing or generating a clip
- **Use a start-frame render of your own model** (`tools/inspect_rig.py -- <model> --start-frame ref_side.png --view side`). Put it in the generator's start-frame slot (e.g. Google Flow) so proportions and silhouette match your rig, or film yourself from the side.
- **Keep prompts short and strict:** one move per clip, locked-off camera, whole body in frame, plain background, real-time speed, no cuts. For runs/walks, add *"as if on a treadmill"*. Use landscape framing for wide swings.
- **Pick the right angle:** Side view first; add a front view for moves that twist across the body. For two-handed moves where one hand hides behind the other in pure profile, turn the start frame slightly three-quarter (`--view tq`).
- **Combos:** Extract a clean frame from the end of clip 1 as the start frame for clip 2.
- **Hit reactions:** Describe *only what the body does* ("staggers backwards as if shoved in the chest"), never the attacker—generators will otherwise draw a second person or sparks. Add *"alone in the scene, nothing else visible"*.
- **Sudden knocks / quick flinches:** Squeezing a multi-second video into 0.2 s looks stiff. Borrow the body from a library clip that already has the weight right and key only the affected arm on top.

### Reading the video
- Split into frames and pick one clean take (watch for leg swaps or jump cuts).
- Because the video keeps your orthographic start-frame camera, **pixels map directly to metres**. Measure hip drop, forward travel, and timing ratios directly off the frames.
- **Copy how the body moves, not generator glitches:** Fix weapon grip angle once and hold it consistent across side and front views.
- **Mirror properly:** An opposite-side move is a true left/right mirror (hands, feet, hips, chest), never a clip played backwards.

## 3. Move-specific notes

- **Walks & runs:** Land high, sink ~1/3 through the step, peak just before the next footfall. Hip on the lifted leg drops; shoulders counter-tilt. Start all locomotion clips on the same footfall so blends never cross legs. Match the clip's ground speed to the game's actual movement speed (`--speed Run=...`).
- **Attacks & lunges:** Align the contact frame with your game's impact tick. If the game moves the character forward during the attack, move planted feet backwards at the exact same travel curve so they stay locked to the floor.
- **Falls & deaths:** Accelerate all the way down, stop sharply on impact, let upper body/limbs follow through, then add a small bounce. Easing into the floor makes it look like sliding down a ramp.
- **End poses:** End action clips close to your idle/carry stance so the engine's 0.1 s crossfade doesn't dip feet through the floor.
