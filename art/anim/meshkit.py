"""Сетка с частями по договору о ткани (cloth.py): у каждой вершины — ключ цвета (он же часть одежды и ткань), у каждой
части — своя ось для развёртки. Нужна женскому телу (body_woman.py) и покрывалу спящего (poses.blanket_mesh).

- MeshT — как body.MeshW (вершины, цвет, веса, грани), плюс ключ цвета вершины и список частей (начало, ось, шов).
- uv_of — развёртка по договору: кольца части (вершины с одной высотой вдоль оси) — cloth.ring_uv: u — дуга от шва
  сзади, м; v — высота вдоль оси, м. Вершина вне кольца (полюс, изогнутая кисть) — угол от шва × расстояние до оси.
  Плоская часть (покрывало) — u, v прямо из точки по двум осям, м. Лицо — cloth.face_uv.
- make_object_t — объект Blender: цвет вершин RGBA (альфа — номер ткани / 7), развёртка UVMap, группы весов.
Цвета — body.COL и свои; ключ цвета однозначен: один hex — одна часть (иначе проверки по цвету спутают части).
"""
import math

from mathutils import Vector

import body as B
import cloth as CLO
import skel as S

TAU = 2.0 * math.pi

# свои цвета (sRGB). Холст, вышивка, пояс, кожа, обувь, онучи — из body.COL; ткани — cloth.PART_FABRIC
COL_W = {
    "trim_dark": "#6B2E26",     # тёмная нить узора: строчки по краю вышивки
    "wear": "#B9AA88",          # потёртый и замаранный холст: край подола, локти
    "patch_linen": "#CDBE98",   # заплата некрашеным холстом
    "poneva": "#433A5A",        # понёва: тёмная крашеная шерсть (клетку кладёт ткань техарта, номер 4)
    "poneva_worn": "#5B5476",   # понёва вытерлась на коленях
    "poneva_band": "#9E3B30",   # тканая кайма по низу понёвы
    "ochre": "#C39A4F",         # жёлтая нить каймы
    "patch": "#6E4A33",         # заплата на понёве — бурое сукно
    "knife": "#4A3426",         # ножны
    "knife_wood": "#94704A",    # черен ножа
    "povoi": "#7E3328",         # повойник: край у лба
    "ubrus": "#F1EBDD",         # убрус — белёный холст
    "venchik": "#8E2F3A",       # лента-венчик
    "plaque": "#B89150",        # бляшки венчика
    "blanket": "#CBB894",       # покрывало — овчина мехом вверх
    "blanket_edge": "#8E6B47",  # срез овчины по краю — кожа
    "lining": "#6F6656",        # купол под подолом (изнанка): тёмный, как тень под подолом
    "hair_girl": "#B39064",     # волосы девушки (people.json — у каждой свои)
    "braid_dark": "#8E7048",    # переплёт косы — темнее волос
    "ribbon": "#A8402F",        # лента в косе
    "bracelet": "#4E8A86",      # стеклянные браслеты
    "border": "#9C4A3E",        # полоса по краю платка (цвет — у каждой свой)
}
PAL = dict(B.COL)
PAL.update(COL_W)
HEX2KEY = {}
for _k, _h in PAL.items():
    assert _h.upper() not in HEX2KEY, ("цвет занят", _k, HEX2KEY.get(_h.upper()))
    HEX2KEY[_h.upper()] = _k
# проверки по GLB узнают часть по цвету с допуском 0,02 (линейный и sRGB): цвета частей одной сетки не ближе 0,025
BODY_KEYS = ("shirt", "trim", "trim_hem", "trim_dark", "wear", "patch_linen", "lining", "poneva", "poneva_worn", "patch",
             "belt", "knife", "knife_wood", "wrap", "pants", "shoe", "skin", "nose", "bracelet")
HEAD_KEYS = ("povoi", "ubrus", "border", "hair_girl", "braid_dark", "ribbon", "venchik")   # бляшки — узор, проверки их не ищут


