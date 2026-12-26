# Style Bible

> **Status:** Starter template. Run the **`style-setup`** skill with your coding agent (say *"set up my art style"*) to tailor this file and `pipeline.json` to your game.

## 1. Visual Identity

- **Game / Setting:** [e.g. cozy island builder, grim medieval roguelike, retro sci-fi tactics]
- **Mood & Lighting:** [e.g. warm afternoon sunlight / always at night / crisp stylized daylight]
- **Camera:** [e.g. isometric top-down ~12 m away / third-person over-the-shoulder / first-person]
- **Silhouette & Proportions:** Chunky, readable shapes at game camera distance. Drop detail smaller than a hand if the camera is far away; exaggerate the 2–3 features that define each object as a black silhouette.
- **Surfaces:** Low-poly with visible facets and flat shading (smooth-shaded per-vertex blends allowed on organic bark/rock/fur). Vertex colours (`Col`), no UVs or textures unless noted.
- **Scale:** `1 unit = 1 metre`. Origin at the centre of the base on the ground (`Z = 0` in Blender, `Y = 0` in exported glTF) for grounded props, or at the hand grip for held weapons/tools. Facing `-Y` in Blender (`-Z` in glTF).

## 2. Colour Palette

Keep every asset strictly on these ramps (dark to light, sRGB hex). Mirrors `palette` in `pipeline.json`.

| Ramp | Hexes (dark -> light) | Used for |
|---|---|---|
| Wood | `3a2a1e` `4f3826` `6b4a32` `8a6444` | Planks, posts, handles, bark |
| Stone | `2e3136` `464a50` `6a6e74` `93969a` | Rocks, walls, masonry |
| Metal | `2e3136` `464a50` `6a6e74` `93969a` | Blades, iron bands, tools |
| Foliage | `1f2a1a` `2e3c22` `40522c` `5a6a38` `7a8448` | Leaves, grass, moss |
| Cloth | `6f6455` `8f826e` `b8a88e` `d9cdb8` | Fabric, rope, parchment, bone |
| Accent | `c07a2a` `f0a850` `ffd890` | Highlights, fire, interactables |

## 3. Triangle Guides

Defaults live in `tools/asset_check.json`. Adjust per kind during `style-setup`.

| Kind | Triangle guide | Typical size |
|---|---|---|
| Small prop / clutter | 300–600 | 0.2–1.2 m |
| Medium prop / furniture | 800–1,500 | 0.5–3.0 m |
| Weapon / tool | 400–800 | 0.4–2.0 m |
| Rock / stump / log | 600–1,200 | 0.4–4.0 m |
| Tree / large structure | 3,000–6,000 | 3.0–12.0 m |

## 4. Concept Prompt Templates

Keep the style, views, palette, and background lines consistent so every concept sheet matches.

### 4.1 Props & Nature (3 variants)

```text
Reference sheet for low-poly 3D game assets, to be used as modelling reference.

Subject: [SUBJECT]

Views: three clearly different variants of the subject in one row, well spaced so they don't
touch or overlap. Each is seen from the front, from slightly above (about 20 degrees), the whole
object in view with nothing cut off. Same scale for all three, standing on the same ground line.
Orthographic, with no perspective distortion.

Art style: low poly, stylized. Flat shading with clearly visible polygon facets and simple chunky
shapes. Leaves, grass and fur as angular clumps, not fine strands. Even, flat lighting with no
dramatic shadows and no cast shadow on the ground.

Palette: only these colours (hex, sRGB), dark to light per material. Wood 3a2a1e 4f3826 6b4a32
8a6444; stone and metal 2e3136 464a50 6a6e74 93969a; foliage 1f2a1a 2e3c22 40522c 5a6a38 7a8448;
cloth and bone 6f6455 8f826e b8a88e d9cdb8; accents c07a2a f0a850 ffd890.

Background: plain light grey, with no ground plane, scenery, text, labels or watermark.
```

### 4.2 Video Reference Prompt (for Animation)

Use a still render of your own rigged character as the **start frame** in your video generator (e.g. Google Flow), or film yourself performing the move.

```text
[ONE MOVE — e.g. "Swings a two-handed hammer overhead and slams it down into the ground."]
Locked-off camera, whole body stays in frame, plain neutral background, real-time speed, no cuts,
alone in the scene with nothing else visible.
```
