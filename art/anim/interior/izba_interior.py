"""Убранство избы изнутри — для лупы (механика ядра §6.8; заявка 2026-11-30 «лупа и убранство»).

Пол, каменка на столбовом опечке, лавки, полати (условность игры), стол, светец с лучиной, кадки и горшки,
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
        if s not in self._sbvh:
            tris = [tuple(int(x) for x in self.T[i]) for i in range(len(self.T))
                    if self.side.get(int(self.piece[self.T[i][0]])) == s]
            self._sbvh[s] = BVHTree.FromPolygons([tuple(map(float, p)) for p in self.V], tris)
        bv = self._sbvh[s]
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


def kadka(mb, x, y, z, R, H, rng, wood, hoopc, lid=False, water=True, hoops=2):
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
    lathe(mb, x, y, z, prof, 8, cols, rng)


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
    kadka(mb, x, y, z, R, H, rng, wood_c, hoopc, water=False, hoops=1)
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

    def anchor(name, pose, place, x, y, z, fwd, note=""):
        anchors.append(dict(name=name, pose=pose, place=place, pos=(x, y, z), fwd=fwd, note=note))

    # ---------------- пол: тёсаные доски вдоль избы (от двери к задней стене), швы — фаски
    fl = {s: I.face(s, zf - 0.10, zf) for s in "RLBF"}         # доски и подзор до 0,10 под полом
    x0, x1, y0, y1 = fl["L"] + GAP, fl["R"] - GAP, fl["F"] + GAP, fl["B"] - GAP
    mb = P["int_floor"]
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
    x_rf, x_lf, y_bf, y_ff = XR - BD, XL + BD, YB - BD, YF + BD          # передние кромки
    # печь: каменка 1,5 × 1,5 м на столбовом опечке, у левой стены, отступив от передней: проход от двери свободен
    fs = {s: I.face(s, zf, zf + 1.65) for s in "LF"}           # опечек и куча камней
    sx0 = fs["L"] + 0.13
    sx1 = sx0 + 1.50
    sy0 = fs["F"] + 1.02
    sy1 = sy0 + 1.50
    mb = P["int_benches"]
    ztop = zf + BH

    def bench(bx0, bx1, by0, by1, along, front):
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
    bench(fx0, x_rf, YF, y_ff, "x", y_ff - 0.05)              # передняя — правее двери
    bench(XL, x_lf, ly0, y_bf, "y", x_lf - 0.05)              # левая — под полатями, за печью
    info["benches"] = dict(front_edges=dict(right=x_rf, left=x_lf, back=y_bf, front=y_ff), door_r=I.door_r)

    # ---------------- печь
    mb = P["int_stove"]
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
    fp = {s: I.face(s, zf + PH - 0.22, zf + PH) for s in "LB"}
    px0 = fp["L"] + GAP
    px1 = px0 + PD
    py0, py1 = sy1 + 0.04, fp["B"] - GAP
    pt = 0.045
    mb = P["int_polati"]
    n = max(4, int(round((py1 - py0) / 0.33)))
    ws = [1.0 + rng.uniform(-0.1, 0.1) for _ in range(n)]
    yy = py0
    for w_ in ws:
        wd = (py1 - py0) * w_ / sum(ws)
        col = g.mixs(wood(rng.uniform(0.35, 0.5)), soot, rng.uniform(0.40, 0.50))      # в полосе дыма — закопчены
        box(mb, ((px0 + px1) / 2, yy + wd / 2, zf + PH - pt / 2), (1, 0, 0), (0, 1, 0), PD / 2, wd / 2, pt / 2, col, 0.006, nw=2)
        yy += wd
    bc = g.mixs(wood(0.5), soot, 0.35)
    zbeam = zf + PH - pt - 0.07
    log(mb, (px1 - 0.075, py0 + 0.02, zbeam), (px1 - 0.075, py1 - 0.008, zbeam), 0.07, rng, bc, segs=8)
    log(mb, (px0 + 0.055, py0 + 0.02, zf + PH - pt - 0.05), (px0 + 0.055, py1 - 0.008, zf + PH - pt - 0.05), 0.05, rng, bc)
    for yp in (py0 + 0.10, (py0 + py1) / 2 + 0.10):
        log(mb, (px1 - 0.075, yp, zf + 0.008), (px1 - 0.075, yp, zbeam - 0.06), 0.065, rng, g.mixs(wood(0.45), soot, 0.15))
    info["polati"] = dict(x=[px0, px1], y=[py0, py1], top=zf + PH)

    # ---------------- стол: в красном углу, наискось от печи; верх TABLE.height, до точки TABLE.gap
    tx1 = x_rf - TG
    tx0 = tx1 - 1.50
    ty1 = y_bf - TG
    ty0 = ty1 - 0.85
    tt = 0.05
    mb = P["int_table"]
    ttop = zf + TH
    yb_ = ty0
    for wd in (0.47, 0.38):              # две тёсаные доски разной ширины: шов не по оси стола
        col = wood(rng.uniform(0.10, 0.22))
        box(mb, ((tx0 + tx1) / 2, yb_ + wd / 2, ttop - tt / 2), (1, 0, 0), (0, 1, 0), 0.75, wd / 2 - 0.001, tt / 2, col, 0.010, nw=3)
        yb_ += wd
    lc = wood(0.32)
    hz = (ttop - tt - zf - 0.002) / 2
    for lx in (tx0 + 0.12, tx1 - 0.12):
        for ly in (ty0 + 0.10, ty1 - 0.10):
            box(mb, (lx, ly, zf + 0.002 + hz), (1, 0, 0), (0, 1, 0), 0.035, 0.035, hz, lc, 0.006)
        box(mb, (lx, (ty0 + ty1) / 2, ttop - tt - 0.045), (1, 0, 0), (0, 1, 0), 0.02, 0.29, 0.045, lc, 0.005)
        box(mb, (lx, (ty0 + ty1) / 2, zf + 0.13), (1, 0, 0), (0, 1, 0), 0.025, 0.29, 0.025, lc, 0.005)
    for ly in (ty0 + 0.10, ty1 - 0.10):
        box(mb, ((tx0 + tx1) / 2, ly, ttop - tt - 0.045), (1, 0, 0), (0, 1, 0), 0.59, 0.02, 0.045, lc, 0.005)
    box(mb, ((tx0 + tx1) / 2, (ty0 + ty1) / 2, zf + 0.13), (1, 0, 0), (0, 1, 0), 0.59, 0.025, 0.025, lc, 0.005)
    info["table"] = dict(x=[tx0, tx1], y=[ty0, ty1], top=ttop)

    # ---------------- места людей (договор anchors.py)
    yc = (ty0 + ty1) / 2
    y_sp = YF + BD + 0.30
    anchor("eat_table_1", "eat", "table", tx0 + 0.38, y_bf, zf, (0.0, -1.0, 0.0), "задняя лавка, лицом к камере")
    anchor("eat_table_2", "eat", "table", tx0 + 1.02, y_bf, zf, (0.0, -1.0, 0.0), "задняя лавка, лицом к камере")
    anchor("eat_table_3", "eat", "table", x_rf, yc, zf, (-1.0, 0.0, 0.0), "правая лавка, во главе стола, красный угол")
    anchor("sit_bench_1", "sit", "bench", x_rf, y_sp + 1.20, zf, (-1.0, 0.0, 0.0), "правая лавка")
    anchor("sit_bench_2", "sit", "bench", x_rf, y_sp + 1.85, zf, (-1.0, 0.0, 0.0), "правая лавка")
    anchor("sit_bench_3", "sit", "bench", -0.50, y_bf, zf, (0.0, -1.0, 0.0), "задняя лавка, у края полатей")
    anchor("sit_bench_4", "sit", "bench", 0.15, y_bf, zf, (0.0, -1.0, 0.0), "задняя лавка")
    anchor("sit_bench_5", "sit", "bench", x_rf, y_sp + 2.50, zf, (-1.0, 0.0, 0.0), "правая лавка, у угла стола")
    anchor("spin_bench_1", "spin", "bench", x_rf, y_sp, zf, (-1.0, 0.0, 0.0), "правая лавка у передней стены, у светца")
    sxb = x_rf - 0.90
    anchor("sleep_bench_1", "sleep", "bench", sxb, (YF + y_ff) / 2, zf + BH, (1.0, 0.0, 0.0),
           "передняя лавка, голова к правому углу")
    anchor("sleep_bench_2", "sleep", "bench", (XL + x_lf) / 2, ly0 + 1.0, zf + BH, (0.0, 1.0, 0.0),
           "левая лавка под полатями: с камеры игры почти не видно")
    anchor("sleep_polati_1", "sleep", "polati", px0 + 0.42, py0 + 1.05, zf + PH, (0.0, 1.0, 0.0), "полати у стены (условность)")
    anchor("sleep_polati_2", "sleep", "polati", px0 + 1.18, py0 + 1.05, zf + PH, (0.0, 1.0, 0.0), "полати у края (условность)")

    # ---------------- светец с лучиной у пряхи; под концом лучины — корытце с водой
    mb = P["int_light"]
    sp = Vector((x_rf - 0.70, y_sp - 0.05, zf))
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
    ey = perp
    box(mb, fork + Vector((0, 0, 0.03)) + d3 * 0.15, d3, ey, 0.19, 0.011, 0.0025, g.hexs(LUCH), 0.001)
    tip = fork + Vector((0, 0, 0.03)) + d3 * 0.34
    lathe(mb, tip.x, tip.y, zf + 0.002, [(0, 0), (0.07, 0), (0.10, 0.06), (0.09, 0.06), (0, 0.035)], 8,
          [wc, wc, wc, g.hexs(WATER), g.hexs(WATER)], rng)
    lights.append(dict(name="light_luchina", pos=tuple(tip), fwd=(d.x, d.y, 0.0), color=LUCHINA_LIGHT,
                       what="горящий конец лучины в светце; +Z точки — куда смотрит лучина"))

    # ---------------- прялка у пряхи: донце на лавке, лопасть стоймя, кудель на верху лопасти (anchors.DISTAFF)
    mb = P["int_distaff"]
    a_sp = next(a for a in anchors if a["name"] == "spin_bench_1")
    pa, fw = Vector(a_sp["pos"]), Vector(a_sp["fwd"])
    lf = Vector((0, 0, 1)).cross(fw)
    q = pa + lf * AN.DISTAFF["x"] + fw * AN.DISTAFF["z"]
    dcol = wood(0.3)
    box(mb, (q + lf * 0.14).to_tuple()[:2] + (zf + BH + 0.016,), fw, lf, 0.075, 0.20, 0.015, dcol, 0.005)
    log(mb, (q.x, q.y, zf + BH + 0.03), (q.x, q.y, zf + 0.67), 0.022, rng, dcol)
    top = zf + AN.DISTAFF["blade_top"]
    box(mb, (q.x, q.y, (zf + 0.66 + top) / 2), fw, (0, 0, 1), 0.085, (top - zf - 0.66) / 2, 0.011, wood(0.22), 0.004)
    kq = q - lf * 0.035
    fx = g.hexs(FLAX)
    lathe(mb, kq.x, kq.y, top - 0.205, [(0, 0), (0.05, 0.02), (0.075, 0.07), (0.068, 0.13), (0.04, 0.175), (0, 0.19)], 8,
          [fx, fx, g.mixs(fx, (1, 1, 1), 0.15), fx, g.mixs(fx, (1, 1, 1), 0.1), fx], rng)

    # ---------------- кадки, горшки, миски, хлеб
    mb = P["int_vessels"]
    kw, hoop = wood(0.35), g.mixs(dark, soot, 0.35)
    fk = {s: I.face(s, zf, zf + 0.6) for s in "LF"}
    kx, ky = fk["L"] + GAP + 0.27, fk["F"] + GAP + 0.27
    kadka(mb, kx, ky, zf + 0.002, 0.24, 0.55, rng, kw, hoop)                                    # вода у двери
    kadka(mb, fk["L"] + GAP + 0.80, fk["F"] + GAP + 0.20, zf + 0.002, 0.17, 0.30, rng, wood(0.3), hoop, hoops=1)   # ушат
    info["water_kadka"] = [kx, ky]
    kadka(mb, x_lf + 0.30, ly0 + 1.05 - 0.55, zf + 0.002, 0.22, 0.50, rng, wood(0.4), hoop, lid=True)       # под полатями
    kadka(mb, x_lf + 0.27, ly0 + 1.05 + 0.15, zf + 0.002, 0.20, 0.45, rng, wood(0.42), hoop, lid=True)
    pot(mb, sx1 + 0.20, sy1 - 0.25, zf + 0.002, 0.17, 0.46, rng, g.hexs(POT2), segs=10)                  # корчага
    for dx_, dy_, pc_ in ((-0.30, -0.16, POT), (-0.55, -0.12, POT2)):                              # у устья, на полу
        pot(mb, mouth.x + dx_, sy0 + dy_, zf + 0.002, 0.08, 0.17, rng, g.hexs(pc_))
    pot(mb, (tx0 + tx1) / 2 - 0.05, yc + 0.02, ttop, 0.10, 0.19, rng, g.hexs(POT), food=KASHA)
    for a in anchors:
        if a["pose"] == "eat":
            bp = Vector(a["pos"]) + Vector(a["fwd"]) * BZ
            bowl(mb, bp.x, bp.y, ttop, 0.075, 0.055, rng, g.hexs(POT2), food=KASHA)
    lathe(mb, tx1 - 0.35, ty0 + 0.24, ttop, [(0, 0), (0.10, 0), (0.115, 0.03), (0.085, 0.07), (0, 0.085)], 8,
          [g.hexs(BREAD)] * 2 + [g.mixs(g.hexs(BREAD), (1, 1, 1), 0.1)] * 2 + [g.mixs(g.hexs(BREAD), (0, 0, 0), 0.1)], rng)

    # ---------------- полица на задней стене (реконструкция музея Руссы), на ней горшки
    mb = P["int_shelf"]
    zs = zf + 1.52
    sy_1 = I.face("B", zs - 0.22, zs + 0.20) - GAP             # кронштейны, доска и горшки на ней
    sy_0 = sy_1 - 0.22
    shx0, shx1 = -0.20, 1.40
    sc = g.mixs(wood(0.3), soot, 0.25)
    box(mb, ((shx0 + shx1) / 2, (sy_0 + sy_1) / 2, zs - 0.0175), (1, 0, 0), (0, 1, 0), (shx1 - shx0) / 2, 0.11, 0.0175, sc, 0.006, nw=2)
    for bx in (shx0 + 0.12, shx1 - 0.12):
        box(mb, (bx, sy_1 - 0.09, zs - 0.035 - 0.09), (1, 0, 0), (0, 1, 0), 0.015, 0.09, 0.09, sc, 0.004)
    for k, bx in enumerate((shx0 + 0.35, shx0 + 0.85, shx0 + 1.35)):
        pot(P["int_vessels"], bx, (sy_0 + sy_1) / 2, zs + 0.002, 0.075 + 0.01 * (k % 2), 0.15 + 0.02 * (k % 2), rng,
            g.hexs(POT if k % 2 else POT2), segs=7)
    info["shelf"] = dict(x=[shx0, shx1], y=[sy_0, sy_1], top=zs)

    # ================= мелочи: слово владельца 30.11 «ещё богаче убранство, ещё мелочей добавить» =================
    # жилая изба — плотно, но без свалки; места людей и проходы держат проверки places и passage
    seat = zf + BH
    wcol = lambda: wood(rng.uniform(0.18, 0.32))      # noqa: E731  точёное дерево мисок, ложек, ковшей
    mbv, mbs = P["int_vessels"], P["int_storage"]
    birch = g.hexs(BIRCH)
    # --- полица на правой стене: между пряхой и sit_bench_1, кронштейны мимо голов сидящих
    zs2 = zf + 1.52
    rx1 = I.face("R", zs2 - 0.22, zs2 + 0.30) - GAP
    rx0 = rx1 - 0.22
    ry0, ry1 = y_sp + 0.50, y_sp + 1.65
    sc2 = g.mixs(wood(0.3), soot, 0.25)
    box(P["int_shelf"], ((rx0 + rx1) / 2, (ry0 + ry1) / 2, zs2 - 0.0175), (0, 1, 0), (-1, 0, 0), (ry1 - ry0) / 2, 0.11, 0.0175,
        sc2, 0.006, nw=2)
    for by in (y_sp + 0.62, y_sp + 1.53):
        box(P["int_shelf"], (rx1 - 0.09, by, zs2 - 0.035 - 0.09), (1, 0, 0), (0, 1, 0), 0.09, 0.015, 0.09, sc2, 0.004)
    rxc = (rx0 + rx1) / 2
    pot(mbv, rxc, y_sp + 0.72, zs2 + 0.002, 0.085, 0.17, rng, g.hexs(POT))
    for k in range(3):                                            # стопка деревянных мисок
        bowl(mbv, rxc, y_sp + 0.93, zs2 + 0.002 + 0.02 * k, 0.085, 0.045, rng, wcol())
    pot(mbv, rxc, y_sp + 1.13, zs2 + 0.002, 0.09, 0.26, rng, g.hexs(POT2))      # корчажка
    ladle(mbv, rxc, y_sp + 1.32, zs2 + 0.002, "y", rng, wcol())
    pot(mbv, rxc, y_sp + 1.56, zs2 + 0.002, 0.075, 0.15, rng, g.hexs(POT))
    # --- задняя полица: между горшками миски, ковш, ложки, чашка
    syc = (sy_0 + sy_1) / 2
    for k in range(3):
        bowl(mbv, shx0 + 0.14, syc, zs + 0.002 + 0.02 * k, 0.085, 0.045, rng, wcol())
    ladle(mbv, shx0 + 0.53, syc, zs + 0.002, "x", rng, wcol())
    for k in range(2):
        spoon(mbv, Vector((shx0 + 1.10, syc - 0.04 + 0.07 * k, zs + 0.008)), "x", rng, wcol())
    bowl(mbv, shx0 + 1.51, syc, zs + 0.002, 0.07, 0.06, rng, g.hexs(POT2))
    # --- ковш на кадке с водой у двери
    ladle(mbv, kx + 0.05, ky + 0.03, zf + 0.002 + 0.475, "x", rng, wcol())
    # --- веретено на донце прялки: стержень и пряслице розового шифера (НС: 1200 веретён, больше 3000 пряслиц)
    zsp = zf + BH + 0.031 + 0.008
    s0, s1 = q + lf * 0.06 + fw * 0.035, q + lf * 0.30 + fw * 0.035
    log(P["int_distaff"], (s0.x, s0.y, zsp), (s1.x, s1.y, zsp), 0.007, rng, wood(0.25))
    w0, w1 = q + lf * 0.10 + fw * 0.035, q + lf * 0.115 + fw * 0.035
    log(P["int_distaff"], (w0.x, w0.y, zsp), (w1.x, w1.y, zsp), 0.017, rng, g.hexs(SLATE))
    # --- зыбка на очепе: матицы нет — очеп привязан к средней стойке полатей; висит у задней лавки
    mb = P["int_cradle"]
    yo = (py0 + py1) / 2 + 0.10
    oA, oB = Vector((px1 - 0.06, yo, zf + 1.40)), Vector((px1 + 1.05, yo, zf + 1.66))
    log(mb, oA, oB, 0.03, rng, g.mixs(wood(0.5), soot, 0.2))
    cz = zf + 0.52
    cl, lnc = g.hexs("#C8A878"), g.hexs(SHIRT)
    lathe(mb, oB.x, yo, cz, [(0, 0), (0.19, 0), (0.21, 0.04), (0.21, 0.23), (0.196, 0.23), (0.196, 0.07), (0, 0.06)], 12,
          [g.mixs(cl, (0, 0, 0), 0.25), cl, cl, g.mixs(cl, (1, 1, 1), 0.1), g.mixs(cl, (0, 0, 0), 0.2), lnc, lnc], rng, kx=1.9)
    hook = oB - Vector((0, 0, 0.03))
    for sxr in (-1, 1):
        for syr in (-1, 1):
            pr_ = Vector((oB.x + sxr * 0.30, yo + syr * 0.15, cz + 0.23))
            dv = hook - pr_
            ex_ = dv.normalized()
            ey_ = ex_.cross(Vector((0, 0, 1))).normalized()
            box(mb, (pr_ + hook) / 2, ex_, ey_, dv.length / 2, 0.004, 0.004, g.hexs(ROPE), 0.001)
    info["cradle"] = dict(center=[oB.x, yo, cz], hook=[oB.x, yo, oB.z])
    # --- травы и лук на жерди вдоль задней стены, ниже среза лупы
    mb = P["int_hanging"]
    zpl = zf + 1.80
    fbh = I.face("B", zpl - 0.40, zpl + 0.05) - GAP
    yp = fbh - 0.18
    pcl = wood(0.45)
    log(mb, (px1 + 0.09, yp, zpl), (x_rf + 0.24, yp, zpl), 0.022, rng, pcl)
    for px_ in (px1 + 0.24, (px1 + x_rf) / 2 + 0.3, x_rf + 0.09):
        box(mb, (px_, (yp + fbh) / 2, zpl - 0.03), (0, 1, 0), (-1, 0, 0), (fbh - yp) / 2, 0.014, 0.014, g.mixs(pcl, dark, 0.2), 0.004)
    for hx_, kind in ((-0.82, "herb"), (-0.57, "herb"), (-0.32, "herb"), (1.62, "onion")):
        if kind == "herb":
            hc = g.hexs(HERBS[rng.randrange(len(HERBS))])
            prof = [(0, -0.27), (0.045, -0.25), (0.06, -0.16), (0.03, -0.05), (0.012, -0.01), (0, 0)]
            cols = [hc, hc, g.mixs(hc, (1, 1, 1), 0.08), hc, g.hexs(ROPE), g.hexs(ROPE)]
        else:
            hc = g.hexs(ONION)
            prof = [(0, -0.30), (0.05, -0.27), (0.03, -0.22), (0.05, -0.17), (0.03, -0.12), (0.04, -0.07), (0, 0)]
            cols = [hc, hc, g.mixs(hc, (0, 0, 0), 0.25), hc, g.mixs(hc, (0, 0, 0), 0.25), hc, g.hexs(ROPE)]
        lathe(mb, hx_, yp, zpl - 0.02, prof, 6, cols, rng)
    # --- рубаха на той же жерди у правого угла, лицом к камере (над задней лавкой, где мест нет)
    shc = g.hexs(SHIRT)
    box(mb, (2.10, yp - 0.03, zpl - 0.02 - 0.30), (1, 0, 0), (0, 0, 1), 0.22, 0.29, 0.008, shc, 0.003)
    box(mb, (2.10, yp - 0.03, zpl - 0.09), (1, 0, 0), (0, 0, 1), 0.34, 0.07, 0.009, g.mixs(shc, (0, 0, 0), 0.05), 0.003)
    # --- свита на грядке под краем полатей, между стойками
    xg, zg = px1 + 0.06, zf + 1.30
    log(mb, (xg, py0 + 0.06, zg), (xg, yo + 0.04, zg), 0.02, rng, wood(0.4))
    for yy_ in (py0 + 0.10, yo):
        box(mb, (px1 + 0.025, yy_, zg - 0.03), (1, 0, 0), (0, 1, 0), 0.05, 0.014, 0.014, wood(0.45), 0.004)
    for y0_, y1_, drop, gc in ((py0 + 0.50, py0 + 1.25, 0.62, SVITA),):
        col = g.hexs(gc)
        for sg in (-1, 1):
            ey_ = Vector((sg * 0.14, 0, -0.99)).normalized()
            top_ = Vector((xg + sg * 0.024, (y0_ + y1_) / 2, zg + 0.018))
            box(mb, top_ + ey_ * (drop / 2), (0, 1, 0), ey_, (y1_ - y0_) / 2, drop / 2, 0.008,
                g.mixs(col, (0, 0, 0), 0.08 if sg > 0 else 0.0), 0.003)
    # --- у входа: вёдра под передней лавкой, серп на ней, топор у её края
    mb = P["int_tools"]
    nfl = int(math.ceil((x_rf - fx0) / 1.4))
    fleg = [fx0 + 0.08 + (x_rf - fx0 - 0.16) * k / nfl for k in range(nfl + 1)]
    yfc = (YF + y_ff) / 2
    info["buckets"] = []
    for k, bx_ in enumerate(((fleg[0] + fleg[1]) / 2 - 0.20, (fleg[0] + fleg[1]) / 2 + 0.20)):
        bucket(mbv, bx_, yfc + 0.01, zf + 0.002, 0.125, 0.27, rng, wood(0.32 + 0.06 * k), hoop)
        info["buckets"].append([bx_, yfc + 0.01])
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
    ab = Vector((fx0 + 0.36, y_ff + 0.22, zf + 0.002))
    at = Vector((fx0 + 0.30, y_ff + 0.012, seat - 0.025))
    log(mb, ab + Vector((0, 0, 0.05)), at, 0.017, rng, wood(0.35))                                     # топорище
    dax = (at - ab).normalized()
    exa = (Vector((1, 0, 0)) - dax * dax.x).normalized()
    box(mb, ab + Vector((0, 0, 0.055)) + exa * 0.04, exa, dax, 0.075, 0.045, 0.016, g.hexs(IRON), 0.004)  # топор обухом вниз
    # --- ларь с коробом под полатями, короб и лукошки под лавками
    lc0 = Vector((x_lf + 0.48, y_bf - 0.32, zf + 0.002))
    lar(mbs, lc0, 0.80, 0.46, 0.48, wood(0.5))
    korob(mbs, lc0 + Vector((0.15, 0, 0.48 + 0.002)), "x", 0.32, 0.24, 0.20, birch)
    rln = int(math.ceil((y_bf - YF) / 1.4))
    rleg = [YF + 0.08 + (y_bf - YF - 0.16) * k / rln for k in range(rln + 1)]
    korob(mbs, Vector((x_rf + 0.22, (rleg[1] + rleg[2]) / 2, zf + 0.002)), "y", 0.34, 0.26, 0.24, birch)
    lukoshko(mbs, x_rf + 0.22, (rleg[2] + rleg[3]) / 2, zf + 0.002, 0.13, 0.20, rng, BERRY)
    bln = int(math.ceil((XR - XL) / 1.4))
    bleg = [XL + 0.08 + (XR - XL - 0.16) * k / bln for k in range(bln + 1)]
    lukoshko(mbs, (bleg[2] + bleg[3]) / 2, y_bf + 0.22, zf + 0.002, 0.14, 0.22, rng, GRAIN)
    # --- овчина на правой лавке между пряхой и sit_bench_1 (на местах лёжа она подняла бы лежанку)
    fleece(P["int_skins"], x_rf, XR - 0.01, y_sp + 0.33, y_sp + 0.87, seat, rng)
    info["korchaga"] = [sx1 + 0.20, sy1 - 0.25]
    # проход: от двери вправо за печь (площадка) и середина избы до стола — относительно печи, стола и лавок
    info["passage"] = [[sx1 + 0.08, sx1 + 1.40, fl["F"] + DOOR_DEPTH, fl["F"] + 1.70, zf + 0.005, zf + 1.70],
                       [sx1 + 0.40, x_rf - 0.70, fl["F"] + 1.70, ty0 - 0.25, zf + 0.005, zf + 1.70]]
    # --- охапка колотых дров у правого бока печи, перед корчагой: за площадкой прохода
    for k in range(6):
        lay, col_ = divmod(k, 3)
        yy_ = fl["F"] + 1.80 + 0.10 * col_ + 0.05 * lay
        zz_ = zf + 0.064 + 0.09 * lay
        x0_ = sx1 + 0.05 + rng.uniform(-0.01, 0.01)
        g.add_log(mbs, (x0_, yy_, zz_), (x0_ + 0.28 + rng.uniform(-0.02, 0.02), yy_, zz_), rng.uniform(0.045, 0.055), rng, segs=5,
                  mids=(), taper=0.04, wobble=0.004, sag=0.0, lump=0.04, col_side=wood(rng.uniform(0.05, 0.25)),
                  col_end=g.hexs(g.PAL["end_grain"]), col_heart=g.mixs(g.hexs(g.PAL["end_grain"]), dark, 0.3),
                  col_ring=g.hexs(g.PAL["end_grain"]), dome=0.004)

    info["door_box"] = [I.door_l + 0.01, I.door_r - 0.01, -(I.axis + 0.2), fl["F"] + DOOR_DEPTH, zf + 0.005, I.door_top - 0.012]
    return P, anchors, lights, info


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
    parts, anchors, lights, info = build(I, A)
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
    for i, k in enumerate(PARTS):                 # номер части — во втором UV (u), как куски стройки у избы
        parts[k].P = [i] * len(parts[k].V)
    for i, s in enumerate("FBLR"):
        soot[s].P = [i] * len(soot[s].V)
    objs.append(g.make_object(name + "_mesh", g.merge_mb([parts[k] for k in PARTS]), mat, root, piece_uv=True))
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
    return dict(name=name, objs=objs, parts=parts, soot=soot, anchors=anchors, lights=lights, info=info, mat=mat,
                hashes=dict(positions_faces=hp, vertex_colors=hc),
                seconds=dict(geometry=round(t1 - t0, 2), ao=round(t2 - t1, 2)))


# ================================================================ проверки — по готовому GLB
def read_glb(path):
    G = GR.GLB(path)
    W = GR.world_mats(G)
    meshes, nodes, mesh_tris = {}, {}, {}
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
            for k, nm in enumerate(names):          # части — по номеру во втором UV
                tri = d["tri"][pid[d["tri"][:, 0]] == k]
                used = np.unique(tri)
                remap = np.full(len(Vb), -1, int)
                remap[used] = np.arange(len(used))
                meshes[nm] = dict(V=Vb[used], T=remap[tri])
        else:
            f = M[:3, :3] @ np.array([0.0, 0.0, 1.0])
            t = M[:3, 3]
            nodes[n.get("name", "")] = dict(pos_g=t, fwd_g=f, pos=np.array([t[0], -t[2], t[1]]),
                                            fwd=np.array([f[0], -f[2], f[1]]))
    return G, meshes, nodes, mesh_tris


def furniture(meshes):
    return [k for k in meshes if k.startswith("int_") and not k.startswith("int_soot")]


def check_walls(meshes, ib, axis):
    worst, bad, where = 1e9, 0, ""
    for k in furniture(meshes):
        for v in meshes[k]["V"]:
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
                for dl in (-0.16, 0.0, 0.16):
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


def check_places(meshes, nodes, plan, zf):
    """Места людей свободны: у сидящих — тело над сиденьем и голени перед ним, у лежащих — тело над лежанкой; в этих
    объёмах нет ни вершины, ни середины грани убранства (прялка пряхи не в счёт — она её)."""
    seat = zf + AN.BENCH["height"]
    pts = {k: np.concatenate([m["V"], m["V"][m["T"]].mean(1)]) for k, m in meshes.items()
           if k.startswith("int_") and not k.startswith("int_soot") and len(m["T"])}
    bad, rows = 0, []
    for a in plan:
        nd = nodes.get(a["name"])
        if nd is None:
            continue
        p, f = nd["pos"], nd["fwd"]
        lf = np.array([-f[1], f[0], 0.0])
        if a["pose"] == "sleep":
            boxes = [(-0.18, 0.18, -0.90, 0.80, p[2] + 0.02, p[2] + 0.28)]
        else:
            boxes = [(-0.18, 0.18, -0.36, -0.08, seat + 0.03, seat + 0.90), (-0.18, 0.18, 0.03, 0.22, zf + 0.03, seat - 0.03)]
        for k, P_ in pts.items():
            if a["pose"] == "spin" and k == "int_distaff":
                continue
            d = P_ - p
            la, fo = d @ lf, d @ f
            for l0, l1, f0, f1, z0, z1 in boxes:
                msk = (la > l0) & (la < l1) & (fo > f0) & (fo < f1) & (P_[:, 2] > z0) & (P_[:, 2] < z1)
                if msk.any():
                    bad += int(msk.sum())
                    rows.append([a["name"], k, int(msk.sum())])
    return dict(ok=bad == 0, value=bad, rows=rows[:8])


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
    C["apart"] = dict(check_apart(nodes, plan, zf), what="места людей не налезают друг на друга", limit="0 пар")
    C["lights"] = dict(check_lights(meshes, nodes, info), what="точки огня: в устье печи и на конце лучины", limit="0")
    C["soot"] = dict(check_soot(meshes, ib), what="копоть лежит на брёвнах: до грани не дальше 12 мм", limit="<= 0.012 м")
    C["floor"] = dict(check_floor(meshes, zf), what="ничто, кроме подзора пола, не ниже пола", limit=">= 0")
    C["budget"] = dict(ok=4000 <= total <= budget, value=total, what="треугольников на всё убранство",
                       limit="4000 … %d" % budget)
    return C, tris


def run_probes(meshes, nodes, plan, info, ib, axis, zf):
    """Подсадка: испорченная копия обязана получить «мимо»."""
    out = []
    m1 = {k: dict(V=m["V"].copy(), T=m["T"]) for k, m in meshes.items()}
    yb = info["benches"]["front_edges"]["back"]
    V = m1["int_benches"]["V"]
    sel = V[:, 1] > yb - 0.005
    # вдвинуть на измеренный лучом зазор + 1 см: ближняя к стене вершина задней лавки окажется в бревне при любой избе
    dmin = min((ib.ray_cast(Vector(tuple(float(x) for x in v)), Vector((0, 1, 0)), 1.0)[3] or 1.0) for v in V[sel])
    V[sel, 1] += dmin + 0.01
    r = check_walls(m1, ib, axis)
    out.append(dict(name="задняя лавка в стену на измеренный зазор + 1 см (%.1f см)" % ((dmin + 0.01) * 100), check="walls",
                    got_ok=r["ok"], value=r["value"], shift_m=round(dmin + 0.01, 4), fired=not r["ok"]))
    m2 = {k: dict(V=m["V"].copy(), T=m["T"]) for k, m in meshes.items()}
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

    g.fresh_scene()
    S = make_scene(I, A, name)
    t = time.perf_counter()
    g.export_glb(glb, S["objs"])
    S["seconds"]["export"] = round(time.perf_counter() - t, 2)
    h1 = sha(glb)

    t = time.perf_counter()
    G, meshes, nodes, mesh_tris = read_glb(glb)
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
    m5 = {k: dict(V=m["V"].copy(), T=m["T"]) for k, m in meshes.items()}
    w0 = I.windows[0] if I.windows else dict(side="L", along=[0, 0], z=[0, 0])
    k0 = 0 if w0["side"] in "RL" else 1
    q5 = np.zeros(3)
    q5[1 - k0], q5[2] = sum(w0["along"]) / 2, sum(w0["z"]) / 2
    q5[k0] = (I.axis - 0.20) * (-1.0 if w0["side"] in "LF" else 1.0)
    m5["int_soot_left"]["V"][0] = q5
    r5 = check_windows(m5, I.windows, I.axis)
    probes.append(dict(name="вершина копоти в щели окна", check="windows", got_ok=r5["ok"], value=r5["value"],
                       fired=not r5["ok"]))
    C["places"] = dict(check_places(meshes, nodes, S["anchors"], A.floor), limit="0 точек",
                       what="места людей свободны: тело и голени у сидящих, тело у лежащих")
    rp = [check_door(meshes, bx) for bx in S["info"]["passage"]]
    C["passage"] = dict(ok=all(r["ok"] for r in rp), value=sum(r["value"] for r in rp),
                        parts=sorted({q for r in rp for q in r["parts"]}), limit="0 точек сетки",
                        what="проход свободен: от двери вправо за печь и середина избы до стола")
    m6 = {k: dict(V=m["V"].copy(), T=m["T"]) for k, m in meshes.items()}
    V6 = m6["int_vessels"]["V"]
    bx6, by6 = S["info"]["buckets"][0]
    sel = (np.hypot(V6[:, 0] - bx6, V6[:, 1] - by6) < 0.16) & (V6[:, 2] < A.floor + 0.40)
    nd6 = nodes["sit_bench_1"]
    tg6 = nd6["pos"] + nd6["fwd"] * 0.12
    V6[sel] += np.array([tg6[0] - bx6, tg6[1] - by6, 0.0])
    r6 = check_places(m6, nodes, S["anchors"], A.floor)
    probes.append(dict(name="ведро в ноги sit_bench_1", check="places", got_ok=r6["ok"], value=r6["value"], fired=not r6["ok"]))
    m7 = {k: dict(V=m["V"].copy(), T=m["T"]) for k, m in meshes.items()}
    V7 = m7["int_vessels"]["V"]
    kx7, ky7 = S["info"]["korchaga"]
    sel = (np.hypot(V7[:, 0] - kx7, V7[:, 1] - ky7) < 0.20) & (V7[:, 2] < A.floor + 0.5)
    b7 = S["info"]["passage"][0]
    V7[sel] += np.array([(b7[0] + b7[1]) / 2 - kx7, (b7[2] + b7[3]) / 2 - ky7, 0.0])
    r7 = [check_door(m7, bx) for bx in S["info"]["passage"]]
    probes.append(dict(name="корчага в проход за дверью", check="passage", got_ok=all(r["ok"] for r in r7),
                       value=sum(r["value"] for r in r7), fired=not all(r["ok"] for r in r7)))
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
                               convention="условность игры" if a["place"] == "polati" else ""))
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
                    door_box_godot=dict(x=[round(inf["door_box"][0], 3), round(inf["door_box"][1], 3)],
                                        y=[round(inf["door_box"][4], 3), round(inf["door_box"][5], 3)],
                                        z=[round(-inf["door_box"][3], 3), round(-inf["door_box"][2], 3)])),
        checks=C, probes=probes, ok=all(c["ok"] for c in C.values()) and all(p["fired"] for p in probes),
        sha256=h1, hashes=S["hashes"], repeat=rep, previews=prev,
        seconds=dict(S["seconds"], checks=secs_checks, render=secs_render,
                     total=round(time.perf_counter() - t_all, 2)),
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
