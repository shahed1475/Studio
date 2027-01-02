"""Places for acted 3D scenes, built from plain shapes inside Blender. Each set has marks (where characters stand), the cameras it needs beyond the usual ones, and an
update for every frame: a lamp that dims, waves, rain, a turning light beam. The words that choose a set are in stage.py."""
import math
import random

import bpy
import numpy as np
from mathutils import Vector

from .actors import ball, box, empty, finish, mat, rod, set_emit, tube

SKIES = {  # horizon colour, zenith colour, strength, key light (colour, energy, elevation)
    "day": ((0.78, 0.88, 0.98), (0.22, 0.48, 0.85), 1.0, ((1.0, 0.94, 0.84), 3.2, 42)),
    "dawn": ((1.0, 0.62, 0.38), (0.30, 0.38, 0.66), 0.85, ((1.0, 0.68, 0.42), 3.4, 11)),
    "evening": ((0.95, 0.42, 0.25), (0.12, 0.12, 0.34), 0.6, ((1.0, 0.55, 0.30), 2.2, 9)),
    "night": ((0.022, 0.045, 0.105), (0.004, 0.008, 0.028), 1.0, ((0.50, 0.66, 1.0), 0.9, 48)),
}


def world(time, strength=None):
    lo, hi, st, (c, e, el) = SKIES[time]
    w = bpy.data.worlds.new("sky")
    bpy.context.scene.world = w
    w.use_nodes = True
    n, l = w.node_tree.nodes, w.node_tree.links
    tc, sep, ramp = n.new("ShaderNodeTexCoord"), n.new("ShaderNodeSeparateXYZ"), n.new("ShaderNodeValToRGB")
    l.new(tc.outputs["Generated"], sep.inputs[0])
    l.new(sep.outputs["Z"], ramp.inputs[0])
    ramp.color_ramp.elements[0].color, ramp.color_ramp.elements[0].position = (*lo, 1), 0.0
    ramp.color_ramp.elements[1].color, ramp.color_ramp.elements[1].position = (*hi, 1), 0.55
    l.new(ramp.outputs[0], n["Background"].inputs[0])
    n["Background"].inputs[1].default_value = st if strength is None else strength
    s = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    s.data.color, s.data.energy, s.data.angle = c, e, 0.06
    s.rotation_euler = (math.radians(90 - el), 0, math.radians(-38))
    bpy.context.scene.collection.objects.link(s)
    return w, s


def area(loc, target, energy, size, color):
    o = bpy.data.objects.new("area", bpy.data.lights.new("area", "AREA"))
    o.data.energy, o.data.size, o.data.color, o.location = energy, size, color, loc
    o.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.collection.objects.link(o)
    return o


def point(loc, energy, color, radius=0.06, parent=None):
    o = bpy.data.objects.new("point", bpy.data.lights.new("point", "POINT"))
    o.data.energy, o.data.color, o.data.shadow_soft_size, o.location, o.parent = energy, color, radius, loc, parent
    bpy.context.scene.collection.objects.link(o)
    return o