def check_palette(pal, used=None):
    """Цвета частей одной сетки различимы проверками (иначе тело примут за понёву или обувь за латку). used — ключи,
    что у человека есть (у замужней нет косы, у девушки нет понёвы)."""
    for grp in (BODY_KEYS, HEAD_KEYS):
        ks = [x for x in grp if x in pal and (used is None or x in used)]
        for i, _a in enumerate(ks):
            for _b in ks[i + 1:]:
                if pal[_a].upper() == pal[_b].upper():
                    continue                       # один цвет двух ключей одной части (вышивка ворота и подола)
                _la, _lb = B.lin(pal[_a]), B.lin(pal[_b])
                _sa = [int(pal[_a][j:j + 2], 16) / 255 for j in (1, 3, 5)]
                _sb = [int(pal[_b][j:j + 2], 16) / 255 for j in (1, 3, 5)]
                assert max(abs(x - y) for x, y in zip(_la, _lb)) > 0.025 or max(abs(x - y) for x, y in zip(_sa, _sb)) > 0.05, \
                    ("цвета частей почти равны", _a, _b)


check_palette(PAL, set(BODY_KEYS) | {"povoi", "ubrus", "border"})
check_palette(PAL, set(HEAD_KEYS) - {"povoi", "ubrus", "border"})
FACE = "face"            # ключ лица: цвет кожи, ткань 7


def fabric_alpha(key):
    return CLO.part_alpha(key)


class MeshT(B.MeshW):
    """MeshW с ключом цвета у каждой вершины и частями для развёртки. pal — свои цвета (человек из people.json),
    fab — ткань по ключу (функция ключ -> имя ткани; по умолчанию cloth.PART_FABRIC)."""

    def __init__(self, name, pal=None, fab=None):
        super().__init__(name)
        self.K = []
        self.parts = []
        self.pal = pal or PAL
        self.fab = fab
        self.who = {}
        self.hex2key = {}
        for k_, h_ in self.pal.items():
            self.hex2key.setdefault(h_.upper(), k_)

    def v(self, p, col, w, key=None):
        i = super().v(p, col, w)
        self.K.append(key or self.hex2key[col.upper()])
        return i

    def vk(self, p, key, w):
        return self.v(p, self.pal[key], w, key)

    def part(self, name, origin, axis, back=(0.0, 0.0, -1.0), kind="rings", axis2=None):
        """Начать часть: дальше идущие вершины — её. kind: rings (кольца вокруг оси), flat (плоская: u вдоль axis2,
        v вдоль axis), face (лицо: прямая проекция; origin — центр головы, axis — радиусы)."""
        self.parts.append(dict(name=name, i0=len(self.V), i1=None, origin=Vector(origin), axis=Vector(axis),
                               back=Vector(back), kind=kind, axis2=Vector(axis2) if axis2 is not None else None))

    def end(self):
        self.parts[-1]["i1"] = len(self.V)

    def extend(self, other):
        o = len(self.V)
        super().extend(other)
        self.K += list(other.K)
        for pt in other.parts:
            q = dict(pt)
            q["i0"], q["i1"] = pt["i0"] + o, pt["i1"] + o
            self.parts.append(q)

    def set_key(self, i, key):
        self.K[i] = key
        self.C[i] = B.lin(self.pal[key] if key != FACE else self.pal["skin"])

    def alpha(self, key):
        return CLO.alpha(self.fab(key)) if self.fab else fabric_alpha(key)


def mirrored_t(src, name=None):
    """Зеркало левой половины: x -> −x, кости Left <-> Right, обход граней обратный; части и ключи — тоже."""
    out = MeshT(name or src.name, src.pal, src.fab)
    out.V = [Vector((-p.x, p.y, p.z)) for p in src.V]
    out.C = list(src.C)
    out.K = list(src.K)
    out.W = [[(S.mirror_name(b), x) for b, x in w] for w in src.W]
    out.F = [tuple(reversed(f)) for f in src.F]
    for pt in src.parts:
        q = dict(pt)
        q["name"] = pt["name"].replace("_L", "_R")
        q["origin"] = Vector((-pt["origin"].x, pt["origin"].y, pt["origin"].z))
        q["axis"] = Vector((-pt["axis"].x, pt["axis"].y, pt["axis"].z)) if pt["kind"] != "face" else pt["axis"].copy()
        q["back"] = Vector((-pt["back"].x, pt["back"].y, pt["back"].z))
        if pt["axis2"] is not None:
            q["axis2"] = Vector((-pt["axis2"].x, pt["axis2"].y, pt["axis2"].z))
        out.parts.append(q)
    return out


def _polar_uv(p, o, ax, back):
    d = p - o
    h = d.dot(ax)
    q = d - ax * h
    side = ax.cross(back)
    a = math.atan2(q.dot(side), q.dot(back)) % TAU
    return a * q.length, h, TAU * q.length


