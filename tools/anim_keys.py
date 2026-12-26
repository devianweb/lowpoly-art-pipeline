"""Helper constructors for writing weapon/character animation keys (see tools/anim_solver.py)."""
import math


def at(ahead, right, up):
    """Build a polar grip tuple (azimuth_deg, reach_m, height_m) from Cartesian (ahead, right, up) in metres."""
    return (math.degrees(math.atan2(right, ahead + 0.04)), math.hypot(right, ahead + 0.04), up)


def other_way(k):
    """Mirror a key left-for-right (for opposite-hand swings)."""
    out = {n: -v if n in ("hips", "chest", "side", "look", "round") else v for n, v in k.items() if n not in ("fl", "fr")}
    if "pel" in k:
        out["pel"] = (-k["pel"][0], *k["pel"][1:])
    for n in ("grip", "haft", "mid"):
        if n in k:
            out[n] = (-k[n][0], *k[n][1:])
    if "left" in k:
        out["left"] = -k["left"]
    for a, b in ("fl", "fr"), ("fr", "fl"):
        if a in k:
            out[b] = (-k[a][0], k[a][1], -k[a][2], *k[a][3:])
    return out


def lower(k):
    """Compute the lower hand's position along the haft from a key's grip, haft direction, and left offset."""
    (az, out, up), (way, rise), a = k["grip"], k["haft"], math.radians
    along = k["left"] * math.cos(a(rise))
    return at(out * math.cos(a(az)) - 0.04 + along * math.cos(a(way)),
              out * math.sin(a(az)) + along * math.sin(a(way)),
              up + k["left"] * math.sin(a(rise)))
