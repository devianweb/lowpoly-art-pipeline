# Prop Concept Prompt Templates

Use the customised template in `STYLE.md` §4 first (it already has your game's art style and palette baked in). If `STYLE.md` hasn't been configured yet, start from these templates and substitute your style and palette lines.

## 1. Props & Nature (3 variants in one image)

Generates 2–3 distinct variants in one go so you can pick the strongest silhouette and crop it to `art-src/<name>/front.png`.

```text
Reference sheet for low-poly 3D game assets, to be used as modelling reference.

Subject: [WHAT IT IS, SIZE IN METRES, 3-5 DEFINING SILHOUETTE FEATURES, MATERIALS/COLOURS USING PALETTE NAMES].

Views: three clearly different variants of the subject in one row, well spaced so they don't
touch or overlap. Each is seen from the front, from slightly above (about 20 degrees), the whole
object in view with nothing cut off. Same scale for all three, standing on the same ground line.
Orthographic, with no perspective distortion.

Art style: [YOUR STYLE FROM STYLE.md — e.g. low poly, stylized, flat shading with clearly visible
polygon facets and simple chunky shapes; leaves and fur as angular clumps, not fine strands].
Even, flat lighting with no dramatic shadows and no cast shadow on the ground.

Palette: [YOUR PALETTE LINE FROM STYLE.md].

Background: plain light grey, with no ground plane, scenery, text, labels or watermark.
```

## 2. Hero / Multi-View Asset (Turnaround)

Use when front + side + back agreement matters (statues, vehicles, ornate benches, creatures).

```text
Turnaround reference sheet for a low-poly 3D game asset, to be used as modelling reference.

Subject: [WHAT IT IS, HEIGHT/WIDTH IN METRES, DEFINING SILHOUETTE FEATURES, MATERIALS/COLOURS].

Views: front, side (left profile), and back, in one row, same scale, aligned at base and top.
Orthographic, with no perspective and no foreshortening.

Art style: [YOUR STYLE FROM STYLE.md]. Flat shading with clearly visible polygon facets and simple
chunky shapes. Even, flat lighting with no dramatic shadows.

Palette: [YOUR PALETTE LINE FROM STYLE.md].

Background: plain light grey, with no ground plane, scenery, text, labels or watermark.
```

## 3. Checking the generated image before modelling

Before writing `finish.py`, verify:
- Variants are genuinely distinct and don't overlap or get clipped at the edges.
- Views agree with each other (for turnarounds, check the side view carefully—generators often drift there).
- No cast shadow on the ground and flat/even lighting (harsh shadows hide the real colours).
- Colours sit reasonably close to your palette ramps (exact snapping happens in `paint`, but wildly off-palette concepts are worth rerolling).
- Silhouette still reads cleanly when zoomed out to thumbnail size.