def glow(name, color, strength, alpha, fade=False):
    """A see-through light, for a beam or rain: emission mixed with nothing. fade: gone at the far end of the shape and at its edges."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    n, l = m.node_tree.nodes, m.node_tree.links
    n.clear()
    out, mix, em, tr = (n.new(k) for k in ("ShaderNodeOutputMaterial", "ShaderNodeMixShader", "ShaderNodeEmission", "ShaderNodeBsdfTransparent"))
    em.inputs[0].default_value, em.inputs[1].default_value, mix.inputs[0].default_value = (*color, 1), strength, alpha
    l.new(tr.outputs[0], mix.inputs[1])
    l.new(em.outputs[0], mix.inputs[2])
    l.new(mix.outputs[0], out.inputs[0])
    if fade:
        tc, sep, flip, edge, sharp, one, two = (n.new(k) for k in ("ShaderNodeTexCoord", "ShaderNodeSeparateXYZ", "ShaderNodeMath", "ShaderNodeLayerWeight", "ShaderNodeMath", "ShaderNodeMath", "ShaderNodeMath"))
        l.new(tc.outputs["Generated"], sep.inputs[0])
        flip.operation, flip.inputs[1].default_value, flip.inputs[0].default_value = "SUBTRACT", 0, 1.0
        l.new(sep.outputs["Z"], flip.inputs[1])
        sharp.operation, sharp.inputs[1].default_value = "POWER", 2.0
        l.new(flip.outputs[0], sharp.inputs[0])
        edge.inputs[0].default_value = 0.5
        rim = n.new("ShaderNodeMath")
        rim.operation, rim.inputs[0].default_value = "SUBTRACT", 1.0
        l.new(edge.outputs["Facing"], rim.inputs[1])
        one.operation = two.operation = "MULTIPLY"
        l.new(sharp.outputs[0], one.inputs[0])
        l.new(rim.outputs[0], one.inputs[1])
        l.new(one.outputs[0], two.inputs[0])
        two.inputs[1].default_value = alpha
        l.new(two.outputs[0], mix.inputs[0])
        return m, two.inputs[1]
    return m, mix.inputs[0]


class Rain:
    def __init__(self, center, spread, height, count=420, seed=4, near=2.2):
        rnd = random.Random(seed)
        self.h, self.p = height, [(center[0] + rnd.uniform(-spread, spread), center[1] + rnd.uniform(-near, spread * 1.4), rnd.random()) for _ in range(count)]
        verts, faces = [], []
        for i in range(count):
            k = i * 4
            verts += [(0, 0, 0)] * 4
            faces.append((k, k + 1, k + 2, k + 3))
        self.me = bpy.data.meshes.new("rain")
        self.me.from_pydata(verts, [], faces)
        o = bpy.data.objects.new("rain", self.me)
        bpy.context.scene.collection.objects.link(o)
        o.data.materials.append(glow("rain", (0.62, 0.76, 1.0), 0.9, 0.34)[0])
        o.visible_shadow = o.visible_diffuse = False

    def at(self, t):
        co = []
        for x, y, ph in self.p:
            z = self.h * (1 - (t * 1.35 + ph) % 1.0)
            dx = 0.16 * (z - self.h / 2)
            co += [(x + dx - 0.006, y, z), (x + dx + 0.006, y, z), (x + dx + 0.07, y, z + 0.42), (x + dx + 0.058, y, z + 0.42)]
        self.me.vertices.foreach_set("co", np.array(co, dtype=np.float32).ravel())
        self.me.update()


class Sea:
    def __init__(self, size, color, height=0.22, res=130, z=0.0, hole=None):
        bpy.ops.mesh.primitive_grid_add(x_subdivisions=res, y_subdivisions=res, size=size)
        self.o = bpy.context.object
        finish(self.o, mat("sea", color, 0.16, coat=0.4), None)
        self.o.location[2] = z
        self.height = height
        co = np.empty(len(self.o.data.vertices) * 3, dtype=np.float32)
        self.o.data.vertices.foreach_get("co", co)
        self.co = co.reshape(-1, 3)

    def level(self, x, y, t):
        return self.height * (0.55 * np.sin(x * 0.55 + t * 1.5) + 0.35 * np.sin(y * 0.8 - t * 1.9 + x * 0.3) + 0.22 * np.sin(x * 1.7 + y * 1.3 + t * 2.7))

    def at(self, t):
        self.co[:, 2] = self.level(self.co[:, 0], self.co[:, 1], t)
        self.o.data.vertices.foreach_set("co", self.co.ravel())
        self.o.data.update()


class Set:
    marks = [((0, 0, 0), 0.0), ((0.95, 0.1, 0), -0.35), ((-0.95, 0.1, 0), 0.35)]
    wide = ((0.0, -5.2, 1.7), (0, 0, 1.0))
    insert = (0.6, 0, 1.0)
    lamp_color = (1.0, 0.72, 0.42)
    shift, insert_from = 0.0, (-0.35, -1, 0.22)

    def __init__(self, time, rain):
        self.time, self.rain = time, None
        self.build()
        if rain:
            self.rain = Rain(*self.rain_area())

    def rain_area(self):
        return (0, 2, 0), 7, 7

    def build(self):
        raise NotImplementedError

    def at(self, t, s):
        if self.rain:
            self.rain.at(t)

    def place(self, actors, t):
        """Move characters that stand on something that moves."""


class Room(Set):
    """A home office: desk with a screen, shelf, plants, window, and a lamp on a side table the character can reach."""
    insert, wide = (0.60, -0.02, 1.0), ((0.3, -3.6, 1.6), (0.1, 0.4, 1.1))
    marks = [((-0.14, -0.1, 0), 0.0), ((0.9, 0.15, 0), -0.4), ((-0.9, 0.15, 0), 0.4)]
    shift = 0.13  # the camera leaves room for the lamp beside the character
    insert_from = (0.45, -1, 0.42)

    def build(self):
        world("day", 0.0)[1].hide_render = True
        wall, floor, wood, white = mat("wall", (0.48, 0.60, 0.58), 0.9), mat("floor", (0.42, 0.26, 0.15), 0.5), mat("wood", (0.50, 0.29, 0.14), 0.45), mat("paint", (0.86, 0.84, 0.80), 0.5)
        dark, green, pot = mat("dark", (0.03, 0.03, 0.035), 0.3), mat("leaf", (0.08, 0.30, 0.12), 0.5), mat("pot", (0.80, 0.42, 0.26), 0.7)
        box(None, (0, 2.05, 1.5), (9, 0.1, 3.2), wall, 0)
        box(None, (-3.0, 0, 1.5), (0.1, 6, 3.2), wall, 0)
        box(None, (3.0, 0, 1.5), (0.1, 6, 3.2), wall, 0)
        box(None, (0, 0, -0.05), (9, 6, 0.1), floor, 0)
        box(None, (0, 1.98, 0.07), (6, 0.05, 0.14), white, 0.01)
        self.glass = mat("glass", (0.72, 0.86, 1.0), 0.5, emit=2.0)
        box(None, (-1.05, 1.99, 1.62), (1.05, 0.02, 1.15), self.glass, 0)
        for x in (-1.6, -1.05, -0.5):
            box(None, (x, 1.96, 1.62), (0.07, 0.07, 1.25), white, 0.01)
        for z in (1.02, 1.62, 2.22):
            box(None, (-1.05, 1.96, z), (1.17, 0.07, 0.07), white, 0.01)
        box(None, (-0.15, 1.45, 0.74), (1.9, 0.72, 0.05), wood, 0.015)
        for x in (-1.0, 0.7):
            box(None, (x, 1.45, 0.36), (0.06, 0.6, 0.72), wood, 0.01)
        self.screen = mat("screen", (0.20, 0.42, 0.75), 0.2, emit=0.8)
        box(None, (0.12, 1.55, 1.14), (0.84, 0.04, 0.52), dark, 0.02)
        box(None, (0.12, 1.525, 1.145), (0.78, 0.01, 0.45), self.screen, 0)
        rod(None, (0.12, 1.57, 0.83), 0.035, 0.16, dark)
        rod(None, (0.12, 1.55, 0.775), 0.13, 0.015, dark)
        box(None, (1.55, 1.82, 1.55), (1.0, 0.28, 0.04), wood, 0.01)
        box(None, (1.55, 1.82, 1.98), (1.0, 0.28, 0.04), wood, 0.01)
        rnd, x = random.Random(3), 1.10
        for c in [(0.72, 0.20, 0.16), (0.92, 0.66, 0.22), (0.16, 0.32, 0.50), (0.86, 0.82, 0.74), (0.24, 0.46, 0.36), (0.66, 0.34, 0.46), (0.9, 0.5, 0.3)]:
            w, h = rnd.uniform(0.045, 0.08), rnd.uniform(0.24, 0.33)
            box(None, (x + w / 2, 1.80, 1.57 + h / 2), (w, 0.2, h), mat("book", c, 0.7), 0.006)
            x += w + 0.006
        self._plant((-2.0, 1.45, 0), 0.19, 1.0, pot, green, 5)
        self._plant((1.80, 1.82, 2.0), 0.08, 0.34, white, green, 8)
        rod(None, (0.62, 0.02, 0.37), 0.03, 0.74, white)
        rod(None, (0.62, 0.02, 0.01), 0.17, 0.02, white)
        rod(None, (0.62, 0.02, 0.75), 0.23, 0.03, wood)
        brass = mat("brass", (0.80, 0.52, 0.20), 0.25, metal=1)
        rod(None, (0.64, 0.04, 0.775), 0.085, 0.02, brass)
        tube(None, [(0.66, 0.05, 0.78), (0.71, 0.05, 1.02), (0.60, 0.02, 1.16)], 0.011, brass)
        self.head = empty("lamp", None, (0.57, 0.0, 1.16))
        self.head.rotation_euler = (0.25, 0.5, 0)
        rod(self.head, (0, 0, -0.03), 0.105, 0.14, mat("shade", (0.92, 0.55, 0.30), 0.6), top=0.045)
        self.bulb = mat("bulb", (1.0, 0.72, 0.38), 0.3, emit=0.0)
        ball(self.head, (0, 0, -0.085), (0.045,) * 3, self.bulb, 20)
        self.light = point((0.50, -0.10, 1.03), 0, self.lamp_color, 0.10)
        self.cold = area((0, -0.7, 2.9), (0, 0, 1.0), 60, 1.6, (0.80, 0.90, 1.0))
        self.window = area((-1.0, 1.7, 1.7), (0.2, -0.2, 1.1), 50, 1.1, (0.80, 0.90, 1.0))
        self.fill = area((-1.5, -2.1, 1.9), (0, 0, 1.25), 30, 1.5, (1.0, 0.93, 0.85))

    def _plant(self, loc, r, h, pot, leaf, seed):
        rnd = random.Random(seed)
        rod(None, (loc[0], loc[1], loc[2] + r * 0.9), r * 0.72, r * 1.8, pot, top=r)
        for k in range(15):
            a, out = k * 2.4, rnd.uniform(0.5, 1.0) * h * 0.55
            p = Vector((loc[0], loc[1], loc[2] + r * 1.7))
            tip = p + Vector((math.cos(a) * out, math.sin(a) * out * 0.8, h * rnd.uniform(0.45, 1.0)))
            mid = p.lerp(tip, 0.55) + Vector((0, 0, h * 0.18))
            tube(None, [p, mid, tip], r * 0.28, leaf, [0.35, 1.15, 0.1])

    def at(self, t, s):
        super().at(t, s)
        k = s["lamp"]
        set_emit(self.bulb, 40 * k)
        self.light.data.energy = 26 * k
        self.cold.data.energy = 110 * (1 - 0.8 * k)
        self.fill.data.energy = 34 + 22 * k
        self.fill.data.color = (1.0, 0.93 - 0.10 * k, 0.88 - 0.25 * k)
        night = self.time in ("evening", "night")
        set_emit(self.glass, 0.35 if night else 1.6)
        self.window.data.energy = 14 if night else 80


class LampRoom(Set):
    """The top room of a lighthouse: a ring of windows, the great lens, a power panel."""
    marks = [((-0.42, -0.35, 0), 0.0), ((0.66, -0.30, 0), -0.32), ((-1.2, 0.0, 0), 0.5)]
    wide, insert = ((-0.5, -4.3, 1.5), (0.15, 0.4, 1.15)), (0.42, 0.75, 1.15)

    def build(self):
        world(self.time)
        iron, red, plank = mat("iron", (0.10, 0.12, 0.15), 0.45, metal=0.6), mat("red", (0.55, 0.07, 0.05), 0.5), mat("plank", (0.30, 0.18, 0.10), 0.6)
        brass, self.glass = mat("brass", (0.80, 0.50, 0.18), 0.25, metal=1), mat("lens", (0.75, 0.95, 0.92), 0.08, emit=0.25, coat=1)
        rod(None, (0, 0.6, -0.05), 3.3, 0.1, plank, verts=72)
        for k in range(12):
            a = 2 * math.pi * k / 12 + 0.13
            x, y = 2.9 * math.cos(a), 0.6 + 2.9 * math.sin(a)
            if y > -0.9:
                rod(None, (x, y, 1.6), 0.05, 3.2, iron)
        for k in range(36):
            a = 2 * math.pi * k / 36
            x, y = 2.92 * math.cos(a), 0.6 + 2.92 * math.sin(a)
            if y > -0.7:
                box(None, (x, y, 0.40), (0.10, 0.54, 0.80), red, 0.01, (0, 0, a))
                for z in (0.82, 2.05):
                    box(None, (x, y, z), (0.09, 0.54, 0.06), iron, 0.01, (0, 0, a))
        rod(None, (0.42, 0.95, 0.30), 0.42, 0.6, iron, top=0.34)
        rod(None, (0.42, 0.95, 0.63), 0.50, 0.06, brass)
        self.core = mat("core", self.lamp_color, 0.3, emit=0.0)
        ball(None, (0.42, 0.95, 1.22), (0.13, 0.13, 0.2), self.core, 32)
        for i, z in enumerate((0.76, 0.88, 1.00, 1.44, 1.56, 1.68)):
            r = 0.47 - 0.06 * abs(i - 2.5)
            bpy.ops.mesh.primitive_torus_add(major_radius=r, minor_radius=0.030, major_segments=64, minor_segments=12)
            finish(bpy.context.object, self.glass, None).location = (0.42, 0.95, z)
        for k in range(6):
            a = 2 * math.pi * k / 6 + 0.5
            rod(None, (0.42 + 0.47 * math.cos(a), 0.95 + 0.47 * math.sin(a), 1.22), 0.014, 1.15, brass)
        rod(None, (0.42, 0.95, 1.86), 0.36, 0.16, brass, top=0.10)
        box(None, (-1.45, 1.25, 0.70), (0.55, 0.25, 1.0), iron, 0.03)
        self.dial = mat("dial", (1.0, 0.25, 0.12), 0.4, emit=2)
        for k in range(3):
            rod(None, (-1.60 + 0.16 * k, 1.115, 0.98), 0.045, 0.02, self.dial, (math.pi / 2, 0, 0))
        tube(None, [(-1.2, 1.3, 0.25), (-0.5, 1.5, 0.04), (0.2, 1.1, 0.06)], 0.03, iron)
        self.light = point((0.42, 0.50, 1.25), 0, self.lamp_color, 0.18)
        night = self.time == "night"
        self.key = area((-2.2, -2.6, 2.6), (-0.2, 0, 0.9), 42 if night else 75, 1.6, (0.50, 0.66, 1.0) if night else (1.0, 0.80, 0.62))
        area((2.3, -0.4, 2.0), (-0.3, 0, 0.9), 26 if night else 30, 1.0, (0.45, 0.60, 1.0))

    def rain_area(self):
        return (0, 5.8, 0), 6, 6, 420, 4, 1.6

    def at(self, t, s):
        super().at(t, s)
        k = s["lamp"]
        set_emit(self.core, 30 * k)
        set_emit(self.glass, 0.12 + 0.85 * k)
        set_emit(self.dial, 3.0 * (1 - k) * (1 if t % 1.0 < 0.5 else 0.15))
        self.light.data.energy = 150 * k


class Lighthouse(Set):
    """Outside: a lighthouse on a rock in the sea, its beam turning, and a small boat."""
    marks = [((40, 40, -9), 0.0)] * 3
    wide, insert = ((-3.0, -23, 2.6), (1.4, 0, 5.0)), (2, 0, 8.4)

    def build(self):
        world(self.time)
        from . import kit

        white, red, iron = mat("white", (0.85, 0.84, 0.80), 0.6), mat("red", (0.60, 0.06, 0.04), 0.5), mat("iron", (0.06, 0.07, 0.09), 0.5)
        self.sea = Sea(90, (0.015, 0.06, 0.10) if self.time == "night" else (0.04, 0.20, 0.27), 0.42, 180)
        stone = mat("rock", (0.13, 0.125, 0.13), 0.85)
        for k, (x, y, r) in enumerate([(2, 0.6, 3.0), (-0.3, 0.9, 1.7), (4.5, 1.2, 1.9), (2.8, -1.4, 1.5), (0.6, -1.0, 1.0), (5.9, 0.2, 0.9)]):
            kit.rock((x, y, -0.1), r, (1, 1, 0.55), 11 + k, stone)
        base = empty("tower", None, (2, 0.4, 1.0))
        rods = [(0.0, 1.5, 1.12, 1.0), (1.5, 1.5, 1.0, 0.89), (3.0, 1.5, 0.89, 0.79), (4.5, 1.5, 0.79, 0.71)]
        for i, (z, h, a, b) in enumerate(rods):
            rod(base, (0, 0, z + h / 2), a, h, (white, red)[i % 2], top=b, verts=64)
        rod(base, (0, 0, 6.07), 1.02, 0.14, iron, verts=64)
        for k in range(20):
            a = 2 * math.pi * k / 20
            rod(base, (0.96 * math.cos(a), 0.96 * math.sin(a), 6.34), 0.018, 0.42, iron, verts=8)
        bpy.ops.mesh.primitive_torus_add(major_radius=0.96, minor_radius=0.022, major_segments=64, minor_segments=8)
        finish(bpy.context.object, iron, base).location = (0, 0, 6.55)
        self.core = mat("core", self.lamp_color, 0.3, emit=0)
        rod(base, (0, 0, 6.72), 0.50, 1.05, self.core, verts=48)
        for k in range(8):
            a = 2 * math.pi * k / 8
            rod(base, (0.56 * math.cos(a), 0.56 * math.sin(a), 6.72), 0.03, 1.1, iron, verts=8)
        rod(base, (0, 0, 7.55), 0.76, 0.6, red, top=0.05, verts=48)
        ball(base, (0, 0, 7.9), (0.09,) * 3, iron, 16)
        self.window = mat("win", (1.0, 0.72, 0.36), 0.4, emit=2.5)
        for z in (1.4, 3.4):
            box(base, (-0.25, -0.98 + z * 0.045, z), (0.24, 0.16, 0.42), self.window, 0.02)
        self.beam = empty("beam", base, (0, 0, 6.72))
        self.beam_alpha = []
        for turn in (0, math.pi):
            for r, a in ((2.5, 0.10), (1.7, 0.12), (0.9, 0.16)):
                m, alpha = glow("beam", (1.0, 0.80, 0.50), 1.0, a, fade=True)
                o = rod(self.beam, (17 * math.cos(turn), 17 * math.sin(turn), 0), 0.22, 34, m, (0, math.pi / 2, turn), top=r, verts=48)
                o.visible_shadow = o.visible_diffuse = False
                self.beam_alpha.append((alpha, a))
        self.light = point((2, -0.8, 8.0), 0, self.lamp_color, 0.5)
        self.boat = Boat((-8.5, -7.0, 0), 1.05)

    def rain_area(self):
        return (-1, -8, 0), 15, 15, 900, 4, 9

    def at(self, t, s):
        super().at(t, s)
        self.sea.at(t)
        k = s["lamp"]
        set_emit(self.core, 14 * k)
        for alpha, a in self.beam_alpha:
            alpha.default_value = a * k
        self.beam.rotation_euler[2] = math.radians(196 + 24 * math.sin(t * 0.55 - 0.9))
        self.light.data.energy = 900 * k
        x = -8.5 + s["boat"] * 6.0
        self.boat.at(x, -7.0, float(self.sea.level(x, -7.0, t)), t)


class Boat:
    def __init__(self, loc, size=1.0):
        self.o = empty("boat", None, loc)
        self.o.scale = (size,) * 3
        hull, rim = mat("hull", (0.10, 0.26, 0.42), 0.5), mat("rim", (0.80, 0.62, 0.40), 0.5)
        verts, faces, n = [], [], 15
        for i in range(n):
            u = i / (n - 1) * 2 - 1
            w = 0.58 * (1 - abs(u) ** 2.6) ** 0.7 + 0.015
            rise = 0.30 * u**2
            for a, (fy, fz) in enumerate([(-1, 0.40), (-0.86, 0.12), (-0.45, -0.12), (0, -0.18), (0.45, -0.12), (0.86, 0.12), (1, 0.40)]):
                verts.append((u * 1.45, fy * w, fz + rise * (0.5 + 0.5 * (fz + 0.18))))
            if i:
                for a in range(6):
                    j, k = (i - 1) * 7 + a, i * 7 + a
                    faces.append((j, j + 1, k + 1, k))
        me = bpy.data.meshes.new("hull")
        me.from_pydata(verts, [], faces)
        o = bpy.data.objects.new("hull", me)
        bpy.context.scene.collection.objects.link(o)
        finish(o, hull, self.o)
        m = o.modifiers.new("s", "SOLIDIFY")
        m.thickness = 0.05
        for side in (0, 6):
            pts = [verts[i * 7 + side] for i in range(n)]
            tube(self.o, [Vector(p) + Vector((0, 0, 0.01)) for p in pts], 0.035, rim)
        box(self.o, (0.45, 0, 0.20), (0.22, 0.95, 0.05), rim, 0.01)
        rod(self.o, (1.12, 0, 0.62), 0.02, 0.5, rim)
        self.lantern = mat("lantern", (1.0, 0.62, 0.25), 0.3, emit=14)
        ball(self.o, (1.12, 0, 0.92), (0.07, 0.07, 0.09), self.lantern, 20)
        point((1.12, -0.12, 0.95), 9, (1.0, 0.62, 0.28), 0.07, self.o)

    def at(self, x, y, z, t):
        self.o.location = (x, y, z + 0.05)
        self.o.rotation_euler = (0.10 * math.sin(t * 1.3), 0.12 * math.sin(t * 1.55 + 0.7), 0.05 * math.sin(t * 0.7))


class AtSea(Set):
    """A character in a small boat on the open sea; the lamp is the far lighthouse's light reaching the boat."""
    marks = [((-0.12, 0, -0.08), 0.0), ((0.72, 0.05, -0.05), -0.5), ((-0.9, 0, 0), 0.4)]
    wide, insert = ((-0.3, -5.6, 1.5), (0.1, 0, 0.85)), (1.1, 0, 0.9)

    def build(self):
        world(self.time)
        night = self.time == "night"
        self.sea = Sea(60, (0.015, 0.06, 0.10) if night else (0.04, 0.20, 0.27), 0.30, 190)
        self.boat = Boat((0, 0, 0), 1.0)
        area((-2.4, -2.8, 2.6), (0, 0, 1), 85 if night else 90, 1.6, (0.72, 0.80, 1.0) if night else (1.0, 0.84, 0.66))
        area((1.2, 2.6, 2.2), (0, 0, 1), 55, 1.2, (0.45, 0.62, 1.0))
        self.warm = area((-3.2, -1.4, 1.8), (0, 0, 1), 0, 0.9, self.lamp_color)
        dark, white = mat("far", (0.05, 0.06, 0.08), 0.8), mat("farw", (0.30, 0.31, 0.33), 0.7)
        far = empty("far", None, (9.5, 24, 0))
        ball(far, (0, 0, -0.4), (3.4, 2, 1.5), dark, 24)
        rod(far, (0, 0, 2.7), 0.52, 3.8, white, top=0.36)
        self.core = mat("farcore", self.lamp_color, 0.3, emit=0)
        rod(far, (0, 0, 4.85), 0.32, 0.55, self.core)
        rod(far, (0, 0, 5.3), 0.42, 0.35, dark, top=0.03)
        self.flare, self.flare_a = glow("flare", self.lamp_color, 1.6, 0.0)
        o = ball(far, (0, -0.8, 4.85), (1.5, 0.2, 1.5), self.flare, 32)
        o.visible_shadow = o.visible_diffuse = False

    def at(self, t, s):
        super().at(t, s)
        self.sea.at(t)
        k = s["lamp"]
        set_emit(self.core, 30 * k)
        self.flare_a.default_value = 0.22 * k
        self.warm.data.energy = 420 * k * (0.75 + 0.25 * math.sin(t * 1.6))
        self.boat.at(0, 0, float(self.sea.level(0, 0, t)), t)

    def place(self, actors, t):
        for a, home in actors:
            a.root.location = (home[0], home[1], self.boat.o.location[2] + home[2])
            a.root.rotation_euler[1] = self.boat.o.rotation_euler[1] * 0.5
            a.root.rotation_euler[0] = self.boat.o.rotation_euler[0] * 0.4


