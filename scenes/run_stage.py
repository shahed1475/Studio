"""Run inside Blender (or with the bpy package): draws one acted shot as numbered frames.   blender -b -P scenes/run_stage.py -- shot.json
The shot record is written by stage.py: set, time, rain, actors (figure, mark, poses, faces and mouth values over time), camera, tracks, frames, fps, size, out_dir.
Frames already on disk are kept, so a stopped render goes on where it stopped."""
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scenes import kit, sets  # noqa: E402
from scenes.actors import FACES, POSES, Actor, ball, mat  # noqa: E402

LENS = 42
# how much of the picture's height a shot covers, in metres of the character's own size, and how far above the head centre it looks: (tall picture, wide picture)
FRAME = {"close_up": (1.30, 0.96, 0.0), "extreme_close_up": (0.62, 0.46, 0.0), "selfie_closeup": (1.22, 0.86, -0.06), "selfie_medium": (1.75, 1.25, -0.20), "medium": (1.8, 1.30, -0.22),
         "over_shoulder": (1.5, 1.1, -0.1), "two_shot": (2.9, 1.65, -0.35), "pov": (1.5, 1.05, -0.1), "tracking": (2.2, 1.5, -0.3), "push_in": (1.9, 1.35, -0.2), "pull_out": (1.5, 1.05, -0.1),
         "low_angle": (1.7, 1.2, -0.1), "high_angle": (1.9, 1.35, -0.2)}
ANGLE = {"low_angle": -0.32, "high_angle": 0.42, "top_down": 1.2, "selfie_closeup": 0.10, "selfie_medium": 0.08}


