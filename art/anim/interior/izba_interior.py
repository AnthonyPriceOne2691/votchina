"""Убранство избы изнутри — для лупы (механика ядра §6.8; заявка 2026-11-30 «лупа и убранство»).

Пол, каменка на столбовом опечке, лавки, полати (условность игры) с постелями, стол, светец с лучиной, кадки и горшки,
полица, прялка, копоть на верхних венцах. Места людей — пустые узлы по договору art/anim/anchors.py,
точки огня — light_stove_mouth и light_luchina. Изба — GLB техарта (art/out/bld_izba_s1.glb): грани брёвен,
проём двери и порог берутся из её сетки, размеры не придумываются. Копоть — оболочка по брёвнам этой избы,
поэтому убранство собирается под зерно избы: int_izba_s1 — для bld_izba_s1.

Запуск из корня проекта, одной командой:
  blender -b --python-exit-code 1 -P art/anim/interior/izba_interior.py -- --izba art/out/bld_izba_s1.glb
Пишет: art/anim/out/interior/int_izba_s1.glb и int_izba_s1.json (треугольники, точки, проверки, хэш).
В GLB две сетки и один материал (вызовы отрисовки множатся на проходы теней огней): int_izba_s1_mesh — убранство,
int_izba_s1_soot — копоть; часть — номер во втором UV (TEXCOORD_1.u, в Godot UV2.x), таблица — в JSON (nodes).
Пустые узлы: места людей по anchors.py и точки огня. Верх убранства ниже среза лупы 2,15 м.
превью art/anim/previews/interior_day.png, interior_close.png, interior_night.png (--no-render — без них).
Проверки идут по готовому GLB; любая «мимо» или подсадка, которая не сработала, — код выхода 1.
Оси: в Blender Z вверх, перед избы −Y; в glTF и Godot Y вверх, перед +Z. Начало — центр основания избы,
как у bld_izba_s1: убранство ложится в избу без сдвига.

Развилки (что взял и почему) — в JSON, поле decisions; история с пометками — поле history.
"""
import argparse
import hashlib
import json
import math
import os
import random
import sys
import time

sys.dont_write_bytecode = True       # не писать __pycache__ в чужие папки
HERE = os.path.dirname(os.path.abspath(__file__))      # art/anim/interior
ANIM = os.path.dirname(HERE)                           # art/anim
ART = os.path.dirname(ANIM)                            # art
ROOT = os.path.dirname(ART)                            # корень проекта
sys.path.insert(0, os.path.join(ART, "blender"))
sys.path.insert(0, ANIM)
import vgeo as g  # noqa: E402
import woodtex as wt  # noqa: E402
import anchors as AN  # noqa: E402
import glbread as GR  # noqa: E402
import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402

TAU = g.TAU
GAP = 0.015              # зазор убранства до бревна при расстановке
MIN_GAP = 0.010          # проверка: не меньше 1 см
SOOT_OFF = 0.005         # оболочка копоти над гранью бревна
SOOT_FROM = 1.45         # копоть — с бревна, середина которого выше этой высоты над полом
DOOR_DEPTH = 0.90        # проход за дверью, который держим пустым
PARTS = ("int_floor", "int_stove", "int_benches", "int_polati", "int_table", "int_light", "int_vessels",
         "int_shelf", "int_distaff", "int_storage", "int_cradle", "int_hanging", "int_tools", "int_skins")
SIDES = {"F": "front", "B": "back", "L": "left", "R": "right"}
HIDE_CUT = ("roof_left", "roof_right", "ridge", "slegi", "barge", "smoke", "mark", "door", "window")
STONES = ("#6E6A64", "#7C756C", "#5F5B56", "#8A7F72", "#6A635A", "#77706A", "#837666")   # валуны: серые, бурые
CLAY, SOOT, SOOT_DEEP = "#A88560", "#2A211B", "#120E0B"
POT, POT2, POT_IN, KASHA = "#5E554C", "#7A6A5A", "#3B342E", "#CDB98E"
WATER, FLAX, IRON, LUCH, BREAD = "#34403F", "#CDBE9C", "#6E7378", "#D9B98A", "#A06A3A"
FIRE, LUCHINA_LIGHT = "#FF9A4A", "#FFC870"
CUT_Z = 2.15             # проба лупы срезает всё выше этой высоты от основания избы
BIRCH, FLEECE, SHIRT, SVITA, ONION = "#C9A877", "#D8C8A8", "#E8E0CE", "#7A6248", "#B8833F"
BERRY, GRAIN, SLATE, ROPE = "#8C3B30", "#D9C089", "#9C7A7A", "#8C7A5E"
HERBS = ("#7E7B4F", "#8A8B5A", "#6F7046", "#857650")


def is_wall(st):
    return st == "base" or st == "gable" or st.startswith("course")


def rel(p):
    return os.path.relpath(os.path.abspath(p), ROOT)


def smooth(e0, e1, x):
    t = min(1.0, max(0.0, (x - e0) / (e1 - e0)))
    return t * t * (3 - 2 * t)


def godot(v):
    """Точка Blender (x, y, z) -> оси glTF и Godot (x, вверх, вперёд)."""
    return [round(float(v[0]), 4), round(float(v[2]), 4), round(float(-v[1]), 4)]


def sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


# ================================================================ изба техарта: сетка из готового GLB
class Izba:
    def __init__(self, glb_path, stages_path, json_path):
        G = GR.GLB(glb_path)
        self.sha = sha(glb_path)
        W = GR.world_mats(G)
        idx = next(i for i, n in enumerate(G.js["nodes"]) if "mesh" in n)
        d = GR.mesh_data(G, idx)
        pr = G.js["meshes"][G.js["nodes"][idx]["mesh"]]["primitives"][0]
        M = W[idx]
        P = d["P"] @ M[:3, :3].T + M[:3, 3]
        N = d["N"] @ M[:3, :3].T
        self.V = np.stack([P[:, 0], -P[:, 2], P[:, 1]], 1)            # glTF -> Blender
        Nb = np.stack([N[:, 0], -N[:, 2], N[:, 1]], 1)
        self.N = Nb / np.maximum(np.linalg.norm(Nb, axis=1, keepdims=True), 1e-9)
        self.T = d["tri"]
        self.C = d["C"]                                               # sRGB, как в файле (ColGame)
        self.UV = G.acc(pr["attributes"]["TEXCOORD_0"])
        self.piece = np.rint(G.acc(pr["attributes"]["TEXCOORD_1"])[:, 0]).astype(int)
        with open(stages_path) as fh:
            st = json.load(fh)
        with open(json_path) as fh:
            self.info = json.load(fh)
        self.stage = {p["n"]: p["stage"] for p in st["pieces"]}
        self.door_json = st["door"]
        self._sbvh = {}
        self.side, self.pz = {}, {}
        for pid in sorted(set(int(x) for x in self.piece)):
            if not is_wall(self.stage.get(pid, "?")):
                continue
            m = self.V[self.piece == pid]
            mx, my = float(m[:, 0].mean()), float(m[:, 1].mean())
            self.side[pid] = ("R" if mx > 0 else "L") if abs(mx) > abs(my) else ("B" if my > 0 else "F")
            self.pz[pid] = float(m[:, 2].min() + m[:, 2].max()) / 2
        self.sideV = {s: self.V[np.isin(self.piece, [p for p, ss in self.side.items() if ss == s])] for s in "RLBF"}
        self.axis = float(np.mean(np.abs(self.sideV["R"][:, 0])))      # ось бревна боковой стены, ≈ a
        self.wall_top = float(max(self.sideV["R"][:, 2].max(), self.sideV["L"][:, 2].max()))   # верх стен под стрехой
        # проём двери — по брёвнам передней стены: щель вокруг середины двери, низ притолоки, верх порога
        F = self.sideV["F"]
        dx = float(self.door_json["center"][0])
        band = F[(F[:, 2] > 0.6) & (F[:, 2] < 1.8) & (np.abs(F[:, 0] - dx) < 1.2)]
        self.door_l = float(band[band[:, 0] < dx][:, 0].max())
        self.door_r = float(band[band[:, 0] > dx][:, 0].min())
        # порог и притолока — длинные брёвна, вершин в пролёте у них нет: берём лучами по сетке передней стены
        fidx = [i for i in range(len(self.T)) if self.side.get(int(self.piece[self.T[i][0]])) == "F"]
        fbv = BVHTree.FromPolygons([tuple(map(float, p)) for p in self.V], [tuple(int(x) for x in self.T[i]) for i in fidx])
        yy = -self.axis                 # по оси бревна: дверных плах в этой сетке нет
        xs_ = [self.door_l + (self.door_r - self.door_l) * k / 4 for k in (0.5, 1, 2, 3, 3.5)]
        self.sill = max(fbv.ray_cast(Vector((x, yy, 1.0)), Vector((0, 0, -1)), 2.0)[0].z for x in xs_)
        self.door_top = min(fbv.ray_cast(Vector((x, yy, 1.0)), Vector((0, 0, 1)), 2.0)[0].z for x in xs_)
        self.mean = wt.MEAN
        # волоковые окна: щель — по тёмной доске внутри стены (заслонка снаружи, её не берём)
        self.windows = []
        for pid in sorted(set(int(x) for x in self.piece)):
            if not self.stage.get(pid, "").startswith("window"):
                continue
            m = self.V[self.piece == pid]
            mx, my = float(m[:, 0].mean()), float(m[:, 1].mean())
            side = ("R" if mx > 0 else "L") if abs(mx) > abs(my) else ("B" if my > 0 else "F")
            k = 0 if side in "RL" else 1
            inner = m[np.abs(m[:, k]) < self.axis]
            if len(inner):
                self.windows.append(dict(side=side, piece=pid, along=[float(inner[:, 1 - k].min()), float(inner[:, 1 - k].max())],
                                         z=[float(inner[:, 2].min()), float(inner[:, 2].max())]))

    def face(self, s, z0, z1, step=0.05, zstep=0.01, pad=0.03):
        """Самая выступающая в избу точка стены s по всей её длине и по высоте предмета z0..z1 (с запасом pad): лучи по
        сетке (вдоль 5 см, по высоте 1 см) из середины избы к стене — по самой сетке брёвен, грани между рядами вершин
        тоже. Зазор предмета держится по построению при любом зерне избы: провис, разброс толщины, сдвиг венца."""
        bv = self._side(s)
        lim = self.axis - 0.20
        z0, z1 = z0 - pad, z1 + pad
        nt, nz = int(math.ceil(2 * lim / step)) + 1, max(2, int(math.ceil((z1 - z0) / zstep)) + 1)
        d = {"R": Vector((1, 0, 0)), "L": Vector((-1, 0, 0)), "B": Vector((0, 1, 0)), "F": Vector((0, -1, 0))}[s]
        hits = []
        for i in range(nt):
            t = -lim + 2 * lim * i / (nt - 1)
            for k in range(nz):
                z = z0 + (z1 - z0) * k / (nz - 1)
                h = bv.ray_cast(Vector((0.0, t, z)) if s in "RL" else Vector((t, 0.0, z)), d, 4.0)
                if h[0] is not None:
                    hits.append(h[0].x if s in "RL" else h[0].y)
        return float(min(hits) if s in "RB" else max(hits))

    def _side(self, s):
        if s not in self._sbvh:
            tris = [tuple(int(x) for x in self.T[i]) for i in range(len(self.T))
                    if self.side.get(int(self.piece[self.T[i][0]])) == s]
            self._sbvh[s] = BVHTree.FromPolygons([tuple(map(float, p)) for p in self.V], tris)
        return self._sbvh[s]

    def hit(self, s, t, z):
        """Где луч из середины избы к стене s на высоте z (вдоль стены — t) встречает бревно: координата по нормали."""
        d = {"R": Vector((1, 0, 0)), "L": Vector((-1, 0, 0)), "B": Vector((0, 1, 0)), "F": Vector((0, -1, 0))}[s]
        h = self._side(s).ray_cast(Vector((0.0, t, z)) if s in "RL" else Vector((t, 0.0, z)), d, 4.0)
        return float(h[0].x if s in "RL" else h[0].y)

    def bvh(self, skip=("mark",)):
        keep = [i for i in range(len(self.T)) if self.stage.get(int(self.piece[self.T[i][0]]), "?") not in skip]
        return BVHTree.FromPolygons([tuple(map(float, p)) for p in self.V], [tuple(int(x) for x in self.T[i]) for i in keep])


# ================================================================ примитивы
def lathe(mb, cx, cy, z0, prof, segs, cols, rng, sm=True, kx=1.0, ky=1.0):
    """Тело вращения: prof — [(r, z)] снаружи снизу вверх, через край, внутрь; r = 0 — полюс (веер)."""
    ph = rng.uniform(0, TAU)
    rings = []
    for (r, z), col in zip(prof, cols):
        if r <= 1e-6:
            rings.append([mb.v((cx, cy, z0 + z), col)])
        else:
            rings.append([mb.v((cx + r * kx * math.cos(ph + TAU * j / segs), cy + r * ky * math.sin(ph + TAU * j / segs), z0 + z),
                                col) for j in range(segs)])
    for A_, B_ in zip(rings, rings[1:]):
        for j in range(segs):
            k = (j + 1) % segs
            if len(A_) == 1:
                mb.f(A_[0], B_[k], B_[j], smooth=sm)
            elif len(B_) == 1:
                mb.f(A_[j], A_[k], B_[0], smooth=sm)
            else:
                mb.f(A_[j], A_[k], B_[k], B_[j], smooth=sm)


def box(mb, c, ex, ey, hx, hy, hz, col, cham=0.01, nw=1, side=None):
    ex, ey = Vector(ex), Vector(ey)
    g.add_board(mb, c, ex, ey, ex.cross(ey), hx, hy, hz, cham, col, side or g.mixs(col, g.hexs(g.PAL["wood_dark"]), 0.3), nw=nw)


def log(mb, p0, p1, r, rng, col, segs=6):
    end = g.hexs(g.PAL["end_grain"])
    g.add_log(mb, p0, p1, r, rng, segs=segs, mids=(), taper=0.03, wobble=0.004, sag=0.0, lump=0.02,
              col_side=col, col_end=g.mixs(end, col, 0.4), col_heart=g.mixs(col, end, 0.3), col_ring=col, dome=0.006)


def kadka(mb, x, y, z, R, H, rng, wood, hoopc, lid=False, water=True, hoops=2, segs=8):
    w2 = g.mixs(wood, g.hexs(g.PAL["wood_dark"]), 0.25)
    prof, cols = [(0, 0), (R, 0)], [w2, w2]
    zs = [(0.06, 0.12)] + ([(H - 0.16, H - 0.10)] if hoops > 1 else [])
    for a, b in zs:
        rr = R * (1 - 0.06 * a / H)
        prof += [(rr, a - 0.005), (rr + 0.006, a), (rr + 0.006, b), (rr, b + 0.005)]
        cols += [wood, hoopc, hoopc, wood]
    rt = R * 0.94
    prof.append((rt, H))
    cols.append(g.mixs(wood, (1, 1, 1), 0.10))
    if lid:
        prof += [(rt + 0.008, H + 0.004), (rt + 0.008, H + 0.03), (0, H + 0.035)]
        cols += [wood, wood, wood]
    else:
        inner = g.mixs(wood, g.hexs(SOOT), 0.45)
        lv = H - (0.07 if water else 0.25)
        prof += [(rt - 0.022, H), (rt - 0.022, lv), (0, lv)]
        cols += [inner, g.hexs(WATER) if water else inner, g.hexs(WATER) if water else inner]
    lathe(mb, x, y, z, prof, segs, cols, rng)


def pot(mb, x, y, z, R, H, rng, col, food=None, segs=7):
    inner = g.hexs(POT_IN)
    top = g.hexs(food) if food else inner
    prof = [(0, 0), (R * 0.62, 0), (R, H * 0.45), (R * 0.74, H * 0.82), (R * 0.84, H), (R * 0.84 - 0.012, H - 0.004),
            (R * 0.70, H * 0.78), (0, H * 0.72)]
    cols = [g.mixs(col, (0, 0, 0), 0.2), col, col, col, g.mixs(col, (1, 1, 1), 0.12), inner, top, top]
    lathe(mb, x, y, z, prof, segs, cols, rng)


def bowl(mb, x, y, z, R, H, rng, col, food=None):
    inner = g.mixs(col, g.hexs(POT_IN), 0.5)
    top = g.hexs(food) if food else inner
    lathe(mb, x, y, z, [(0, 0), (R * 0.55, 0), (R, H), (R - 0.008, H), (0, H * 0.4)], 7,
          [col, col, g.mixs(col, (1, 1, 1), 0.1), inner, top], rng)


def bottom_samples(V, T, step=0.012, band=0.12):
    """Точки низа предмета: самые низкие вершины и густая сетка по граням, смотрящим вниз, в нижних band метрах.
    Одна и та же выборка — для укладки на опору при сборке и для проверки опоры по готовому файлу."""
    V = np.asarray(V, float)
    zmin = float(V[:, 2].min())
    pts = [p for p in V if p[2] <= zmin + 0.003]
    for t in T:
        a, b, c = V[t[0]], V[t[1]], V[t[2]]
        if min(a[2], b[2], c[2]) > zmin + band:
            continue
        nrm = np.cross(b - a, c - a)
        ln = float(np.linalg.norm(nrm))
        if ln < 1e-12 or nrm[2] / ln > -0.3:
            continue
        es = sorted(((float(np.linalg.norm(q - p_)), p_, q, r_) for p_, q, r_ in ((a, b, c), (b, c, a), (c, a, b))),
                    key=lambda e: -e[0])
        L, p_, q, r_ = es[0]
        ab, ac = q - p_, r_ - p_
        hgt = ln / max(L, 1e-9)
        nu, nv = max(1, int(math.ceil(L / step))), max(1, int(math.ceil(hgt / step)))
        for j in range(nv + 1):
            tt = j / nv
            ns = max(1, int(round(nu * (1 - tt))))
            for i in range(ns + 1):
                pts.append(p_ + ab * ((1 - tt) * i / ns) + ac * tt)
    return pts


def rest_on(mb, v0, f0, bvh=None, floor_z=None, eps=0.001):
    """Положить предмет (вершины v0…, грани f0…) на опору по построению: из каждой точки его низа луч вниз в чужую сетку
    bvh (и в плоскость floor_z); предмет сдвигается по высоте так, что ни одна точка не ниже опоры, а нижняя касается."""
    V = [tuple(v) for v in mb.V]
    vi = sorted({i for f in mb.F[f0:] for i in f})
    loc = {i: k for k, i in enumerate(vi)}
    T = [[loc[i] for i in f[:3]] for f in mb.F[f0:]] + [[loc[f[0]], loc[f[i]], loc[f[i + 1]]] for f in mb.F[f0:]
                                                         for i in range(2, len(f) - 1)]
    need = None
    for p in bottom_samples([V[i] for i in vi], T):
        sup = floor_z
        if bvh is not None:
            h = bvh.ray_cast(Vector((p[0], p[1], p[2] + 0.30)), Vector((0, 0, -1)), 1.0)
            if h[0] is not None:
                sup = h[0].z if sup is None else max(sup, h[0].z)
        if sup is not None:
            need = sup - p[2] if need is None else max(need, sup - p[2])
    if need is not None:
        for i in range(v0, len(mb.V)):
            mb.V[i].z += need + eps
    return need


def pole(mb, p0, p1, r, col):
    """Жердь: ровный шестигранник без кривизны — лежит на штырях плоской гранью (низ — на r·cos 30° под осью)."""
    end = g.hexs(g.PAL["end_grain"])
    g.add_log(mb, p0, p1, r, random.Random(0), segs=6, mids=(), taper=0.0, wobble=0.0, sag=0.0, lump=0.0,
              col_side=col, col_end=g.mixs(end, col, 0.4), col_heart=g.mixs(col, end, 0.3), col_ring=col, dome=0.004)


def tenon(mb, I, s, t, z, back, col):
    """Шип крепления: брусок 2 × 2 см от тела кронштейна или штыря в бревно стены на 1,5 см — по лучу к стене."""
    end = I.hit(s, t, z) + (0.015 if s in "RB" else -0.015)
    mid, hl = (back + end) / 2, abs(end - back) / 2
    if s in "RL":
        box(mb, (mid, t, z), (1, 0, 0), (0, 1, 0), hl, 0.01, 0.01, col, 0.002)
    else:
        box(mb, (t, mid, z), (0, 1, 0), (-1, 0, 0), hl, 0.01, 0.01, col, 0.002)


def ladle(mb, x, y, z, ax, rng, col):
    """Ковш: черпак-лодочка и ручка вверх (вывод: точёная посуда Новгорода — разведка 2 — 09)."""
    kx, ky = (1.35, 1.0) if ax == "x" else (1.0, 1.35)
    lathe(mb, x, y, z, [(0, 0), (0.045, 0), (0.07, 0.05), (0.063, 0.05), (0, 0.012)], 7,
          [col, col, g.mixs(col, (1, 1, 1), 0.08), g.mixs(col, (0, 0, 0), 0.25), g.mixs(col, (0, 0, 0), 0.3)], rng, kx=kx, ky=ky)
    d = Vector((1, 0, 0)) if ax == "x" else Vector((0, 1, 0))
    d3 = (d * math.cos(0.55) + Vector((0, 0, math.sin(0.55)))).normalized()
    c0 = Vector((x, y, z + 0.045)) + d * (0.07 * 1.35)
    box(mb, c0 + d3 * 0.055, d3, Vector((-d.y, d.x, 0.0)), 0.06, 0.011, 0.007, col, 0.002)


def spoon(mb, p, ax, rng, col):
    """Ложка: черенок и черпак, лежит на полице."""
    d = Vector((1, 0, 0)) if ax == "x" else Vector((0, 1, 0))
    box(mb, p + d * 0.045, d, Vector((-d.y, d.x, 0.0)), 0.06, 0.008, 0.005, col, 0.002)
    q = p - d * 0.04
    kx, ky = (1.35, 1.0) if ax == "x" else (1.0, 1.35)
    dk = g.mixs(col, (0, 0, 0), 0.2)
    lathe(mb, q.x, q.y, p.z - 0.005, [(0, 0), (0.015, 0), (0.022, 0.012), (0.018, 0.012), (0, 0.005)], 6,
          [col, col, col, dk, dk], rng, kx=kx, ky=ky)


def lukoshko(mb, x, y, z, R, H, rng, fill):
    """Лукошко из бересты, внутри — ягода или зерно."""
    b, f = g.hexs(BIRCH), g.hexs(fill)
    lathe(mb, x, y, z, [(0, 0), (R * 0.88, 0), (R, H), (R - 0.012, H), (R - 0.012, H - 0.04), (0, H - 0.045)], 9,
          [g.mixs(b, (0, 0, 0), 0.2), b, g.mixs(b, (1, 1, 1), 0.1), g.mixs(b, (0, 0, 0), 0.25), f, f], rng)