class Outdoors(Set):
    """Hills, trees, a path and a fence: the place used when the script names no place the kit knows."""
    wide = ((0.6, -6.0, 1.7), (0, 0.5, 1.1))

    def build(self):
        from . import kit

        world(self.time)
        g = {"day": (0.20, 0.38, 0.11), "dawn": (0.26, 0.34, 0.13), "evening": (0.18, 0.24, 0.12), "night": (0.03, 0.08, 0.06)}[self.time]
        kit.terrain(70, 160, 2.6, 0.06, 2, False, mat("grass", g, 0.95), 5.0)
        rnd, trunk = random.Random(9), mat("trunk", (0.20, 0.11, 0.06), 0.8)
        crown = [mat(f"crown{k}", tuple(c * f for c in (g[0] * 0.8, g[1] * 0.95, g[2])), 0.9) for k, f in enumerate((0.8, 1.05, 1.3))]
        for k in range(26):
            a, d = math.radians(rnd.uniform(25, 155)), rnd.uniform(6, 20)
            x, y, h = math.cos(a) * d, math.sin(a) * d + 1, rnd.uniform(2.2, 4.2)
            rod(None, (x, y, h * 0.3), 0.13, h * 0.9, trunk, top=0.08, verts=12)
            for j in range(4):
                r = h * rnd.uniform(0.20, 0.30)
                ball(None, (x + rnd.uniform(-0.5, 0.5), y + rnd.uniform(-0.4, 0.4), h * 0.72 + j * 0.28), (r, r, r * 0.9), crown[k % 3], 20)
        fence = mat("fence", (0.62, 0.50, 0.36), 0.8)
        for k in range(13):
            box(None, (-6 + k, 2.6, 0.42), (0.10, 0.06, 0.95), fence, 0.01)
        for z in (0.42, 0.72):
            box(None, (0, 2.57, z), (12.4, 0.04, 0.09), fence, 0.01)
        self.light = point((0.2, -1.6, 1.9), 0, self.lamp_color, 0.3)
        area((-2.4, -3.0, 2.8), (0, 0, 1), 34 if self.time == "night" else 70, 1.8, (0.55, 0.70, 1.0) if self.time == "night" else (1.0, 0.92, 0.82))

    def at(self, t, s):
        super().at(t, s)
        self.light.data.energy = 60 * s["lamp"]


