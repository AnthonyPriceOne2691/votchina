"""Предметы у входа — по ним постройку узнают с камеры (разведка 7 — 01: «сруб, навес и свой предмет у входа»).

Кодом, как изба: сетки замкнуты, цвет — в вершинах (материал без фактуры, make_material), размеры настоящие.
Здесь общее для амбара и служб; свои предметы построек — в их файлах bld_<id>.py.
- sack: куль с зерном, стоит (рогожный, перевязан сверху) — 0,6 м, как в руках у фигурки аниматора;
- sacks: кучка кулей на рогоже, часть лежит сверху;
- kad: кадь — широкая низкая бочка без крышки с зерном вровень с краем, два обруча;
- rogozha: рогожа — плоская подстилка из лыка.
Цвета — из визуального стиля: лён, рожь, солома, дерево.
"""
import math

from mathutils import Vector

import vgeo as g

LINEN, LINEN_SH = g.hexs("#EDE6D6"), g.hexs("#CFC4AE")
RYE, STRAW = g.hexs("#DBA83A"), g.hexs("#EADBA8")
WOOD_L, WOOD_D, END = g.hexs(g.PAL["wood_light"]), g.hexs(g.PAL["wood_dark"]), g.hexs(g.PAL["end_grain"])
BAST = g.mixs(STRAW, WOOD_D, 0.62)                  # рогожа, лыко: жёлто-бурая, темнее кулей
SACK = g.mixs(STRAW, WOOD_D, 0.42)                  # рогожный куль: светлее подстилки, темнее соломы


def _cyl(mb, rng, p0, p1, r, col, col_end, segs=12, profile=((0.0, 0.55), (0.07, 0.86), (0.16, 1.0)),
         lump=0.06, wobble=0.01, taper=0.0):
    g.add_log(mb, p0, p1, r, rng, segs=segs, profile=profile, wobble=wobble, lump=lump, taper=taper, sag=0.0,
              col_side=col, col_end=col_end, col_heart=col_end, col_ring=col_end, cap_rings=0, dome=0.02)


def sack(mb, rng, pos, h=0.70, r=0.19, lean=(0.0, 0.0), col=None):
    """Куль стоит: низ чуть в земле, верх перехвачен — сужение и тёмная завязка."""
    col = col or g.mixs(SACK, WOOD_D, rng.uniform(0.0, 0.18))
    x, y, z = pos
    p0 = Vector((x, y, z - 0.02))
    p1 = Vector((x + lean[0], y + lean[1], z + h))
    _cyl(mb, rng, p0, p1, r * rng.uniform(0.92, 1.06), col, g.mixs(col, WOOD_D, 0.25), segs=12,
         profile=((0.0, 0.70), (0.06, 0.95), (0.14, 1.0)), lump=0.07, taper=0.16)
    top = p1 + (p1 - p0).normalized() * 0.01           # перехват и хохолок завязки
    tie = g.mixs(col, WOOD_D, 0.55)
    _cyl(mb, rng, top - Vector((0, 0, 0.06)), top + Vector((0, 0, 0.05)), r * 0.30, tie, tie, segs=8,
         profile=((0.0, 0.8), (0.03, 1.0)), lump=0.04)
    _cyl(mb, rng, top + Vector((0, 0, 0.03)), top + Vector((0, 0, 0.13)), r * 0.42, g.mixs(col, WOOD_D, 0.2),
         tie, segs=8, profile=((0.0, 0.5), (0.04, 1.0)), lump=0.12)


def sack_lying(mb, rng, pos, yaw_deg, L=0.66, r=0.20, col=None):
    col = col or g.mixs(SACK, WOOD_D, rng.uniform(0.0, 0.18))
    a = math.radians(yaw_deg)
    d = Vector((math.cos(a), math.sin(a), 0.0)) * (L / 2)
    c = Vector(pos) + Vector((0, 0, r * 0.82))
    _cyl(mb, rng, c - d, c + d, r, col, g.mixs(col, WOOD_D, 0.25), segs=12,
         profile=((0.0, 0.55), (0.09, 0.9), (0.2, 1.0)), lump=0.08)


def rogozha(mb, rng, center, w, d, yaw_deg=0.0, z=0.0):
    """Подстилка из лыка: тонкая плоская пластина с тёмной каймой по краю."""
    a = math.radians(yaw_deg)
    ex = (math.cos(a), math.sin(a), 0.0)
    ey = (-math.sin(a), math.cos(a), 0.0)
    col = g.mixs(BAST, WOOD_D, rng.uniform(0.0, 0.1))
    g.add_board(mb, Vector((center[0], center[1], z + 0.008)), ex, ey, (0, 0, 1), w / 2, d / 2, 0.008, 0.003,
                col, g.mixs(col, WOOD_D, 0.35))


def sacks(mb, rng, center, n=5, yaw_deg=0.0, mat=True, z=0.0):
    """Кучка кулей на рогоже: стоят рядом по два ряда, один-два лежат сверху. Возвращает число кулей."""
    a = math.radians(yaw_deg)
    ex = Vector((math.cos(a), math.sin(a), 0.0))
    ey = Vector((-math.sin(a), math.cos(a), 0.0))
    c = Vector((center[0], center[1], 0.0))
    stand = max(2, n - max(1, n // 4))
    cols = (stand + 1) // 2
    if mat:
        rogozha(mb, rng, (c.x, c.y), cols * 0.46 + 0.5, 1.35, yaw_deg, z=z)
    k = 0
    for i in range(stand):
        row, col_ = divmod(i, cols)
        p = c + ex * ((col_ - (cols - 1) / 2) * 0.44 + rng.uniform(-0.04, 0.04)) + ey * ((row - 0.5) * 0.44)
        sack(mb, rng, (p.x, p.y, z + 0.016), lean=(rng.uniform(-0.05, 0.05), rng.uniform(-0.05, 0.05)))
        k += 1
    for i in range(n - stand):
        p = c + ex * ((i - (n - stand - 1) / 2) * 0.5) + ey * 0.05
        sack_lying(mb, rng, (p.x, p.y, z + 0.62), yaw_deg + rng.uniform(-12, 12))
        k += 1
    return k


def kad(mb, rng, pos, r=0.34, h=0.66):
    """Кадь: клёпки (бок чуть гранёный), зерно вровень с краем, два тёмных обруча."""
    x, y, z = pos
    wood = g.mixs(WOOD_L, WOOD_D, rng.uniform(0.35, 0.55))
    g.add_log(mb, (x, y, z - 0.02), (x, y, z + h), r, rng, segs=16, profile=((0.0, 0.97), (0.025, 1.0)),
              wobble=0.004, lump=0.012, taper=0.10, sag=0.0, col_side=wood, col_end=RYE, col_heart=RYE,
              col_ring=g.mixs(RYE, WOOD_D, 0.2), cap_rings=1, dome=0.03)
    hoop = g.mixs(WOOD_D, (0.25, 0.2, 0.15), 0.4)
    for zz in (z + 0.12, z + h - 0.12):
        t = (zz - z) / h
        rr = r * (1 + 0.10 * (0.5 - t)) + 0.012
        g.add_log(mb, (x, y, zz - 0.025), (x, y, zz + 0.025), rr, rng, segs=16, profile=((0.0, 1.0), (0.03, 1.0)),
                  wobble=0.0, lump=0.0, taper=0.0, sag=0.0, col_side=hoop, col_end=hoop, col_heart=hoop,
                  col_ring=hoop, cap_rings=0, dome=0.0)