def korob(mb, c, ax, L, W, H, col):
    """Короб с крышкой (вывод: короба плели кочедыками — разведка 4 — 02)."""
    ex, ey = ((1, 0, 0), (0, 1, 0)) if ax == "x" else ((0, 1, 0), (-1, 0, 0))
    box(mb, (c.x, c.y, c.z + H * 0.42), ex, ey, L / 2, W / 2, H * 0.42, col, 0.02)
    box(mb, (c.x, c.y, c.z + H * 0.89), ex, ey, L / 2 + 0.008, W / 2 + 0.008, H * 0.11, g.mixs(col, (0, 0, 0), 0.1), 0.012)


def lar(mb, c, L, W, H, col):
    """Ларь из досок с крышкой и двумя железными полосами (вывод: лари — Колчин 1968 по оглавлению, разведка 8, 2.9)."""
    hb = H * 0.86
    box(mb, (c.x, c.y, c.z + hb / 2), (1, 0, 0), (0, 1, 0), L / 2, W / 2, hb / 2, col, 0.012, nw=2)
    box(mb, (c.x, c.y, c.z + hb + (H - hb) / 2), (1, 0, 0), (0, 1, 0), L / 2 + 0.015, W / 2 + 0.015, (H - hb) / 2,
        g.mixs(col, (1, 1, 1), 0.06), 0.01, nw=2)
    for sg in (-1, 1):
        box(mb, (c.x + sg * L / 3, c.y, c.z + H + 0.002), (1, 0, 0), (0, 1, 0), 0.022, W / 2 + 0.02, 0.006, g.hexs(IRON), 0.002)


def bucket(mb, x, y, z, R, H, rng, wood_c, hoopc):
    """Ведро-бадейка: клёпки, обруч, два ушка и дужка (бондари — разведка 2 — 09)."""
    kadka(mb, x, y, z, R, H, rng, wood_c, hoopc, water=False, hoops=1, segs=7)
    for sg in (-1, 1):
        box(mb, (x + sg * R * 0.92, y, z + H + 0.03), (1, 0, 0), (0, 1, 0), 0.008, 0.012, 0.045, wood_c, 0.002)
    box(mb, (x, y, z + H + 0.075), (1, 0, 0), (0, 1, 0), R * 0.92, 0.008, 0.008, wood_c, 0.002)


def fleece(mb, xe, xw, y0, y1, zs, rng):
    """Овчина на лавке вдоль y: шерсть кверху кочками, передний край (xe) свисает с лавки."""
    base = g.hexs(FLEECE)
    xs = [xe - 0.016, xe - 0.004] + [xe + (xw - xe) * k / 3 for k in (1, 2, 3)]
    ny = 7
    rows = []
    for i, x in enumerate(xs):
        row = []
        for j in range(ny):
            u = j / (ny - 1)
            y = y0 + (y1 - y0) * u + (rng.uniform(-0.012, 0.012) if 0 < j < ny - 1 else 0.0)
            if i == 0:
                z = zs - 0.085 + rng.uniform(-0.01, 0.01)
            elif i == 1:
                z = zs + 0.010
            else:
                z = zs + 0.012 + 0.022 * rng.random() * math.sin(math.pi * u)
            row.append(mb.v((x, y, z), g.mixs(base, (0, 0, 0), rng.uniform(0.0, 0.12))))
        rows.append(row)
    for i in range(len(xs) - 1):
        for j in range(ny - 1):
            mb.f(rows[i][j], rows[i + 1][j], rows[i + 1][j + 1], rows[i][j + 1])
    under = [[mb.v((x, mb.V[rows[i][j]].y, zs + 0.001), g.mixs(base, (0, 0, 0), 0.3)) for j in range(ny)]
             for i, x in enumerate(xs) if i >= 1]                     # кожа снизу: лежит на лавке
    for i in range(len(under) - 1):
        for j in range(ny - 1):
            mb.f(under[i][j], under[i][j + 1], under[i + 1][j + 1], under[i + 1][j])


def stone(mb, c, w, sx, sy, sz, rng, col, tone, ax=None):
    """Валун: сплюснутый неровный эллипсоид 6 × 4 — 20 вершин, 36 треугольников, как vtown.stone_mesh техарта (та
    ставит камень на карту высот земли, эта — на глину печи). w — наружу из кучи (по ней камень сплюснут), ax — длинная
    ось (иначе случайный поворот). tone(p, zl, col) — цвет вершины: zl — сторона камня, −1 к глине, +1 наружу."""
    w = Vector(w).normalized()
    if ax is None:
        ref = Vector((0, 0, 1)) if abs(w.z) < 0.9 else Vector((1, 0, 0))
        u = ref.cross(w).normalized()
        v = w.cross(u)
        r_ = rng.uniform(0, TAU)
        u, v = u * math.cos(r_) + v * math.sin(r_), v * math.cos(r_) - u * math.sin(r_)
    else:
        u = (Vector(ax) - w * Vector(ax).dot(w)).normalized()
        v = w.cross(u)
    a, b, cc = rng.uniform(0, TAU), rng.uniform(0, TAU), rng.uniform(0, TAU)

    def vert(x, y, z):
        nrm = 1 + 0.08 * math.sin(2.3 * x + a) * math.cos(1.7 * y + b) + 0.05 * math.sin(3.1 * z + cc)
        x, y, z = x * nrm, y * nrm, z * nrm
        z = 0.75 * z if z > 0 else z                  # наружная сторона стёрта, площе
        q = c + u * (x * sx) + v * (y * sy) + w * (z * sz)
        return mb.v(q, tone(q, z, col))

    bot = vert(0.0, 0.0, -1.0)
    rings = []
    for i in (1, 2, 3):
        ph, off = -math.pi / 2 + math.pi * i / 4, 0.5 * (i % 2) * TAU / 6
        rings.append([vert(math.cos(ph) * math.cos(off + TAU * j / 6), math.cos(ph) * math.sin(off + TAU * j / 6),
                           math.sin(ph)) for j in range(6)])
    top = vert(0.0, 0.0, 1.0)
    for j in range(6):
        k = (j + 1) % 6
        mb.f(bot, rings[0][k], rings[0][j])
        for A_, B_ in zip(rings, rings[1:]):
            mb.f(A_[j], A_[k], B_[k], B_[j])
        mb.f(rings[-1][j], rings[-1][k], top)


def kamenka(mb, x0, x1, y0, y1, zb, H, rng, NS=28, NR=7):
    """Каменка: глиняная подушка куполом (#A88560), на ней — куча из отдельных окатанных валунов 15–30 см (слово
    техарта 30.11: с 10–14 м камень читается формой, а не фактурой). У каждого валуна свой тон, верх кучи в копоти.
    Устье — арка в передней грани (−Y), углубление в глину; перед устьем камней нет, огонь виден снизу между камнями;
    над устьем — плоский камень-перемычка. Возвращает середину устья у основания и число камней."""
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    hx, hy = (x1 - x0) / 2, (y1 - y0) / 2
    tm, mw, md = 0.46, 0.21, 0.26                  # устье: доля высоты, полуширина, глубина

    def shape(u, t):
        th = -math.pi / 2 + TAU * u - 0.55 * math.sin(TAU * u)
        pw = 4.2 - 2.0 * t
        c, s = math.cos(th), math.sin(th)
        ex, ey = math.copysign(abs(c) ** (2 / pw), c), math.copysign(abs(s) ** (2 / pw), s)
        R = 1.0 - 0.05 * t
        if t > 0.40:
            R *= math.sqrt(max(0.0, 1.0 - ((t - 0.40) / 0.60) ** 2))
        return Vector((cx + hx * ex * R, cy + hy * ey * R, zb + H * t))

    clay, soot, deep = g.hexs(CLAY), g.hexs(SOOT), g.hexs(SOOT_DEEP)

    def smoke(q, t, s):
        """Над устьем и по его краям — дым: копоть гуще."""
        if q.y < cy - hy * 0.55 and abs(q.x - cx) < mw + 0.25 and t < tm + 0.45:
            s = max(s, 0.80 - 1.3 * max(0.0, abs(q.x - cx) - mw) - 0.7 * max(0.0, t - tm))
        return min(0.9, s)

    def core(q, t):
        dxm = q.x - cx
        w_ = mw if t <= tm * 0.5 else mw * math.sqrt(max(0.0, 1 - ((t - tm * 0.5) / (tm * 0.5)) ** 2))
        if q.y < cy - hy * 0.6 and t <= tm + 1e-6 and abs(dxm) < w_:
            return mb.v(q + Vector((0, md, 0)), deep)
        return mb.v(q, g.mixs(clay, soot, smoke(q, t, 0.10 + 0.55 * smooth(0.40, 0.98, t))))

    v0 = len(mb.V)
    rings = [[core(shape(j / NS, i / NR), i / NR) for j in range(NS)] for i in range(NR)]
    pole = mb.v((cx, cy, zb + H + 0.01), g.mixs(clay, soot, 0.65))
    v1 = len(mb.V)
    for A_, B_ in zip(rings, rings[1:]):
        for j in range(NS):
            k = (j + 1) % NS
            mb.f(A_[j], A_[k], B_[k], B_[j])
    for j in range(NS):
        mb.f(rings[-1][j], rings[-1][(j + 1) % NS], pole)

    def tone(q, zl, col):
        t = (q.z - zb) / H
        c0 = g.mixs(col, (0, 0, 0), 0.28 * (1 - (zl + 1) / 2))       # к глине камень темнее
        return g.mixs(c0, soot, smoke(q, t, 0.06 + 0.55 * smooth(0.40, 1.0, t)))

    cen = Vector((cx, cy, zb + 0.18))
    nst, f0 = 0, len(mb.F)
    for t0, n, r0, r1 in ((0.10, 14, 0.12, 0.15), (0.30, 12, 0.11, 0.145), (0.50, 10, 0.10, 0.135), (0.68, 10, 0.095, 0.13),
                          (0.85, 6, 0.09, 0.12), (0.97, 2, 0.10, 0.12)):
        off = rng.uniform(0, 1)
        for k in range(n):
            u = ((k + off + rng.uniform(-0.2, 0.2)) / n) % 1.0
            t = min(0.97, t0 + rng.uniform(-0.04, 0.04))
            q = shape(u, t)
            sx_ = rng.uniform(r0, r1)
            sy_, sz_ = sx_ * rng.uniform(0.70, 0.95), sx_ * rng.uniform(0.60, 0.80)
            col = g.mixs(g.hexs(STONES[rng.randrange(len(STONES))]), (1, 1, 1), rng.uniform(-0.04, 0.06))
            if q.y < cy - hy * 0.55 and t < tm + 0.12 and abs(q.x - cx) < mw + sx_ + 0.02:
                continue                                              # устье открыто
            n_ = (q - cen).normalized()
            stone(mb, q + n_ * (sz_ * 0.35), n_, sx_, sy_, sz_, rng, col, tone)
            nst += 1
    pl = shape(0.0, tm + 0.08)                                        # перемычка над устьем
    stone(mb, pl + Vector((0, -0.02, 0.03)), (0, -0.35, 0.94), 0.25, 0.13, 0.07, rng, g.hexs(STONES[2]), tone, ax=(1, 0, 0))
    # доля глины под камнями: луч из вершины подушки наружу упирается в камень (устье не считаем)
    sb = BVHTree.FromPolygons([tuple(v) for v in mb.V], [tuple(f) for f in mb.F[f0:]])
    hit = tot = 0
    for i in range(v0, v1):
        q = mb.V[i]
        if mb.C[i] == g.lin(deep):
            continue
        tot += 1
        hit += sb.ray_cast(q + (q - cen).normalized() * 0.002, (q - cen).normalized(), 0.25)[0] is not None
    return Vector((cx, cy - hy, zb)), nst + 1, round(hit / max(1, tot), 3)


