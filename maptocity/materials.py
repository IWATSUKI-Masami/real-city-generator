"""Procedural materials (no image textures)."""
import bpy

PREFIX = "RCG_"


def _tree(mat):
    if mat.node_tree is None:
        try:
            mat.use_nodes = True
        except Exception:
            pass
    return mat.node_tree


class NB:
    """Tiny node-building helper."""

    def __init__(self, mat):
        self.nt = _tree(mat)
        self.nt.nodes.clear()
        self.x = 0
        self.out = self.node("ShaderNodeOutputMaterial")
        self.bsdf = self.node("ShaderNodeBsdfPrincipled")
        self.link(self.bsdf.outputs[0], self.out.inputs["Surface"])

    def node(self, t, **props):
        n = self.nt.nodes.new(t)
        n.location = (self.x, 0)
        self.x -= 180
        for k, v in props.items():
            setattr(n, k, v)
        return n

    def link(self, a, b):
        self.nt.links.new(a, b)

    def val(self, v, name=None):
        n = self.node("ShaderNodeValue")
        n.outputs[0].default_value = v
        if name:
            n.name = n.label = name
        return n.outputs[0]

    def math(self, op, a, b=None, c=None):
        n = self.node("ShaderNodeMath", operation=op)
        for i, s in enumerate((a, b, c)):
            if s is None:
                continue
            if isinstance(s, (int, float)):
                n.inputs[i].default_value = s
            else:
                self.link(s, n.inputs[i])
        return n.outputs[0]

    def mix_col(self, fac, a, b):
        n = self.node("ShaderNodeMix", data_type='RGBA')
        ins = {s.identifier: s for s in n.inputs}
        for sock, v in ((ins["Factor_Float"], fac), (ins["A_Color"], a), (ins["B_Color"], b)):
            if isinstance(v, (int, float)):
                sock.default_value = v
            elif isinstance(v, tuple):
                sock.default_value = v if len(v) == 4 else (*v, 1.0)
            else:
                self.link(v, sock)
        return [s for s in n.outputs if s.identifier == "Result_Color"][0]

    def set(self, name, v):
        s = self.bsdf.inputs.get(name)
        if s is None:
            return
        if isinstance(v, (int, float)):
            s.default_value = v
        elif isinstance(v, tuple):
            s.default_value = v if len(v) == 4 else (*v, 1.0)
        else:
            self.link(v, s)

    def attr(self, name):
        n = self.node("ShaderNodeAttribute")
        n.attribute_name = name
        return n

    def noise(self, scale, coord="Object"):
        tc = self.node("ShaderNodeTexCoord")
        n = self.node("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value = scale
        self.link(tc.outputs[coord], n.inputs["Vector"])
        return n.outputs[0]

    def varied(self, col, amount=0.25, scale=0.15):
        """Color with large-scale noise variation."""
        f = self.noise(scale)
        dark = tuple(c * (1 - amount) for c in col[:3])
        light = tuple(min(1.0, c * (1 + amount)) for c in col[:3])
        return self.mix_col(f, dark, light)


def _get(name):
    m = bpy.data.materials.get(PREFIX + name)
    if m is None:
        m = bpy.data.materials.new(PREFIX + name)
        return m, True
    return m, False


def simple(name, color, rough=0.8, metal=0.0, vary=0.2, scale=0.12, emission=None, bump=0.0):
    m, new = _get(name)
    if not new:
        return m
    b = NB(m)
    b.set("Base Color", b.varied(color, vary, scale) if vary else color)
    b.set("Roughness", rough)
    b.set("Metallic", metal)
    if emission:
        b.set("Emission Color", emission[0])
        night = b.val(0.0, "RCG_Night")
        b.set("Emission Strength", b.math("MULTIPLY_ADD", night, emission[1], emission[2]))
    if bump:
        bn = b.node("ShaderNodeBump")
        bn.inputs["Strength"].default_value = bump
        b.link(b.noise(scale * 40), bn.inputs["Height"])
        b.set("Normal", bn.outputs[0])
    m.diffuse_color = (*color[:3], 1.0)
    return m


def brick(name, c1, c2, mortar, scale, rough=0.85):
    m, new = _get(name)
    if not new:
        return m
    b = NB(m)
    uv = b.node("ShaderNodeUVMap")
    uv.uv_map = "UVMap"
    br = b.node("ShaderNodeTexBrick")
    br.inputs["Color1"].default_value = (*c1, 1)
    br.inputs["Color2"].default_value = (*c2, 1)
    br.inputs["Mortar"].default_value = (*mortar, 1)
    br.inputs["Scale"].default_value = scale
    br.inputs["Mortar Size"].default_value = 0.015
    b.link(uv.outputs[0], br.inputs["Vector"])
    b.set("Base Color", br.outputs[0])
    b.set("Roughness", rough)
    m.diffuse_color = (*c1, 1.0)
    return m


def facade():
    m, new = _get("Wall")
    if not new:
        return m
    b = NB(m)
    uv = b.node("ShaderNodeUVMap")
    uv.uv_map = "UVMap"
    sep = b.node("ShaderNodeSeparateXYZ")
    b.link(uv.outputs[0], sep.inputs[0])
    u, v = sep.outputs[0], sep.outputs[1]
    col = b.attr("bcolor")
    dat = b.node("ShaderNodeSeparateColor")
    b.link(b.attr("bdata").outputs["Color"], dat.inputs[0])
    commercial, rnd, tower = dat.outputs[0], dat.outputs[1], dat.outputs[2]
    fu = b.math("FRACT", u)
    fv = b.math("FRACT", v)
    lo_u = b.math("MULTIPLY_ADD", tower, -0.17, 0.22)
    hi_u = b.math("SUBTRACT", 1.0, lo_u)
    lo_v = b.math("MULTIPLY_ADD", tower, -0.18, 0.28)
    hi_v = b.math("MULTIPLY_ADD", tower, 0.12, 0.82)
    win = b.math("MULTIPLY", b.math("GREATER_THAN", fu, lo_u), b.math("LESS_THAN", fu, hi_u))
    win = b.math("MULTIPLY", win, b.math("GREATER_THAN", fv, lo_v))
    win = b.math("MULTIPLY", win, b.math("LESS_THAN", fv, hi_v))
    ground = b.math("MULTIPLY", b.math("LESS_THAN", v, 1.0), commercial)
    shop = b.math("MULTIPLY", b.math("GREATER_THAN", fu, 0.06), b.math("LESS_THAN", fu, 0.94))
    shop = b.math("MULTIPLY", shop, b.math("GREATER_THAN", fv, 0.06))
    shop = b.math("MULTIPLY", shop, b.math("LESS_THAN", fv, 0.80))
    mask = b.node("ShaderNodeMix", data_type='FLOAT')
    ins = {s.identifier: s for s in mask.inputs}
    b.link(ground, ins["Factor_Float"])
    b.link(win, ins["A_Float"])
    b.link(shop, ins["B_Float"])
    mask = [s for s in mask.outputs if s.identifier == "Result_Float"][0]
    mask = b.math("MULTIPLY", mask, b.math("GREATER_THAN", v, 0.02))
    wall_col = b.mix_col(b.noise(0.08), b.mix_col(0.12, col.outputs["Color"], (0, 0, 0)), col.outputs["Color"])
    glass = b.mix_col(ground, (0.035, 0.045, 0.055), (0.08, 0.08, 0.075))
    b.set("Base Color", b.mix_col(mask, wall_col, glass))
    b.set("Roughness", b.math("MULTIPLY_ADD", mask, -0.8, 0.88))
    b.set("Metallic", b.math("MULTIPLY", mask, 0.35))
    # lit windows at night
    cx = b.node("ShaderNodeCombineXYZ")
    b.link(b.math("FLOOR", u), cx.inputs[0])
    b.link(b.math("FLOOR", v), cx.inputs[1])
    b.link(b.math("MULTIPLY", rnd, 97.0), cx.inputs[2])
    wn = b.node("ShaderNodeTexWhiteNoise")
    b.link(cx.outputs[0], wn.inputs["Vector"])
    # second, independent random value per window (brightness / colour)
    sepw = b.node("ShaderNodeSeparateColor")
    b.link(wn.outputs["Color"], sepw.inputs[0])
    w2, w3 = sepw.outputs[1], sepw.outputs[2]
    # per-building occupancy: some buildings are mostly dark, some busy (about 8-35% of windows lit)
    thr = b.math("MULTIPLY_ADD", rnd, 0.25, 0.70)
    lit = b.math("GREATER_THAN", wn.outputs[0], thr)
    night = b.val(0.0, "RCG_Night")
    # per-window brightness: mostly dim, a few bright; shop fronts stay fully lit
    lvl = b.math("MULTIPLY_ADD", b.math("MULTIPLY", w2, w2), 0.9, 0.18)
    lvl = b.math("MAXIMUM", b.math("MULTIPLY", lit, lvl), b.math("MULTIPLY", ground, 1.4))
    strength = b.math("MULTIPLY", b.math("MULTIPLY", lvl, mask), night)
    warm = b.mix_col(w2, (1.0, 0.45, 0.16), (1.0, 0.72, 0.42))
    cool = (0.72, 0.84, 1.0)
    b.set("Emission Color", b.mix_col(b.math("GREATER_THAN", w3, 0.8), warm, cool))
    b.set("Emission Strength", strength)
    m.diffuse_color = (0.7, 0.68, 0.64, 1.0)
    return m


def attr_colored(name, rough=0.8, vary=0.15):
    m, new = _get(name)
    if not new:
        return m
    b = NB(m)
    col = b.attr("bcolor")
    f = b.noise(0.3)
    dark = b.mix_col(vary, col.outputs["Color"], (0, 0, 0))
    b.set("Base Color", b.mix_col(f, dark, col.outputs["Color"]))
    b.set("Roughness", rough)
    m.diffuse_color = (0.4, 0.4, 0.4, 1.0)
    return m


def water():
    m, new = _get("Water")
    if not new:
        return m
    b = NB(m)
    b.set("Base Color", (0.015, 0.045, 0.06))
    b.set("Roughness", 0.04)
    b.set("Specular IOR Level", 0.6)
    bn = b.node("ShaderNodeBump")
    bn.inputs["Strength"].default_value = 0.08
    b.link(b.noise(1.2), bn.inputs["Height"])
    b.set("Normal", bn.outputs[0])
    m.diffuse_color = (0.05, 0.15, 0.2, 1.0)
    return m


def leaves(name, color):
    m, new = _get(name)
    if not new:
        return m
    b = NB(m)
    oi = b.node("ShaderNodeObjectInfo")
    dark = tuple(c * 0.65 for c in color)
    yellow = (color[0] * 1.5, color[1] * 1.2, color[2] * 0.7)
    b.set("Base Color", b.mix_col(oi.outputs["Random"], dark, yellow))
    b.set("Roughness", 0.75)
    m.diffuse_color = (*color, 1.0)
    return m


def car_paint(i):
    cols = [(0.6, 0.6, 0.62), (0.02, 0.02, 0.025), (0.55, 0.04, 0.03), (0.06, 0.15, 0.35)]
    return simple("CarPaint%d" % i, cols[i % 4], rough=0.25, metal=0.6, vary=0)


def get_all():
    """Create (if needed) and return every material by short name."""
    M = {}
    M["Wall"] = facade()
    M["Roof"] = attr_colored("Roof", 0.85)
    M["RoofDetail"] = attr_colored("RoofDetail", 0.6, 0.0)
    M["Ground"] = simple("Ground", (0.24, 0.27, 0.17), vary=0.3, scale=0.02)
    M["Surround"] = simple("Surround", (0.22, 0.26, 0.16), vary=0.35, scale=0.002)
    M["Grass"] = simple("Grass", (0.17, 0.33, 0.09), vary=0.3, scale=0.08)
    M["Forest"] = simple("Forest", (0.10, 0.20, 0.06), vary=0.3, scale=0.05)
    M["Pitch"] = simple("Pitch", (0.16, 0.42, 0.14), vary=0.05)
    M["Sand"] = simple("Sand", (0.80, 0.72, 0.52), vary=0.1)
    M["Rock"] = simple("Rock", (0.42, 0.40, 0.37), vary=0.25)
    M["Farmland"] = simple("Farmland", (0.42, 0.37, 0.20), vary=0.25)
    M["Water"] = water()
    # streets pick up a faint sodium/LED glow at night (stands in for street-lamp light pools)
    glow = (1.0, 0.55, 0.22, 1)
    M["Asphalt"] = simple("Asphalt", (0.055, 0.055, 0.06), rough=0.9, vary=0.25, scale=0.3, bump=0.05,
                          emission=(glow, 0.035, 0.0))
    M["Parking"] = simple("Parking", (0.09, 0.09, 0.095), rough=0.9, vary=0.2, scale=0.3, emission=(glow, 0.025, 0.0))
    M["Plaza"] = brick("Plaza", (0.42, 0.40, 0.37), (0.36, 0.34, 0.32), (0.28, 0.28, 0.27), 6.0)
    M["Sidewalk"] = brick("Sidewalk", (0.56, 0.55, 0.53), (0.50, 0.49, 0.47), (0.38, 0.38, 0.37), 3.0)
    M["Path"] = simple("Path", (0.50, 0.46, 0.38), vary=0.2)
    M["Concrete"] = simple("Concrete", (0.55, 0.55, 0.53), vary=0.15)
    M["Curb"] = simple("Curb", (0.68, 0.68, 0.66), vary=0.05)
    M["Marking"] = simple("Marking", (0.85, 0.85, 0.82), rough=0.6, vary=0, emission=(glow, 0.06, 0.0))
    M["MarkingYellow"] = simple("MarkingYellow", (0.85, 0.62, 0.08), rough=0.6, vary=0)
    M["Ballast"] = simple("Ballast", (0.33, 0.31, 0.29), vary=0.2, scale=2.0)
    M["Rail"] = simple("Rail", (0.45, 0.42, 0.40), rough=0.35, metal=1.0, vary=0)
    M["Sleeper"] = simple("Sleeper", (0.30, 0.22, 0.16), vary=0)
    # assets
    M["Bark"] = simple("Bark", (0.18, 0.12, 0.08), vary=0)
    M["Leaves"] = leaves("Leaves", (0.13, 0.30, 0.07))
    M["Needles"] = leaves("Needles", (0.06, 0.18, 0.07))
    M["Metal"] = simple("Metal", (0.12, 0.13, 0.14), rough=0.5, metal=0.8, vary=0)
    M["Bulb"] = simple("Bulb", (1.0, 0.9, 0.7), vary=0, emission=((1.0, 0.75, 0.45, 1), 25.0, 0.5))
    M["SignalRed"] = simple("SignalRed", (0.5, 0.02, 0.02), vary=0, emission=((1.0, 0.05, 0.02, 1), 8.0, 4.0))
    M["SignalGreen"] = simple("SignalGreen", (0.02, 0.4, 0.2), vary=0, emission=((0.1, 1.0, 0.5, 1), 8.0, 4.0))
    M["Wood"] = simple("Wood", (0.35, 0.22, 0.12), vary=0)
    M["Hydrant"] = simple("Hydrant", (0.6, 0.05, 0.03), rough=0.4, vary=0)
    M["CarGlass"] = simple("CarGlass", (0.02, 0.025, 0.03), rough=0.05, vary=0)
    M["Tire"] = simple("Tire", (0.02, 0.02, 0.02), rough=0.9, vary=0)
    M["Headlight"] = simple("Headlight", (0.9, 0.9, 0.85), vary=0, emission=((1.0, 0.95, 0.8, 1), 20.0, 0.0))
    for i in range(4):
        M["CarPaint%d" % i] = car_paint(i)
    return M


def set_night(value):
    for m in bpy.data.materials:
        if m.name.startswith(PREFIX) and m.node_tree:
            n = m.node_tree.nodes.get("RCG_Night")
            if n:
                n.outputs[0].default_value = value
