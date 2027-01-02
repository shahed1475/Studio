"""Characters for acted 3D scenes, built from plain shapes inside Blender: a stylised person and a small robot, with bendy arms, a face that acts and a mouth that follows
the voice. Nothing is downloaded. Look (skin, hair, clothes, colours) comes from the cast sheet's own words (stage.figure), so the same character looks the same in every shot.

Local space: the floor is z 0, the character looks along -y, +x is the viewer's right when the camera stands in front."""
import math
import random

import bmesh
import bpy
from mathutils import Vector


def mat(name, color, rough=0.55, emit=0.0, metal=0.0, coat=0.0, sss=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Coat Weight"].default_value = coat
    b.inputs["Subsurface Weight"].default_value = sss
    b.inputs["Subsurface Radius"].default_value = (0.08, 0.03, 0.02)
    if emit:
        b.inputs["Emission Color"].default_value = (*color, 1)
        b.inputs["Emission Strength"].default_value = emit
    return m


def set_emit(m, strength):
    m.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = strength


def empty(name, parent=None, loc=(0, 0, 0)):
    o = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(o)
    o.parent, o.location = parent, loc
    return o


def finish(o, material, parent, smooth=True):
    if material:
        o.data.materials.append(material)
    o.parent = parent
    if smooth:
        o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
    return o


def ball(parent, loc, scale, material, seg=40):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1, segments=seg, ring_count=seg // 2)
    o = finish(bpy.context.object, material, parent)
    o.location, o.scale = loc, scale
    return o


def box(parent, loc, size, material, bevel=0.03, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1)
    o = bpy.context.object
    o.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel:
        b = o.modifiers.new("b", "BEVEL")
        b.width, b.segments = bevel, 4
    finish(o, material, parent, smooth=bool(bevel))
    o.location, o.rotation_euler = loc, rot
    return o


def rod(parent, loc, radius, depth, material, rot=(0, 0, 0), top=None, verts=40):
    bpy.ops.mesh.primitive_cone_add(vertices=verts, radius1=radius, radius2=radius if top is None else top, depth=depth)
    o = bpy.context.object
    finish(o, material, parent, smooth=False)
    for p in o.data.polygons:
        p.use_smooth = len(p.vertices) == 4
    o.location, o.rotation_euler = loc, rot
    return o


def lathe(parent, profile, material, squash=1.0, seg=48):
    """A solid of revolution from [(radius, z)], flattened front to back by `squash`."""
    verts, faces = [], []
    for r, z in profile:
        for k in range(seg):
            a = 2 * math.pi * k / seg
            verts.append((r * math.cos(a), r * math.sin(a) * squash, z))
    for i in range(len(profile) - 1):
        for k in range(seg):
            j = (k + 1) % seg
            faces.append((i * seg + k, i * seg + j, (i + 1) * seg + j, (i + 1) * seg + k))
    me = bpy.data.meshes.new("lathe")
    me.from_pydata(verts, [], faces)
    o = bpy.data.objects.new("lathe", me)
    bpy.context.scene.collection.objects.link(o)
    finish(o, material, parent)
    s = o.modifiers.new("s", "SUBSURF")
    s.levels = s.render_levels = 1
    return o


def tube(parent, points, radius, material, taper=None):
    """A soft tube through points; move it each frame with set_tube."""
    cu = bpy.data.curves.new("tube", "CURVE")
    cu.dimensions, cu.bevel_depth, cu.bevel_resolution, cu.resolution_u, cu.use_fill_caps = "3D", radius, 6, 10, True
    sp = cu.splines.new("BEZIER")
    sp.bezier_points.add(len(points) - 1)
    o = bpy.data.objects.new("tube", cu)
    bpy.context.scene.collection.objects.link(o)
    o.data.materials.append(material)
    o.parent = parent
    for i, p in enumerate(sp.bezier_points):
        p.handle_left_type = p.handle_right_type = "AUTO"
        p.radius = taper[i] if taper else 1.0
    set_tube(o, points)
    return o


def set_tube(o, points):
    for p, q in zip(o.data.splines[0].bezier_points, points):
        p.co = q


def elbow(shoulder, hand, upper, lower, side):
    """Where the elbow goes for a hand position, bending out and down; the hand is pulled in when it is out of reach."""
    s, h = Vector(shoulder), Vector(hand)
    d = h - s
    reach = min(d.length, (upper + lower) * 0.985)
    h = s + d.normalized() * reach
    a = (upper**2 - lower**2 + reach**2) / (2 * reach)
    off = math.sqrt(max(0.0, upper**2 - a**2))
    along = (h - s).normalized()
    pole = Vector((0.55 * side, 0.35, -1.0))
    pole = (pole - along * pole.dot(along)).normalized()
    return s + along * a + pole * off, h


# hand targets for a person, (viewer's right hand, viewer's left hand); a robot uses them lowered to its own shoulders
REST = ((0.33, -0.10, 0.60), (-0.33, -0.10, 0.60))
POSES = {
    "rest": REST,
    "point_up": ((0.40, -0.28, 1.60), REST[1]),
    "point_down": ((0.20, -0.48, 0.78), REST[1]),
    "wave": ((0.52, -0.20, 1.45), REST[1]),
    "hold": ((0.20, -0.50, 1.06), REST[1]),
    "offer": ((0.14, -0.58, 0.98), (-0.14, -0.58, 0.98)),
    "shrug": ((0.52, -0.30, 1.02), (-0.52, -0.30, 1.02)),
    "think": ((0.13, -0.34, 1.13), (-0.12, -0.34, 0.80)),
    "cheer": ((0.48, -0.10, 1.66), (-0.48, -0.10, 1.66)),
    "rub_eyes": ((0.13, -0.37, 1.40), REST[1]),
    "open": ((0.42, -0.42, 1.00), (-0.42, -0.42, 1.00)),
    "heart": ((0.07, -0.36, 0.90), (-0.07, -0.36, 0.90)),
    "side": ((0.60, -0.28, 1.06), REST[1]),
    "side_left": (REST[0], (-0.60, -0.28, 1.06)),
}
# emotion: brow height, brow tilt (+ is worried, - is angry), smile (-1..1), eye openness, head pitch (+ is down), resting mouth opening
FACES = {
    "neutral": (0, 0, 0.15, 1, 0, 0), "happy": (0.02, 0.05, 0.9, 0.92, -0.03, 0.05), "excited": (0.045, 0.05, 1, 1.12, -0.06, 0.25), "amused": (0.02, 0, 0.8, 0.8, 0, 0.05),
    "tender": (0.01, 0.25, 0.55, 0.85, 0.06, 0), "proud": (0.015, 0, 0.7, 0.85, -0.1, 0), "relieved": (0.02, 0.2, 0.6, 0.75, 0.02, 0.05), "sad": (0.0, 0.45, -0.7, 0.75, 0.16, 0),
    "worried": (0.02, 0.4, -0.45, 1.05, 0.03, 0.05), "afraid": (0.05, 0.5, -0.6, 1.25, 0, 0.18), "angry": (-0.03, -0.4, -0.6, 0.85, 0.05, 0), "frustrated": (-0.02, -0.25, -0.5, 0.75, 0.04, 0),
    "surprised": (0.06, 0.1, 0, 1.28, -0.04, 0.3), "disgusted": (-0.02, -0.15, -0.6, 0.65, -0.04, 0), "embarrassed": (0.02, 0.35, 0.2, 0.8, 0.12, 0),
    "determined": (-0.025, -0.28, 0.0, 0.95, 0.02, 0), "sarcastic": (0.0, -0.1, 0.35, 0.65, -0.03, 0), "curious": (0.035, 0.12, 0.25, 1.12, -0.02, 0.05),
    "skeptical": (0.0, -0.15, -0.15, 0.7, 0, 0), "confident": (0.01, -0.06, 0.65, 0.92, -0.04, 0),
}


class Actor:
    """One character. act() puts it in a pose; the caller decides how values move over time."""

    def __init__(self, fig, loc=(0, 0, 0), turn=0.0):
        self.fig, self.kind = fig, fig.get("kind", "person")
        self.root = empty("root", None, loc)
        self.root.rotation_euler[2] = turn
        self.size = float(fig.get("size", 1.0))
        self.root.scale = (self.size,) * 3
        self.body = empty("body", self.root)
        (self._robot if self.kind == "robot" else self._person)()

    # ---- building
    def _person(self):
        f = self.fig
        rnd = random.Random(f.get("seed", 1))
        skin = mat("skin", f["skin"], 0.5, sss=0.12)
        top, hair, legs, dark = mat("top", f["top"], 0.85), mat("hair", f["hair"], 0.5), mat("legs", f["legs"], 0.8), mat("eye", (0.012, 0.01, 0.012), 0.08, coat=1.0)
        white, mouth, brow = mat("white", (0.95, 0.95, 0.95), 0.3, emit=0.4), mat("mouth", (0.22, 0.02, 0.03), 0.5), mat("brow", tuple(c * 0.7 for c in f["hair"]), 0.7)
        blush, lip = mat("blush", tuple(a * b for a, b in zip(f["skin"], (1.0, 0.66, 0.62))), 0.6), mat("lip", tuple(a * b for a, b in zip(f["skin"], (0.72, 0.42, 0.42))), 0.5)
        self.shoulder, self.neck_z, self.drop = (0.215, 0.0, 1.0), 1.08, 0.0
        for s in (1, -1):
            tube(self.root, [(0.10 * s, 0, 0.62), (0.115 * s, -0.01, 0.34), (0.12 * s, 0, 0.07)], 0.085, legs)
            ball(self.root, (0.125 * s, -0.05, 0.05), (0.085, 0.15, 0.065), mat("shoe", f.get("shoes", (0.9, 0.9, 0.88)), 0.6))
        lathe(self.body, [(0.0, 0.50), (0.17, 0.50), (0.225, 0.53), (0.235, 0.62), (0.225, 0.78), (0.235, 0.92), (0.215, 1.01), (0.13, 1.065), (0.085, 1.08), (0.0, 1.08)], top, 0.78)
        if f.get("coat"):
            lathe(self.body, [(0.245, 0.40), (0.26, 0.42), (0.245, 0.7), (0.245, 0.92), (0.225, 1.01), (0.14, 1.06)], top, 0.82)
        lathe(self.body, [(0.085, 1.045), (0.118, 1.05), (0.122, 1.085), (0.10, 1.10), (0.075, 1.10)], top)
        rod(self.body, (0, 0, 1.11), 0.07, 0.12, skin)
        self.head = empty("head", self.body, (0, 0, self.neck_z))
        h = ball(self.head, (0, 0, 0.30), (1, 1, 1), skin, 64)
        for v in h.data.vertices:  # a soft egg: full cheeks, small chin, flatter back
            x, y, z = v.co
            w = 1.0 - 0.16 * max(0.0, -z) ** 1.6
            v.co = (x * 0.272 * w, y * (0.262 if y < 0 else 0.25) * (1 - 0.06 * max(0.0, -z)), z * 0.298)
        for s in (1, -1):
            ball(self.head, (0.268 * s, 0.01, 0.27), (0.035, 0.05, 0.065), skin, 24)
            ball(self.head, (0.150 * s, -0.188, 0.19), (0.05, 0.026, 0.033), blush, 24)
        ball(self.head, (0, -0.268, 0.245), (0.032, 0.034, 0.028), skin, 24)
        self.eyes, self.brows = [], []
        for s in (1, -1):
            e = empty("eye", self.head, (0.098 * s, -0.238, 0.302))
            e.rotation_euler[2] = 0.36 * s
            ball(e, (0, 0, 0), (0.036, 0.018, 0.053), dark, 32)
            ball(e, (-0.012, -0.0165, 0.021), (0.0115, 0.006, 0.0135), white, 16)
            ball(e, (0.012, -0.0165, -0.019), (0.006, 0.004, 0.007), white, 12)
            self.eyes.append(e)
            b = tube(self.head, [(0, 0, 0)] * 3, 0.0115, brow, [0.7, 1.15, 0.7])
            self.brows.append(b)
        self.mouth = ball(self.head, (0, -0.243, 0.135), (0.045, 0.02, 0.01), mouth, 32)
        self.smile = tube(self.head, [(0, 0, 0)] * 3, 0.0085, lip, [0.7, 1, 0.7])
        self._hair(f, hair, rnd)
        if f.get("glasses"):
            g = mat("glasses", (0.04, 0.04, 0.05), 0.3)
            for s in (1, -1):
                bpy.ops.mesh.primitive_torus_add(major_radius=0.072, minor_radius=0.008, major_segments=40, minor_segments=10)
                o = finish(bpy.context.object, g, self.head)
                o.location, o.rotation_euler = (0.098 * s, -0.272, 0.298), (math.pi / 2, 0, 0.3 * s)
            rod(self.head, (0, -0.285, 0.305), 0.007, 0.05, g, (0, math.pi / 2, 0))
        if f.get("earrings"):
            for s in (1, -1):
                ball(self.head, (0.275 * s, -0.005, 0.19), (0.014,) * 3, mat("gold", (0.9, 0.62, 0.18), 0.2, metal=1), 16)
        self._arms(top, skin, 0.062, 0.058, 0.33, 0.33)

    def _hair(self, f, m, rnd):
        style, hood = f.get("hair_style", "short"), f.get("hood")
        cap = ball(self.head, (0, 0.022, 0.325), (0.292, 0.282, 0.298), m, 48)
        me = cap.data
        bm = bmesh.new()
        bm.from_mesh(me)
        # open the cap at the face: keep what is above the hairline in front, everything behind the ears
        cut = [v for v in bm.verts if (v.co.y < 0.10 and v.co.z < 0.42 - 0.55 * max(0.0, abs(v.co.x) - 0.25) - 0.3 * max(0.0, v.co.y + 0.2)) or v.co.z < (-0.62 if style == "short" else -0.8)]
        bmesh.ops.delete(bm, geom=cut, context="VERTS")
        bm.to_mesh(me)
        bm.free()
        if style == "bald":
            cap.hide_render = True
        t = cap.modifiers.new("t", "SOLIDIFY")
        t.thickness, t.offset = 0.08, 0
        if style == "curly":
            for k in range(130):
                a, z = rnd.uniform(0, 2 * math.pi), rnd.uniform(-0.25, 1.0)
                r = math.sqrt(max(0.0, 1 - max(0, z) ** 2))
                x, y = r * math.cos(a), r * math.sin(a)
                if y < 0.05 and z < 0.55 and abs(x) < 0.90:
                    continue
                s = rnd.uniform(0.052, 0.078)
                ball(self.head, (x * 0.30, 0.03 + y * 0.28, 0.315 + z * 0.29 - (0.06 if z < 0 else 0)), (s, s, s), m, 16)
            for side in (1, -1):
                for k in range(16):
                    s = rnd.uniform(0.05, 0.07)
                    ball(self.head, (side * rnd.uniform(0.25, 0.315), rnd.uniform(0.0, 0.16), rnd.uniform(0.02, 0.26)), (s, s, s), m, 16)
        elif style in ("long", "bob"):
            low = -0.10 if style == "long" else 0.10
            for k in range(13):
                a = math.radians(-12 + 204 * k / 12)
                x, y = math.cos(a) * 0.275, 0.03 + math.sin(a) * 0.25
                tube(self.head, [(x * 0.8, y * 0.8, 0.50), (x * 1.04, y * 1.04, 0.28), (x * 1.0, y * 1.05, low)], 0.055, m, [0.7, 1.1, 0.75])
        elif style == "bun":
            ball(self.head, (0, 0.14, 0.64), (0.105, 0.105, 0.095), m, 32)
        elif style == "short":
            for k in range(7):  # a swept fringe
                x = -0.17 + 0.05 * k
                tube(self.head, [(x, -0.06, 0.62), (x + 0.05, -0.225, 0.545), (x + 0.10, -0.262, 0.47)], 0.042, m, [1, 1.0, 0.35])
        if hood:  # a raincoat hood around the head, open at the face
            hm = mat("hood", f["top"], 0.45)
            o = ball(self.head, (0, 0.05, 0.31), (0.345, 0.325, 0.365), hm, 48)
            bm = bmesh.new()
            bm.from_mesh(o.data)
            bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.y < -0.28], context="VERTS")
            bm.to_mesh(o.data)
            bm.free()
            s = o.modifiers.new("s", "SOLIDIFY")
            s.thickness = 0.07

    def _robot(self):
        f = self.fig
        shell, dark, trim = mat("shell", f["top"], 0.35, coat=0.6), mat("dark", (0.03, 0.035, 0.045), 0.25, coat=0.5), mat("trim", f.get("trim", (0.85, 0.83, 0.78)), 0.4)
        rubber = mat("rubber", (0.06, 0.065, 0.075), 0.7)
        self.shoulder, self.neck_z, self.drop = (0.235, 0.0, 0.70), 0.80, 0.27
        for s in (1, -1):
            box(self.root, (0.17 * s, 0, 0.095), (0.11, 0.40, 0.19), rubber, 0.085)
            rod(self.root, (0.232 * s, 0.10, 0.095), 0.052, 0.02, trim, (0, math.pi / 2, 0))
            rod(self.root, (0.232 * s, -0.10, 0.095), 0.052, 0.02, trim, (0, math.pi / 2, 0))
        rod(self.root, (0, 0, 0.22), 0.09, 0.12, dark)
        box(self.body, (0, 0, 0.51), (0.42, 0.33, 0.47), shell, 0.09)
        box(self.body, (0, -0.150, 0.53), (0.25, 0.05, 0.25), trim, 0.03)
        rod(self.body, (0, -0.178, 0.53), 0.085, 0.02, dark, (math.pi / 2, 0, 0))
        self.heart_mat = mat("heart", f.get("glow", (1.0, 0.34, 0.05)), 0.3, emit=2.0)
        self.heart = ball(self.body, (0, -0.185, 0.53), (0.058, 0.03, 0.058), self.heart_mat, 32)
        rod(self.body, (0, 0, 0.775), 0.075, 0.08, rubber)
        self.head = empty("head", self.body, (0, 0, self.neck_z))
        box(self.head, (0, 0, 0.20), (0.50, 0.36, 0.36), shell, 0.11)
        box(self.head, (0, -0.158, 0.20), (0.41, 0.06, 0.26), dark, 0.028)
        self.eye_mat = mat("eyes", f.get("eye_glow", (0.16, 0.78, 1.0)), 0.3, emit=2.4)
        self.eyes, self.brows = [], []
        for s in (1, -1):
            e = empty("eye", self.head, (0.088 * s, -0.19, 0.215))
            ball(e, (0, 0, 0), (0.036, 0.008, 0.055), self.eye_mat, 32)
            self.eyes.append(e)
            rod(self.head, (0.262 * s, 0, 0.20), 0.062, 0.04, trim, (0, math.pi / 2, 0))
            self.brows.append(None)
        self.mouth = ball(self.head, (0, -0.19, 0.115), (0.04, 0.007, 0.006), self.eye_mat, 24)
        self.smile = None
        rod(self.head, (0.12, 0.02, 0.44), 0.009, 0.14, dark)
        self.tip_mat = mat("tip", f.get("glow", (1.0, 0.34, 0.05)), 0.3, emit=2.0)
        ball(self.head, (0.12, 0.02, 0.52), (0.03,) * 3, self.tip_mat, 24)
        self._arms(rubber, trim, 0.034, 0.062, 0.33, 0.33)

    def _arms(self, sleeve, skin, thick, hand, upper, lower):
        self.upper, self.lower, self.arms, self.hands = upper, lower, [], []
        for s in (1, -1):
            self.arms.append(tube(self.body, [(0, 0, 0)] * 3, thick, sleeve, [1.1, 1.0, 0.85]))
            h = empty("hand", self.body)
            ball(h, (0, 0, 0), (hand, hand * 0.8, hand), skin, 28)
            ball(h, (-0.04 * s, -0.025, 0.035), (hand * 0.34, hand * 0.34, hand * 0.55), skin, 16)
            self.hands.append(h)
            self._shoulder_cap(s, sleeve, thick)

    def _shoulder_cap(self, s, sleeve, thick):
        x, y, z = self.shoulder
        ball(self.body, (x * s, y, z - 0.01), (thick * 1.35,) * 3, sleeve, 24)

    # ---- acting
    def act(self, hands=REST, face=FACES["neutral"], mouth=0.0, head=(0, 0, 0), look=(0, 0), lean=0.0, sway=0.0, bob=0.0, blink=0.0, eye_power=1.0, heart=1.0):
        """hands: two targets in person space; head: pitch, roll, yaw; look: eye shift; blink 0 to 1; eye_power and heart dim a robot's lights."""
        lift, tilt, smile, wide, pitch, rest = face
        self.body.rotation_euler = (lean, sway, 0)
        self.body.location[2] = bob
        self.head.rotation_euler = (-(pitch + head[0]), head[1], head[2])
        for s, arm, hand, target in zip((1, -1), self.arms, self.hands, hands):
            sx, sy, sz = self.shoulder
            sh = (sx * s, sy, sz - 0.015)
            el, wr = elbow(sh, (target[0], target[1], target[2] - self.drop), self.upper, self.lower, s)
            set_tube(arm, [sh, el, wr])
            hand.location = wr
        opened = max(0.06, wide * (1 - blink))
        m = max(mouth, rest * 0.6)
        if self.kind == "robot":
            for e, s in zip(self.eyes, (1, -1)):
                e.scale = (1, 1, opened * (0.25 if eye_power < 0.06 else 1))
                e.location = (0.088 * s + look[0] * 0.03, -0.19, 0.215 + look[1] * 0.02)
                e.rotation_euler[1] = -tilt * 0.9 * s
            set_emit(self.eye_mat, 2.4 * eye_power)
            set_emit(self.heart_mat, 2.0 * heart)
            set_emit(self.tip_mat, 2.0 * eye_power)
            self.heart.scale = (0.058,) * 3 if heart > 0.02 else (0.001,) * 3
            self.heart.scale[1] *= 0.5
            self.mouth.scale = (0.042 + 0.02 * max(0, smile) - 0.012 * m, 0.007, 0.006 + 0.034 * m)
            return
        for e, b, s in zip(self.eyes, self.brows, (1, -1)):
            e.scale = (1 + 0.05 * (wide - 1), 1, opened)
            e.location = (0.098 * s + look[0] * 0.012, -0.238, 0.302 + look[1] * 0.01)
            z = 0.392 + lift + 0.012 * (wide - 1)
            inner, outer = z + 0.05 * tilt, z - 0.05 * tilt - 0.008
            set_tube(b, [(0.052 * s, -0.256, inner), (0.10 * s, -0.25, z + 0.012), (0.148 * s, -0.222, outer)])
        w = 0.052 + 0.016 * max(0.0, smile) - 0.014 * m
        self.mouth.scale = (w * 0.92, 0.022, 0.004 + 0.046 * m)
        self.mouth.location[2] = 0.135 - 0.012 * m
        bend = 0.022 * smile
        ww = 0.056 + 0.012 * max(0.0, smile)
        y = -0.262
        set_tube(self.smile, [(-ww, y + 0.024, 0.137 + bend), (0, y - 0.003, 0.137 - bend * 0.55), (ww, y + 0.024, 0.137 + bend)])
        self.smile.hide_render = m > 0.14
        self.mouth.hide_render = m <= 0.14