# ================================================================ убранство
def build(I, A):
    rng = random.Random(A.seed * 7907 + 2711)
    zf = A.floor
    BH, BD, BT = AN.BENCH["height"], AN.BENCH["depth"], AN.BENCH["thick"]
    TH, TG, BZ = AN.TABLE["height"], AN.TABLE["gap"], AN.TABLE["bowl_z"]
    PH, PD = AN.POLATI["height"], AN.POLATI["depth"]
    light, dark = g.hexs(g.PAL["wood_light"]), g.hexs(g.PAL["wood_dark"])
    soot = g.hexs(SOOT)
    wood = lambda t: g.mixs(light, dark, t)          # noqa: E731
    P = {k: g.MB(i + 11) for i, k in enumerate(PARTS)}
    anchors, lights, info = [], [], {}
    items = [dict(name="без метки", kind="none")]       # 0 — копоть и то, что метку не получило

    def item(name, kind):
        """Предмет — то, что стоит или висит само: stand — на опоре снизу, hang — висит на своей точке, attach —
        привязан к соседнему, wall — врублен в стену шипом, base — пол. Номер — в первом UV вершин (u)."""
        items.append(dict(name=name, kind=kind))
        return len(items) - 1

    def anchor(name, pose, place, x, y, z, fwd, note=""):
        anchors.append(dict(name=name, pose=pose, place=place, pos=(x, y, z), fwd=fwd, note=note))

    # ---------------- пол: тёсаные доски вдоль избы (от двери к задней стене), швы — фаски
    fl = {s: I.face(s, zf - 0.10, zf) for s in "RLBF"}         # доски и подзор до 0,10 под полом
    x0, x1, y0, y1 = fl["L"] + GAP, fl["R"] - GAP, fl["F"] + GAP, fl["B"] - GAP
    mb = P["int_floor"]
    mb.cur = item("пол", "base")
    nb, nl, c = 14, 8, 0.010
    ws = [1.0 + rng.uniform(-0.12, 0.12) for _ in range(nb)]
    xs = [x0]
    for w_ in ws:
        xs.append(xs[-1] + (x1 - x0) * w_ / sum(ws))
    ys = [y0 + (y1 - y0) * k / nl for k in range(nl + 1)]
    row = lambda x, z, cc: [mb.v((x, y, z), cc) for y in ys]   # noqa: E731
    first = last = None
    for i in range(nb):
        col = wood(rng.uniform(0.26, 0.46))
        colg = g.mixs(col, dark, 0.35)
        ra, rb, rc, rd = row(xs[i], zf - c, colg), row(xs[i] + c, zf, col), row(xs[i + 1] - c, zf, col), row(xs[i + 1], zf - c, colg)
        first = first or ra
        last = rd
        for A_, B_ in ((ra, rb), (rb, rc), (rc, rd)):
            for k in range(nl):
                mb.f(A_[k], B_[k], B_[k + 1], A_[k + 1], smooth=False)
    skc = g.mixs(dark, soot, 0.5)
    lo_l, lo_r = row(x0, zf - 0.10, skc), row(x1, zf - 0.10, skc)       # подзор по краям: щель у брёвен тёмная
    for k in range(nl):
        mb.f(first[k], lo_l[k], lo_l[k + 1], first[k + 1], smooth=False)
        mb.f(lo_r[k], last[k], last[k + 1], lo_r[k + 1], smooth=False)
    for yy, sg in ((y0, 1), (y1, -1)):
        top = [mb.v((x, yy, zf - c), skc) for x in xs]
        bot = [mb.v((x, yy, zf - 0.10), skc) for x in xs]
        for k in range(nb):
            if sg > 0:                    # передний — лицом к +Y (в избу), задний — к −Y
                mb.f(top[k], top[k + 1], bot[k + 1], bot[k], smooth=False)
            else:
                mb.f(bot[k], bot[k + 1], top[k + 1], top[k], smooth=False)
    info["floor"] = dict(x=[x0, x1], y=[y0, y1], boards=nb)

    # ---------------- лавки: верх сиденья BENCH.height, глубина BENCH.depth от стены, толщина BENCH.thick
    fb = {s: I.face(s, zf + BH - BT, zf + BH) for s in "RLBF"}
    XR, XL, YB, YF = fb["R"] - GAP, fb["L"] + GAP, fb["B"] - GAP, fb["F"] + GAP
    # лавки для сна (передняя и левая): поза сна сшита под лавку BENCH.depth — лежащий посередине, покрывало свисает за
    # оба края; у стены под свес — щель: полуширина кожи с покрывалом − полглубины лавки + BODY_WALL + 5 мм. Грань стены —
    # по высоте лежащего: от низа свеса до верха колен (кожа клипа сна, pose_volumes)
    pvA = getattr(A, "pv", None)
    sf = (pvA or {}).get("sleep_fit") or {}
    s_half, s_up, s_low = sf.get("half_m", BD / 2), sf.get("up_m", 0.50), sf.get("flap_low_m", 0.0)
    s_gap = max(GAP, s_half - BD / 2 + BODY_WALL + 0.005)
    fsl = {s: I.face(s, zf + BH + min(s_low, -BT), zf + BH + s_up) for s in "LF"}
    XLs, YFs = max(XL, fsl["L"] + s_gap), max(YF, fsl["F"] + s_gap)
    x_rf, x_lf, y_bf, y_ff = XR - BD, XLs + BD, YB - BD, YFs + BD        # передние кромки
    info["sleep_bench_gap_m"] = dict(front=round(YFs - fsl["F"], 4), left=round(XLs - fsl["L"], 4), need=round(s_gap, 4))
    if pvA is not None and len(pvA["vols"]["sleep"]):
        cs_ = (_dec(pvA["vols"]["sleep"]) + 0.5) * VOX
        s_r, s_l = -float(cs_[:, 0].min()) + VOX / 2, float(cs_[:, 0].max()) + VOX / 2     # полуширина объёма вправо, влево
    else:
        s_r, s_l = 0.32, 0.32
    # печь: каменка 1,5 × 1,5 м на столбовом опечке, у левой стены, отступив от передней: проход от двери свободен
    fs = {s: I.face(s, zf, zf + 1.65) for s in "LF"}           # опечек и куча камней
    sx0 = fs["L"] + 0.13
    sx1 = sx0 + 1.50
    sy0 = fs["F"] + 1.02
    sy1 = sy0 + 1.50
    mb = P["int_benches"]
    ztop = zf + BH

    def bench(bx0, bx1, by0, by1, along, front):
        mb.cur = item("лавка", "stand")
        col = wood(rng.uniform(0.08, 0.20))
        Ln = (bx1 - bx0) if along == "x" else (by1 - by0)
        if along == "x":
            box(mb, ((bx0 + bx1) / 2, (by0 + by1) / 2, ztop - BT / 2), (1, 0, 0), (0, 1, 0), Ln / 2, (by1 - by0) / 2,
                BT / 2, col, 0.012, nw=max(1, int(round(Ln / 0.7))))
        else:
            box(mb, ((bx0 + bx1) / 2, (by0 + by1) / 2, ztop - BT / 2), (0, 1, 0), (-1, 0, 0), Ln / 2, (bx1 - bx0) / 2,
                BT / 2, col, 0.012, nw=max(1, int(round(Ln / 0.7))))
        n = int(math.ceil(Ln / 1.4)) + 1
        hz = (ztop - BT - zf - 0.002) / 2
        for k in range(n):
            t = 0.08 + (Ln - 0.16) * k / (n - 1)
            px, py = (bx0 + t, front) if along == "x" else (front, by0 + t)
            box(mb, (px, py, zf + 0.002 + hz), (1, 0, 0), (0, 1, 0), 0.035, 0.035, hz, g.mixs(col, dark, 0.15), 0.006)

    fx0 = I.door_r + 0.12
    ly0 = sy1 + 0.10
    bench(XL, XR, y_bf, YB, "x", y_bf + 0.05)                 # задняя — во всю стену
    bench(x_rf, XR, YF, y_bf, "y", x_rf + 0.05)               # правая — от передней стены до задней лавки
    bench(fx0, x_rf, YFs, y_ff, "x", y_ff - 0.05)             # передняя — правее двери; для сна, щель у стены
    bench(XLs, x_lf, ly0, y_bf, "y", x_lf - 0.05)             # левая — под полатями, за печью; для сна, щель у стены
    info["benches"] = dict(front_edges=dict(right=x_rf, left=x_lf, back=y_bf, front=y_ff), door_r=I.door_r)

    # ---------------- печь
    mb = P["int_stove"]
    mb.cur = item("печь", "stand")
    ho, slab = 0.50, 0.05
    pc = wood(0.55)
    for px, py in ((sx0 + 0.07, sy0 + 0.07), (sx1 - 0.07, sy0 + 0.07), (sx0 + 0.07, sy1 - 0.07), (sx1 - 0.07, sy1 - 0.07)):
        log(mb, (px, py, zf + 0.008), (px, py, zf + ho + 0.03), 0.07, rng, g.mixs(pc, soot, 0.15))
    scx, scy = (sx0 + sx1) / 2, (sy0 + sy1) / 2
    for k in range(2):                                         # плахи опечка между столбами, по две на сторону
        zc = zf + 0.005 + 0.12 + 0.245 * k
        cc = g.mixs(wood(rng.uniform(0.45, 0.6)), soot, 0.1 + 0.1 * k)
        box(mb, (scx, sy0 + 0.035, zc), (1, 0, 0), (0, 0, 1), 0.66, 0.118, 0.025, cc, 0.01)
        box(mb, (scx, sy1 - 0.035, zc), (-1, 0, 0), (0, 0, 1), 0.66, 0.118, 0.025, cc, 0.01)
        box(mb, (sx0 + 0.035, scy, zc), (0, -1, 0), (0, 0, 1), 0.66, 0.118, 0.025, cc, 0.01)
        box(mb, (sx1 - 0.035, scy, zc), (0, 1, 0), (0, 0, 1), 0.66, 0.118, 0.025, cc, 0.01)
    box(mb, (scx, scy, zf + ho + slab / 2), (1, 0, 0), (0, 1, 0), 0.75, 0.75, slab / 2, g.mixs(g.hexs(CLAY), soot, 0.25), 0.012)
    zb = zf + ho + slab
    mouth, nstones, cover = kamenka(mb, sx0 + 0.12, sx1 - 0.12, sy0 + 0.20, sy1 - 0.12, zb, 1.20 - ho - slab, rng)   # перед — на месте
    ztop_st = max(v.z for v in mb.V)
    lights.append(dict(name="light_stove_mouth", pos=(mouth.x, mouth.y + 0.10, zb + 0.13), fwd=(0.0, -1.0, 0.0),
                       color=FIRE, what="огонь в устье каменки; +Z точки — наружу из устья, к передней стене и двери"))
    info["stove"] = dict(x=[sx0, sx1], y=[sy0, sy1], top=ztop_st, zb=zb, mouth=[mouth.x, mouth.y, zb], stones=nstones, stone_cover=cover)

    # ---------------- полати (условность): настил на POLATI.height, глубина POLATI.depth от левой стены, за печью
    # постель (сенник) под каждым лежащим на полатях — шириной лавки: свес покрывала висит за её край и не достаёт настила
    # (1 см воздуха); верх постели — POLATI.height, настил ниже на её толщину
    bed_t = max(0.04, math.ceil((-s_low + 0.010) * 100 - 1e-6) / 100)
    zdeck = zf + PH - bed_t
    fp = {s: I.face(s, zdeck - 0.22, zf + PH) for s in "LB"}
    px0 = fp["L"] + GAP
    px1 = px0 + PD
    py0, py1 = sy1 + 0.04, fp["B"] - GAP
    pt = 0.045
    mb = P["int_polati"]
    mb.cur = item("полати", "stand")
    n = max(4, int(round((py1 - py0) / 0.33)))
    ws = [1.0 + rng.uniform(-0.1, 0.1) for _ in range(n)]
    yy = py0
    for w_ in ws:
        wd = (py1 - py0) * w_ / sum(ws)
        col = g.mixs(wood(rng.uniform(0.35, 0.5)), soot, rng.uniform(0.40, 0.50))      # в полосе дыма — закопчены
        box(mb, ((px0 + px1) / 2, yy + wd / 2, zdeck - pt / 2), (1, 0, 0), (0, 1, 0), PD / 2, wd / 2, pt / 2, col, 0.006, nw=2)
        yy += wd
    bc = g.mixs(wood(0.5), soot, 0.35)
    # брус под краем настила — тёсаный; низ там же, где без постелей (настил ниже на толщину постели — брус ниже на
    # столько же тоньше): иначе он входил в объём головы сидящего у края полатей (sit_bench_3, изба s3)
    rb = max(0.035, 0.07 - (zf + PH - zdeck) / 2)
    zbeam = zdeck - pt - rb
    box(mb, (px1 - 0.075, (py0 + 0.02 + py1 - 0.008) / 2, zbeam), (0, 1, 0), (-1, 0, 0), (py1 - 0.008 - py0 - 0.02) / 2, 0.06,
        rb, bc, 0.01, nw=3)
    log(mb, (px0 + 0.055, py0 + 0.02, zdeck - pt - 0.05), (px0 + 0.055, py1 - 0.008, zdeck - pt - 0.05), 0.05, rng, bc)
    for yp in (py0 + 0.10, (py0 + py1) / 2 + 0.10):
        log(mb, (px1 - 0.075, yp, zf + 0.008), (px1 - 0.075, yp, zbeam - rb + 0.01), 0.065, rng, g.mixs(wood(0.45), soot, 0.15))
    fpl = I.face("L", zdeck - 0.01, zf + PH + s_up)
    bx3 = max(px0, fpl + s_gap)                                   # постель у стены: свес к стене — как у лавок
    bx4 = min(bx3 + s_r + s_l + 0.06, px1 - BD - 0.02)            # вторая: объёмы двоих не пересекаются
    yb0 = py0 + 1.05 - 0.93
    yb1 = min(py0 + 1.05 + 0.88, py1 - 0.01)
    mb.cur = item("постель на полатях", "stand")
    for k, bx in enumerate((bx3, bx4)):
        col = g.mixs(g.hexs(FLAX), g.hexs(BIRCH), 0.35 + 0.2 * k)
        box(mb, (bx + BD / 2, (yb0 + yb1) / 2, zdeck + 0.001 + (bed_t - 0.001) / 2), (1, 0, 0), (0, 1, 0), BD / 2,
            (yb1 - yb0) / 2, (bed_t - 0.001) / 2, col, 0.012)
    info["polati"] = dict(x=[px0, px1], y=[py0, py1], top=zf + PH, deck=zdeck, bed_t=bed_t)

    # ---------------- стол: в красном углу, наискось от печи; верх TABLE.height, до точки TABLE.gap
    tx1 = x_rf - TG
    tx0 = tx1 - 1.80                    # 1,8 м: трое едят разом — объёмы поз за столом не пересекаются
    ty1 = y_bf - TG
    ty0 = ty1 - 0.85
    tt = 0.05
    mb = P["int_table"]
    mb.cur = item("стол", "stand")
    ttop = zf + TH
    yb_ = ty0
    for wd in (0.47, 0.38):              # две тёсаные доски разной ширины: шов не по оси стола
        col = wood(rng.uniform(0.10, 0.22))
        box(mb, ((tx0 + tx1) / 2, yb_ + wd / 2, ttop - tt / 2), (1, 0, 0), (0, 1, 0), 0.90, wd / 2 - 0.001, tt / 2, col, 0.010, nw=3)
        yb_ += wd
    lc = wood(0.32)
    hz = (ttop - tt - zf - 0.002) / 2
    for lx in (tx0 + 0.12, tx1 - 0.12):
        for ly in (ty0 + 0.10, ty1 - 0.10):
            box(mb, (lx, ly, zf + 0.002 + hz), (1, 0, 0), (0, 1, 0), 0.035, 0.035, hz, lc, 0.006)
        box(mb, (lx, (ty0 + ty1) / 2, ttop - tt - 0.045), (1, 0, 0), (0, 1, 0), 0.02, 0.29, 0.045, lc, 0.005)
        box(mb, (lx, (ty0 + ty1) / 2, zf + 0.13), (1, 0, 0), (0, 1, 0), 0.025, 0.29, 0.025, lc, 0.005)
    for ly in (ty0 + 0.10, ty1 - 0.10):
        box(mb, ((tx0 + tx1) / 2, ly, ttop - tt - 0.045), (1, 0, 0), (0, 1, 0), 0.74, 0.02, 0.045, lc, 0.005)
    box(mb, ((tx0 + tx1) / 2, (ty0 + ty1) / 2, zf + 0.13), (1, 0, 0), (0, 1, 0), 0.74, 0.025, 0.025, lc, 0.005)
    info["table"] = dict(x=[tx0, tx1], y=[ty0, ty1], top=ttop)

    # ---------------- места людей (договор anchors.py)
    yc = (ty0 + ty1) / 2
    y_sp = y_ff + 0.30
    anchor("eat_table_1", "eat", "table", tx1 - 1.52, y_bf, zf, (0.0, -1.0, 0.0), "задняя лавка, лицом к камере")
    anchor("eat_table_2", "eat", "table", tx1 - 0.70, y_bf, zf, (0.0, -1.0, 0.0), "задняя лавка, лицом к камере")
    anchor("eat_table_3", "eat", "table", x_rf, yc, zf, (-1.0, 0.0, 0.0), "правая лавка, во главе стола, красный угол")
    anchor("sit_bench_1", "sit", "bench", x_rf, y_sp + 1.20, zf, (-1.0, 0.0, 0.0), "правая лавка")
    anchor("sit_bench_2", "sit", "bench", x_rf, y_sp + 1.85, zf, (-1.0, 0.0, 0.0), "правая лавка")
    anchor("sit_bench_3", "sit", "bench", -0.95, y_bf, zf, (0.0, -1.0, 0.0), "задняя лавка, у края полатей")
    anchor("sit_bench_4", "sit", "bench", -0.28, y_bf, zf, (0.0, -1.0, 0.0), "задняя лавка")
    anchor("sit_bench_5", "sit", "bench", x_rf, y_sp + 2.50, zf, (-1.0, 0.0, 0.0), "правая лавка, у угла стола")
    anchor("spin_bench_1", "spin", "bench", x_rf, y_sp, zf, (-1.0, 0.0, 0.0), "правая лавка у передней стены, у светца")
    sxb = x_rf - 0.90
    sb = zf + BH
    y1_ = YFs + BD / 2          # передняя лавка: лежащий посередине, голова к +X (поза сна сшита под лавку BENCH.depth)
    x2_ = XLs + BD / 2          # левая лавка: посередине, голова к +Y
    x3_ = bx3 + BD / 2          # полати: посередине своей постели
    x4_ = bx4 + BD / 2
    anchor("sleep_bench_1", "sleep", "bench", sxb, y1_, sb, (1.0, 0.0, 0.0), "передняя лавка, голова к правому углу")
    anchor("sleep_bench_2", "sleep", "bench", x2_, ly0 + 1.0, sb, (0.0, 1.0, 0.0),
           "левая лавка под полатями: с камеры игры почти не видно")
    anchor("sleep_polati_1", "sleep", "polati", x3_, py0 + 1.05, zf + PH, (0.0, 1.0, 0.0), "полати у стены (условность)")
    anchor("sleep_polati_2", "sleep", "polati", x4_, py0 + 1.05, zf + PH, (0.0, 1.0, 0.0), "полати у края (условность)")
    info["sleep_overhang_m"] = round(s_half - BD / 2, 4)    # кожа с покрывалом за оба края лежанки (все посередине)
    info["sleep_halfwidth_m"] = dict(skin=round(s_half, 4), volume_right=round(s_r, 3), volume_left=round(s_l, 3))

    # ---------------- светец с лучиной у пряхи; под концом лучины — корытце с водой
    mb = P["int_light"]
    mb.cur = item("светец", "stand")
    fmax = 0.55                                    # передний край объёма пряхи ниже 1,25 м (по позе, если есть)
    pv = getattr(A, "pv", None)
    if pv is not None and len(pv["vols"]["spin"]):
        cv = (_dec(pv["vols"]["spin"]) + 0.5) * VOX
        sv = (cv[:, 1] < 1.25) & (np.abs(cv[:, 0]) < 0.40)
        if sv.any():
            fmax = float(cv[sv, 2].max()) + VOX / 2
    info["spin_front_m"] = round(fmax, 3)
    sp = Vector((x_rf - (fmax + 0.14 + 0.34 * math.cos(math.radians(16.0))), y_sp + 0.06, zf))
    tgt = Vector((x_rf - 0.12, y_sp + 0.02, zf))
    d = (tgt - sp)
    d.z = 0.0
    d.normalize()
    perp = Vector((-d.y, d.x, 0.0))
    wc = wood(0.4)
    box(mb, (sp.x, sp.y, zf + 0.02), (1, 0, 0), (0, 1, 0), 0.22, 0.035, 0.018, wc, 0.006)
    box(mb, (sp.x, sp.y, zf + 0.02 + 0.0005), (0, 1, 0), (-1, 0, 0), 0.22, 0.035, 0.018, g.mixs(wc, dark, 0.1), 0.006)
    log(mb, (sp.x, sp.y, zf + 0.038), (sp.x, sp.y, zf + 1.10), 0.026, rng, wood(0.45))
    fork = Vector((sp.x, sp.y, zf + 1.12))
    ir = g.hexs(IRON)
    box(mb, fork - Vector((0, 0, 0.02)), (1, 0, 0), (0, 1, 0), 0.02, 0.02, 0.012, ir, 0.003)
    for sg in (-1, 1):
        box(mb, fork + perp * (0.012 * sg) + Vector((0, 0, 0.025)), (1, 0, 0), (0, 1, 0), 0.005, 0.005, 0.035, ir, 0.002)
    tilt = math.radians(16.0)
    d3 = Vector((d.x * math.cos(tilt), d.y * math.cos(tilt), -math.sin(tilt)))
    box(mb, fork + Vector((0, 0, 0.03)) + d3 * 0.15, d3, perp, 0.19, 0.011, 0.0025, g.hexs(LUCH), 0.001)
    tip = fork + Vector((0, 0, 0.03)) + d3 * 0.34
    mb.cur = item("корытце под лучиной", "stand")
    lathe(mb, tip.x, tip.y, zf + 0.002, [(0, 0), (0.07, 0), (0.10, 0.06), (0.09, 0.06), (0, 0.035)], 8,
          [wc, wc, wc, g.hexs(WATER), g.hexs(WATER)], rng)
    lights.append(dict(name="light_luchina", pos=tuple(tip), fwd=(d.x, d.y, 0.0), color=LUCHINA_LIGHT,
                       what="горящий конец лучины в светце; +Z точки — куда смотрит лучина"))

    # ---------------- прялка у пряхи: донце на лавке, лопасть стоймя, кудель на верху лопасти (anchors.DISTAFF)
    mb = P["int_distaff"]
    mb.cur = item("прялка", "stand")
    a_sp = next(a for a in anchors if a["name"] == "spin_bench_1")
    pa, fw = Vector(a_sp["pos"]), Vector(a_sp["fwd"])
    lf = Vector((0, 0, 1)).cross(fw)
    q = pa + lf * AN.DISTAFF["x"] + fw * AN.DISTAFF["z"]
    dcol = wood(0.3)
    # донце на лавке слева от пряхи, до 0,55 от точки; ближний конец — в 1 см от кожи клипа (левое бедро сидя лежит на
    # лавке на высоте донца: в жизни пряха садилась на донце, здесь поза сидит на лавке — донце рядом, допущение игры)
    d_x0 = 0.05
    if pvA is not None and "spin" in pvA.get("pts", {}):
        Ps_ = pvA["pts"]["spin"][~pvA["prop"]["spin"]]
        zn = (Ps_[:, 1] < BH + 0.031 + 0.01) & (Ps_[:, 2] > AN.DISTAFF["z"] - 0.06 - 0.085) & \
             (Ps_[:, 2] < AN.DISTAFF["z"] - 0.06 + 0.085) & (Ps_[:, 0] > 0)
        if zn.any():
            d_x0 = max(d_x0, float(Ps_[zn, 0].max()) + 0.01)
    if d_x0 > AN.DISTAFF["x"] - 0.035:
        raise RuntimeError("донце прялки: бедро пряхи доходит до ножки (%.3f м)" % d_x0)
    info["distaff_base_x_m"] = [round(d_x0, 4), 0.55]
    dc = pa + lf * ((d_x0 + 0.55) / 2) + fw * (AN.DISTAFF["z"] - 0.06)
    box(mb, dc.to_tuple()[:2] + (zf + BH + 0.016,), fw, lf, 0.075, (0.55 - d_x0) / 2, 0.015, dcol, 0.005)
    log(mb, (q.x, q.y, zf + BH + 0.03), (q.x, q.y, zf + 0.67), 0.022, rng, dcol)
    top = zf + AN.DISTAFF["blade_top"]
    # лопасть — в коробке позы (poses.BLADE: ширина 0,14, толщина 0,03): поза проверена против неё; при ширине 0,17
    # передний край входил в левую руку пряхи на 3,8 мм (проверка spin)
    box(mb, (q.x, q.y, (zf + 0.66 + top) / 2), fw, (0, 0, 1), BLADE_W / 2, (top - zf - 0.66) / 2, 0.011, wood(0.22), 0.004)
    kq = q - lf * KUDEL_OFF
    fx = g.hexs(FLAX)
    lathe(mb, kq.x, kq.y, top - 0.205, [(0, 0), (0.05, 0.02), (0.075, 0.07), (0.068, 0.13), (0.04, 0.175), (0, 0.19)], 8,
          [fx, fx, g.mixs(fx, (1, 1, 1), 0.15), fx, g.mixs(fx, (1, 1, 1), 0.1), fx], rng)
    f_don = len(mb.F)
    # веретено на донце: стержень и пряслице розового шифера (НС: 1200 веретён, больше 3000 пряслиц); ложится лучом
    mb.cur = item("веретено", "stand")
    v0, f0 = len(mb.V), len(mb.F)
    zsp = zf + BH + 0.031 + 0.03
    s0, s1 = q + lf * 0.04 + fw * (-0.06), q + lf * 0.26 + fw * (-0.06)
    log(mb, (s0.x, s0.y, zsp), (s1.x, s1.y, zsp), 0.007, rng, wood(0.25))
    w0, w1 = q + lf * 0.08 + fw * (-0.06), q + lf * 0.095 + fw * (-0.06)
    log(mb, (w0.x, w0.y, zsp), (w1.x, w1.y, zsp), 0.017, rng, g.hexs(SLATE))
    rest_on(mb, v0, f0, BVHTree.FromPolygons([tuple(v) for v in mb.V], [tuple(f) for f in mb.F[:f_don]]))

    # ---------------- кадки, горшки, миски, хлеб
    mb = P["int_vessels"]
    kw, hoop = wood(0.35), g.mixs(dark, soot, 0.35)
    fk = {s: I.face(s, zf, zf + 0.6) for s in "LF"}
    kx, ky = fk["L"] + GAP + 0.27, fk["F"] + GAP + 0.27
    mb.cur = item("кадка с водой", "stand")
    kadka(mb, kx, ky, zf + 0.002, 0.24, 0.55, rng, kw, hoop)
    mb.cur = item("ушат", "stand")
    kadka(mb, fk["L"] + GAP + 0.80, fk["F"] + GAP + 0.20, zf + 0.002, 0.17, 0.30, rng, wood(0.3), hoop, hoops=1, segs=7)
    info["water_kadka"] = [kx, ky]
    mb.cur = item("кадка под полатями", "stand")
    kadka(mb, x_lf + 0.62, ly0 + 1.05 - 0.55, zf + 0.002, 0.22, 0.50, rng, wood(0.4), hoop, lid=True)   # за свесом спящего
    mb.cur = item("кадка под полатями", "stand")
    kadka(mb, x_lf + 0.60, ly0 + 1.05 + 0.15, zf + 0.002, 0.20, 0.45, rng, wood(0.42), hoop, lid=True)
    mb.cur = item("корчага", "stand")
    pot(mb, sx1 + 0.20, sy1 - 0.25, zf + 0.002, 0.17, 0.46, rng, g.hexs(POT2), segs=10)
    for dx_, dy_, pc_ in ((-0.30, -0.16, POT), (-0.55, -0.12, POT2)):                              # у устья, на полу
        mb.cur = item("горшок у печи", "stand")
        pot(mb, mouth.x + dx_, sy0 + dy_, zf + 0.002, 0.08, 0.17, rng, g.hexs(pc_))
    mb.cur = item("горшок с кашей", "stand")
    pot(mb, (tx0 + tx1) / 2 - 0.05, yc - 0.05, ttop, 0.10, 0.19, rng, g.hexs(POT), food=KASHA)
    for a in anchors:
        if a["pose"] == "eat":
            bp = Vector(a["pos"]) + Vector(a["fwd"]) * BZ
            mb.cur = item("миска на столе", "stand")
            bowl(mb, bp.x, bp.y, ttop, 0.075, 0.055, rng, g.hexs(POT2), food=KASHA)
    mb.cur = item("хлеб", "stand")
    lathe(mb, tx0 + 0.55, ty0 + 0.16, ttop, [(0, 0), (0.10, 0), (0.115, 0.03), (0.085, 0.07), (0, 0.085)], 8,
          [g.hexs(BREAD)] * 2 + [g.mixs(g.hexs(BREAD), (1, 1, 1), 0.1)] * 2 + [g.mixs(g.hexs(BREAD), (0, 0, 0), 0.1)], rng)

    # ---------------- полица на задней стене (реконструкция музея Руссы); кронштейны врублены в стену шипом
    mb = P["int_shelf"]
    zs = zf + 1.52
    sy_1 = I.face("B", zs - 0.22, zs + 0.20) - GAP
    sy_0 = sy_1 - 0.22
    shx0, shx1 = -0.08, 1.90                # кронштейны — в просветах между местами (sit_bench_4 | eat_table_1, за eat_table_2)
    sc = g.mixs(wood(0.3), soot, 0.25)
    mb.cur = item("полица задняя", "stand")
    box(mb, ((shx0 + shx1) / 2, (sy_0 + sy_1) / 2, zs - 0.0175), (1, 0, 0), (0, 1, 0), (shx1 - shx0) / 2, 0.11, 0.0175, sc,
        0.006, nw=2)
    for bx in (shx0 + 0.09, shx1 - 0.12):
        mb.cur = item("кронштейн полицы", "wall")
        box(mb, (bx, sy_1 - 0.09, zs - 0.035 - 0.09), (1, 0, 0), (0, 1, 0), 0.015, 0.09, 0.09, sc, 0.004)
        tenon(mb, I, "B", bx, zs - 0.035 - 0.09, sy_1, sc)
    for k, bx in enumerate((shx0 + 0.35, shx0 + 0.85, shx0 + 1.35)):
        P["int_vessels"].cur = item("горшок на полице", "stand")
        pot(P["int_vessels"], bx, (sy_0 + sy_1) / 2, zs + 0.002, 0.075 + 0.01 * (k % 2), 0.15 + 0.02 * (k % 2), rng,
            g.hexs(POT if k % 2 else POT2), segs=7)
    info["shelf"] = dict(x=[shx0, shx1], y=[sy_0, sy_1], top=zs)

    # ================= мелочи: слово владельца 30.11 «ещё богаче убранство, ещё мелочей добавить» =================
    # жилая изба — плотно, но без свалки; всё стоит на опоре или висит на своей точке (проверка support)
    seat = zf + BH
    wcol = lambda: wood(rng.uniform(0.18, 0.32))      # noqa: E731  точёное дерево мисок, ложек, ковшей
    mbv, mbs = P["int_vessels"], P["int_storage"]
    birch = g.hexs(BIRCH)
    # --- полица на правой стене: между пряхой и sit_bench_1, кронштейны мимо голов сидящих, врублены шипом
    zs2 = zf + 1.52
    rx1 = I.face("R", zs2 - 0.22, zs2 + 0.30) - GAP
    rx0 = rx1 - 0.22
    ry0, ry1 = y_sp + 0.50, y_sp + 1.65
    sc2 = g.mixs(wood(0.3), soot, 0.25)
    mb = P["int_shelf"]
    mb.cur = item("полица правая", "stand")
    box(mb, ((rx0 + rx1) / 2, (ry0 + ry1) / 2, zs2 - 0.0175), (0, 1, 0), (-1, 0, 0), (ry1 - ry0) / 2, 0.11, 0.0175, sc2, 0.006,
        nw=2)
    for by in (y_sp + 0.62, y_sp + 1.53):
        mb.cur = item("кронштейн полицы", "wall")
        box(mb, (rx1 - 0.09, by, zs2 - 0.035 - 0.09), (1, 0, 0), (0, 1, 0), 0.09, 0.015, 0.09, sc2, 0.004)
        tenon(mb, I, "R", by, zs2 - 0.035 - 0.09, rx1, sc2)
    rxc = (rx0 + rx1) / 2
    mbv.cur = item("горшок на полице", "stand")
    pot(mbv, rxc, y_sp + 0.72, zs2 + 0.002, 0.085, 0.17, rng, g.hexs(POT))
    for k in range(3):                                            # стопка мисок: миска вложена в миску
        mbv.cur = item("миска в стопке", "stand")
        bowl(mbv, rxc, y_sp + 0.93, zs2 + 0.002 + 0.035 * k, 0.085, 0.045, rng, wcol())
    mbv.cur = item("корчажка на полице", "stand")
    pot(mbv, rxc, y_sp + 1.12, zs2 + 0.002, 0.09, 0.26, rng, g.hexs(POT2))
    mbv.cur = item("горшок на полице", "stand")
    pot(mbv, rxc, y_sp + 1.31, zs2 + 0.002, 0.075, 0.15, rng, g.hexs(POT))
    mbv.cur = item("ковш на полице", "stand")                 # в конце полицы, ручка — за край
    ladle(mbv, rxc, y_sp + 1.48, zs2 + 0.002, "y", rng, wcol())
    # --- задняя полица: между горшками миски, ковш, ложки, чашка
    syc = (sy_0 + sy_1) / 2
    for k in range(3):
        mbv.cur = item("миска в стопке", "stand")
        bowl(mbv, shx0 + 0.14, syc, zs + 0.002 + 0.035 * k, 0.085, 0.045, rng, wcol())
    mbv.cur = item("ковш на полице", "stand")
    ladle(mbv, shx0 + 0.53, syc, zs + 0.002, "x", rng, wcol())
    for k in range(2):
        mbv.cur = item("ложка", "stand")
        spoon(mbv, Vector((shx0 + 1.10, syc - 0.04 + 0.07 * k, zs + 0.008)), "x", rng, wcol())
    mbv.cur = item("чашка", "stand")
    bowl(mbv, shx0 + 1.51, syc, zs + 0.002, 0.07, 0.06, rng, g.hexs(POT2))
    # --- ковш на воде в кадке у двери
    mbv.cur = item("ковш в кадке", "stand")
    ladle(mbv, kx + 0.05, ky + 0.03, zf + 0.002 + 0.48, "x", rng, wcol())
    # --- зыбка на очепе: матицы нет — очеп привязан к передней стойке полатей, за печью; колыбель у тёплой печи
    mb = P["int_cradle"]
    yo = py0 + 0.10
    oA, oB = Vector((px1 - 0.06, yo, zf + 1.40)), Vector((px1 + 0.85, yo, zf + 1.64))
    mb.cur = item("очеп", "attach")
    log(mb, oA, oB, 0.03, rng, g.mixs(wood(0.5), soot, 0.2))
    cz = zf + 0.52
    cl, lnc = g.hexs("#C8A878"), g.hexs(SHIRT)
    mb.cur = item("зыбка", "hang")
    lathe(mb, oB.x, yo, cz, [(0, 0), (0.19, 0), (0.21, 0.04), (0.21, 0.23), (0.196, 0.23), (0.196, 0.07), (0, 0.06)], 12,
          [g.mixs(cl, (0, 0, 0), 0.25), cl, cl, g.mixs(cl, (1, 1, 1), 0.1), g.mixs(cl, (0, 0, 0), 0.2), lnc, lnc], rng, kx=1.9)
    hook = oB - Vector((0, 0, 0.022))
    for sxr in (-1, 1):
        for syr in (-1, 1):
            pr_ = Vector((oB.x + sxr * 0.30, yo + syr * 0.15, cz + 0.23))
            dv = hook - pr_
            ex_ = dv.normalized()
            ey_ = ex_.cross(Vector((0, 0, 1))).normalized()
            box(mb, (pr_ + hook) / 2, ex_, ey_, dv.length / 2, 0.004, 0.004, g.hexs(ROPE), 0.001)
    info["cradle"] = dict(center=[oB.x, yo, cz], hook=[oB.x, yo, oB.z])
    # --- травы, лук и рубаха на жерди вдоль задней стены, ниже среза лупы; жердь лежит на штырях, штыри врублены шипом
    mb = P["int_hanging"]
    zpl, rp = zf + 1.80, 0.022
    pbot = zpl - rp * math.cos(math.radians(30))                  # низ шестигранной жерди — плоская грань
    fbh = I.face("B", zpl - 0.40, zpl + 0.05) - GAP
    yp = fbh - 0.18
    pcl = wood(0.45)
    for px_ in (px1 + 0.24, (px1 + x_rf) / 2 + 0.3, x_rf + 0.09):
        mb.cur = item("штырь жерди", "wall")
        box(mb, (px_, (yp + fbh) / 2, pbot - 0.012), (0, 1, 0), (-1, 0, 0), (fbh - yp) / 2 + 0.01, 0.014, 0.014,
            g.mixs(pcl, dark, 0.2), 0.004)
        tenon(mb, I, "B", px_, pbot - 0.012, fbh, g.mixs(pcl, dark, 0.2))
    mb.cur = item("жердь для трав", "stand")
    pole(mb, (px1 + 0.09, yp, zpl), (x_rf + 0.24, yp, zpl), rp, pcl)
    for hx_, kind in ((-0.82, "herb"), (-0.57, "herb"), (-0.32, "herb"), (1.62, "onion")):
        if kind == "herb":
            hc = g.hexs(HERBS[rng.randrange(len(HERBS))])
            prof = [(0, -0.27), (0.045, -0.25), (0.06, -0.16), (0.03, -0.05), (0.012, -0.01), (0, 0)]
            cols = [hc, hc, g.mixs(hc, (1, 1, 1), 0.08), hc, g.hexs(ROPE), g.hexs(ROPE)]
        else:
            hc = g.hexs(ONION)
            prof = [(0, -0.30), (0.05, -0.27), (0.03, -0.22), (0.05, -0.17), (0.03, -0.12), (0.04, -0.07), (0, 0)]
            cols = [hc, hc, g.mixs(hc, (0, 0, 0), 0.25), hc, g.mixs(hc, (0, 0, 0), 0.25), hc, g.hexs(ROPE)]
        mb.cur = item("связка трав" if kind == "herb" else "связка лука", "hang")
        lathe(mb, hx_, yp, pbot - 0.001, prof, 6, cols, rng)
    shc = g.hexs(SHIRT)
    mb.cur = item("рубаха", "hang")
    box(mb, (2.10, yp - 0.012, pbot - 0.001 - 0.29), (1, 0, 0), (0, 0, 1), 0.22, 0.29, 0.008, shc, 0.003)
    box(mb, (2.10, yp - 0.012, pbot - 0.001 - 0.07), (1, 0, 0), (0, 0, 1), 0.34, 0.07, 0.009, g.mixs(shc, (0, 0, 0), 0.05), 0.003)
    # --- свита на грядке под краем полатей, между стойками; грядка лежит на штырях, вбитых в стойки
    xg, zg, rg = px1 + 0.06, zf + 1.30, 0.02
    gbot, gtop = zg - rg * math.cos(math.radians(30)), zg + rg * math.cos(math.radians(30))
    ym = (py0 + py1) / 2 + 0.10
    for yy_ in (py0 + 0.10, ym):
        mb.cur = item("штырь грядки", "attach")
        box(mb, (px1 + 0.025, yy_, gbot - 0.012), (1, 0, 0), (0, 1, 0), 0.05, 0.014, 0.014, wood(0.45), 0.004)
    mb.cur = item("грядка", "stand")
    pole(mb, (xg, py0 + 0.06, zg), (xg, ym + 0.04, zg), rg, wood(0.4))
    col = g.hexs(SVITA)
    mb.cur = item("свита", "hang")
    for sg in (-1, 1):
        ey_ = Vector((sg * 0.14, 0, -0.99)).normalized()
        top_ = Vector((xg + sg * 0.012, py0 + 0.875, gtop))
        box(mb, top_ + ey_ * 0.31, (0, 1, 0), ey_, 0.375, 0.31, 0.008, g.mixs(col, (0, 0, 0), 0.08 if sg > 0 else 0.0), 0.003)
    # --- у входа: вёдра под передней лавкой, серп на ней, топор у её края
    mb = P["int_tools"]
    nfl = int(math.ceil((x_rf - fx0) / 1.4))
    fleg = [fx0 + 0.08 + (x_rf - fx0 - 0.16) * k / nfl for k in range(nfl + 1)]
    yfc = (YFs + y_ff) / 2
    info["buckets"] = []
    for k, bx_ in enumerate(((fleg[0] + fleg[1]) / 2 - 0.20, (fleg[0] + fleg[1]) / 2 + 0.20)):
        mbv.cur = item("ведро", "stand")
        bucket(mbv, bx_, yfc + 0.01, zf + 0.002, 0.125, 0.27, rng, wood(0.32 + 0.06 * k), hoop)
        info["buckets"].append([bx_, yfc + 0.01])
    mb.cur = item("серп", "stand")
    v0, f0 = len(mb.V), len(mb.F)
    sk = Vector((fx0 + 0.15, yfc, seat + 0.006))
    log(mb, sk + Vector((-0.11, 0, 0.008)), sk + Vector((0.0, 0, 0.008)), 0.014, rng, wood(0.3))       # рукоять серпа
    ca_ = sk + Vector((0.05, -0.06, 0.0))
    th0 = math.atan2(sk.y - ca_.y, sk.x - ca_.x)
    pts_ = [ca_ + Vector((0.09 * math.cos(th0 - math.radians(36) * i), 0.09 * math.sin(th0 - math.radians(36) * i), 0.0))
            for i in range(7)]
    for a_, b_ in zip(pts_, pts_[1:]):
        dv = b_ - a_
        box(mb, (a_ + b_) / 2, dv.normalized(), Vector((-dv.y, dv.x, 0.0)).normalized(), dv.length / 2 + 0.004, 0.011, 0.003,
            g.hexs(IRON), 0.001)
    rest_on(mb, v0, f0, floor_z=seat)
    mb.cur = item("топор", "stand")
    v0, f0 = len(mb.V), len(mb.F)
    ab = Vector((fx0 + 0.36, y_ff + 0.22, zf + 0.002))
    at = Vector((fx0 + 0.30, y_ff + 0.012, seat - 0.025))
    log(mb, ab + Vector((0, 0, 0.05)), at, 0.017, rng, wood(0.35))                                     # топорище
    dax = (at - ab).normalized()
    exa = (Vector((1, 0, 0)) - dax * dax.x).normalized()
    box(mb, ab + Vector((0, 0, 0.055)) + exa * 0.04, exa, dax, 0.075, 0.045, 0.016, g.hexs(IRON), 0.004)  # топор обухом вниз
    rest_on(mb, v0, f0, floor_z=zf)
    # --- ларь с коробом под полатями (короб между железными полосами), короб и лукошки под лавками
    lc0 = Vector((x_lf + 0.65, y_bf - 0.32, zf + 0.002))       # за свесом спящего на левой лавке, до объёма sit_bench_3
    mbs.cur = item("ларь", "stand")
    lar(mbs, lc0, 0.50, 0.46, 0.48, wood(0.5))
    mbs.cur = item("короб на ларе", "stand")
    korob(mbs, lc0 + Vector((0.0, 0, 0.48 + 0.002)), "x", 0.26, 0.22, 0.20, birch)
    rln = int(math.ceil((y_bf - YF) / 1.4))
    rleg = [YF + 0.08 + (y_bf - YF - 0.16) * k / rln for k in range(rln + 1)]
    mbs.cur = item("короб под лавкой", "stand")
    korob(mbs, Vector((x_rf + 0.22, (rleg[1] + rleg[2]) / 2, zf + 0.002)), "y", 0.34, 0.26, 0.24, birch)
    mbs.cur = item("лукошко с ягодой", "stand")
    lukoshko(mbs, x_rf + 0.22, (rleg[2] + rleg[3]) / 2, zf + 0.002, 0.13, 0.20, rng, BERRY)
    bln = int(math.ceil((XR - XL) / 1.4))
    bleg = [XL + 0.08 + (XR - XL - 0.16) * k / bln for k in range(bln + 1)]
    mbs.cur = item("лукошко с зерном", "stand")
    lukoshko(mbs, (bleg[2] + bleg[3]) / 2, y_bf + 0.22, zf + 0.002, 0.14, 0.22, rng, GRAIN)
    # --- овчина на правой лавке между пряхой и sit_bench_1 (на местах лёжа она подняла бы лежанку)
    P["int_skins"].cur = item("овчина", "stand")
    fleece(P["int_skins"], x_rf, XR - 0.01, y_sp + 0.33, y_sp + 0.87, seat, rng)
    info["korchaga"] = [sx1 + 0.20, sy1 - 0.25]
    # --- охапка колотых дров у правого бока печи: нижние три на полу, верхние два в ложбинах — укладка лучом
    low = []
    for k in range(5):
        lay, col_ = (0, k) if k < 3 else (1, k - 3)
        yy_ = fl["F"] + 1.80 + 0.10 * col_ + 0.05 * lay
        x0_ = sx1 + 0.05 + rng.uniform(-0.01, 0.01)
        mbs.cur = item("полено", "stand")
        v0, f0 = len(mbs.V), len(mbs.F)
        g.add_log(mbs, (x0_, yy_, zf + 0.10 + 0.10 * lay), (x0_ + 0.28 + rng.uniform(-0.02, 0.02), yy_, zf + 0.10 + 0.10 * lay),
                  rng.uniform(0.045, 0.055), rng, segs=5, mids=(), taper=0.04, wobble=0.004, sag=0.0, lump=0.04,
                  col_side=wood(rng.uniform(0.05, 0.25)), col_end=g.hexs(g.PAL["end_grain"]),
                  col_heart=g.mixs(g.hexs(g.PAL["end_grain"]), dark, 0.3), col_ring=g.hexs(g.PAL["end_grain"]), dome=0.004)
        bv = None if not low else BVHTree.FromPolygons([tuple(v) for v in mbs.V], [tuple(f) for f in low])
        rest_on(mbs, v0, f0, bvh=bv, floor_z=zf)
        if lay == 0:
            low += mbs.F[f0:]
    # коридоры с запасом на тело (§16: радиус около 0,3 м): осевые линии в плане, трубка радиуса 0,3 м свободна
    F_, dcx = fl["F"], (I.door_l + I.door_r) / 2
    info["corridors"] = [
        dict(name="дверь", pts=[[dcx, F_ - 0.15], [dcx, F_ + 0.40]]),
        dict(name="от двери за печь", pts=[[dcx, F_ + 0.40], [dcx + 0.20, F_ + 0.75], [sx1 + 0.42, F_ + 1.15], [sx1 + 1.10, F_ + 1.30]]),
        dict(name="середина до стола", pts=[[sx1 + 1.10, F_ + 1.30], [(tx0 + tx1) / 2, ty0 - 0.40]]),
        dict(name="у правой лавки", pts=[[x_rf - 0.62, y_sp + 0.52], [x_rf - 0.62, ty0 - 0.38]]),
        dict(name="у задней лавки", pts=[[px1 + 0.36, y_bf - 0.62], [tx0 - 0.34, y_bf - 0.62]]),
    ]
    info["step"] = dict(x=[I.door_l + 0.15, dcx, I.door_r - 0.15], y=[F_ + 0.05, F_ + 0.30, F_ + 0.55])

    info["door_box"] = [I.door_l + 0.01, I.door_r - 0.01, -(I.axis + 0.2), fl["F"] + DOOR_DEPTH, zf + 0.005, I.door_top - 0.012]
    return P, anchors, lights, info, items


