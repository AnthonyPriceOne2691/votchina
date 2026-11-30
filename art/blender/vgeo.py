"""Общая часть скриптов крыла моделей «Вотчины» (art/blender/*.py).

Здесь: палитра, сборщик сетки (чистый Python, без bpy.ops), бревно и доска,
запекание затенения в цвета вершин (свои лучи через BVH, без шума и случайности),
материал, экспорт GLB, проверки числами, превью-рендер.
Все скрипты запускаются так (из корня проекта):
  blender -b --python-exit-code 1 -P art/blender/<скрипт>.py -- <параметры>
Ничего из сети, ничего чужого: только Blender и стандартная библиотека Python.
"""
import json
import math
import os
import struct
import sys
import hashlib
from collections import Counter

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import woodtex as wt  # noqa: E402  раскладка листа фактуры: полосы брёвен и досок, круги торцов

TAU = 2.0 * math.pi

# ---------------------------------------------------------------- палитра
# Коды — из docs/визуальный стиль.md §4 с поправками разведки 08, приложение Б.
PAL = {
    "wood_light": "#C49A6C",   # дерево светлое
    "wood_dark": "#7A5234",    # дерево тёмное
    "end_grain": "#E2C39A",    # торец бревна (поправка Б: было #D9B07C)
    "grass": "#759A52",        # трава летом (поправка Б: было #7FA05A)
    "interior": "#2B1E14",     # тёмный проём (цвет текста интерфейса)
    "sky": "#BFD3E0",
}