def ease(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def track(v, u):
    """A number, or [[share of the shot, value], ...] read at u."""
    if not isinstance(v, list):
        return float(v)
    if u <= v[0][0]:
        return float(v[0][1])
    for (a, x), (b, y) in zip(v, v[1:]):
        if u <= b:
            return x + (y - x) * ease((u - a) / max(1e-6, b - a))
    return float(v[-1][1])


def mix(a, b, k):
    return tuple(x + (y - x) * k for x, y in zip(a, b))


def current(keys, t, table, move=0.5):
    """The table row at t from [[second, name], ...], moving from the last one in `move` seconds."""
    now, before, since = keys[0][1], keys[0][1], -9.0
    for at, name in keys:
        if at <= t:
            before, now, since = now, name, at
    k = ease((t - since) / move)
    a, b = table[before], table[now]
    return tuple(mix(x, y, k) if isinstance(x, tuple) else x + (y - x) * k for x, y in zip(a, b)), now


def main(spec):
    w, h = spec["width"], spec["height"]
    sc = kit.reset(w, h, "CYCLES", spec.get("samples", 8))
    sc.cycles.max_bounces, sc.cycles.diffuse_bounces, sc.cycles.transparent_max_bounces = 3, 2, 12
    sc.cycles.caustics_reflective = sc.cycles.caustics_refractive = False
    sc.cycles.sample_clamp_indirect = 4
    sc.render.use_persistent_data = True
    sc.view_settings.look = "AgX - Punchy"
    sc.view_settings.exposure = spec.get("exposure", 0.35)
    place = sets.SETS[spec["set"]](spec["time"], spec.get("rain"))
    cast = []
    for a in spec["actors"]:
        home, turn = place.marks[a.get("mark", 0) % len(place.marks)]
        act = Actor(a["figure"], home, a.get("turn", turn))
        act.home = home
        cast.append((a, act))
    gift = None
    if any("gift" in a for a in spec["actors"]):
        gm = mat("gift", (1.0, 0.55, 0.16), 0.3, emit=9)
        gift = ball(None, (0, 0, -5), (0.055,) * 3, gm, 24)
        gl = sets.point((0, 0, -5), 9, (1.0, 0.6, 0.25), 0.05)
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera, cam.data.lens = cam, LENS
    tall, fps, frames = h > w, spec["fps"], spec["frames"]
    vfov = 2 * math.atan((18 if tall else 18 * h / w) / LENS)
    c, out = spec["camera"], Path(spec["out_dir"])
    only = spec.get("only")
    for f in range(frames):
        path = out / f"f_{f:04d}.png"
        if (only is not None and f not in only) or (path.exists() and path.stat().st_size > 0):
            continue
        t, u = f / fps, f / max(1, frames - 1)
        state = {"lamp": track(spec.get("lamp", 0), u), "boat": track(spec.get("boat", 0), u)}
        place.at(t, state)
        place.place([(act, act.home) for _, act in cast], t)
        for n, (a, act) in enumerate(cast):
            hands, pose = current(a["poses"], t, POSES)
            face, mood = current(a["faces"], t, FACES, 0.3)
            m = a["mouth"][f] if f < len(a.get("mouth", [])) else 0.0
            ph = n * 1.7 + 0.4
            if pose == "wave":
                hands = ((hands[0][0] + 0.09 * math.sin(t * 9), hands[0][1], hands[0][2]), hands[1])
            if pose == "rub_eyes":
                hands = ((hands[0][0] + 0.015 * math.sin(t * 11), hands[0][1], hands[0][2] + 0.01 * math.cos(t * 11)), hands[1])
            breathe = math.sin(t * 1.9 + ph)
            hands = tuple((x + 0.006 * math.sin(t * 1.3 + ph), y, z + 0.008 * breathe + 0.03 * m) for x, y, z in hands)
            beat = (t + ph) % 3.4
            blink = ease(1 - abs(beat - 0.09) / 0.09) if beat < 0.18 else 0.0
            nod = 0.05 * m + 0.03 * math.sin(t * 1.1 + ph)
            yaw = 0.10 * math.sin(t * 0.55 + ph) + track(a.get("yaw", 0), u)
            shake = 0.02 * math.sin(t * 34) if mood == "afraid" else 0.0
            act.act(hands, face, m, (nod + track(a.get("nod", 0), u), 0.05 * math.sin(t * 0.8 + ph), yaw + shake), (0.5 * math.sin(t * 0.45 + ph), 0), lean=0.03 + 0.03 * m + track(a.get("lean", 0), u),
                    sway=0.018 * math.sin(t * 0.9 + ph), bob=0.006 * breathe - 0.05 * track(a.get("slump", 0), u), blink=blink, eye_power=track(a.get("eyes", 1), u), heart=track(a.get("heart", 1), u))
            if "gift" in a and gift:
                k = track(a["gift"], u)
                bpy.context.view_layer.update()
                p = (act.hands[0].matrix_world.translation + act.hands[1].matrix_world.translation) / 2 if pose in ("offer", "heart") else act.hands[0].matrix_world.translation
                gift.location, gl.location = p + Vector((0, -0.05, 0.10)), p + Vector((0, -0.16, 0.16))
                gift.scale = (0.055 * max(k, 0.001),) * 3
                gl.data.energy = 9 * k
        bpy.context.view_layer.update()
        kind = c["kind"]
        drift = Vector((math.sin(t * 0.9) + 0.5 * math.sin(t * 2.3 + 1), 0, math.cos(t * 0.8) + 0.4 * math.sin(t * 2.9))) * (0.011 if kind.startswith("selfie") else 0.003)
        focus = [cast[i][1] for i in c.get("focus", [0]) if i < len(cast)]
        zoom = {"push_in": 1 - 0.20 * ease(u), "pull_out": 1 + 0.32 * ease(u)}.get(kind, 1 - 0.045 * u) * track(c.get("zoom", 1), u)
        if kind in ("wide", "insert", "top_down") or not focus:
            eye, look = (Vector(v) for v in place.wide)
            if kind == "insert":
                look = Vector(place.insert)
                eye = look + Vector(place.insert_from).normalized() * (0.62 if tall else 0.50) / (2 * math.tan(vfov / 2)) * 1.25
            elif kind == "top_down":
                eye = look + Vector((0, -2.2, 4.2))
            elif tall:
                eye = look + (eye - look) * 1.25
            eye = look + (eye - look) * zoom
        else:
            look = sum((a.head.matrix_world @ Vector((0, 0, 0.25)) for a in focus), Vector()) / len(focus)
            size = sum(a.size for a in focus) / len(focus)
            tall_h, wide_h, low = FRAME.get(kind, FRAME["medium"])
            look.z += (low - c.get("lower", 0)) * size
            d = (tall_h if tall else wide_h) * size * zoom / (2 * math.tan(vfov / 2))
            side = c.get("side", 0.16 if kind.startswith("selfie") else 0.22)
            if kind == "tracking":
                side += 0.5 * (u - 0.5)
            up = ANGLE.get(kind, 0.03)
            eye = look + Vector((math.sin(side) * math.cos(up), -math.cos(side) * math.cos(up), math.sin(up))) * d
            look.x += (0.0 if kind == "extreme_close_up" else place.shift * (1 if "medium" in kind else 0.35)) + c.get("shift", 0) * d
            eye.x += (0.0 if kind == "extreme_close_up" else place.shift * (1 if "medium" in kind else 0.35))
        cam.location = eye + drift
        cam.rotation_euler = (look + drift * 0.4 - cam.location).to_track_quat("-Z", "Y").to_euler()
        cam.data.dof.use_dof = kind not in ("wide", "top_down")
        cam.data.dof.focus_distance, cam.data.dof.aperture_fstop = (look - eye).length - 0.2, 1.6 if kind != "insert" else 3.5
        sc.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
    print("STAGE_DONE", frames)


if __name__ == "__main__":
    main(json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text()))