def build_soot(I, zf):
    """Оболочка копоти по внутренним граням брёвен этой избы: брёвна выше SOOT_FROM над полом, сдвиг SOOT_OFF по
    нормали. Цвет — цвет бревна (с его затенением), уведённый в копоть, выше — темнее. По стене на узел."""
    out = {s: g.MB(101 + i) for i, s in enumerate("FBLR")}
    maps = {s: {} for s in "FBLR"}
    zthr = zf + SOOT_FROM
    inward = {"R": (-1.0, 0.0), "L": (1.0, 0.0), "B": (0.0, -1.0), "F": (0.0, 1.0)}
    span = I.axis - 0.12
    sl = g.lin(g.hexs(SOOT))
    mean = I.mean if isinstance(I.mean, (tuple, list)) else (I.mean,) * 3
    for tri in I.T:
        pid = int(I.piece[tri[0]])
        s = I.side.get(pid)
        if s is None or I.pz[pid] < zthr:
            continue
        P0, P1, P2 = I.V[tri[0]], I.V[tri[1]], I.V[tri[2]]
        n = np.cross(P1 - P0, P2 - P0)
        ln = float(np.linalg.norm(n))
        if ln < 1e-12:
            continue
        n /= ln
        c = (P0 + P1 + P2) / 3
        iw = inward[s]
        if n[0] * iw[0] + n[1] * iw[1] < 0.25:
            continue
        along, across = (abs(c[1]), abs(c[0])) if s in "RL" else (abs(c[0]), abs(c[1]))
        if along > span or across > I.axis or c[2] > I.wall_top + 0.05:     # фронтоны лупа всё равно срезает
            continue
        mb, mp = out[s], maps[s]
        idx = []
        for vi in tri:
            vi = int(vi)
            if vi not in mp:
                p = I.V[vi] + I.N[vi] * SOOT_OFF
                base = [g.s2l(float(x)) * m for x, m in zip(I.C[vi], mean)]
                dd = 0.86 + 0.11 * smooth(zthr - 0.1, zf + 2.0, float(p[2]))
                mp[vi] = len(mb.V)
                mb.V.append(Vector(tuple(float(x) for x in p)))
                mb.C.append(tuple(b * (1 - dd) + s_ * dd for b, s_ in zip(base, sl)))
                mb.P.append(0)
            idx.append(mp[vi])
        mb.f(*idx, smooth=True)
    return out


def bake_ao_occ(groups, occ_V, occ_T, samples=32, max_dist=0.9, bias=0.012):
    """Затенение в вершины своими лучами по BVH (как vgeo.bake_ao), но заслоняют ещё и брёвна избы."""
    V, F, offs = [], [], []
    for mb in groups:
        offs.append(len(V))
        V += [tuple(p) for p in mb.V]
        F += [tuple(i + offs[-1] for i in f) for f in mb.F]
    nmy, nfy = len(V), len(F)
    V += [tuple(map(float, p)) for p in occ_V]
    F += [tuple(int(i) + nmy for i in t) for t in occ_T]
    bvh = BVHTree.FromPolygons(V, F)
    N = [Vector() for _ in range(nmy)]
    for f in F[:nfy]:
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
        out = []
        for li in range(len(mb.V)):
            vi = offs[gi] + li
            n = N[vi].normalized() if N[vi].length > 1e-9 else Vector((0, 0, 1))
            t = n.cross(Vector((0, 0, 1)) if abs(n.z) < 0.9 else Vector((1, 0, 0))).normalized()
            b = n.cross(t)
            org = Vector(V[vi]) + n * bias
            q = V[vi]
            ang = ((int(round(q[0] * 1000)) * 73856093 ^ int(round(q[1] * 1000)) * 19349663 ^
                    int(round(q[2] * 1000)) * 83492791) % 100003) * (TAU / 100003)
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


def make_scene(I, A, name):
    """Собрать убранство в пустой сцене: сетки, затенение, пустые узлы. Возвращает объекты для экспорта и данные."""
    t0 = time.perf_counter()
    parts, anchors, lights, info, items = build(I, A)
    soot = build_soot(I, A.floor)
    t1 = time.perf_counter()
    occ = [i for i in range(len(I.T)) if I.stage.get(int(I.piece[I.T[i][0]]), "?") not in HIDE_CUT]
    groups = [parts[k] for k in PARTS]
    ao = bake_ao_occ(groups, I.V, I.T[occ])
    for mb, kk in zip(groups, ao):
        for i, k in enumerate(kk):
            f = 0.34 + 0.66 * max(0.0, k)
            mb.C[i] = tuple(c * f for c in mb.C[i])
    t2 = time.perf_counter()
    mat = g.make_material("mat_int_vcol")
    root = g.make_root(name)
    objs = [root]
    for i, k in enumerate(PARTS):                 # номер предмета — в первом UV (u), номер части — во втором
        mb = parts[k]
        mb.UV = [((float(mb.P[f[0]]), 0.0),) * len(f) for f in mb.F]
        mb.P = [i] * len(mb.V)
    for i, s in enumerate("FBLR"):
        soot[s].P = [i] * len(soot[s].V)
    objs.append(g.make_object(name + "_mesh", g.merge_mb([parts[k] for k in PARTS]), mat, root, uv=True, piece_uv=True))
    objs.append(g.make_object(name + "_soot", g.merge_mb([soot[s] for s in "FBLR"]), mat, root, piece_uv=True))
    for a in anchors + lights:
        e = g.make_root(a["name"])
        e.parent = root
        e.empty_display_type = "ARROWS"
        e.empty_display_size = 0.3
        e.location = a["pos"]
        e.rotation_euler = (0.0, 0.0, math.atan2(a["fwd"][0], -a["fwd"][1]))   # −Y Blender (= +Z glTF) — вперёд
        objs.append(e)
    groups_all = groups + [soot[s] for s in "FBLR"]
    hp, hc = g.geom_hashes(groups_all)
    return dict(name=name, items=items, objs=objs, parts=parts, soot=soot, anchors=anchors, lights=lights, info=info, mat=mat,
                hashes=dict(positions_faces=hp, vertex_colors=hc),
                seconds=dict(geometry=round(t1 - t0, 2), ao=round(t2 - t1, 2)))


# ================================================================ проверки — по готовому GLB
def read_glb(path):
    G = GR.GLB(path)
    W = GR.world_mats(G)
    meshes, nodes, mesh_tris, items_geo = {}, {}, {}, {}
    for i, n in enumerate(G.js["nodes"]):
        M = W[i]
        if "mesh" in n:
            d = GR.mesh_data(G, i)
            Pg = d["P"] @ M[:3, :3].T + M[:3, 3]
            Vb = np.stack([Pg[:, 0], -Pg[:, 2], Pg[:, 1]], 1)
            pr = G.js["meshes"][n["mesh"]]["primitives"][0]
            pid = np.rint(G.acc(pr["attributes"]["TEXCOORD_1"])[:, 0]).astype(int)
            names = list(PARTS) if n["name"].endswith("_mesh") else ["int_soot_" + SIDES[s] for s in "FBLR"]
            mesh_tris[n["name"]] = int(len(d["tri"]))
            iid = np.rint(G.acc(pr["attributes"]["TEXCOORD_0"])[:, 0]).astype(int) if "TEXCOORD_0" in pr["attributes"] \
                else np.zeros(len(Vb), int)
            for k, nm in enumerate(names):          # части — по номеру во втором UV
                tri = d["tri"][pid[d["tri"][:, 0]] == k]
                used = np.unique(tri)
                remap = np.full(len(Vb), -1, int)
                remap[used] = np.arange(len(used))
                meshes[nm] = dict(V=Vb[used], T=remap[tri], I=iid[used])
            if n["name"].endswith("_mesh"):         # предметы — по номеру в первом UV
                for k in sorted(set(int(x) for x in iid)):
                    tri = d["tri"][iid[d["tri"][:, 0]] == k]
                    used = np.unique(tri)
                    remap = np.full(len(Vb), -1, int)
                    remap[used] = np.arange(len(used))
                    items_geo[k] = dict(V=Vb[used], T=remap[tri])
        else:
            f = M[:3, :3] @ np.array([0.0, 0.0, 1.0])
            t = M[:3, 3]
            nodes[n.get("name", "")] = dict(pos_g=t, fwd_g=f, pos=np.array([t[0], -t[2], t[1]]),
                                            fwd=np.array([f[0], -f[2], f[1]]))
    return G, meshes, nodes, mesh_tris, items_geo