class Street(Set):
    """A small street: shop fronts with lit windows, lamp posts and a pavement."""
    wide = ((0.4, -6.2, 1.7), (0, 0.4, 1.3))

    def build(self):
        world(self.time)
        rnd, night = random.Random(5), self.time in ("night", "evening")
        box(None, (0, -1, -0.05), (40, 9, 0.1), mat("pave", (0.30, 0.29, 0.30), 0.8 if not night else 0.25), 0)
        x = -12.0
        for c in [(0.55, 0.24, 0.18), (0.70, 0.58, 0.40), (0.22, 0.34, 0.42), (0.66, 0.40, 0.30), (0.36, 0.44, 0.34), (0.60, 0.52, 0.50), (0.48, 0.22, 0.26), (0.62, 0.56, 0.38)]:
            w, h = rnd.uniform(2.6, 3.4), rnd.uniform(4.5, 6.8)
            box(None, (x + w / 2, 4.5, h / 2), (w - 0.06, 2, h), mat("house", c, 0.9), 0.02)
            box(None, (x + w / 2, 3.35, 2.35), (w - 0.5, 0.5, 0.10), mat("awning", tuple(min(1, v * 1.5) for v in c), 0.7), 0.01, (0.35, 0, 0))
            lit = mat("lit", (1.0, 0.76, 0.42) if night else (0.45, 0.60, 0.72), 0.3, emit=1.1 if night else 0.3)
            box(None, (x + w / 2, 3.48, 1.25), (w - 0.9, 0.06, 1.5), lit, 0.02)
            for fl in range(int((h - 3) // 1.3)):
                for k in (-0.7, 0.7):
                    box(None, (x + w / 2 + k, 3.48, 3.35 + fl * 1.3), (0.55, 0.06, 0.8), lit if rnd.random() < 0.6 or not night else mat("off", (0.05, 0.06, 0.08), 0.3), 0.02)
            x += w
        iron, self.bulb = mat("iron", (0.05, 0.055, 0.06), 0.5), mat("post", self.lamp_color, 0.3, emit=12 if night else 0)
        for px in (-3.2, 3.2):
            rod(None, (px, 2.2, 1.6), 0.045, 3.2, iron)
            ball(None, (px, 2.2, 3.35), (0.17, 0.17, 0.20), self.bulb, 24)
            if night:
                point((px, 1.9, 3.3), 130, self.lamp_color, 0.2)
        self.light = point((0.2, -1.6, 1.9), 0, self.lamp_color, 0.3)
        area((-2.4, -3.0, 2.8), (0, 0, 1), 45 if night else 70, 1.8, (0.70, 0.78, 1.0) if night else (1.0, 0.93, 0.85))

    def at(self, t, s):
        super().at(t, s)
        self.light.data.energy = 60 * s["lamp"]


SETS = {"room": Room, "lamp_room": LampRoom, "lighthouse": Lighthouse, "boat": AtSea, "outdoors": Outdoors, "street": Street}