def uv_of(mb):
    """-> (uv по вершинам, обхват по вершинам): развёртка частей по договору о ткани."""
    n = len(mb.V)
    uv, circ = [(0.0, 0.0)] * n, [0.0] * n
    fixed = getattr(mb, "uv_fixed", None)       # развёртка, посчитанная в позе (покрывало): (u, v) по вершинам
    for pt in mb.parts:
        if fixed is not None and pt["kind"] == "flat":
            for i in range(pt["i0"], pt["i1"]):
                uv[i] = fixed[i]
            continue
        ids = range(pt["i0"], pt["i1"])
        if pt["kind"] == "face":
            for i in ids:
                uv[i] = CLO.face_uv(mb.V[i], pt["origin"], pt["axis"])
            continue
        if pt["kind"] == "flat":
            for i in ids:
                d = mb.V[i] - pt["origin"]
                uv[i] = (d.dot(pt["axis2"]), d.dot(pt["axis"]))
            continue
        o, ax = pt["origin"], pt["axis"].normalized()
        back = (pt["back"] - ax * pt["back"].dot(ax)).normalized()
        rings = {}
        face = pt.get("face")
        for i in ids:
            if face is not None and mb.K[i] == FACE:          # лицо — прямая проекция спереди
                uv[i] = CLO.face_uv(mb.V[i], face[0], face[1])
                continue
            rings.setdefault(round((mb.V[i] - o).dot(ax), 5), []).append(i)
        for ring in rings.values():
            if len(ring) >= 3:
                got, c = CLO.ring_uv([tuple(mb.V[i]) for i in ring], tuple(o), tuple(ax), tuple(back))
                for i, (u, v) in zip(ring, got):
                    uv[i], circ[i] = (u, v), c
            else:
                for i in ring:
                    u, v, c = _polar_uv(mb.V[i], o, ax, back)
                    uv[i], circ[i] = (u, v), c
    return uv, circ


def make_object_t(mb, arm_ob, mat, probe_mix=False):
    """Сетка в Blender (оси glTF -> Blender), цвет RGBA с номером ткани в альфе — по углам граней (CORNER): у грани
    одна ткань (большинство её вершин), на стыке частей вершины расходятся при экспорте, граница ткани резкая;
    развёртка UVMap по частям, группы вершин по костям, модификатор арматуры. probe_mix — подсадка проверки
    «одна ткань на грань»: у каждой 37-й грани один угол другой ткани. -> объект"""
    import bpy
    me = bpy.data.meshes.new(mb.name)
    me.from_pydata([tuple(S.to_b(p)) for p in mb.V], [], [tuple(f) for f in mb.F])
    me.polygons.foreach_set("use_smooth", [True] * len(mb.F))
    attr = me.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    flat = []
    for fi, poly in enumerate(me.polygons):
        al = [mb.alpha(mb.K[i]) if hasattr(mb, "alpha") else fabric_alpha(mb.K[i]) for i in poly.vertices]
        a_face = max(set(al), key=lambda a: (al.count(a), -al.index(a)))
        for j, i in enumerate(poly.vertices):
            c = mb.C[i]
            a = a_face
            if probe_mix and fi % 37 == 0 and j == 0:
                a = (round(a_face * 7) + 1) % 8 / 7.0
            flat += [c[0], c[1], c[2], a]
    attr.data.foreach_set("color", flat)
    me.color_attributes.active_color = attr
    uv, circ = uv_of(mb)
    lay = me.uv_layers.new(name="UVMap")
    fl = []
    for poly in me.polygons:
        vs = list(poly.vertices)
        us = [uv[i][0] for i in vs]
        c = max(circ[i] for i in vs)
        if c > 0:
            us = CLO.seam_fix(us, c)
        for i, u in zip(vs, us):
            fl += [u, uv[i][1]]
    lay.data.foreach_set("uv", fl)
    me.uv_layers.active = lay
    me.update()
    me.materials.append(mat)
    ob = bpy.data.objects.new(mb.name, me)
    bpy.context.scene.collection.objects.link(ob)
    ob.parent = arm_ob
    groups = {}
    for b in S.NAMES:
        if any(bb == b for w in mb.W for bb, _ in w):
            groups[b] = ob.vertex_groups.new(name=b)
    for i, w in enumerate(mb.W):
        for b, x in w:
            groups[b].add([i], x, "REPLACE")
    md = ob.modifiers.new("arm", "ARMATURE")
    md.object = arm_ob
    return ob