def furniture(meshes):
    return [k for k in meshes if k.startswith("int_") and not k.startswith("int_soot")]


_SKIP_WALL = set()


def check_walls(meshes, ib, axis, skip=None):
    """Убранство не в брёвнах (зазор ≥ 1 см); шипы креплений (предметы wall) не в счёт — их держит проверка опоры."""
    skip = _SKIP_WALL if skip is None else skip
    worst, bad, where = 1e9, 0, ""
    for k in furniture(meshes):
        ids = meshes[k].get("I")
        for vi, v in enumerate(meshes[k]["V"]):
            if ids is not None and int(ids[vi]) in skip:
                continue
            pv = Vector(tuple(float(x) for x in v))
            loc, nrm, _, dist = ib.find_nearest(pv)
            inside = (pv - loc).dot(nrm) < 0.0 or abs(v[0]) > axis or abs(v[1]) > axis
            dd = -dist if inside else dist
            if dd < MIN_GAP:
                bad += 1
            if dd < worst:
                worst, where = dd, k
    return dict(ok=bad == 0, value=round(worst, 4), bad_vertices=bad, worst_part=where)


def check_door(meshes, box_):
    n_in, parts_in = 0, []
    for k, m in meshes.items():
        V, T = m["V"], m["T"]
        pts = np.concatenate([V, V[T].mean(1), (V[T[:, 0]] + V[T[:, 1]]) / 2, (V[T[:, 1]] + V[T[:, 2]]) / 2,
                              (V[T[:, 2]] + V[T[:, 0]]) / 2])
        msk = ((pts[:, 0] > box_[0]) & (pts[:, 0] < box_[1]) & (pts[:, 1] > box_[2]) & (pts[:, 1] < box_[3]) &
               (pts[:, 2] > box_[4]) & (pts[:, 2] < box_[5]))
        if msk.any():
            n_in += int(msk.sum())
            parts_in.append(k)
    return dict(ok=n_in == 0, value=n_in, parts=parts_in)


def furn_bvh(meshes, keys=None):
    keys = keys or furniture(meshes)
    Vs, Ts, off = [], [], 0
    for k in keys:
        Vs.append(meshes[k]["V"])
        Ts.append(meshes[k]["T"] + off)
        off += len(meshes[k]["V"])
    V, T = np.concatenate(Vs), np.concatenate(Ts)
    return BVHTree.FromPolygons([tuple(map(float, p)) for p in V], [tuple(int(x) for x in t) for t in T])


def check_anchors(meshes, nodes, plan, zf):
    fb = furn_bvh(meshes)

    def down(q, zs, maxd=2.5):
        h = fb.ray_cast(Vector((float(q[0]), float(q[1]), zs)), Vector((0, 0, -1)), maxd)
        return None if h[0] is None else h[0].z

    def free_up(q, z0, dist):
        return fb.ray_cast(Vector((float(q[0]), float(q[1]), z0)), Vector((0, 0, 1)), dist)[0] is None

    seat, tz = zf + AN.BENCH["height"], zf + AN.TABLE["height"]
    rows, ok_all = [], True
    for a in plan:
        nd, why = nodes.get(a["name"]), []
        if nd is None:
            rows.append(dict(name=a["name"], ok=False, why=["нет узла в GLB"]))
            ok_all = False
            continue
        p, f = nd["pos"], nd["fwd"]
        lf = np.array([-f[1], f[0], 0.0])
        at = lambda dl, df: p + lf * dl + f * df       # noqa: E731
        if abs(f[2]) > 1e-4 or abs(float(np.dot(f[:2], np.array(a["fwd"][:2]))) - 1.0) > 1e-4:
            why.append("поворот не тот или ось +Z не по горизонтали")
        if a["pose"] in ("sit", "eat", "spin"):
            if abs(p[2] - zf) > 0.005:
                why.append("точка не на полу: %+.3f м" % (p[2] - zf))
            h = down(at(0, 0), p[2] + 0.30)
            if h is None or abs(h - p[2]) > 0.015:
                why.append("под точкой нет пола")
            for dl in ((-0.22, 0.0, 0.22) if a["pose"] != "spin" else (-0.22, 0.0)):
                h = down(at(dl, -0.10), seat + 0.10)
                if h is None or abs(h - seat) > 0.006:
                    why.append("за точкой нет сиденья на %.2f м (сбоку %+.2f)" % (AN.BENCH["height"], dl))
            h = down(at(0, -0.03), seat + 0.10)
            if h is None or abs(h - seat) > 0.006:
                why.append("край сиденья дальше 3 см за точкой")
            h = down(at(0, 0.03), seat + 0.10)
            if h is not None and h > seat - 0.05:
                why.append("сиденье выступает за точку")
            if a["pose"] == "eat":
                h = down(at(0, AN.TABLE["gap"] + 0.03), tz + 0.10)
                if h is None or abs(h - tz) > 0.006:
                    why.append("стола нет за %.2f м перед точкой" % AN.TABLE["gap"])
                h = down(at(0, AN.TABLE["gap"] - 0.03), tz + 0.10)
                if h is not None and h > tz - 0.05:
                    why.append("стол ближе %.2f м" % AN.TABLE["gap"])
                h = down(at(0, AN.TABLE["bowl_z"]), tz + 0.4)
                if h is None or h < tz + 0.01:
                    why.append("нет миски на %.2f м" % AN.TABLE["bowl_z"])
            if a["pose"] == "spin":
                h = down(at(AN.DISTAFF["x"], AN.DISTAFF["z"]), zf + 1.6)
                if h is None or abs(h - (zf + AN.DISTAFF["blade_top"])) > 0.01:
                    why.append("верх лопасти прялки не на %.2f м" % AN.DISTAFF["blade_top"])
        else:
            s = zf + (AN.BENCH["height"] if a["place"] == "bench" else AN.POLATI["height"])
            if abs(p[2] - s) > 0.005:
                why.append("точка не на верхе лежанки: %+.3f м" % (p[2] - s))
            for df in (-0.90, -0.60, -0.30, 0.0, 0.30, 0.60, 0.80):
                for dl in (0.0,):
                    q = at(dl, df)
                    h = down(q, s + 0.25)
                    if h is None or abs(h - s) > 0.010:
                        why.append("лежанка кончается: вдоль %+.2f, вбок %+.2f" % (df, dl))
                    elif not free_up(q, s + 0.02, 0.32):
                        why.append("над телом тесно: вдоль %+.2f" % df)
        rows.append(dict(name=a["name"], ok=not why, why=why))
        ok_all &= not why
    return dict(ok=ok_all, value=sum(r["ok"] for r in rows), of=len(rows), rows=rows)


def check_apart(nodes, plan, zf):
    """Места не налезают друг на друга: прямоугольник в плане (сидит: сиденье и ноги; лежит: тело) и полоса высот."""
    fps = []
    for a in plan:
        nd = nodes.get(a["name"])
        if nd is None:
            continue
        p, f = nd["pos"], nd["fwd"]
        lf = (-f[1], f[0])
        if a["pose"] == "sleep":
            dl, d0, d1, z0, z1 = 0.25, -0.95, 0.85, p[2], p[2] + 0.35
        else:
            dl, d0, d1, z0, z1 = AN.SEAT_WIDTH / 2 - 0.025, -0.40, 0.30, zf, zf + 1.3
        cs = [(p[0] + lf[0] * sl + f[0] * sd, p[1] + lf[1] * sl + f[1] * sd) for sl, sd in ((-dl, d0), (dl, d0), (dl, d1), (-dl, d1))]
        fps.append((a["name"], cs, z0, z1))

    def overlap(A_, B_):
        for poly in (A_, B_):
            for i in range(4):
                ex, ey = poly[(i + 1) % 4][0] - poly[i][0], poly[(i + 1) % 4][1] - poly[i][1]
                ax = (-ey, ex)
                pa = [x * ax[0] + y * ax[1] for x, y in A_]
                pb = [x * ax[0] + y * ax[1] for x, y in B_]
                if max(pa) <= min(pb) + 1e-6 or max(pb) <= min(pa) + 1e-6:
                    return False
        return True

    clash = []
    for i in range(len(fps)):
        for j in range(i + 1, len(fps)):
            if fps[i][3] > fps[j][2] and fps[j][3] > fps[i][2] and overlap(fps[i][1], fps[j][1]):
                clash.append([fps[i][0], fps[j][0]])
    return dict(ok=not clash, value=len(clash), pairs=clash)


def check_lights(meshes, nodes, info):
    why = []
    st = nodes.get("light_stove_mouth")
    sb = furn_bvh(meshes, ["int_stove"])
    if st is None:
        why.append("нет light_stove_mouth")
    else:
        p, f = Vector(tuple(st["pos"])), Vector(tuple(st["fwd"]))
        if sb.ray_cast(p, f, 0.6)[0] is not None:
            why.append("устье закрыто: луч наружу упёрся в печь")
        h = sb.ray_cast(p, -f, 0.40)
        if h[0] is None:
            why.append("точка не в устье: за ней нет печи")
        s = info["stove"]
        if not (s["x"][0] < p.x < s["x"][1] and s["y"][0] < p.y < s["y"][1] and s["zb"] < p.z < s["zb"] + 0.35):
            why.append("точка вне печи")
    lu = nodes.get("light_luchina")
    if lu is None:
        why.append("нет light_luchina")
    else:
        dmin = float(np.min(np.linalg.norm(meshes["int_light"]["V"] - lu["pos"], axis=1)))
        if dmin > 0.02:
            why.append("точка лучины не на конце лучины: %.3f м" % dmin)
    return dict(ok=not why, value=len(why), why=why)


def check_soot(meshes, ib):
    worst, n = 0.0, 0
    for k in meshes:
        if k.startswith("int_soot"):
            for v in meshes[k]["V"]:
                dist = ib.find_nearest(Vector(tuple(float(x) for x in v)))[3]
                worst = max(worst, dist)
                n += 1
    return dict(ok=n > 0 and worst <= 0.012, value=round(worst, 4), vertices=n)


def check_floor(meshes, zf):
    lo = min(float(meshes[k]["V"][:, 2].min()) for k in furniture(meshes) if k != "int_floor")
    lf = float(meshes["int_floor"]["V"][:, 2].min())
    return dict(ok=lo >= zf - 0.001 and lf >= zf - 0.101, value=round(lo - zf, 4), floor_skirt=round(lf - zf, 4))


def check_windows(meshes, windows, axis):
    """В щели волокового окна нет ни вершины, ни середины грани копоти. Смотрим середину щели: ±6 см от оси окна по
    высоте, без 3 см у торцов брёвен — края брёвен над и под окном (провис, разброс толщины) туда не дотягиваются."""
    n_in, bad = 0, []
    for w in windows:
        k = 0 if w["side"] in "RL" else 1
        zc = (w["z"][0] + w["z"][1]) / 2
        a0, a1, z0, z1 = w["along"][0] + 0.03, w["along"][1] - 0.03, zc - 0.06, zc + 0.06
        for nm, m in meshes.items():
            if not nm.startswith("int_soot") or not len(m["T"]):
                continue
            V, T = m["V"], m["T"]
            pts = np.concatenate([V, V[T].mean(1)])
            msk = ((pts[:, 1 - k] > a0) & (pts[:, 1 - k] < a1) & (pts[:, 2] > z0) & (pts[:, 2] < z1) &
                   (pts[:, k] * (-1.0 if w["side"] in "LF" else 1.0) > axis - 0.30))     # только своя стена
            n_in += int(msk.sum())
            for q in pts[msk][:4]:
                bad.append([SIDES[w["side"]], nm] + [round(float(x), 3) for x in q])
    return dict(ok=n_in == 0 and len(windows) > 0, value=n_in, windows=len(windows), points=bad)


VOX, VMARGIN = 0.04, 0.02
BODY_WALL = VOX / 2      # кожа позы от бревна не ближе 2 см — та же мера, что прежде у центра воксела, теперь по самой коже
ON_BED = 0.030           # лёжа тело и покрывало не дальше 3 см за край своей лежанки (poses_build.ON_BENCH_MM)
COVER_IN = 0.002         # покрывало в своей лежанке не глубже 2 мм (poses_build.COVER_BENCH_MM)
LIE_IN = 0.010           # тело лёжа в своей лежанке не глубже 1 см (poses_build.LIE_TOL)
SPIN_DRAFTS, KUDEL_HOLD, KUDEL_REACH = 2, 0.15, 0.12    # пряха (poses_build): 2 тяги за клип, «держит» — 0…0,15 тяги, до кудели ≤ 12 см
KUDEL_OFF = 0.035        # кудель убранства — на 3,5 см ближе к пряхе, чем ось лопасти
BLADE_W = 0.14           # ширина лопасти прялки — как poses.BLADE["width"] (поза проверена против этой коробки)
POSE_CLIPS = {"sit": "anm_sit_bench-loop", "eat": "anm_eat_table-loop", "spin": "anm_spin_bench-loop",
              "sleep": "anm_sleep_bench-loop"}
POSE_PROPS = {"eat": ("prop_spoon",), "spin": ("prop_spindle",), "sleep": ("prop_blanket",)}


def _enc(k):
    k = np.asarray(k, np.int64) + 512
    return (k[:, 0] << 20) | (k[:, 1] << 10) | k[:, 2]


def _dec(e):
    return np.stack([(e >> 20) & 1023, (e >> 10) & 1023, e & 1023], 1).astype(np.int64) - 512


def pose_volumes():
    """Объём места — из настоящих поз (art/anim/out/chr_man.glb, а если есть — и chr_woman.glb, объединением): кожа
    клипа в осях клипа (Root стоит в точке места: x — влево, y — вверх, z — вперёд), каждый 3-й кадр; тело (узлы chr_*),
    у своей позы — ложка, веретено или одеяло; ноша на Prop не в счёт. Вокселы 4 см, запас 2 см."""
    files = [f for f in (os.path.join(ANIM, "out", "chr_man.glb"), os.path.join(ANIM, "out", "chr_woman.glb"))
             if os.path.exists(f)]
    offs = np.array([[0, 0, 0]] + [[sg * VMARGIN * (i == j) for j in range(3)] for i in range(3) for sg in (1, -1)])
    acc = {k: [] for k in POSE_CLIPS}
    raw = {k: [] for k in POSE_CLIPS}        # кожа как есть (оси клипа) и признак «своя вещь» — для точных проверок
    tips = []                                # пряха: кончик пальцев левой в фазе «держит», оси клипа
    frames = {k: 0 for k in POSE_CLIPS}
    for path in files:
        gl = GR.GLB(path)
        names = gl.names()
        anims = gl.animations()
        k_tip = 1.0 if os.path.basename(path) == "chr_man.glb" else None    # кончик — по мужчине 1,70, как в poses_build
        for pose, clip in POSE_CLIPS.items():
            if clip not in anims:
                continue
            nodes_ = [i for i, n in enumerate(gl.js["nodes"]) if "skin" in n and "mesh" in n and
                      (names[i].startswith("chr_") or names[i] in POSE_PROPS.get(pose, ()))]
            an = anims[clip]
            times = sorted({float(t) for ch in an.values() for v in ch.values() for t in v[0]})
            for t in times[::3]:
                W = GR.world_mats(gl, an, t)
                for ni in nodes_:
                    P = GR.skinned_positions(gl, ni, W)[0]
                    for o in offs:
                        acc[pose].append(_enc(np.floor((P + o) / VOX)))
                    raw[pose].append((P, np.full(len(P), names[ni] in POSE_PROPS.get(pose, ()))))
                frames[pose] += 1
            if pose == "spin" and k_tip is not None and "LeftHand" in names:
                hi = names.index("LeftHand")
                for t in times:              # как poses_build: LeftHand + ось Y кисти × 0,15, тяга — доля клипа × число тяг
                    if (t / times[-1] * SPIN_DRAFTS) % 1.0 < KUDEL_HOLD:
                        W = GR.world_mats(gl, an, t)
                        tips.append(W[hi][:3, 3] + W[hi][:3, 1] * (0.15 * k_tip))
    pts, prop = {}, {}
    for k, lst in raw.items():               # кадры почти одинаковы: точки ближе 1 мм друг к другу — одна (первая)
        if lst:
            P = np.concatenate([x[0] for x in lst])
            M = np.concatenate([x[1] for x in lst])
            _, idx = np.unique(np.round(P / 0.001).astype(np.int64), axis=0, return_index=True)
            idx.sort()
            pts[k], prop[k] = P[idx], M[idx]
    fit = {}
    if "sleep" in pts:                       # лежащий: полуширина кожи с покрывалом и низ свеса за краем лежанки
        Ps = pts["sleep"]
        half = float(np.abs(Ps[:, 0]).max())
        out_ = np.abs(Ps[:, 0]) > AN.BENCH["depth"] / 2
        fit = dict(half_m=round(half, 4), up_m=round(float(Ps[:, 1].max()), 4),
                   flap_low_m=round(float(Ps[out_, 1].min()) if out_.any() else 0.0, 4))
    vols = {k: (np.unique(np.concatenate(v)) if v else np.zeros(0, np.int64)) for k, v in acc.items()}
    ext = {}
    for k, v in vols.items():
        if len(v):
            c = (_dec(v) + 0.5) * VOX
            ext[k] = dict(left_x=[round(float(c[:, 0].min()), 2), round(float(c[:, 0].max()), 2)],
                          up_y=[round(float(c[:, 1].min()), 2), round(float(c[:, 1].max()), 2)],
                          fwd_z=[round(float(c[:, 2].min()), 2), round(float(c[:, 2].max()), 2)])
    return dict(vols=vols, files=[rel(f) for f in files], frames=frames, voxels={k: int(len(v)) for k, v in vols.items()},
                extent_m=ext, pts=pts, prop=prop, tips=np.array(tips).reshape(-1, 3), sleep_fit=fit)


def _items_bvh(meshes):
    keys = [k for k in furniture(meshes) if len(meshes[k]["T"])]
    Vs, Ts, fit, off = [], [], [], 0
    for k in keys:
        m = meshes[k]
        Vs.append(m["V"])
        Ts.append(m["T"] + off)
        fit.extend(int(m["I"][t[0]]) for t in m["T"])
        off += len(m["V"])
    V, T = np.concatenate(Vs), np.concatenate(Ts)
    return BVHTree.FromPolygons([tuple(map(float, q)) for q in V], [tuple(int(x) for x in t) for t in T]), fit


def own_items(meshes, nodes, a, zf, reg, fb=None, fit=None):
    """Своё у места: опора позы (лавка, полати, стол — лучом вниз), пол под ногами, своя миска у едока, своя прялка пряхи."""
    if fb is None:
        fb, fit = _items_bvh(meshes)
    nd = nodes[a["name"]]
    p, f = nd["pos"], nd["fwd"]
    ex = {i for i, it in enumerate(reg) if it["kind"] == "base"}

    def hit(q, z0):
        h = fb.ray_cast(Vector((float(q[0]), float(q[1]), z0)), Vector((0, 0, -1)), 3.0)
        if h[0] is not None:
            ex.add(fit[h[2]])
    seat, tz = zf + AN.BENCH["height"], zf + AN.TABLE["height"]
    if a["pose"] == "sleep":            # своя опора — вся стопка под лежащим: постель и настил полатей (точно — sleep_bed)
        for df in (-0.6, 0.0, 0.6):
            ex.update(_under(fb, fit, p + f * df, p[2] + 0.30, 0.45))
    else:
        for df in (-0.10, -0.25):
            hit(p + f * df, seat + 0.10)
    if a["pose"] == "eat":
        hit(p + f * (AN.TABLE["gap"] + 0.05), tz + 0.10)
        hit(p + f * AN.TABLE["bowl_z"], tz + 0.40)
    if a["pose"] == "spin":
        ex |= {i for i, it in enumerate(reg) if it["name"] in ("прялка", "веретено")}
    return ex


def place_world(PV, nd, pose):
    """Вокселы места в мире (те же 4 см) — для пересечений мест-соседей."""
    v = PV["vols"][pose]
    if not len(v):
        return np.zeros(0, np.int64)
    c = (_dec(v) + 0.5) * VOX
    p, f = nd["pos"], nd["fwd"]
    lf = np.array([-f[1], f[0], 0.0])
    up = np.array([0.0, 0.0, 1.0])
    w = p[None, :] + c[:, 0:1] * lf[None, :] + c[:, 1:2] * up[None, :] + c[:, 2:3] * f[None, :]
    return np.unique(_enc(np.floor(w / VOX)))


def face_points(V, T, step=0.02):
    """Вершины и точки по каждой грани с шагом не больше step (барицентрическая сетка по длинной стороне): большая
    грань без вершин внутри объёма тоже попадёт. Возвращает точки и номер грани у каждой (−1 — вершина)."""
    V = np.asarray(V, float)
    T = np.asarray(T, int)
    out, tri = [V], [np.full(len(V), -1)]
    if len(T):
        a, b, c = V[T[:, 0]], V[T[:, 1]], V[T[:, 2]]
        L = np.maximum(np.maximum(np.linalg.norm(b - a, axis=1), np.linalg.norm(c - b, axis=1)), np.linalg.norm(a - c, axis=1))
        n = np.maximum(1, np.ceil(L / step).astype(int))
        for k in np.unique(n):
            sel = np.where(n == k)[0]
            ij = np.array([(i, j) for i in range(k + 1) for j in range(k + 1 - i)], float) / k
            P = a[sel, None, :] + (b[sel] - a[sel])[:, None, :] * ij[None, :, 0:1] + (c[sel] - a[sel])[:, None, :] * ij[None, :, 1:2]
            out.append(P.reshape(-1, 3))
            tri.append(np.repeat(sel, len(ij)))
    return np.concatenate(out), np.concatenate(tri)