def hexs(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def mixs(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def s2l(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def lin(c):
    return tuple(s2l(x) for x in c)


def l2s(c):
    """Линейное -> sRGB (одно число)."""
    return c * 12.92 if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def script_args():
    argv = sys.argv
    return argv[argv.index("--") + 1:] if "--" in argv else []


# ---------------------------------------------------------------- сборщик сетки
class MB:
    """Сетка из списков: вершины (цвет линейный), грани, флаг гладкости грани, развёртка UV по углам граней.
    UV у каждой грани свои (как loops в Blender): швы развёртки не трогают вершины, затенение и хэши формы."""

    def __init__(self, salt=0):
        self.V = []
        self.C = []
        self.F = []
        self.S = []
        self.UV = []
        self.P = []                       # номер куска стройки у каждой вершины (бревно, доска, колышек)
        self.cur = 0                      # кусок, к которому идут новые вершины
        self._q = (int(salt) * 2654435761 + 97) & 0xFFFFFFFF

    def v(self, p, col_srgb):
        self.V.append(Vector(p))
        self.C.append(lin(col_srgb))
        self.P.append(self.cur)
        return len(self.V) - 1

    def f(self, *idx, smooth=True, uv=None):
        self.F.append(tuple(idx))
        self.S.append(smooth)
        self.UV.append(tuple(uv) if uv is not None else ((0.0, 0.0),) * len(idx))

    def r(self):
        """Число 0..1 для сдвигов узора на листе фактуры: свой счётчик, общий rng брёвен не трогается."""
        self._q = (self._q * 1664525 + 1013904223) & 0xFFFFFFFF
        return self._q / 4294967296.0

    def tris(self):
        return sum(len(f) - 2 for f in self.F)


def add_log(mb, p0, p1, r, rng, segs=12, profile=((0.0, 0.84), (0.07, 1.0)), mids=(),
            taper=0.05, wobble=0.012, sag=0.0, lump=0.025,
            col_side=None, col_end=None, col_heart=None, col_ring=None,
            cap_rings=0, dome=0.015):
    """Скруглённый цилиндр от p0 до p1: торцы с фаской-скруглением, лёгкая кривизна
    оси, овальность и сбег. Торец — веер (или кольца с чередованием цвета)."""
    p0 = Vector(p0)
    p1 = Vector(p1)
    dv = p1 - p0
    L = dv.length
    a = dv / L
    ref = Vector((0, 0, 1)) if abs(a.z) < 0.9 else Vector((1, 0, 0))
    u = ref.cross(a).normalized()
    v = a.cross(u)
    ph = [rng.uniform(0, TAU) for _ in range(6)]
    lam_u = rng.uniform(1.4, 3.2)
    lam_v = rng.uniform(1.4, 3.2)
    wu = wobble * rng.uniform(0.4, 1.0)
    wv = wobble * rng.uniform(0.4, 1.0)
    pl = profile[-1][0]
    if L < 2 * pl + 0.05:
        ds = [(0.0, profile[0][1]), (L, profile[0][1])]
        nprof = 1
    else:
        ds = list(profile)
        ds += [(d, 1.0) for d in sorted(set(round(m, 4) for m in mids)) if pl + 0.1 < d < L - pl - 0.1]
        ds += [(L - d, f) for d, f in reversed(profile)]
        nprof = len(profile)
    rings, centers = [], []
    for i, (d, f) in enumerate(ds):
        t = d / L
        c = (p0 + a * d + u * (wu * math.sin(TAU * d / lam_u + ph[0]))
             + v * (wv * math.sin(TAU * d / lam_v + ph[1])) + Vector((0, 0, -sag * 4 * t * (1 - t))))
        rad = r * f * (1 + taper * (0.5 - t))
        j_end = min(i, len(ds) - 1 - i)
        if j_end < nprof:
            col = mixs(col_end, col_side, (j_end / (nprof - 1)) if nprof > 1 else 0.0)
        else:
            col = col_side
        ring = []
        for j in range(segs):
            th = TAU * j / segs
            lf = 1 + lump * (math.sin(2 * th + ph[2] + 1.7 * d) + 0.6 * math.sin(3 * th + ph[3] + 2.3 * d)) / 1.6
            pos = c + (u * math.cos(th) + v * math.sin(th)) * (rad * lf)
            ring.append(mb.v(pos, col))
        rings.append(ring)
        centers.append(c)
    # развёртка бока: U — вдоль оси (метры / T_LOG), V — по окружности (вся высота полосы брёвен)
    u0 = mb.r()                           # сдвиг узора вдоль оси: соседние брёвна не повторяют друг друга
    vq = [1.0 - wt.log_v(j / segs) for j in range(segs + 1)]
    for i in range(len(rings) - 1):
        A, B = rings[i], rings[i + 1]
        ua, ub = u0 + ds[i][0] / wt.T_LOG, u0 + ds[i + 1][0] / wt.T_LOG
        for j in range(segs):
            k = (j + 1) % segs
            mb.f(A[j], A[k], B[k], B[j], uv=((ua, vq[j]), (ua, vq[j + 1]), (ub, vq[j + 1]), (ub, vq[j])))

    def cap(ring, cen, sign):
        # sign=+1: верхний торец (нормаль +a), -1: нижний. Развёртка — круг торца на листе (свой, с поворотом).
        dk, rot = int(mb.r() * 4) % 4, mb.r() * TAU
        cr_, sr_ = math.cos(rot), math.sin(rot)
        dcx, dcy = wt.disc_center(dk)
        rref = r * ds[0][1] * 1.12

        def tuv(idx):
            out = []
            for i in idx:
                d = mb.V[i] - cen
                x, y = d.dot(u), d.dot(v)
                out.append((dcx + (x * cr_ - y * sr_) / rref * wt.R_DISC,
                            1.0 - (dcy + (x * sr_ + y * cr_) / rref * wt.R_DISC)))
            return out

        rim = [mb.V[i] for i in ring]
        fr = [0.72, 0.46, 0.22][:cap_rings]
        prev = ring
        for kk, fq in enumerate(fr):
            colr = col_ring if kk % 2 == 0 else mixs(col_end, col_ring, 0.35)
            cur = []
            for j in range(segs):
                pos = cen + (rim[j] - cen) * fq + a * sign * dome * (1 - fq * fq)
                cur.append(mb.v(pos, colr))
            for j in range(segs):
                k = (j + 1) % segs
                q = (prev[j], prev[k], cur[k], cur[j]) if sign > 0 else (prev[k], prev[j], cur[j], cur[k])
                mb.f(*q, uv=tuv(q))
            prev = cur
        cv = mb.v(cen + a * sign * dome, col_heart)
        for j in range(segs):
            k = (j + 1) % segs
            q = (cv, prev[j], prev[k]) if sign > 0 else (cv, prev[k], prev[j])
            mb.f(*q, uv=tuv(q))

    cap(rings[0], centers[0], -1)
    cap(rings[-1], centers[-1], +1)


def add_board(mb, center, ex, ey, ez, hx, hy, hz, c, col_top, col_side, nw=1):
    """Доска-подушка: полуразмеры hx,hy,hz по осям ex,ey,ez (ex×ey=ez), фаска c сверху (+ez).
    Верх и низ плоские, бока и фаска гладкие — край ловит свет. nw — полос поперёк ширины (по ex):
    у широкой доски (тёс) затенение в вершинах иначе есть только по углам и ложится полосой."""
    center = Vector(center)
    ex, ey, ez = Vector(ex), Vector(ey), Vector(ez)

    def P(sx, sy, sz):
        return center + ex * sx + ey * sy + ez * sz

    xs = [-1.0 + 2.0 * i / nw for i in range(nw + 1)]
    sg = [(x, -1) for x in xs] + [(x, 1) for x in reversed(xs)]      # при nw=1 — четыре угла, как было
    M = len(sg) - 1
    L1 = [mb.v(P(sx * hx, sy * hy, -hz), col_side) for sx, sy in sg]
    L2 = [mb.v(P(sx * hx, sy * hy, hz - c), col_side) for sx, sy in sg]
    L3 = [mb.v(P(sx * (hx - c), sy * (hy - c), hz), col_top) for sx, sy in sg]
    # развёртка: волокно (U) — вдоль самой длинной стороны доски, V — поперёк, на полосе досок листа
    hs, axes = (hx, hy, hz), (ex, ey, ez)
    gi = max(range(3), key=lambda i: (hs[i], -i))
    oth = [i for i in range(3) if i != gi]
    span = max(2 * max(hs[i] for i in oth), 0.6 + 2 * min(hs[i] for i in oth))
    u0, off = mb.r(), mb.r() * max(0.0, wt.W_BOARD - span)

    def face(*idx, smooth=True):
        Pp = [mb.V[i] for i in idx]
        nr = (Pp[1] - Pp[0]).cross(Pp[2] - Pp[0])
        fa = max(range(3), key=lambda i: (abs(nr.dot(axes[i])), -i))
        Lq = [((p - center).dot(ex), (p - center).dot(ey), (p - center).dot(ez)) for p in Pp]
        if fa == gi:                      # торец доски: волокно поперёк, слои видны полосами
            uv = [(u0 + q[oth[0]] / wt.T_BOARD, q[oth[1]] + hs[oth[1]]) for q in Lq]
        else:
            ca = 3 - gi - fa
            sh = 0.0 if hs[fa] <= hs[ca] else 0.6        # пласть — с начала полосы, кромка — дальше
            uv = [(u0 + q[gi] / wt.T_BOARD, q[ca] + hs[ca] + sh) for q in Lq]
        mb.f(*idx, smooth=smooth, uv=[(x, 1.0 - wt.board_v(min(wt.W_BOARD, y + off))) for x, y in uv])

    for j in range(nw):
        face(L1[M - j], L1[M - j - 1], L1[j + 1], L1[j], smooth=False)
    for i in range(M + 1):
        k = (i + 1) % (M + 1)
        face(L1[i], L1[k], L2[k], L2[i])
        face(L2[i], L2[k], L3[k], L3[i])
    for j in range(nw):
        face(L3[j], L3[j + 1], L3[M - j - 1], L3[M - j], smooth=False)


def add_ribbon(mb, top, bot, en, ht, col_face, col_edge):
    """Доска с фигурным краем (причелина): top и bot — точки верхнего и нижнего края (поровну),
    en — нормаль плоскости доски, ht — полутолщина. Лицо и изнанка — полосы четырёхугольников
    (плоские), нижняя кромка гладкая — волна ловит свет. Обход граней выправляется по знаку объёма."""
    en = Vector(en)
    f0 = len(mb.F)
    TF = [mb.v(Vector(p) + en * ht, col_edge) for p in top]
    BF = [mb.v(Vector(p) + en * ht, col_face) for p in bot]
    TB = [mb.v(Vector(p) - en * ht, col_edge) for p in top]
    BB = [mb.v(Vector(p) - en * ht, col_face) for p in bot]
    # развёртка: U — вдоль доски по верхнему краю, V — вниз от него (полоса досок листа)
    s = [0.0]
    for i in range(1, len(top)):
        s.append(s[-1] + (Vector(top[i]) - Vector(top[i - 1])).length)
    dd = [(Vector(b) - Vector(t)).length for t, b in zip(top, bot)]
    u0, off = mb.r(), 0.05 + 0.4 * mb.r()
    U = [u0 + x / wt.T_BOARD for x in s]
    du, t2 = 2 * ht / wt.T_BOARD, 2 * ht

    def V(m):
        return 1.0 - wt.board_v(min(wt.W_BOARD, off + m))

    for i in range(len(top) - 1):
        j = i + 1
        mb.f(TF[i], TF[j], BF[j], BF[i], smooth=False,
             uv=((U[i], V(0)), (U[j], V(0)), (U[j], V(dd[j])), (U[i], V(dd[i]))))
        mb.f(TB[j], TB[i], BB[i], BB[j], smooth=False,
             uv=((U[j], V(0)), (U[i], V(0)), (U[i], V(dd[i])), (U[j], V(dd[j]))))
        mb.f(BF[i], BF[j], BB[j], BB[i],
             uv=((U[i], V(dd[i])), (U[j], V(dd[j])), (U[j], V(dd[j] + t2)), (U[i], V(dd[i] + t2))))
        mb.f(TB[i], TB[j], TF[j], TF[i], smooth=False,
             uv=((U[i], V(-t2)), (U[j], V(-t2)), (U[j], V(0)), (U[i], V(0))))
    e = len(top) - 1
    mb.f(TF[0], BF[0], BB[0], TB[0], smooth=False,
         uv=((U[0], V(0)), (U[0], V(dd[0])), (U[0] + du, V(dd[0])), (U[0] + du, V(0))))
    mb.f(TB[e], BB[e], BF[e], TF[e], smooth=False,
         uv=((U[e] + du, V(0)), (U[e] + du, V(dd[e])), (U[e], V(dd[e])), (U[e], V(0))))
    vol = 0.0
    for f in mb.F[f0:]:
        p0 = mb.V[f[0]]
        for i in range(1, len(f) - 1):
            vol += p0.dot(mb.V[f[i]].cross(mb.V[f[i + 1]]))
    if vol < 0:
        for i in range(f0, len(mb.F)):
            mb.F[i] = tuple(reversed(mb.F[i]))
            mb.UV[i] = tuple(reversed(mb.UV[i]))


# ---------------------------------------------------------------- проверки сетки
def manifold_errors(mb):
    c = Counter()
    for f in mb.F:
        for i in range(len(f)):
            c[(f[i], f[(i + 1) % len(f)])] += 1
    return sum(1 for (x, y), n in c.items() if n != 1 or c.get((y, x), 0) != 1)


def signed_volume(mb):
    vol = 0.0
    for f in mb.F:
        p0 = mb.V[f[0]]
        for i in range(1, len(f) - 1):
            vol += p0.dot(mb.V[f[i]].cross(mb.V[f[i + 1]])) / 6.0
    return vol


def geom_hashes(groups):
    hp, hc = hashlib.sha256(), hashlib.sha256()
    for mb in groups:
        hp.update(struct.pack("<i", len(mb.V)))
        for p in mb.V:
            hp.update(struct.pack("<3i", *[int(round(x * 1e5)) for x in p]))
        for f in mb.F:
            hp.update(struct.pack("<%di" % (len(f) + 1), len(f), *f))
        for col in mb.C:
            hc.update(struct.pack("<3i", *[int(round(x * 1e4)) for x in col]))
    return hp.hexdigest(), hc.hexdigest()


# ---------------------------------------------------------------- затенение в вершины
def bake_ao(groups, samples=32, max_dist=1.1, bias=0.02, ground=True, ground_half=40.0, solo=None):
    """Свои лучи по BVH: на вершину samples направлений в полусфере (косинусный
    веер Фибоначчи, поворот веера — по месту вершины) — без случайности.
    Земля (плоскость z=0) участвует в затенении, но в модель не входит.
    solo[i] = True: группа i не затеняет остальных, а сама затеняется только землёй и собой
    (разметка стройки: рядом с готовой избой её нет)."""
    solo = list(solo) if solo else [False] * len(groups)
    V, FG, offs = [], [], []
    for mb in groups:
        offs.append(len(V))
        V += [tuple(p) for p in mb.V]
        FG.append([tuple(i + offs[-1] for i in f) for f in mb.F])
    gv = len(V)
    GF = []
    if ground:
        h = ground_half
        V += [(-h, -h, 0.0), (h, -h, 0.0), (h, h, 0.0), (-h, h, 0.0)]
        GF = [(gv, gv + 1, gv + 2, gv + 3)]
    F = [f for gi, fs in enumerate(FG) if not solo[gi] for f in fs] + GF
    bvh_main = BVHTree.FromPolygons(V, F)
    N = [Vector() for _ in V]
    for f in [f for fs in FG for f in fs] + GF:
        n = Vector()
        for i in range(len(f)):
            p, q = V[f[i]], V[f[(i + 1) % len(f)]]
            n.x += (p[1] - q[1]) * (p[2] + q[2])
            n.y += (p[2] - q[2]) * (p[0] + q[0])
            n.z += (p[0] - q[0]) * (p[1] + q[1])
        for i in f:
            N[i] += n
    dirs = []
    for i in range(samples):
        uu = (i + 0.5) / samples
        rr = math.sqrt(uu)
        th = i * 2.399963229728653
        dirs.append((rr * math.cos(th), rr * math.sin(th), math.sqrt(1 - uu)))
    res = []
    for gi, mb in enumerate(groups):
        bvh = BVHTree.FromPolygons(V, FG[gi] + GF) if solo[gi] else bvh_main
        out = []
        for li in range(len(mb.V)):
            vi = offs[gi] + li
            n = N[vi]
            n = n.normalized() if n.length > 1e-9 else Vector((0, 0, 1))
            t = n.cross(Vector((0, 0, 1)) if abs(n.z) < 0.9 else Vector((1, 0, 0))).normalized()
            b = n.cross(t)
            org = Vector(V[vi]) + n * bias
            q = V[vi]                         # поворот веера — от места вершины, а не от её номера:
            ang = ((int(round(q[0] * 1000)) * 73856093 ^ int(round(q[1] * 1000)) * 19349663 ^
                    int(round(q[2] * 1000)) * 83492791) % 100003) * (TAU / 100003)
            # новая деталь в другой сетке не сдвигает затенение остальных (раньше сдвигала нумерацию)
            ca, sa = math.cos(ang), math.sin(ang)
            occ = 0.0
            for x, y, z in dirs:
                xr, yr = x * ca - y * sa, x * sa + y * ca
                hit = bvh.ray_cast(org, t * xr + b * yr + n * z, max_dist)
                if hit[0] is not None:
                    occ += 1.0 - hit[3] / max_dist
            out.append(1.0 - occ / samples)
        res.append(out)
    return res


def apply_ao(mb, ao, floor=0.40, gamma=1.0, grad=0.10, zref=3.0):
    """Цвет вершины × затенение × лёгкий градиент по высоте (светлее кверху)."""
    for i, k in enumerate(ao):
        f = floor + (1 - floor) * (max(0.0, k) ** gamma)
        f *= 1.0 + grad * (min(1.0, max(0.0, mb.V[i].z / zref)) - 0.5)
        mb.C[i] = tuple(c * f for c in mb.C[i])


# ---------------------------------------------------------------- сцена, материал, объекты
def fresh_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    return bpy.context.scene


def make_material(name="mat_vcol", rough=0.85):
    m = bpy.data.materials.new(name)
    m.use_backface_culling = True        # сетки замкнуты: в glTF doubleSided = false
    try:
        m.use_nodes = True
    except Exception:
        pass
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    vc = nt.nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "Col"
    nt.links.new(vc.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = rough
    for key in ("Specular IOR Level", "Specular"):
        if key in bsdf.inputs:
            bsdf.inputs[key].default_value = 0.15
            break
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return m


def merge_mb(groups):
    """Склейка сеток в одну (вершины, цвета, грани, гладкость, развёртка, номера кусков)."""
    out = MB()
    for m in groups:
        off = len(out.V)
        out.V += m.V
        out.C += m.C
        out.P += m.P
        out.F += [tuple(i + off for i in f) for f in m.F]
        out.S += m.S
        out.UV += m.UV
    return out


def make_object(name, mb, mat, parent=None, uv=False, piece_uv=False, stakes=(), wind=None):
    """stakes — номера кусков-колышков (разметка стройки, не материал): у них во втором UV v = 1, у остальных 0.
    glTF переворачивает v, поэтому в Godot UV2.y = 1 у постоянных частей и 0 у колышков (шейдер их убирает).
    wind — веса ветра по вершинам (sway, flutter, phase[, spare]) для шейдеров tree_wind и grass_wind: третий и
    четвёртый UV («Wind» и «Wind2», в glTF TEXCOORD_2 и TEXCOORD_3), в Godot — CUSTOM0 = (sway, flutter, phase, spare).
    Первые два UV тогда есть всегда (пустые, если не заданы), чтобы ветер лёг на свои номера. v в Blender пишем как
    1 − значение: glTF переворачивает v, и в Godot приходит само значение."""
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(p) for p in mb.V], [], [tuple(f) for f in mb.F])
    me.polygons.foreach_set("use_smooth", mb.S)
    attr = me.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="POINT")
    flat = []
    for c in mb.C:
        flat += [c[0], c[1], c[2], 1.0]
    attr.data.foreach_set("color", flat)
    # В GLB уходит цвет в sRGB («ColGame»), а не линейный, как велит glTF: Godot хранит цвет вершин по 8 бит,
    # линейный цвет в тёмном ломается ступеньками (ошибка до 24 %, в sRGB — до 4 %). Шейдер игры раскодирует.
    # Превью Blender читают линейный «Col» по имени.
    game = me.color_attributes.new(name="ColGame", type="FLOAT_COLOR", domain="POINT")
    game.data.foreach_set("color", [l2s(x) if i % 4 != 3 else x for i, x in enumerate(flat)])
    me.color_attributes.active_color = game
    for attr_name, val in (("default_color_name", "ColGame"), ("render_color_index", 1)):   # экспорт берёт этот
        try:
            setattr(me.color_attributes, attr_name, val)
        except Exception:
            pass
    if uv or piece_uv:  # развёртка по углам граней: U — вдоль волокна, V — поперёк (касательные пойдут вдоль U)
        lay = me.uv_layers.new(name="UVMap")
        lay.data.foreach_set("uv", [x for fc in mb.UV for p in fc for x in p] if uv else [0.0] * (2 * sum(map(len, mb.F))))
    if piece_uv:  # второй UV: u — номер куска стройки (в glTF TEXCOORD_1, в Godot UV2), v — 1 у колышков
        lay2 = me.uv_layers.new(name="Piece")
        st = set(stakes)
        lay2.data.foreach_set("uv", [x for f in mb.F for i in f
                                     for x in (float(mb.P[i]), 1.0 if mb.P[i] in st else 0.0)])
        me.uv_layers.active = me.uv_layers["UVMap"]
        me.uv_layers["UVMap"].active_render = True
    if wind is not None:
        if len(wind) != len(mb.V):
            raise ValueError(f"{name}: весов ветра {len(wind)}, вершин {len(mb.V)}")
        n_loops = sum(map(len, mb.F))
        if not (uv or piece_uv):
            me.uv_layers.new(name="UVMap").data.foreach_set("uv", [0.0] * (2 * n_loops))
        if not piece_uv:
            me.uv_layers.new(name="Piece").data.foreach_set("uv", [0.0] * (2 * n_loops))
        w4 = [tuple(w) + (0.0,) * (4 - len(w)) for w in wind]
        me.uv_layers.new(name="Wind").data.foreach_set(
            "uv", [x for f in mb.F for i in f for x in (float(w4[i][0]), 1.0 - float(w4[i][1]))])
        me.uv_layers.new(name="Wind2").data.foreach_set(
            "uv", [x for f in mb.F for i in f for x in (float(w4[i][2]), 1.0 - float(w4[i][3]))])
        me.uv_layers.active = me.uv_layers["UVMap"]
        me.uv_layers["UVMap"].active_render = True
    me.update()
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    if parent is not None:
        ob.parent = parent
    return ob


def import_model(path, location=(0.0, 0.0, 0.0), rot_deg=0.0, base_mat=None, finished=True):
    """Импорт нашего GLB в сцену превью. Цвет вершин в файле — sRGB (для игры): раскодируем в линейный «Col»,
    как у сеток, собранных здесь. Второй UV (номера кусков стройки) называем «Piece». finished — готовая
    постройка: все куски, колышков нет (piece_material). Возвращает сетки."""
    import numpy as np
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    for r in [o for o in new if o.parent is None]:
        r.location = location
        r.rotation_mode = "XYZ"
        r.rotation_euler = (0.0, 0.0, math.radians(rot_deg))
    meshes = [o for o in new if o.type == "MESH"]
    for o in meshes:
        me = o.data
        if me.color_attributes:
            ca = me.color_attributes[0]
            buf = np.empty(len(ca.data) * 4, np.float32)
            ca.data.foreach_get("color", buf)
            c = buf.reshape(-1, 4)
            c[:, :3] = np.where(c[:, :3] <= 0.04045, c[:, :3] / 12.92, ((c[:, :3] + 0.055) / 1.055) ** 2.4)
            ca.data.foreach_set("color", c.ravel())
            ca.name = "Col"
            me.color_attributes.active_color = ca
        if len(me.uv_layers) > 1:
            me.uv_layers[1].name = "Piece"
        if base_mat is not None:
            me.materials.clear()
            me.materials.append(piece_material(base_mat, base_mat.name + "_done") if finished and len(me.uv_layers) > 1
                                else base_mat)
    return meshes


def make_root(name):
    ob = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def export_glb(path, objs, tex=False):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    names = {p.identifier for p in bpy.ops.export_scene.gltf.get_rna_type().properties}
    kw = dict(filepath=path, export_format="GLB", use_selection=True, export_yup=True,
              export_cameras=False, export_lights=False, export_normals=True,
              export_vertex_color="ACTIVE", export_all_vertex_colors=False,
              export_active_vertex_color_when_no_material=True,
              export_materials="EXPORT", export_animations=False, export_extras=False)
    if tex:     # развёртка и касательные (вдоль U — вдоль волокна; нужны анизотропии в Godot)
        kw.update(export_texcoords=True, export_tangents=True)
    bpy.ops.export_scene.gltf(**{k: v for k, v in kw.items() if k in names})


def glb_info(path):
    """Смотрим в готовый GLB: треугольники, цвета вершин, габариты (Y вверх), размер."""
    with open(path, "rb") as fh:
        data = fh.read()
    clen = struct.unpack("<I", data[12:16])[0]
    js = json.loads(data[20:20 + clen])
    acc = js["accessors"]
    tri, verts, color_ok, prims, uv_ok, tan_ok = 0, 0, True, 0, True, True
    for m in js.get("meshes", []):
        for p in m["primitives"]:
            prims += 1
            tri += acc[p["indices"]]["count"] // 3
            verts += acc[p["attributes"]["POSITION"]]["count"]
            color_ok &= "COLOR_0" in p["attributes"]
            uv_ok &= "TEXCOORD_0" in p["attributes"]
            tan_ok &= "TANGENT" in p["attributes"]
    return dict(bytes=len(data), triangles=tri, vertices=verts, primitives=prims,
                nodes=[n.get("name") for n in js.get("nodes", [])],
                vertex_colors_in_every_primitive=color_ok,
                uv_in_every_primitive=uv_ok, tangents_in_every_primitive=tan_ok,
                images=[im.get("uri", "embedded") for im in js.get("images", [])],
                materials=[m.get("name") for m in js.get("materials", [])])


# ---------------------------------------------------------------- фактура: материал и общий лист
def _load_image(path, non_color):
    im = bpy.data.images.load(os.path.abspath(path), check_existing=False)
    if non_color:
        im.colorspace_settings.name = "Non-Color"
    return im


def make_material_tex(name, col_path, nrm_path, rough=0.85):
    """Цвет вершин (палитра и запечённое затенение) × лист фактуры (множитель), нормали с листа по UVMap.
    Так же считает и glTF: baseColor = COLOR_0 × baseColorTexture."""
    m = bpy.data.materials.new(name)
    m.use_backface_culling = True
    try:
        m.use_nodes = True
    except Exception:
        pass
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    vc = nt.nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "Col"
    tc = nt.nodes.new("ShaderNodeTexImage")
    tc.image = _load_image(col_path, False)
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs[0].default_value = 1.0
    ca, cb = [s for s in mix.inputs if s.type == "RGBA"][:2]
    nt.links.new(vc.outputs["Color"], ca)
    nt.links.new(tc.outputs["Color"], cb)
    nt.links.new([s for s in mix.outputs if s.type == "RGBA"][0], bsdf.inputs["Base Color"])
    tn = nt.nodes.new("ShaderNodeTexImage")
    tn.image = _load_image(nrm_path, True)
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nm.space = "TANGENT"
    nm.uv_map = "UVMap"
    nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    bsdf.inputs["Roughness"].default_value = rough
    for key in ("Specular IOR Level", "Specular"):
        if key in bsdf.inputs:
            bsdf.inputs[key].default_value = 0.15
            break
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return m


def glb_textures(path, uris, nrm_scale=1.0, by_material=None):
    """Переписывает GLB: картинки — внешними файлами (uris: лист цвета и нормалей, пути от GLB), в материалах —
    baseColorTexture и normalTexture на них, байты картинок из GLB убираются. Так все постройки делят один лист:
    Godot грузит внешние картинки как ресурсы, одна текстура на всех. Порядок и байты — без случайности.
    by_material={имя материала: (лист цвета, лист нормалей)} — свои листы у материалов (предметы: дерево и ткань);
    материалы не из списка остаются без картинок (цвет вершин)."""
    with open(path, "rb") as fh:
        data = fh.read()
    jl = struct.unpack("<I", data[12:16])[0]
    js = json.loads(data[20:20 + jl])
    p = 20 + jl
    binb = data[p + 8:p + 8 + struct.unpack("<I", data[p:p + 4])[0]] if p + 8 <= len(data) else b""
    drop = {im["bufferView"] for im in js.get("images", []) if "bufferView" in im}
    remap, views, out = {}, [], bytearray()
    for i, bv in enumerate(js.get("bufferViews", [])):
        if i in drop:
            continue
        out += b"\0" * (-len(out) % 4)
        o = bv.get("byteOffset", 0)
        nb = dict(bv)
        nb["byteOffset"] = len(out)
        out += binb[o:o + bv["byteLength"]]
        remap[i] = len(views)
        views.append(nb)
    out += b"\0" * (-len(out) % 4)
    for a in js.get("accessors", []):
        if "bufferView" in a:
            a["bufferView"] = remap[a["bufferView"]]
    js["bufferViews"] = views
    js["buffers"] = [{"byteLength": len(out)}]
    if by_material:
        uris = [u for k in sorted(by_material) for u in by_material[k]]
    js["images"] = [{"name": os.path.splitext(os.path.basename(u))[0], "uri": u} for u in uris]
    js["samplers"] = [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}]
    js["textures"] = [{"sampler": 0, "source": i} for i in range(len(uris))]
    for m in js.get("materials", []):
        pbr = m.setdefault("pbrMetallicRoughness", {})
        pbr.pop("metallicRoughnessTexture", None)
        if by_material:                                  # свои листы: прежние ссылки снять (порядок ключей — как был)
            pbr.pop("baseColorTexture", None)
            m.pop("normalTexture", None)
        m.pop("occlusionTexture", None)
        m.pop("emissiveTexture", None)
        for ek in [k for k, ev in m.get("extensions", {}).items() if any("Texture" in x for x in ev)]:
            del m["extensions"][ek]
        if by_material:
            if m.get("name") not in by_material:
                continue
            k = sorted(by_material).index(m["name"])
            pbr["baseColorTexture"] = {"index": 2 * k}
            m["normalTexture"] = {"index": 2 * k + 1, "scale": nrm_scale}
        else:
            pbr["baseColorTexture"] = {"index": 0}
            m["normalTexture"] = {"index": 1, "scale": nrm_scale}
    jb = json.dumps(js, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    jb += b" " * (-len(jb) % 4)
    total = 12 + 8 + len(jb) + 8 + len(out)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<4sII", b"glTF", 2, total))
        fh.write(struct.pack("<I4s", len(jb), b"JSON") + jb)
        fh.write(struct.pack("<I4s", len(out), b"BIN\0") + bytes(out))
    return total


# ---------------------------------------------------------------- превью с камеры игры
def render_png(path, target=None, half_width=None, az=28.0, el=55.0, fov=30.0, res=(1200, 675),
               engine="eevee", samples=32, sun=2.3, ambient=0.6, ground_col=None,
               sun_dir=(-0.45, -0.5, 0.75), small=False, game=None):
    """Камера как в «визуальном стиле» §2: перспектива, угол 30° (здесь — по горизонтали), наклон 55° сверху.
    az — поворот вокруг цели от направления «спереди» (−Y) к +X.
    game=dict(target, dist, yaw[, pitch]) — камера ровно как в окне игры (game_camera): 30° по вертикали.
    small=True — превью для art/previews: перезаписать лёгким PNG (save_png_small), без метаданных."""
    def cam_set(sc_):
        if game is not None:
            game_camera(sc_, game["target"], game["dist"], game.get("yaw", -20.0), game.get("pitch"))
        else:
            _camera(sc_, target, half_width, az, el, fov)
    sc = bpy.context.scene
    ids = [e.identifier for e in sc.render.bl_rna.properties["engine"].enum_items]
    if engine == "eevee":
        sc.render.engine = next(i for i in ids if "EEVEE" in i)
        try:
            sc.eevee.taa_render_samples = samples
        except Exception:
            pass
    elif engine == "workbench":
        sc.render.engine = "BLENDER_WORKBENCH"
    else:
        sc.render.engine = "CYCLES"
        sc.cycles.samples = samples
        sc.cycles.device = "CPU"
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    sc.render.filepath = path
    sc.view_settings.view_transform = "Standard"
    try:
        sc.view_settings.look = "None"
    except Exception:
        pass
    if "ground" in bpy.data.objects:
        cam_set(sc)
        bpy.ops.render.render(write_still=True)
        if small:
            save_png_small(load_png(path), path)
        return
    # земля
    gc = lin(hexs(ground_col or PAL["grass"]))
    gm = bpy.data.materials.new("mat_ground")
    try:
        gm.use_nodes = True
    except Exception:
        pass
    b = gm.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (gc[0], gc[1], gc[2], 1)
    b.inputs["Roughness"].default_value = 1.0
    h = 120.0
    me = bpy.data.meshes.new("ground")
    me.from_pydata([(-h, -h, 0), (h, -h, 0), (h, h, 0), (-h, h, 0)], [], [(0, 1, 2, 3)])
    me.materials.append(gm)
    go = bpy.data.objects.new("ground", me)
    sc.collection.objects.link(go)
    # небо и солнце
    w = bpy.data.worlds.new("w")
    try:
        w.use_nodes = True
    except Exception:
        pass
    sk = lin(hexs(PAL["sky"]))
    w.node_tree.nodes["Background"].inputs[0].default_value = (sk[0], sk[1], sk[2], 1)
    w.node_tree.nodes["Background"].inputs[1].default_value = ambient
    sc.world = w
    ld = bpy.data.lights.new("sun", "SUN")
    ld.energy = sun
    ld.angle = math.radians(4.0)
    ld.color = (1.0, 0.93, 0.82)
    lo = bpy.data.objects.new("sun", ld)
    sc.collection.objects.link(lo)
    lo.rotation_euler = Vector(sun_dir).normalized().to_track_quat("Z", "Y").to_euler()
    cam_set(sc)
    bpy.ops.render.render(write_still=True)
    if small:
        save_png_small(load_png(path), path)


def piece_material(base, name="mat_pieces", open_pieces=1e6, stakes_on=0.0):
    """Копия материала, которая открывает куски стройки, как шейдер в игре: видно куски с номером
    (UV «Piece».u) меньше порога «thr»; колышки (UV «Piece».v = 1, метка из make_object) — пока «stakes_on» = 1.
    Узлы «thr» и «stakes_on» меняются от кадра к кадру."""
    m = base.copy()
    m.name = name
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    uvn = nt.nodes.new("ShaderNodeUVMap")
    uvn.uv_map = "Piece"
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(uvn.outputs["UV"], sep.inputs[0])

    def val(nm, v):
        n = nt.nodes.new("ShaderNodeValue")
        n.name = nm
        n.outputs[0].default_value = v
        return n.outputs[0]

    def op(kind, a, b):
        n = nt.nodes.new("ShaderNodeMath")
        n.operation = kind
        nt.links.new(a, n.inputs[0])
        if isinstance(b, float):
            n.inputs[1].default_value = b
        else:
            nt.links.new(b, n.inputs[1])
        return n.outputs[0]

    shown = op("LESS_THAN", sep.outputs[0], val("thr", open_pieces))
    keep = op("MAXIMUM", op("LESS_THAN", sep.outputs[1], 0.5), val("stakes_on", stakes_on))
    nt.links.new(op("MULTIPLY", shown, keep), bsdf.inputs["Alpha"])
    for attr, v in (("surface_render_method", "DITHERED"), ("blend_method", "CLIP")):
        try:
            setattr(m, attr, v)
        except Exception:
            pass
    return m


def snow_material(base, name, lo=0.5, hi=0.8, snow="#EEF3F7", rough=0.8):
    """Копия материала со снегом сверху: базовый цвет уходит в снег там, где поверхность смотрит вверх
    (нормаль по z от lo до hi): скаты кровли, верх венцов и кольев, ярусы ели."""
    m = base.copy()
    m.name = name
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    sock = bsdf.inputs["Base Color"]
    src = sock.links[0].from_socket if sock.is_linked else None
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Normal"], sep.inputs[0])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.interpolation_type = "SMOOTHSTEP"
    mr.clamp = True
    nt.links.new(sep.outputs[2], mr.inputs["Value"])
    mr.inputs["From Min"].default_value = lo
    mr.inputs["From Max"].default_value = hi
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MIX"
    a, b = [x for x in mix.inputs if x.type == "RGBA"][:2]
    if src is not None:
        nt.links.new(src, a)
    else:
        a.default_value = sock.default_value
    sc = lin(hexs(snow))
    b.default_value = (sc[0], sc[1], sc[2], 1.0)
    nt.links.new(mr.outputs["Result"], mix.inputs[0])
    nt.links.new([x for x in mix.outputs if x.type == "RGBA"][0], sock)
    bsdf.inputs["Roughness"].default_value = rough
    return m


def clip_material(base, z_cut, name="mat_clip"):
    """Копия материала, где видно только то, что ниже z_cut (мировые метры): так игра откроет стадию
    стройки снизу вверх (в Godot — шейдер). Изнанка видна — срез не пустой."""
    m = base.copy()
    m.name = name
    m.use_backface_culling = False
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Position"], sep.inputs[0])
    lt = nt.nodes.new("ShaderNodeMath")
    lt.operation = "LESS_THAN"
    nt.links.new(sep.outputs[2], lt.inputs[0])
    lt.inputs[1].default_value = z_cut
    nt.links.new(lt.outputs[0], bsdf.inputs["Alpha"])
    for attr, val in (("surface_render_method", "DITHERED"), ("blend_method", "CLIP")):
        try:
            setattr(m, attr, val)
        except Exception:
            pass
    return m


def plot_object(half, name="plot", r=0.8, edge=0.45):
    """Площадка стройки для превью: голая выровненная земля — скруглённый квадрат, край мягко
    уходит в траву (в игре это рисует карта натоптанности земли, а не модель)."""
    earth, grass = hexs("#9C7C58"), hexs(PAL["grass"])
    mb = MB()

    def ring(hh, rr, col, z):
        pts = []
        for q in range(4):
            cx, cy = (1 if q in (0, 3) else -1) * (hh - rr), (1 if q in (0, 1) else -1) * (hh - rr)
            a0 = q * math.pi / 2
            for k in range(7):
                a = a0 + (math.pi / 2) * k / 6
                pts.append(mb.v((cx + rr * math.cos(a), cy + rr * math.sin(a), z), col))
        return pts

    inner = ring(half, r, mixs(earth, hexs(PAL["wood_dark"]), 0.12), 0.004)
    outer = ring(half + edge, r + edge, mixs(earth, grass, 0.85), 0.002)
    c = mb.v((0.0, 0.0, 0.004), mixs(earth, hexs(PAL["wood_dark"]), 0.18))
    n = len(inner)
    for i in range(n):
        j = (i + 1) % n
        mb.f(c, inner[i], inner[j], smooth=False)
        mb.f(inner[i], outer[i], outer[j], inner[j], smooth=False)
    m = make_material("mat_plot", rough=1.0)
    return make_object(name, mb, m)


def game_pitch(dist):
    """Наклон камеры игры по расстоянию (визуальный стиль §2, CameraRig клиента): 42° на 14 м, 55° на 70 м,
    70° на 420 м, между точками — по логарифму расстояния. Снимок клиента на 28 м — 47,7°, здесь 47,6°."""
    pts = [(14.0, 42.0), (70.0, 55.0), (420.0, 70.0)]
    d = min(max(dist, pts[0][0]), pts[-1][0])
    for (d0, p0), (d1, p1) in zip(pts, pts[1:]):
        if d <= d1:
            return p0 + (p1 - p0) * math.log(d / d0) / math.log(d1 / d0)
    return pts[-1][1]


def game_camera(sc, target, dist, yaw=-20.0, pitch=None, fov_v=30.0):
    """Камера как в окне игры: перспектива, 30° по вертикали (Godot Camera3D.Fov, KEEP_HEIGHT; у _camera — 30° по
    горизонтали, кадр уже), наклон по расстоянию (game_pitch). yaw — «поворот» снимка клиента: −20° — камера с
    юго-юго-запада (по умолчанию в игре); камера смотрит на target с расстояния dist."""
    if "cam" in bpy.data.objects:
        bpy.data.objects.remove(bpy.data.objects["cam"])
    cd = bpy.data.cameras.new("cam")
    cd.sensor_fit = "VERTICAL"
    cd.angle_y = math.radians(fov_v)
    cd.clip_start, cd.clip_end = 0.3, 1000.0
    co = bpy.data.objects.new("cam", cd)
    sc.collection.objects.link(co)
    el = math.radians(game_pitch(dist) if pitch is None else pitch)
    yr = math.radians(yaw)
    tgt = Vector(target)
    co.location = tgt + Vector((math.sin(yr) * math.cos(el), -math.cos(yr) * math.cos(el), math.sin(el))) * dist
    co.rotation_euler = (tgt - co.location).to_track_quat("-Z", "Y").to_euler()
    sc.camera = co
    return co


def frame_ground_corners(sc, z=0.0):
    """Где углы кадра камеры сцены касаются земли z (метры): 4 точки (x, y) или None, если луч уходит в небо."""
    co = sc.camera
    bpy.context.view_layer.update()
    fr = co.data.view_frame(scene=sc)
    out = []
    for p in fr:
        w = co.matrix_world @ p
        o = co.matrix_world.translation
        d = w - o
        if d.z >= -1e-6:
            out.append(None)
            continue
        t = (z - o.z) / d.z
        q = o + d * t
        out.append((round(q.x, 2), round(q.y, 2)))
    return out


def _camera(sc, target, half_width, az, el, fov):
    if "cam" in bpy.data.objects:
        bpy.data.objects.remove(bpy.data.objects["cam"])
    cd = bpy.data.cameras.new("cam")
    cd.sensor_fit = "HORIZONTAL"
    cd.angle = math.radians(fov)
    cd.clip_end = 1000.0
    co = bpy.data.objects.new("cam", cd)
    sc.collection.objects.link(co)
    D = half_width / math.tan(math.radians(fov) / 2)
    azr, elr = math.radians(az), math.radians(el)
    tgt = Vector(target)
    co.location = tgt + Vector((math.sin(azr) * math.cos(elr), -math.cos(azr) * math.cos(elr), math.sin(elr))) * D
    co.rotation_euler = (tgt - co.location).to_track_quat("-Z", "Y").to_euler()
    sc.camera = co


# ---------------------------------------------------------------- лента кадров
# Цифры 3×5 для номеров кадров: своя сетка, без шрифтов.
_DIGITS = {"0": ("111", "101", "101", "101", "111"), "1": ("010", "110", "010", "010", "111"), "2": ("111", "001", "111", "100", "111"),
           "3": ("111", "001", "111", "001", "111"), "4": ("101", "101", "111", "001", "001"),
           "5": ("111", "100", "111", "001", "111"), "6": ("111", "100", "111", "101", "111"),
           "7": ("111", "001", "010", "010", "010"), "8": ("111", "101", "111", "101", "111"),
           "9": ("111", "101", "111", "001", "111")}


def compose_png(paths, cols, out_path, gap=8, bg="#EDE6D8", labels=True, full=False):
    """Склеивает кадры одного размера в сетку (cols в ряд), в левом верхнем углу кадра — его номер.
    full=True — без палитры, полный цвет (save_png_full): для листов, где одна палитра на разные настроения
    (утро, день, вечер, зима) даёт ступеньки."""
    import numpy as np
    frames = []
    for p in paths:
        im = bpy.data.images.load(p)
        npx = len(im.pixels)
        w, h = im.size
        a = np.empty(npx, dtype=np.float32)
        im.pixels.foreach_get(a)
        frames.append(np.flipud(a.reshape(h, w, 4)))      # строки сверху вниз
        bpy.data.images.remove(im)
    h, w = frames[0].shape[:2]
    rows = (len(frames) + cols - 1) // cols
    W, H = cols * w + (cols + 1) * gap, rows * h + (rows + 1) * gap
    big = np.empty((H, W, 4), dtype=np.float32)
    big[:, :, :3] = hexs(bg)
    big[:, :, 3] = 1.0
    ink = hexs(PAL["interior"])
    for i, fr in enumerate(frames):
        r, c = divmod(i, cols)
        y0, x0 = gap + r * (h + gap), gap + c * (w + gap)
        big[y0:y0 + h, x0:x0 + w] = fr
        if labels:
            draw_label(big, str(i + 1), x0, y0, max(3, h // 64), hexs(bg), ink)
    if full:
        return save_png_full(np.flipud(big[:, :, :3]), out_path)
    return save_png_small(np.flipud(big[:, :, :3]), out_path)


def save_png_full(arr_rgb01, path):
    """PNG в полном цвете (8 бит на канал) своей записью: фильтр Paeth на каждой строке, zlib 9, без даты и прочих
    метаданных — одинаковые пиксели дают одинаковые байты. arr — (h, w, 3) в 0..1 (sRGB), строки снизу вверх."""
    import numpy as np
    import zlib
    x = np.clip(np.rint(np.flipud(arr_rgb01[..., :3]) * 255.0), 0, 255).astype(np.int16)
    h, w = x.shape[:2]
    a = np.zeros_like(x)
    a[:, 1:] = x[:, :-1]                  # слева
    b = np.zeros_like(x)
    b[1:] = x[:-1]                        # сверху
    c = np.zeros_like(x)
    c[1:, 1:] = x[:-1, :-1]               # сверху слева
    p = a + b - c
    pa, pb, pc = np.abs(p - a), np.abs(p - b), np.abs(p - c)
    pred = np.where((pa <= pb) & (pa <= pc), a, np.where(pb <= pc, b, c))
    f = ((x - pred) % 256).astype(np.uint8).reshape(h, w * 3)
    raw = np.concatenate([np.full((h, 1), 4, np.uint8), f], axis=1).tobytes()

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(data)
    return dict(bytes=len(data), colors="полный цвет", rmse_8bit=0.0)


def draw_label(img, text, x0, y0, sc, bg, ink):
    """Номер кадра цифрами 3×5 на плашке в левом верхнем углу (img — строки сверху вниз)."""
    n = len(text)
    px, py = x0 + 2 * sc, y0 + 2 * sc
    img[py - sc:py + 6 * sc, px - sc:px + (4 * n) * sc, :3] = bg
    for d, ch0 in enumerate(text):
        for gy, row in enumerate(_DIGITS.get(ch0, ())):
            for gx, ch in enumerate(row):
                if ch == "1":
                    xx = px + (4 * d + gx) * sc
                    img[py + gy * sc:py + (gy + 1) * sc, xx:xx + sc, :3] = ink


def load_png(path):
    """PNG в массив (h, w, 3), 0..1 как в файле (sRGB), строки снизу вверх — как пиксели Blender."""
    import numpy as np
    im = bpy.data.images.load(path, check_existing=False)
    w, h = im.size
    a = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(a)
    bpy.data.images.remove(im)
    return a.reshape(h, w, 4)[..., :3]


def quantize(rgb8, n=256, iters=10, sample=60000, seed=0):
    """Палитра n цветов: k-средних по выборке пикселей (зерно постоянное — тот же файл)."""
    import numpy as np
    px = rgb8.reshape(-1, 3).astype(np.float32)
    rng = np.random.default_rng(seed)
    sub = px[rng.choice(len(px), size=min(len(px), sample), replace=False)]
    cen = sub[rng.choice(len(sub), size=min(n, len(sub)), replace=False)].copy()
    for _ in range(iters):
        lab = np.concatenate([((sub[s:s + 20000, None, :] - cen[None]) ** 2).sum(-1).argmin(1)
                              for s in range(0, len(sub), 20000)])
        for k in range(len(cen)):
            m = lab == k
            if m.any():
                cen[k] = sub[m].mean(0)
    # ближайший цвет палитры ищем для разных цветов картинки, а не для каждого пикселя: то же, но быстрее
    p8 = rgb8.reshape(-1, 3).astype(np.int32)
    uk, inv = np.unique((p8[:, 0] << 16) | (p8[:, 1] << 8) | p8[:, 2], return_inverse=True)
    uc = np.stack([(uk >> 16) & 255, (uk >> 8) & 255, uk & 255], -1).astype(np.float32)
    uidx = np.concatenate([((uc[s:s + 20000, None, :] - cen[None]) ** 2).sum(-1).argmin(1)
                           for s in range(0, len(uc), 20000)]).astype(np.uint8)
    return uidx[inv.reshape(-1)].reshape(rgb8.shape[:2]), np.clip(np.rint(cen), 0, 255).astype(np.uint8)


def save_png_small(arr_rgb01, path, colors=256):
    """Превью лёгким PNG: палитра 256 цветов и своя запись файла (zlib 9, без даты и прочих метаданных) —
    в 3 раза легче, на глаз без потерь; одинаковые пиксели дают одинаковые байты.
    arr — (h, w, 3) в 0..1 (как в файле, sRGB), строки снизу вверх (как пиксели Blender)."""
    import numpy as np
    import zlib
    rgb8 = np.clip(np.rint(np.flipud(arr_rgb01[..., :3]) * 255.0), 0, 255).astype(np.uint8)
    idx, pal = quantize(rgb8, colors)
    h, w = idx.shape
    raw = b"".join(b"\x00" + idx[y].tobytes() for y in range(h))

    def chunk(t, data):
        return struct.pack(">I", len(data)) + t + data + struct.pack(">I", zlib.crc32(t + data) & 0xFFFFFFFF)

    with open(path, "wb") as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 3, 0, 0, 0))
                 + chunk(b"PLTE", pal.tobytes()) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
    rmse = float(np.sqrt(((pal[idx].astype(np.float32) - rgb8.astype(np.float32)) ** 2).mean()))
    return dict(bytes=os.path.getsize(path), colors=colors, rmse_8bit=round(rmse, 2))


def thumb(arr, nx=16, ny=12):
    """Средние цвета клеток ny×nx (0..1, 3 знака) — сверка снимков с допуском между прогонами."""
    h, w = arr.shape[:2]
    out = []
    for j in range(ny):
        for i in range(nx):
            c = arr[j * h // ny:(j + 1) * h // ny, i * w // nx:(i + 1) * w // nx].reshape(-1, 3).mean(0)
            out.append([round(float(x), 3) for x in c])
    return out