def check_places(meshes, nodes, plan, zf, PV=None, reg=None):
    """Места людей свободны — по объёмам настоящих поз (pose_volumes): ни вершины, ни середины грани убранства в объёме
    места. Не в счёт своё: опора позы (лавка, полати, стол), пол под ногами, своя миска, своя прялка пряхи."""
    PV = PV or _PV
    reg = reg or _REG
    fb, fit = _items_bvh(meshes)
    keys = [k for k in furniture(meshes) if len(meshes[k]["T"])]
    pts_l, pit_l = [], []
    for k in keys:
        m = meshes[k]
        P_, tr_ = face_points(m["V"], m["T"])
        it_ = np.empty(len(P_), int)
        nv = len(m["V"])
        it_[:nv] = m["I"]
        it_[nv:] = m["I"][m["T"][tr_[nv:], 0]]
        pts_l.append(P_)
        pit_l.append(it_)
    pts, pit = np.concatenate(pts_l), np.concatenate(pit_l)
    bad, rows = 0, []
    for a in plan:
        nd = nodes.get(a["name"])
        vol = PV["vols"].get(a["pose"])
        if nd is None or vol is None or not len(vol):
            rows.append([a["name"], "нет объёма позы", 0])
            bad += 1
            continue
        p, f = nd["pos"], nd["fwd"]
        lf = np.array([-f[1], f[0], 0.0])
        d = pts - p
        loc = np.stack([d @ lf, d[:, 2], d @ f], 1)
        inv = np.isin(_enc(np.floor(loc / VOX)), vol)
        ex = own_items(meshes, nodes, a, zf, reg, fb, fit)
        inv &= ~np.isin(pit, list(ex))
        if inv.any():
            n = int(inv.sum())
            bad += n
            who = sorted({reg[int(i)]["name"] if int(i) < len(reg) else "?" for i in pit[inv]})
            rows.append([a["name"], ", ".join(who), n])
    return dict(ok=bad == 0, value=bad, rows=rows[:10], volumes=dict(files=PV["files"], frames=PV["frames"],
                                                                         voxels=PV["voxels"], voxel_m=VOX, margin_m=VMARGIN,
                                                                         extent_m=PV.get("extent_m")))


_PV, _REG = None, None


def _sd(b, q):
    """Расстояние со знаком до сетки BVH: минус — внутри (по нормали ближайшей грани)."""
    pv = Vector((float(q[0]), float(q[1]), float(q[2])))
    loc, nrm, _, dist = b.find_nearest(pv)
    return dist if (pv - loc).dot(nrm) >= 0 else -dist


def to_place(nd, P):
    """Точки в осях клипа (x — влево, y — вверх, z — вперёд) — в мир точки места."""
    p, f = nd["pos"], nd["fwd"]
    lf = np.array([-f[1], f[0], 0.0])
    return p[None, :] + P[:, 0:1] * lf[None, :] + P[:, 1:2] * np.array([0.0, 0.0, 1.0])[None, :] + P[:, 2:3] * f[None, :]


def _geo_bvh(items_geo, ids):
    Vs, Ts, off = [], [], 0
    for i in ids:
        Vs.append(items_geo[i]["V"])
        Ts.append(items_geo[i]["T"] + off)
        off += len(items_geo[i]["V"])
    V, T = np.concatenate(Vs), np.concatenate(Ts)
    return BVHTree.FromPolygons([tuple(map(float, q)) for q in V], [tuple(int(x) for x in t) for t in T]), V


def _under(fb, fit, q, z0, depth):
    """Предметы под точкой по лучу вниз от z0 на глубину depth: лежанка и то, на чём она лежит (постель — на полатях)."""
    out, o, d, left = [], Vector((float(q[0]), float(q[1]), z0)), Vector((0, 0, -1)), depth
    for _ in range(16):
        h = fb.ray_cast(o, d, left)
        if h[0] is None:
            break
        if fit[h[2]] not in out:
            out.append(fit[h[2]])
        left -= (h[0] - o).length + 1e-4
        o = h[0] + d * 1e-4
    return out


def check_bodies_walls(nodes, plan, PV, ib):
    """Тело позы не в брёвнах (§16, правило 1): кожа клипа со своей вещью (покрывало, ложка, веретено) в мире каждого
    места против брёвен своей избы — не ближе BODY_WALL (2 см) к грани, по каждой точке кожи. Прежде мерили центр
    воксела 4 см с запасом 2 см (центр ≥ 2 см — кожа ≥ 2 см, но ложно «мимо» до 6 см): лежащему посередине лавки у стены
    это не давало места. Точки — из вокселов объёма, чьи центры ближе 8 см к бревну (кожа дальше 4,5 см туда не попадёт)."""
    rows, bad = [], 0
    for a in plan:
        nd, v, P = nodes.get(a["name"]), PV["vols"].get(a["pose"]), PV.get("pts", {}).get(a["pose"])
        if nd is None or v is None or not len(v) or P is None:
            continue
        c = (_dec(v) + 0.5) * VOX
        sdv = np.array([_sd(ib, q) for q in to_place(nd, c)])
        near = v[sdv < 0.08]
        mind, nb, how = float(sdv.min()) - 0.035, 0, "воксел"
        if len(near):
            sel = np.isin(_enc(np.floor(P / VOX)), near)
            ds = np.array([_sd(ib, q) for q in to_place(nd, P[sel])]) if sel.any() else np.zeros(0)
            if len(ds):
                mind, nb, how = float(ds.min()), int((ds < BODY_WALL).sum()), "кожа"
        bad += nb
        rows.append(dict(name=a["name"], min_m=round(mind, 4), skin_near=nb, by=how))
    worst = min(rows, key=lambda r: r["min_m"]) if rows else None
    return dict(ok=bool(bad == 0 and rows and worst["min_m"] >= BODY_WALL), value=worst["min_m"] if worst else None,
                worst=worst, places=rows)


def check_sleep_bed(meshes, items_geo, nodes, plan, PV):
    """Лежащий на своей лежанке (§16, правила 1–2), по коже клипа сна с покрывалом, в мире каждого места сна: тело и
    покрывало не дальше ON_BED (3 см) за край лежанки вбок (край — где луч вниз уже не попадает в её верх; фаска до 2 см —
    ещё лежанка); покрывало не входит в лежанку и в то, на чём она лежит, глубже COVER_IN (2 мм), тело — глубже LIE_IN
    (1 см). Пороги — те же, что у позы (poses_build), но по настоящей лавке, постели и настилу этой избы."""
    fb, fit = _items_bvh(meshes)
    P, M = PV.get("pts", {}).get("sleep"), PV.get("prop", {}).get("sleep")
    rows, ok = [], True
    down = Vector((0, 0, -1))
    for a in plan:
        if a["pose"] != "sleep":
            continue
        nd = nodes.get(a["name"])
        if nd is None or P is None:
            rows.append(dict(name=a["name"], ok=False, why="нет точки или кожи позы"))
            ok = False
            continue
        p, f = nd["pos"], nd["fwd"]
        lf = np.array([-f[1], f[0], 0.0])
        top = float(p[2])
        stack = _under(fb, fit, p, top + 0.20, 0.35)
        if not stack:
            rows.append(dict(name=a["name"], ok=False, why="под точкой пусто"))
            ok = False
            continue
        bed = stack[0]

        def on(dl, df):
            q = p + lf * dl + f * df
            h = fb.ray_cast(Vector((float(q[0]), float(q[1]), top + 0.20)), down, 0.25)
            return h[0] is not None and fit[h[2]] == bed and abs(h[0].z - top) <= 0.02

        edge = {}
        for sg in (1, -1):
            e = 1.0
            for df in (-0.6, 0.0, 0.6):
                lo, hi = 0.0, None
                for k in range(1, 201):
                    if not on(sg * k * 0.005, df):
                        hi = k * 0.005
                        break
                    lo = k * 0.005
                if hi is None:
                    continue
                for _ in range(8):
                    mid = (lo + hi) / 2
                    if on(sg * mid, df):
                        lo = mid
                    else:
                        hi = mid
                e = min(e, lo)
            edge[sg] = e
        over = {}
        for nm, sel in (("body", ~M), ("cover", M)):
            Q = P[sel]
            over[nm] = max(float(Q[:, 0].max()) - edge[1], float(-Q[:, 0].min()) - edge[-1]) if len(Q) else -1.0
        bv, _ = _geo_bvh(items_geo, stack)
        W = to_place(nd, P)
        zsel = (W[:, 2] < top + 0.10) & (W[:, 2] > top - 0.20)
        dep = {"body": 0.0, "cover": 0.0}
        for q, m in zip(W[zsel], M[zsel]):
            d = _sd(bv, q)
            k_ = "cover" if m else "body"
            if -d > dep[k_]:
                dep[k_] = -d
        r_ok = max(over.values()) <= ON_BED and dep["cover"] <= COVER_IN and dep["body"] <= LIE_IN
        ok &= r_ok
        rows.append(dict(name=a["name"], ok=bool(r_ok), bed=stack[0], under=stack[1:],
                         edge_m=[round(edge[1], 4), round(edge[-1], 4)],
                         over_mm={k: round(1000 * v, 1) for k, v in over.items()},
                         in_bed_mm={k: round(1000 * v, 1) for k, v in dep.items()}))
    worst = max((max(r.get("over_mm", {"x": 0}).values()) for r in rows), default=0)
    return dict(ok=bool(ok and rows), value=worst, rows=rows)


def kudel_bvh(items_geo, reg, nd, zf, shift=None):
    """Кудель — грани прялки в цилиндре кудели (ось — как в сборке: DISTAFF, к пряхе на KUDEL_OFF; r ≤ 8 см, по высоте
    от низа кудели до её верха). Лопасть туда не попадает: её вершины только у верха и низа и дальше 9 см от оси."""
    ik = next(i for i, it in enumerate(reg) if it["name"] == "прялка")
    V, T = items_geo[ik]["V"], items_geo[ik]["T"]
    p, f = nd["pos"], nd["fwd"]
    lf = np.array([-f[1], f[0], 0.0])
    ax = p + lf * (AN.DISTAFF["x"] - KUDEL_OFF) + f * AN.DISTAFF["z"] + (0.0 if shift is None else shift)
    top = zf + AN.DISTAFF["blade_top"]
    inn = (np.hypot(V[:, 0] - ax[0], V[:, 1] - ax[1]) < 0.08) & (V[:, 2] > top - 0.21) & (V[:, 2] < top - 0.01)
    tri = T[inn[T].all(1)]
    if not len(tri):
        return None
    return BVHTree.FromPolygons([tuple(map(float, q)) for q in V], [tuple(int(x) for x in t) for t in tri])


def check_spin(items_geo, nodes, plan, PV, reg, zf, shift=None):
    """Пряха у своей прялки, по коже клипа со своим веретеном в мире места: тело не в прялке (донце, ножка, лопасть,
    кудель) и не в запасном веретене на донце — 0 (как distaff_touch позы); пальцы левой в фазе «держит» — у кудели
    убранства не дальше KUDEL_REACH (12 см, как kudel_reach позы; кончик — LeftHand + ось Y × 0,15)."""
    ids = [i for i, it in enumerate(reg) if it["name"] in ("прялка", "веретено")]
    P, tips = PV.get("pts", {}).get("spin"), PV.get("tips")
    rows, ok = [], True
    for a in plan:
        if a["pose"] != "spin":
            continue
        nd = nodes.get(a["name"])
        if nd is None or P is None or not ids:
            rows.append(dict(name=a["name"], ok=False, why="нет точки, кожи или прялки"))
            ok = False
            continue
        bv, Vd = _geo_bvh(items_geo, ids)
        W = to_place(nd, P)
        lo, hi = Vd.min(0) - 0.02, Vd.max(0) + 0.02
        sel = np.all((W > lo) & (W < hi), 1)
        dep, where = 0.0, None
        for j in np.where(sel)[0]:
            d = _sd(bv, W[j])
            if -d > dep:
                dep, where = -d, [round(float(x), 3) for x in P[j]]
        kb = kudel_bvh(items_geo, reg, nd, zf, shift)
        reach = None
        if kb is not None and tips is not None and len(tips):
            reach = max(kb.find_nearest(Vector(tuple(float(x) for x in q)))[3] for q in to_place(nd, tips))
        r_ok = dep == 0.0 and reach is not None and reach <= KUDEL_REACH
        ok &= r_ok
        rows.append(dict(name=a["name"], ok=bool(r_ok), body_in_distaff_mm=round(1000 * dep, 2), where_clip=where,
                         tips=int(len(tips)) if tips is not None else 0,
                         fingers_to_kudel_hold_max_mm=round(1000 * reach, 1) if reach is not None else None))
    return dict(ok=bool(ok and rows), value=[r.get("body_in_distaff_mm") for r in rows] +
                [r.get("fingers_to_kudel_hold_max_mm") for r in rows], rows=rows)


def check_support(items_geo, reg, ib, only=None):
    """Всё стоит на опоре (§16, правило 2) — по готовому файлу, опора ищется лучом, не по числам раскладки.
    stand: лучи вниз из точек низа предмета в чужую сетку — хоть одна точка касается (|зазор| ≤ 5 мм), ни одна не утоплена
    глубже 5 мм. hang и attach: своя точка касается чужой сетки (≤ 5 мм). wall: шип в бревне — касается или внутри, ≤ 4 см."""
    ids = sorted(k for k in items_geo if k > 0)
    Vs, Ts, fit, off = [], [], [], 0
    for iid in ids:
        V, T = items_geo[iid]["V"], items_geo[iid]["T"]
        Vs.append(V)
        Ts.append(T + off)
        fit.extend([iid] * len(T))
        off += len(V)
    V_all, T_all = np.concatenate(Vs), np.concatenate(Ts)
    bvh = BVHTree.FromPolygons([tuple(map(float, q)) for q in V_all], [tuple(int(x) for x in t) for t in T_all])
    down, upv = Vector((0, 0, -1)), Vector((0, 0, 1))
    soft = {i for i, it in enumerate(reg) if it["kind"] == "hang"}          # висящее (ткань, связки) опорой не служит

    def first(o, d, own, maxd):
        """Первая чужая грань, смотрящая вверх (опора), по лучу o→d; свои и висящие грани и грани не кверху — насквозь."""
        for _ in range(24):
            h = bvh.ray_cast(o, d, maxd)
            if h[0] is None:
                return None
            if fit[h[2]] != own and fit[h[2]] not in soft and h[1].z > 0.3:
                return h
            maxd -= (h[0] - o).length + 1e-4
            o = h[0] + d * 1e-4
            if maxd <= 0:
                return None
        return None
    rows = []
    for iid in (only if only is not None else ids):
        it = reg[iid] if iid < len(reg) else dict(name="без метки", kind="none")
        kind = it["kind"]
        V, T = items_geo[iid]["V"], items_geo[iid]["T"]
        row = dict(id=int(iid), name=it["name"], kind=kind)
        if kind == "stand":
            gaps = []
            for q in bottom_samples(V, T):
                h = first(Vector((float(q[0]), float(q[1]), float(q[2]) + 0.006)), down, iid, 2.5)
                if h is not None:
                    gaps.append(float(q[2]) - h[0].z)
                hu = first(Vector((float(q[0]), float(q[1]), float(q[2]) - 0.001)), upv, iid, 0.03)
                if hu is not None:                        # над точкой низа — чужой верх: предмет в нём утоплен
                    gaps.append(float(q[2]) - hu[0].z)
            if gaps:
                touch, sink = min(abs(x) for x in gaps), min(gaps)
                row.update(touch_m=round(touch, 4), sink_m=round(sink, 4), gap_m=round(max(touch, -sink), 4),
                           ok=bool(touch <= 0.005 and sink >= -0.005))
            else:
                row.update(gap_m=9.0, ok=False, why="под предметом пусто")
        elif kind in ("hang", "attach"):
            best = 1.0
            for v in V:
                for _, _, fi, dist in bvh.find_nearest_range(Vector(tuple(float(x) for x in v)), 0.02):
                    if fit[fi] != iid and dist < best:
                        best = dist
            row.update(contact_m=round(float(best), 4), gap_m=round(float(best), 4), ok=bool(best <= 0.005))
        elif kind == "wall":
            ins, near = 0.0, 1.0
            for v in V:
                pv = Vector(tuple(float(x) for x in v))
                loc, nrm, _, dist = ib.find_nearest(pv)
                if (pv - loc).dot(nrm) < 0:
                    ins = max(ins, dist)
                else:
                    near = min(near, dist)
            row.update(in_wall_m=round(ins, 4), near_m=round(near, 4),
                       gap_m=round(0.0 if ins > 0 else near, 4), ok=bool((ins > 0 or near <= 0.005) and ins <= 0.04))
        else:
            continue
        rows.append(row)
    bad = [r for r in rows if not r["ok"]]
    worst = max(rows, key=lambda r: r["gap_m"]) if rows else None
    return dict(ok=not bad and bool(rows), value=len(bad), items=len(rows), worst=worst, bad=bad[:8],
                kinds={k: sum(r["kind"] == k for r in rows) for k in ("stand", "hang", "attach", "wall")})


def knee_rects(nodes, seated):
    """Колени и ноги сидящих в плане: от края сиденья вперёд на 0,30 м, по 0,25 м в стороны."""
    out = []
    for a in seated:
        nd = nodes.get(a["name"])
        if nd is None:
            continue
        p, f = nd["pos"][:2], nd["fwd"][:2]
        lf = np.array([-f[1], f[0]])
        out.append([tuple(p + lf * sl + f * sd) for sl, sd in ((-0.25, 0.0), (0.25, 0.0), (0.25, 0.30), (-0.25, 0.30))])
    return out


def _ray_rects(q, d, rects, far=3.0):
    best = far
    for rc in rects:
        for (x0, y0), (x1, y1) in zip(rc, rc[1:] + rc[:1]):
            ex, ey = x1 - x0, y1 - y0
            den = d[0] * ey - d[1] * ex
            if abs(den) < 1e-12:
                continue
            wx, wy = x0 - q[0], y0 - q[1]
            t = (wx * ey - wy * ex) / den
            u = (wx * d[1] - wy * d[0]) / den
            if t >= 0 and 0 <= u <= 1:
                best = min(best, t)
    return best


def _dist_poly(Q, P):
    best = np.full(len(Q), 1e9)
    for a, b in zip(P, P[1:]):
        ab = b - a
        t = np.clip(((Q - a) @ ab) / float(ab @ ab), 0, 1)
        best = np.minimum(best, np.linalg.norm(Q - (a + t[:, None] * ab), axis=1))
    return best


def check_corridors(meshes, ib, corridors, knees, zf, R=0.30):
    """ib — брёвна избы без створки двери: для прохода дверь открыта."""
    """Проход впускает тело (§16, правило 3): трубка радиуса R вокруг осевой линии коридора свободна от убранства и колен
    сидящих на высоте 0,05–1,70 м над полом; ширина — лучами поперёк оси на пяти высотах до убранства, брёвен и колен."""
    keys = [k for k in furniture(meshes) if len(meshes[k]["T"])]
    fb = furn_bvh(meshes, keys)
    pts = np.concatenate([np.concatenate([meshes[k]["V"], meshes[k]["V"][meshes[k]["T"]].mean(1)]) for k in keys])
    pts = pts[(pts[:, 2] > zf + 0.05) & (pts[:, 2] < zf + 1.70)][:, :2]
    kp = []
    for rc in knees:
        for (x0, y0), (x1, y1) in zip(rc, rc[1:] + rc[:1]):
            n = max(2, int(math.hypot(x1 - x0, y1 - y0) / 0.02))
            kp += [(x0 + (x1 - x0) * t / n, y0 + (y1 - y0) * t / n) for t in range(n)]
    kp = np.array(kp, float) if kp else np.zeros((0, 2))
    out = []
    for c in corridors:
        P = np.array(c["pts"], float)
        inside = int((_dist_poly(pts, P) < R).sum()) + (int((_dist_poly(kp, P) < R).sum()) if len(kp) else 0)
        wmin, at = 9.0, None
        for a, b in zip(P, P[1:]):
            L = float(np.linalg.norm(b - a))
            d = (b - a) / L
            n = np.array([-d[1], d[0]])
            ns = max(1, int(L / 0.10))
            for i in range(ns + 1):
                q = a + (b - a) * i / ns
                for hz in (0.15, 0.60, 1.00, 1.40, 1.65):
                    w = 0.0
                    for sg in (1.0, -1.0):
                        dd, dr = 3.0, Vector((sg * n[0], sg * n[1], 0.0))
                        o = Vector((float(q[0]), float(q[1]), zf + hz))
                        for bv in (fb, ib):
                            h = bv.ray_cast(o, dr, 3.0)
                            if h[0] is not None:
                                dd = min(dd, h[3])
                        if hz < AN.BENCH["height"] + 0.15:
                            dd = min(dd, _ray_rects(q, (sg * n[0], sg * n[1]), knees))
                        w += dd
                    if float(w) < wmin:
                        wmin, at = float(w), [round(float(q[0]), 3), round(float(q[1]), 3), round(hz, 2)]
        out.append(dict(name=c["name"], points_in_tube=inside, width_m=round(wmin, 3), at=at,
                        ok=bool(inside == 0 and wmin >= 2 * R)))
    nar = min(out, key=lambda r: r["width_m"])
    return dict(ok=bool(all(r["ok"] for r in out)), value=nar["width_m"], narrowest=nar["name"], corridors=out)


def check_step(meshes, info, zf):
    """Шаг с порога внутрь: под шагом пол, выше до 1 м — пусто."""
    fb = furn_bvh(meshes)
    hits = []
    for x in info["step"]["x"]:
        for y in info["step"]["y"]:
            h = fb.ray_cast(Vector((x, y, zf + 1.0)), Vector((0, 0, -1)), 2.0)
            hits.append(None if h[0] is None else round(h[0].z - zf, 4))
    ok = bool(all(hh is not None and -0.015 <= hh <= 0.002 for hh in hits))
    return dict(ok=ok, value=sum(hh is not None and -0.015 <= hh <= 0.002 for hh in hits), of=len(hits), floor_hits_m=hits)


def run_checks(meshes, nodes, plan, info, ib, axis, zf, budget):
    tris = {k: int(len(m["T"])) for k, m in meshes.items()}
    total = sum(tris.values())
    C = {}
    C["walls"] = dict(check_walls(meshes, ib, axis), what="ни одна вершина убранства (кроме копоти) не в бревне, зазор до "
                      "грани бревна не меньше 1 см", limit=">= %.3f м" % MIN_GAP)
    C["doorway"] = dict(check_door(meshes, info["door_box"]), what="проём двери и %.1f м прохода за ним пусты" % DOOR_DEPTH,
                        limit="0 точек сетки")
    C["anchors"] = dict(check_anchors(meshes, nodes, plan, zf), what="точки по договору anchors.py: на полу или на верхе "
                        "лежанки, сиденье, стол, миска, прялка, лежанка вдоль тела", limit="все")
    C["lights"] = dict(check_lights(meshes, nodes, info), what="точки огня: в устье печи и на конце лучины", limit="0")
    C["soot"] = dict(check_soot(meshes, ib), what="копоть лежит на брёвнах: до грани не дальше 12 мм", limit="<= 0.012 м")
    C["floor"] = dict(check_floor(meshes, zf), what="ничто, кроме подзора пола, не ниже пола", limit=">= 0")
    C["budget"] = dict(ok=4000 <= total <= budget, value=total, what="треугольников на всё убранство",
                       limit="4000 … %d" % budget)
    return C, tris


def run_probes(meshes, nodes, plan, info, ib, axis, zf):
    """Подсадка: испорченная копия обязана получить «мимо»."""
    out = []
    m1 = {k: dict(V=m["V"].copy(), T=m["T"], I=m.get("I")) for k, m in meshes.items()}
    yb = info["benches"]["front_edges"]["back"]
    V = m1["int_benches"]["V"]
    sel = V[:, 1] > yb - 0.005
    # вдвинуть на измеренный лучом зазор + 1 см: ближняя к стене вершина задней лавки окажется в бревне при любой избе
    dmin = min((ib.ray_cast(Vector(tuple(float(x) for x in v)), Vector((0, 1, 0)), 1.0)[3] or 1.0) for v in V[sel])
    V[sel, 1] += dmin + 0.01
    r = check_walls(m1, ib, axis)
    out.append(dict(name="задняя лавка в стену на измеренный зазор + 1 см (%.1f см)" % ((dmin + 0.01) * 100), check="walls",
                    got_ok=r["ok"], value=r["value"], shift_m=round(dmin + 0.01, 4), fired=not r["ok"]))
    m2 = {k: dict(V=m["V"].copy(), T=m["T"], I=m.get("I")) for k, m in meshes.items()}
    V = m2["int_vessels"]["V"]
    kx, ky = info["water_kadka"]
    sel = (np.hypot(V[:, 0] - kx, V[:, 1] - ky) < 0.30) & (V[:, 2] < zf + 0.6)
    b = info["door_box"]
    V[sel] += np.array([(b[0] + b[1]) / 2 - kx, b[3] - 0.45 - ky, 0.0])
    r = check_door(m2, b)
    out.append(dict(name="кадка с водой в проём двери", check="doorway", got_ok=r["ok"], value=r["value"], fired=not r["ok"]))
    n3 = {k: dict(v) for k, v in nodes.items()}
    n3["sit_bench_1"] = dict(n3["sit_bench_1"], pos=n3["sit_bench_1"]["pos"] + np.array([0.0, 0.0, 0.03]))  # допуск 5 мм + 2,5 см
    r = check_anchors(meshes, n3, [a for a in plan if a["name"] == "sit_bench_1"], zf)
    out.append(dict(name="точка sit_bench_1 выше пола на 3 см", check="anchors", got_ok=r["ok"], fired=not r["ok"]))
    n4 = {k: dict(v) for k, v in nodes.items()}
    n4["eat_table_1"] = dict(n4["eat_table_1"], pos=n4["eat_table_1"]["pos"] + np.array([0.0, -0.06, 0.0]))  # допуск 3 см + 3 см
    r = check_anchors(meshes, n4, [a for a in plan if a["name"] == "eat_table_1"], zf)
    out.append(dict(name="точка eat_table_1 на 6 см к столу", check="anchors", got_ok=r["ok"], fired=not r["ok"]))
    return out


# ================================================================ превью
def izba_cut(I):
    """Изба, как её покажет лупа: без кровли, без ближней (передней) стены с фронтоном, дверью и окошком."""
    mb = g.MB()
    remap = {}
    for tri in I.T:
        pid = int(I.piece[tri[0]])
        if I.stage.get(pid, "?") in HIDE_CUT or I.side.get(pid) == "F":
            continue
        idx = []
        for vi in tri:
            vi = int(vi)
            if vi not in remap:
                remap[vi] = len(mb.V)
                mb.V.append(Vector(tuple(float(x) for x in I.V[vi])))
                mb.C.append(g.lin(tuple(float(x) for x in I.C[vi])))
                mb.P.append(0)
            idx.append(remap[vi])
        mb.f(*idx, smooth=True, uv=[(float(I.UV[v][0]), 1.0 - float(I.UV[v][1])) for v in tri])
    return mb


def dummies(anchors, names):
    """Болванки людей на точках (позы — у другого субагента): брусочки в рост 1,70."""
    mb = g.MB(7)
    SH, PO, SK, HA, BL, KE = (g.hexs(h) for h in ("#E8E0CE", "#8F877A", "#E2B49A", "#4A3526", "#A8875C", "#EDE6D6"))
    up = Vector((0, 0, 1))
    for a in anchors:
        if a["name"] not in names:
            continue
        P0, f = Vector(a["pos"]), Vector(a["fwd"])
        lf = up.cross(f)

        def bx(c, h, col):
            g.add_board(mb, P0 + lf * c[0] + f * c[1] + up * c[2], f, lf, up, h[1], h[0], h[2], 0.012, col,
                        g.mixs(col, (0, 0, 0), 0.15))
        if a["pose"] == "sleep":
            bx((0, -0.50, 0.08), (0.15, 0.45, 0.075), PO)
            bx((0, 0.22, 0.11), (0.19, 0.30, 0.10), SH)
            bx((0, 0.66, 0.10), (0.085, 0.10, 0.09), SK)
            bx((0, 0.70, 0.17), (0.09, 0.09, 0.03), HA)
            bx((0, -0.22, 0.20), (0.25, 0.70, 0.025), BL)
            continue
        for sg in (-1, 1):
            bx((0.10 * sg, 0.10, 0.235), (0.05, 0.055, 0.233), PO)
            bx((0.10 * sg, -0.10, 0.52), (0.065, 0.23, 0.068), PO)
            bx((0.21 * sg, -0.25, 0.93), (0.045, 0.05, 0.15), SH)
        bx((0, -0.27, 0.84), (0.17, 0.11, 0.27), SH)
        head = KE if a["pose"] == "spin" else SK
        bx((0, -0.25, 1.24), (0.085, 0.10, 0.11), head)
        bx((0, -0.27, 1.36), (0.09, 0.105, 0.025), KE if a["pose"] == "spin" else HA)
        if a["pose"] == "eat":
            for sg in (-1, 1):
                bx((0.15 * sg, 0.08, 0.80), (0.04, 0.17, 0.04), SH)
        elif a["pose"] == "spin":
            bx((0.20, -0.10, 1.02), (0.04, 0.04, 0.13), SH)
            bx((-0.15, -0.02, 0.68), (0.04, 0.15, 0.04), SH)
        else:
            for sg in (-1, 1):
                bx((0.17 * sg, -0.06, 0.64), (0.04, 0.15, 0.04), SH)
    return mb


def emit_mat(name, hexcol, strength):
    m = bpy.data.materials.new(name)
    try:
        m.use_nodes = True
    except Exception:
        pass
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    c = g.lin(g.hexs(hexcol))
    em.inputs["Color"].default_value = (c[0], c[1], c[2], 1.0)
    em.inputs["Strength"].default_value = strength
    nt.links.new(em.outputs["Emission"], out.inputs["Surface"])
    return m


def render_previews(I, S, A, izba_json):
    t = time.perf_counter()
    texd = os.path.join(os.path.dirname(A.izba_path), "")
    files = (izba_json.get("texture") or {}).get("files") or []
    if len(files) >= 2:
        mt = g.make_material_tex("mat_izba_prev", os.path.join(texd, files[0]), os.path.join(texd, files[1]))
    else:
        mt = g.make_material("mat_izba_prev")
    g.make_object("izba_cut", izba_cut(I), mt, uv=len(files) >= 2)
    bpy.data.objects[S["name"] + "_soot"].hide_render = True        # копоть ближней стены уходит вместе со стеной
    g.make_object("prev_soot", g.merge_mb([S["soot"][s] for s in "BLR"]), S["mat"])
    dm = g.make_material("mat_dummy")
    day = g.make_object("dummies_day", dummies(S["anchors"], ("eat_table_1", "eat_table_2", "eat_table_3", "sit_bench_1",
                                                              "sit_bench_4", "spin_bench_1", "sleep_polati_1")), dm)
    night = g.make_object("dummies_night", dummies(S["anchors"], ("sleep_polati_1", "sleep_polati_2", "sleep_bench_1",
                                                                  "sleep_bench_2", "spin_bench_1")), dm)
    night.hide_render = True
    out = []
    res = (960, 600)
    p = os.path.join(A.previews, "interior_day.png")
    g.render_png(p, game=dict(target=(0.2, 0.25, 0.8), dist=14.0, yaw=-20.0, pitch=55.0), res=res, samples=32, small=True)
    out.append(p)
    p = os.path.join(A.previews, "interior_close.png")
    g.render_png(p, game=dict(target=(-0.9, 0.2, 0.9), dist=8.0, yaw=26.0, pitch=48.0), res=res, samples=32, small=True)
    out.append(p)
    # ночь: синий тон ночи, слабая луна; огонь в устье и на лучине
    w = bpy.data.worlds["w"]
    bg = w.node_tree.nodes["Background"]
    nc = g.lin(g.hexs("#1E2A44"))
    bg.inputs[0].default_value = (nc[0], nc[1], nc[2], 1.0)
    bg.inputs[1].default_value = 0.45
    sun = bpy.data.objects["sun"].data
    sun.energy, sun.color = 0.18, (0.62, 0.72, 1.0)
    day.hide_render, night.hide_render = True, False
    fm = emit_mat("mat_fire", FIRE, 7.0)
    lm = emit_mat("mat_flame", LUCHINA_LIGHT, 14.0)
    st = next(x for x in S["lights"] if x["name"] == "light_stove_mouth")
    lu = next(x for x in S["lights"] if x["name"] == "light_luchina")
    fmb = g.MB()
    g.add_board(fmb, Vector(st["pos"]) + Vector((0, 0.06, -0.06)), (1, 0, 0), (0, 1, 0), (0, 0, 1), 0.10, 0.07, 0.04, 0.01,
                (1, 1, 1), (1, 1, 1))
    g.make_object("fire", fmb, fm)
    lmb = g.MB()
    g.add_board(lmb, Vector(lu["pos"]) + Vector((0, 0, 0.03)), (1, 0, 0), (0, 1, 0), (0, 0, 1), 0.012, 0.012, 0.035, 0.004,
                (1, 1, 1), (1, 1, 1))
    g.make_object("flame", lmb, lm)
    for nm, pos, col, wv, rad in (("l_fire", Vector(st["pos"]) + Vector((0, -0.25, 0.12)), FIRE, 110.0, 0.15),
                                  ("l_luch", Vector(lu["pos"]) + Vector((0, 0, 0.04)), LUCHINA_LIGHT, 60.0, 0.03)):
        ld = bpy.data.lights.new(nm, "POINT")
        ld.energy = wv
        ld.color = g.lin(g.hexs(col))
        ld.shadow_soft_size = rad
        ob = bpy.data.objects.new(nm, ld)
        bpy.context.scene.collection.objects.link(ob)
        ob.location = pos
    p = os.path.join(A.previews, "interior_night.png")
    g.render_png(p, game=dict(target=(0.0, 0.1, 0.8), dist=11.0, yaw=-20.0, pitch=55.0), res=res, samples=32, small=True)
    out.append(p)
    return [dict(file=rel(x), bytes=os.path.getsize(x)) for x in out], round(time.perf_counter() - t, 2)


# ================================================================ главное
DECISIONS = [
    "Печь — каменка на столбовом опечке, 1,5 × 1,5 м: куча из отдельных окатанных валунов 15–30 см на глиняной "
    "подушке #A88560 (слово техарта 30.11: с 10–14 м камень читается формой, не фактурой); валун — сплюснутый неровный "
    "эллипсоид в 36 треугольников, как vtown.stone_mesh (своя функция: та ставит камень на карту высот земли); перед "
    "устьем камней нет, над ним — камень-перемычка. Опечек по разведке 8 (Русса — дом конца XII в. с "
    "каменной печью, сруб XIV в. со столбовым опечком; НС — 1,5×1,5 или 2×2 в углу у входа). Глинобитную отверг: для "
    "Руссы разведка даёт каменку. На каменке не лежат — точек на ней нет.",
    "Печь — у входа, вплотную к левой стене, отступив на 1,0 м от передней. Дверь стоит в 1,2 м от левой стены: печь "
    "1,5 м в сам угол не встаёт, не закрыв проём. Правый угол отверг: там окошко, а с камеры игры (поворот −20°) печь "
    "заслоняла бы красный угол.",
    "Устье — к передней стене, к двери: с камеры игры огонь виден, отсвет ложится на дверь. Устье в комнату отверг: оно "
    "смотрело бы от камеры. Куда смотрело устье в XII в., разведка не нашла (8, 2.10).",
    "Полати — условность игры (разведка 8, 2.8: в раскопках не уцелели): за печью вдоль левой стены, настил 1,6 м на "
    "1,55 м над полом по anchors.py. Над дверью отверг: низ настила был бы ниже притолоки.",
    "Потолка нет: лупа срезает всё выше 2,15 м, снаружи его не видно, а при потолке на верхе стен (2,1 м от пола) полатям "
    "на 1,55 м нет места. Дымника у избы техарта больше нет: дым уходит в волоковые окна под потолком — во фронтоне и на "
    "левой стене над печью (разведка 8). Засурцев и Янин потолок допускали (разведка 2 — 09) — вопрос техарту.",
    "Пол — на 0,30 м над землёй (у пробы лупы было 0,45): верх порога избы 0,48 м, порог выше пола на 0,18 м — высокий "
    "порог. При полу 0,45 верх полатей встал бы на 2,00 м и лежащие на них уходили бы под срез лупы 2,15 м, а стоящий "
    "человек — головой в срез.",
    "Две сетки и один материал (просьба пробы лупы: вызовы отрисовки множатся на проходы теней двух огней): убранство и "
    "копоть; часть — номером во втором UV, как куски стройки у избы техарта. Копоть отдельной сеткой: ей не нужна тень. "
    "Копоть — только до верха стен: фронтоны выше 2,15 м лупа срезает.",
    "Стол — в красном углу, наискось от печи (задний правый): с камеры игры его видно лучше всего; едят двое лицом к "
    "камере и один во главе стола.",
    "Копоть — оболочкой в 5 мм по граням самих брёвен, с бревна, середина которого выше 1,45 м от пола. Граница идёт по "
    "пазу между брёвнами: 1,33 м на передней и задней стенах, 1,48 м на боковых — в полосе 1,3–1,6 м (разведка 8). "
    "Прозрачную копоть отверг: сортировка и цена в Godot. Узел на стену: лупа прячет копоть ближней стены вместе со стеной.",
    "Ткацкий стан не ставлю: для XII в. спорен (разведка 8, 2.6: стан X–XI вв. без рамы, ремизки к потолку; 2-09: "
    "горизонтальный — не раньше начала XIII в.). В избе 5,3 × 5,3 м с печью, полатями и столом он загромождает вид. "
    "Если нужен — неподвижный стан без рамы, ремизки на шнурах с полатного бруса; узел int_loom.",
    "Полица с горшками на задней стене — по реконструкции музея Руссы (разведка 8, 2.5), не находка.",
    "Прялка: донце на лавке влево от пряхи, лопасть у её левого бедра. Пряха на донце не сидит, чтобы не спорить с позой "
    "(по этнографии сидела на донце).",
    "Фактуры дерева у убранства нет: цвет вершин, один материал, затенение запечено с брёвнами избы.",
    "Мелочи по слову владельца 30.11 «ещё богаче»: вторая полица на правой стене; на полицах горшки, корчажка, стопки "
    "деревянных мисок, ковши, ложки; ковш на кадке у двери; ларь с коробом под полатями; короб и лукошки под лавками; "
    "вёдра под передней лавкой у двери, серп на ней, топор у её края; веретено на донце прялки; зыбка на очепе; травы, "
    "лук и рубаха на жерди вдоль задней стены; свита на грядке под краем полатей; охапка дров у печи; овчина на правой "
    "лавке. Всё формой, "
    "не фактурой: с 10–14 м читается форма (техарт).",
    "Зыбка: очеп привязан к средней стойке полатей — матицы и потолка нет. К стене отверг: привязка вошла бы в бревно "
    "(зазор 1 см). У стойки зыбка висит перед задней лавкой: мать качает её сидя (sit_bench_3, sit_bench_4).",
    "Одежда: рубаха — на жерди у задней стены, в правом углу, лицом к камере (на грядке под полатями она висела бы к камере "
    "ребром); свита — на грядке под краем полатей. Над печью отверг: там волоковое окно.",
    "Овчина — на правой лавке между местами пряхи и sit_bench_1: на месте лёжа она подняла бы лежанку, и проверка точек "
    "сказала бы «мимо».",
    "Физика с самого начала (§16): всё на опоре — опора ищется лучом вниз по готовому файлу (проверка support); "
    "поленья, веретено, серп и топор ложатся на опору лучом при сборке; стопка мисок вложена миска в миску (шаг 3,5 см "
    "вместо 2: нижние тонули в верхних); короб на ларе — между железными полосами; ковш в кадке — на воде; жерди — ровный "
    "шестигранник плоской гранью на штырях.",
    "Кронштейны полиц и штыри жерди врублены в стену шипом на 1,5 см по лучу к бревну: без шипа полица висела бы в 1,5 см "
    "от стены. Проверка стен шипы не считает, проверка опоры держит их глубину ≤ 4 см.",
    "Зыбка — к передней стойке полатей, у печи: у задней лавки между коленями сидящих (sit_bench_3, sit_bench_4) и "
    "колыбелью оставалось 0,39 м — уже 0,6 м прохода (§16, радиус тела 0,3 м).",
    "Места сна (02.12, новый chr_man: сон под покрывалом) — посередине лежанки: поза сна сшита под лавку BENCH.depth, "
    "покрывало свисает за оба края на 2,8 см. Прежде точку отодвигали от стены на полуширину объёма (вокселы 4 см + 2 см) "
    "— лежащий свешивался с лавки на 10 см, а свес покрывала со стороны стены уходил в лавку на 2,8 см и в настил "
    "полатей на 1,8 см. Теперь у лавок для сна (передней и левой) — щель к стене под свес (sleep_bench_gap_m), на "
    "полатях — постель (сенник) шириной лавки, настил ниже на её толщину. Тело от брёвен — по самой коже (≥ 2 см), "
    "лежанка — проверкой sleep_bed.",
    "Прялка (02.12): донце — слева от левого бедра пряхи, в 1 см от кожи клипа (было — под бедром, бедро в донце на "
    "14,6 мм; в жизни пряха садилась на донце, поза сидит на лавке — допущение игры); лопасть шириной 0,14, как коробка "
    "позы. Тело в прялке и пальцы у кудели — по коже клипа и сетке убранства (проверка spin).",
    "Места — по точкам граней с шагом ≤ 2 см, а не по вершинам: большая грань без вершин внутри объёма тоже ловится. "
    "Прямоугольная проверка «apart» снята: места-соседи — по настоящим объёмам поз, данными (places_exclusive).",
    "Коридоры (§16): трубка радиуса 0,3 м вокруг осевой линии свободна и ширина поперёк на пяти высотах ≥ 0,6 м; от двери "
    "путь идёт правой половиной проёма — левая упирается в угол печи.",
    "Бюджет — 10 000 треугольников (было 8000): изба сама 9 876, под лупой открыта одна изба, сеток по-прежнему две — "
    "вызовов отрисовки не прибавилось; мелочи — около 2,7 тыс.",
]
HISTORY = [
    "каменка на опечке, дощатый пол — факт по Руссе (разведка 8, 2.1–2.2; опечек столбовой — сруб XIV в., по аналогии)",
    "печь в углу у входа — факт по НС (разведка 2 — 09)",
    "лавки вдоль стен, стол — НС и реконструкция музея Руссы",
    "светец с лучиной — факт: лучина в железных светцах (разведка 2 — 09)",
    "полати, полица — условность игры и реконструкция музея: в раскопках не уцелели",
    "копоть выше 1,3–1,6 м от пола — вывод разведки 8 (2.7) по поздней аналогии",
    "кадки — бондарное ремесло Новгорода (кадки до 0,9 м, разведка 2 — 09); обручи деревянные — допущение",
    "горшки серые и бурые, хлеб и каша на столе — допущение уюта",
    "устье к передней стене, прялка с донцем, число людей в избе — допущение игры",
    "веретёна и пряслица — факт: в Новгороде 1200 веретён и больше 3000 пряслиц (разведка 2 — 09, НС); пряслице розового "
    "шифера — вывод",
    "серп — факт: 55 серпов в Новгороде (разведка 4 — 02); топор — справка §7; вёдра и кадки — бондари (разведка 2 — 09)",
    "деревянные миски, ковши, ложки — вывод: токари по дереву, посуда из клёна и ясеня (разведка 2 — 09)",
    "лари и колыбели — вывод: в деревянных изделиях Новгорода (Колчин 1968 по оглавлению; разведка 8, 2.9 — не прочитано); "
    "зыбка на очепе — этнография, допущение игры",
    "короба — вывод: кочедыками плели и короба (разведка 4 — 02); лукошко — разведка 4 — 02",
    "рубаха и свита — факт по разведке 2 — 09 (справка §16.2); овчина — кожух из овчины, двери завешивали овчиной "
    "(разведка 2 — 09)",
    "лук и травы под потолком — вывод: лук и чеснок среди культур (разведка 2 — 09, по памяти, не сверено)",
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--izba", default="art/out/bld_izba_s1.glb")
    ap.add_argument("--out", default="art/anim/out/interior")
    ap.add_argument("--previews", default="art/anim/previews")
    ap.add_argument("--floor", type=float, default=0.30, help="верх пола над землёй, м")
    ap.add_argument("--seed", type=int, default=1, help="зерно оттенков досок и камней")
    ap.add_argument("--budget", type=int, default=10000,
                    help="предел треугольников на всё убранство: как сама изба (9 876), открыта одна, сеток две")
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--no-repeat", action="store_true", help="без второй сборки для сверки хэша")
    A = ap.parse_args(g.script_args())
    absj = lambda p: p if os.path.isabs(p) else os.path.join(ROOT, p)      # noqa: E731
    A.izba_path, A.out, A.previews = absj(A.izba), absj(A.out), absj(A.previews)
    os.makedirs(A.out, exist_ok=True)
    os.makedirs(A.previews, exist_ok=True)
    t_all = time.perf_counter()
    base = os.path.splitext(A.izba_path)[0]
    I = Izba(A.izba_path, base + "_stages.json", base + ".json")
    name = os.path.basename(base).replace("bld_", "int_", 1)
    glb = os.path.join(A.out, name + ".glb")

    global _PV
    _PV = pose_volumes()
    A.pv = _PV
    g.fresh_scene()
    S = make_scene(I, A, name)
    t = time.perf_counter()
    g.export_glb(glb, S["objs"])
    S["seconds"]["export"] = round(time.perf_counter() - t, 2)
    h1 = sha(glb)

    t = time.perf_counter()
    global _SKIP_WALL
    _SKIP_WALL = {i for i, it in enumerate(S["items"]) if it["kind"] == "wall"}
    G, meshes, nodes, mesh_tris, items_geo = read_glb(glb)
    ib = I.bvh()
    C, tris = run_checks(meshes, nodes, S["anchors"], S["info"], ib, I.axis, A.floor, A.budget)
    mats = [m.get("name") for m in G.js.get("materials", [])]
    C["draw"] = dict(ok=len(mesh_tris) <= 2 and len(mats) == 1, value=[len(mesh_tris), len(mats)], limit="<= 2 и 1",
                     what="сеток и материалов: вызовы отрисовки множатся на проходы теней огней (проба лупы)")
    zmax = max(float(meshes[k]["V"][:, 2].max()) for k in furniture(meshes))
    ptop = float(meshes["int_polati"]["V"][:, 2].max())
    C["cut"] = dict(ok=zmax <= CUT_Z - 0.02 and ptop + 0.25 <= CUT_Z + 1e-6, value=[round(zmax, 3), round(ptop, 3)],
                    limit="верх всего <= %.2f м, верх полатей + 0,25 м на лежащего <= %.2f м" % (CUT_Z - 0.02, CUT_Z),
                    what="лупа срезает всё выше %.2f м от основания избы: убранство и люди на полатях ниже среза" % CUT_Z)
    probes = run_probes(meshes, nodes, S["anchors"], S["info"], ib, I.axis, A.floor)
    C["windows"] = dict(check_windows(meshes, I.windows, I.axis), limit="0 точек",
                        what="у волоковых окон копоти нет: в щели брёвен ни вершины, ни середины грани копоти")
    m5 = {k: dict(V=m["V"].copy(), T=m["T"], I=m.get("I")) for k, m in meshes.items()}
    w0 = I.windows[0] if I.windows else dict(side="L", along=[0, 0], z=[0, 0])
    k0 = 0 if w0["side"] in "RL" else 1
    q5 = np.zeros(3)
    q5[1 - k0], q5[2] = sum(w0["along"]) / 2, sum(w0["z"]) / 2
    q5[k0] = (I.axis - 0.20) * (-1.0 if w0["side"] in "LF" else 1.0)
    m5["int_soot_left"]["V"][0] = q5
    r5 = check_windows(m5, I.windows, I.axis)
    probes.append(dict(name="вершина копоти в щели окна", check="windows", got_ok=r5["ok"], value=r5["value"],
                       fired=not r5["ok"]))
    reg = S["items"]
    global _REG
    _REG = reg
    C["places"] = dict(check_places(meshes, nodes, S["anchors"], A.floor), limit="0 точек",
                       what="места людей свободны по объёмам настоящих поз (кожа клипов, вокселы 4 см + 2 см); своё — "
                            "опора позы, пол, своя миска, своя прялка — не в счёт")
    wv = {a_["name"]: place_world(_PV, nodes[a_["name"]], a_["pose"]) for a_ in S["anchors"] if a_["name"] in nodes}
    exclusive = []
    nm_ = sorted(wv)
    for i_, a1 in enumerate(nm_):
        for a2 in nm_[i_ + 1:]:
            if len(np.intersect1d(wv[a1], wv[a2])):
                exclusive.append([a1, a2])
    sl_ = sorted(n_ for n_ in nm_ if n_.startswith("sleep_"))
    exs = {tuple(x) for x in exclusive} | {(b_, a_) for a_, b_ in exclusive}
    night_free = [["spin_bench_1", x1, x2] for i_, x1 in enumerate(sl_) for x2 in sl_[i_ + 1:]
                  if not {("spin_bench_1", x1), ("spin_bench_1", x2), (x1, x2)} & exs]
    C["bodies_walls"] = dict(check_bodies_walls(nodes, S["anchors"], _PV, ib), limit="центр воксела тела ≥ 2 см от бревна",
                             what="тело позы не в брёвнах: объём каждого места против брёвен своей избы")
    n11 = {k: dict(v) for k, v in nodes.items()}
    n11["sleep_bench_1"] = dict(n11["sleep_bench_1"], pos=n11["sleep_bench_1"]["pos"] + np.array([0.0, -0.05, 0.0]))
    r11 = check_bodies_walls(n11, [a_ for a_ in S["anchors"] if a_["name"] == "sleep_bench_1"], _PV, ib)
    probes.append(dict(name="точка sleep_bench_1 на 5 см к стене", check="bodies_walls", got_ok=r11["ok"], value=r11["value"],
                       fired=not r11["ok"]))
    # большая наклонная грань поперёк тела sleep_polati_1: вершины и середина — вне всех объёмов, ловится только по граням
    nd12 = nodes["sleep_polati_1"]
    f12 = nd12["fwd"]
    lf12 = np.array([-f12[1], f12[0], 0.0])
    up12 = np.array([0.0, 0.0, 1.0])
    B12 = np.array([nd12["pos"] + lf12 * 1.5 + up12 * 0.20, nd12["pos"] - lf12 * 1.5 + up12 * 0.20, nd12["pos"] + up12 * 2.0])
    i12 = len(reg)
    m12 = {k: dict(V=m["V"].copy(), T=m["T"], I=m.get("I")) for k, m in meshes.items()}
    m12["int_probe_board"] = dict(V=B12, T=np.array([[0, 1, 2]]), I=np.array([i12, i12, i12]))
    reg12 = reg + [dict(name="доска-подсадка", kind="stand")]
    pre = np.concatenate([B12, B12.mean(0)[None, :]])
    hits_v = 0
    for a_ in S["anchors"]:
        ndv = nodes[a_["name"]]
        fv = ndv["fwd"]
        lfv = np.array([-fv[1], fv[0], 0.0])
        dv = pre - ndv["pos"]
        lv = np.stack([dv @ lfv, dv[:, 2], dv @ fv], 1)
        hits_v += int(np.isin(_enc(np.floor(lv / VOX)), _PV["vols"][a_["pose"]]).sum())
    r12 = check_places(m12, nodes, S["anchors"], A.floor, reg=reg12)
    probes.append(dict(name="наклонная грань поперёк тела sleep_polati_1 (вершин и середины в объёмах: %d)" % hits_v,
                       check="places", got_ok=r12["ok"], value=r12["value"], fired=bool(not r12["ok"] and hits_v == 0)))
    C["support"] = dict(check_support(items_geo, reg, ib), limit="stand: касание ≤ 5 мм, не утоплено глубже 5 мм; "
                        "hang и attach: касание ≤ 5 мм; wall: шип в бревне, не глубже 4 см",
                        what="всё стоит на опоре или висит на своей точке (§16, правило 2); опора — лучом по готовому файлу")
    seated = [a_ for a_ in S["anchors"] if a_["pose"] in ("sit", "eat", "spin")]
    knees = knee_rects(nodes, seated)
    ib_open = I.bvh(skip=("mark", "door"))
    C["passage"] = dict(check_corridors(meshes, ib_open, S["info"]["corridors"], knees, A.floor),
                        limit="трубка радиуса 0,30 м свободна, ширина ≥ 0,60 м налегке",
                        what="проход впускает тело (§16, правило 3): дверь, от двери за печь, середина до стола, у мест "
                             "сидящих")
    C["step"] = dict(check_step(meshes, S["info"], A.floor), limit="под шагом пол, выше пусто",
                     what="с порога внутрь, на пол: шаг вниз на %.2f м, ничто не мешает" % (I.sill - A.floor))
    m6 = {k: dict(V=m["V"].copy(), T=m["T"], I=m.get("I")) for k, m in meshes.items()}
    V6 = m6["int_vessels"]["V"]
    bx6, by6 = S["info"]["buckets"][0]
    sel = (np.hypot(V6[:, 0] - bx6, V6[:, 1] - by6) < 0.16) & (V6[:, 2] < A.floor + 0.40)
    nd6 = nodes["sit_bench_1"]
    tg6 = nd6["pos"] + nd6["fwd"] * 0.12
    V6[sel] += np.array([tg6[0] - bx6, tg6[1] - by6, 0.0])
    r6 = check_places(m6, nodes, S["anchors"], A.floor)
    probes.append(dict(name="ведро в ноги sit_bench_1", check="places", got_ok=r6["ok"], value=r6["value"], fired=not r6["ok"]))
    ig = lambda: {k: dict(V=v["V"].copy(), T=v["T"]) for k, v in items_geo.items()}      # noqa: E731
    i8 = next(i for i, it in enumerate(reg) if it["name"] == "горшок на полице")
    g8 = ig()
    g8[i8]["V"][:, 2] += 0.03
    r8 = check_support(g8, reg, ib, only=[i8])
    probes.append(dict(name="горшок на полице поднят на 3 см", check="support", got_ok=r8["ok"],
                       value=r8["worst"].get("gap_m"), fired=not r8["ok"]))
    i9 = next(i for i, it in enumerate(reg) if it["name"] == "ведро")
    g9 = ig()
    g9[i9]["V"][:, 2] -= 0.02
    r9 = check_support(g9, reg, ib, only=[i9])
    probes.append(dict(name="ведро утоплено в пол на 2 см", check="support", got_ok=r9["ok"],
                       value=r9["worst"].get("sink_m"), fired=not r9["ok"]))
    C["sleep_bed"] = dict(check_sleep_bed(meshes, items_geo, nodes, S["anchors"], _PV),
                          limit="за край лежанки ≤ %.0f мм; покрывало в лежанке ≤ %.0f мм, тело ≤ %.0f мм" %
                                (ON_BED * 1000, COVER_IN * 1000, LIE_IN * 1000),
                          what="лежащий с покрывалом на своей лежанке: не шире её и не в ней (кожа клипа сна; лавка, "
                               "постель и настил полатей этой избы)")
    sl1 = [a_ for a_ in S["anchors"] if a_["name"] == "sleep_bench_1"]
    n13 = {k: dict(v) for k, v in nodes.items()}
    f13 = n13["sleep_bench_1"]["fwd"]
    n13["sleep_bench_1"] = dict(n13["sleep_bench_1"], pos=n13["sleep_bench_1"]["pos"] + np.array([-f13[1], f13[0], 0.0]) * 0.08)
    r13 = check_sleep_bed(meshes, items_geo, n13, sl1, _PV)
    probes.append(dict(name="точка sleep_bench_1 на 8 см вбок от середины лавки (как прежняя раскладка)", check="sleep_bed",
                       got_ok=r13["ok"], value=r13["value"], fired=not r13["ok"]))
    ip = next(i for i, it in enumerate(reg) if it["name"] == "полати")
    bt = S["info"]["polati"]["bed_t"]
    m14 = {k: dict(V=m["V"].copy(), T=m["T"], I=m.get("I")) for k, m in meshes.items()}
    m14["int_polati"]["V"][m14["int_polati"]["I"] == ip, 2] += bt
    g14 = ig()
    g14[ip]["V"][:, 2] += bt
    r14 = check_sleep_bed(m14, g14, nodes, [a_ for a_ in S["anchors"] if a_["place"] == "polati"], _PV)
    probes.append(dict(name="постели нет: настил полатей поднят на её место (%.0f см)" % (bt * 100), check="sleep_bed",
                       got_ok=r14["ok"], value=[r_.get("in_bed_mm") for r_ in r14["rows"]], fired=not r14["ok"]))
    C["spin"] = dict(check_spin(items_geo, nodes, S["anchors"], _PV, reg, A.floor),
                     limit="тело в прялке 0 мм; пальцы у кудели ≤ %.0f мм" % (KUDEL_REACH * 1000),
                     what="пряха у своей прялки: кожа клипа не в прялке и не в веретене на донце, пальцы левой в фазе "
                          "«держит» — у кудели убранства")
    sp1 = [a_ for a_ in S["anchors"] if a_["pose"] == "spin"]
    nd15 = nodes[sp1[0]["name"]]
    lf15 = np.array([-nd15["fwd"][1], nd15["fwd"][0], 0.0])
    ids15 = [i for i, it in enumerate(reg) if it["name"] in ("прялка", "веретено")]
    g15 = ig()
    for i_ in ids15:
        g15[i_]["V"] = g15[i_]["V"] - lf15 * 0.06
    r15 = check_spin(g15, nodes, sp1, _PV, reg, A.floor, shift=-lf15 * 0.06)
    probes.append(dict(name="прялка на 6 см к пряхе", check="spin", got_ok=r15["ok"],
                       value=r15["rows"][0].get("body_in_distaff_mm"),
                       fired=bool((r15["rows"][0].get("body_in_distaff_mm") or 0) > 0)))
    g16 = ig()
    for i_ in ids15:
        g16[i_]["V"] = g16[i_]["V"] + lf15 * 0.15
    r16 = check_spin(g16, nodes, sp1, _PV, reg, A.floor, shift=lf15 * 0.15)
    probes.append(dict(name="прялка на 15 см дальше от пряхи", check="spin", got_ok=r16["ok"],
                       value=r16["rows"][0].get("fingers_to_kudel_hold_max_mm"),
                       fired=bool((r16["rows"][0].get("fingers_to_kudel_hold_max_mm") or 0) > KUDEL_REACH * 1000)))
    best = None                                   # ближний к коридору предмет — на 0,25 м в трубку
    for k in furniture(meshes):
        ids = meshes[k]["I"]
        for iid in sorted(set(int(x) for x in ids)):
            if iid >= len(reg) or reg[iid]["kind"] not in ("stand", "hang"):
                continue
            Vi = meshes[k]["V"][ids == iid]
            Vi = Vi[(Vi[:, 2] > A.floor + 0.05) & (Vi[:, 2] < A.floor + 1.70)]
            if not len(Vi):
                continue
            for c in S["info"]["corridors"]:
                Pc = np.array(c["pts"], float)
                for a_, b_ in zip(Pc, Pc[1:]):
                    ab = b_ - a_
                    t_ = np.clip(((Vi[:, :2] - a_) @ ab) / float(ab @ ab), 0, 1)
                    cp = a_ + t_[:, None] * ab
                    dd = np.linalg.norm(Vi[:, :2] - cp, axis=1)
                    j = int(dd.argmin())
                    if best is None or dd[j] < best[0]:
                        best = (float(dd[j]), k, iid, cp[j] - Vi[j, :2], c["name"])
    d10, k10, i10, vec, cname = best
    sh = vec * ((d10 - 0.05) / d10)
    m10 = {k: dict(V=m["V"].copy(), T=m["T"], I=m.get("I")) for k, m in meshes.items()}
    sel = m10[k10]["I"] == i10
    m10[k10]["V"][sel, 0] += sh[0]
    m10[k10]["V"][sel, 1] += sh[1]
    r10 = check_corridors(m10, ib_open, S["info"]["corridors"], knees, A.floor)
    probes.append(dict(name="%s на 0,25 м в коридор «%s»" % (reg[i10]["name"], cname), check="passage", got_ok=r10["ok"],
                       value=r10["value"], fired=not r10["ok"]))
    secs_checks = round(time.perf_counter() - t, 2)

    rep = None
    if not A.no_repeat:                   # вторая сборка с нуля: тот же файл побайтно
        t = time.perf_counter()
        g.fresh_scene()
        S = make_scene(I, A, name)
        tmp = os.path.join(A.out, name + ".repeat.glb")
        g.export_glb(tmp, S["objs"])
        h2 = sha(tmp)
        os.remove(tmp)
        rep = dict(ok=h1 == h2, sha256_second=h2, seconds=round(time.perf_counter() - t, 2))
        C["repeat"] = dict(ok=h1 == h2, value=h1 == h2, what="две сборки с нуля — один sha256", limit="равны")

    prev, secs_render = [], 0.0
    if not A.no_render:
        prev, secs_render = render_previews(I, S, A, I.info)

    plan = {a["name"]: a for a in S["anchors"]}
    places = []
    for nm, nd in sorted(nodes.items()):
        if nm in plan:
            a = plan[nm]
            fg = nd["fwd_g"]
            places.append(dict(name=nm, pose=a["pose"], place=a["place"], pos=[round(float(x), 4) for x in nd["pos_g"]],
                               yaw_deg=round(math.degrees(math.atan2(fg[0], fg[2])), 2),
                               fwd=[round(float(x), 4) for x in fg], note=a["note"],
                               convention="условность игры" if a["place"] == "polati" else "",
                               excludes=sorted({y for x, y in exs if x == nm})))
    lts = []
    for L_ in S["lights"]:
        nd = nodes[L_["name"]]
        lts.append(dict(name=L_["name"], pos=[round(float(x), 4) for x in nd["pos_g"]],
                        fwd=[round(float(x), 4) for x in nd["fwd_g"]], color=L_["color"], what=L_["what"]))
    inf = S["info"]
    zf = A.floor
    doc = dict(
        model=name, glb=rel(glb), izba=dict(glb=rel(A.izba_path), sha256=I.sha, door=I.door_json),
        axes="glTF и Godot: Y вверх, перед избы +Z, начало — центр основания избы; точки: +Z — лицом (у лёжа — голова), "
             "+X — левая рука",
        floor_top_m=zf, threshold_top_m=round(I.sill, 3), door_top_m=round(I.door_top, 3),
        door_opening_x_m=[round(I.door_l, 3), round(I.door_r, 3)],
        windows=[dict(side=SIDES[w["side"]], piece=w["piece"], along_m=[round(x, 3) for x in w["along"]],
                      y_m=[round(x, 3) for x in w["z"]],
                      along_axis="x" if w["side"] in "FB" else "z (Godot: −y Blender)") for w in I.windows],
        nodes=dict(meshes={name + "_mesh": "убранство", name + "_soot": "копоть на брёвнах (тень ей не нужна)"},
                   mesh_triangles=mesh_tris, materials=[m.get("name") for m in G.js.get("materials", [])],
                   parts_uv2=dict((str(i), k) for i, k in enumerate(PARTS)),
                   soot_uv2=dict((str(i), "int_soot_" + SIDES[s]) for i, s in enumerate("FBLR")),
                   uv2_rule="второй UV (glTF TEXCOORD_1, в Godot UV2): u — номер части; у копоти — номер стены: копоть "
                            "ближней стены прятать вместе со стеной",
                   places=[p["name"] for p in places], lights=[x["name"] for x in lts]),
        triangles_by_part=tris, triangles=sum(tris.values()),
        vertex_colors="COLOR_0 в sRGB, как у построек техарта (шейдер игры раскодирует); материал один, без фактуры",
        places=places, lights=lts,
        smoke=dict(soot_from_above_floor_m=[round(1.33, 2), round(1.48, 2)],
                   rule=("копоть — с бревна, середина которого выше %.2f м от пола: граница по пазу между брёвнами. При "
                         "топке дым стоит слоем от 1,3–1,6 м до кровли (разведка 8) — туман или частицы ставит проба лупы; "
                         "люди сидят и лежат ниже слоя. Полати — в нижнем краю слоя." % SOOT_FROM)),
        layout=dict(stove=dict(x=[round(godot((v, 0, 0))[0], 3) for v in inf["stove"]["x"]],
                               z=[round(-v, 3) for v in inf["stove"]["y"]], top_m=round(inf["stove"]["top"], 3),
                               stones=inf["stove"]["stones"], stone_cover=inf["stove"]["stone_cover"],
                               stone_cover_rule="доля вершин глиняной подушки, над которыми лежит камень; остальное — "
                                                "глина в швах"),
                    polati=dict(x=[round(v, 3) for v in inf["polati"]["x"]], z=[round(-v, 3) for v in inf["polati"]["y"]],
                                top_m=round(inf["polati"]["top"], 3), convention="условность игры"),
                    table=dict(x=[round(v, 3) for v in inf["table"]["x"]], z=[round(-v, 3) for v in inf["table"]["y"]],
                               top_m=round(inf["table"]["top"], 3)),
                    bench_front_edges=dict((k, round(v if k in ("right", "left") else -v, 3))
                                           for k, v in inf["benches"]["front_edges"].items()),
                    spin_front_m=inf.get("spin_front_m"), sleep_overhang_m=inf.get("sleep_overhang_m"),
                    sleep_halfwidth_m=inf.get("sleep_halfwidth_m"), sleep_bench_gap_m=inf.get("sleep_bench_gap_m"),
                    polati_deck_m=round(inf["polati"]["deck"], 3), polati_bed_m=inf["polati"]["bed_t"],
                    distaff_base_x_m=inf.get("distaff_base_x_m"), sleep_fit_m=(_PV or {}).get("sleep_fit"),
                    door_box_godot=dict(x=[round(inf["door_box"][0], 3), round(inf["door_box"][1], 3)],
                                        y=[round(inf["door_box"][4], 3), round(inf["door_box"][5], 3)],
                                        z=[round(-inf["door_box"][3], 3), round(-inf["door_box"][2], 3)])),
        checks=C, probes=probes, ok=all(c["ok"] for c in C.values()) and all(p["fired"] for p in probes),
        sha256=h1, hashes=S["hashes"], repeat=rep, previews=prev,
        seconds=dict(S["seconds"], checks=secs_checks, render=secs_render,
                     total=round(time.perf_counter() - t_all, 2)),
        items=[dict(id=i, name=it["name"], kind=it["kind"]) for i, it in enumerate(S["items"])],
        places_exclusive=exclusive, night_free_sets=night_free,
        decisions=DECISIONS, history=HISTORY,
        loom=dict(built=False, mark="спорно", why=DECISIONS[8]))
    with open(os.path.join(A.out, name + ".json"), "w") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
    bad = [k for k, c in C.items() if not c["ok"]]
    nf = [p["name"] for p in probes if not p["fired"]]
    print("INTERIOR", name, "tris", doc["triangles"], tris, "meshes", mesh_tris, "floor", zf, "sill", round(I.sill, 3),
          "door_top", round(I.door_top, 3), "wall_top", round(I.wall_top, 3))
    print("CHECKS", "ok" if not bad else "МИМО: " + ", ".join(bad), {k: c.get("value") for k, c in C.items()})
    print("PROBES", "сработали все %d" % len(probes) if not nf else "НЕ сработали: " + ", ".join(nf))
    print("SHA256", h1, "repeat", rep and rep["ok"], "seconds", doc["seconds"])
    for r in C["anchors"]["rows"]:
        if not r["ok"]:
            print("  точка", r["name"], r["why"])
    if bad or nf:
        raise RuntimeError("убранство: проверка сказала «мимо» (%s) или подсадка не сработала (%s)" % (bad, nf))


main()
