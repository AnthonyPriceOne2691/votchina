"""Предметы у входа — по ним постройку узнают с камеры (разведка 7 — 01: «сруб, навес и свой предмет у входа»).

Кодом, как изба: сетки замкнуты, размеры настоящие. С 30.11 (отзыв владельца об общем виде: «добавить фактуры и
рисунка мелким деталям типа мешков») — с фактурой:
- ткань (кули, рогожа) — в сетку mb.cloth, лист рогожи vcloth.py: переплетение лент, складки, шов, перехват;
- дерево (кадь, поленница) — в сетку mb.wood, общий лист дерева: волокна, кольца на торцах;
- прочее (зерно в кади) — в саму mb, цвет вершин.
Если у mb нет .cloth и .wood, всё идёт в mb (как раньше). Сборщики (buildings.py, barn.py, village.py) дают
обе сетки и свои материалы; цвет вершин ткани и дерева делится на MEAN листа.
- sack — куль с зерном стоит (рогожный, перевязан сверху), 0,7 м; sack_lying — лежит;
- sacks — кучка кулей на рогоже, часть лежит сверху; rogozha — подстилка из лыка;
- kad — кадь: клёпки, два обруча, зерно горкой вровень с краем;
- polennitsa — поленница вдоль стены: поленья по 0,5 м торцами наружу, рядами.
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


def cloth_of(mb):
    return getattr(mb, "cloth", mb)


def wood_of(mb):
    return getattr(mb, "wood", mb)


def _cyl(mb, rng, p0, p1, r, col, col_end, segs=12, profile=((0.0, 0.55), (0.07, 0.86), (0.16, 1.0)),
         lump=0.06, wobble=0.01, taper=0.0):
    g.add_log(mb, p0, p1, r, rng, segs=segs, profile=profile, wobble=wobble, lump=lump, taper=taper, sag=0.0,
              col_side=col, col_end=col_end, col_heart=col_end, col_ring=col_end, cap_rings=0, dome=0.02)


def _around(mb, n0, n1, axis_p, axis_d, fn):
    """Для вершин n0…n1 — угол вокруг оси и вектор от неё; fn(номер, угол, вектор) правит вершину."""
    a = Vector(axis_d).normalized()
    ref = Vector((1, 0, 0)) if abs(a.x) < 0.9 else Vector((0, 1, 0))
    u = (ref - a * ref.dot(a)).normalized()
    w = a.cross(u)
    for i in range(n0, n1):
        d = mb.V[i] - Vector(axis_p)
        rv = d - a * d.dot(a)
        if rv.length < 1e-6:
            continue
        fn(i, math.atan2(rv.dot(w), rv.dot(u)), rv)


def sack(mb, rng, pos, h=0.70, r=0.19, lean=(0.0, 0.0), col=None):
    """Куль стоит: низ чуть в земле, складки вдоль, шов сбоку темнее, верх перехвачен, хохолок завязки."""
    cm = cloth_of(mb)
    col = col or g.mixs(SACK, WOOD_D, rng.uniform(0.0, 0.18))
    x, y, z = pos
    p0 = Vector((x, y, z - 0.02))
    p1 = Vector((x + lean[0], y + lean[1], z + h))
    n0 = len(cm.V)
    _cyl(cm, rng, p0, p1, r * rng.uniform(0.92, 1.06), col, g.mixs(col, WOOD_D, 0.25), segs=16,
         profile=((0.0, 0.70), (0.06, 0.95), (0.14, 1.0)), lump=0.07, taper=0.16)
    n1 = len(cm.V)
    seam = rng.uniform(0, g.TAU)
    folds = [(rng.uniform(0.02, 0.05), rng.randint(3, 6), rng.uniform(0, g.TAU)) for _ in range(2)]
    dark = g.lin(g.mixs(col, WOOD_D, 0.45))

    def shape(i, th, rv):
        f = sum(a * math.sin(k * th + ph) for a, k, ph in folds)           # складки вдоль куля
        cm.V[i] += rv * f
        ds = abs((th - seam + math.pi) % g.TAU - math.pi)
        if ds < 0.22:                                                        # шов — тёмная полоса
            t = 1 - ds / 0.22
            cm.C[i] = tuple(c + (d - c) * 0.55 * t for c, d in zip(cm.C[i], dark))
    _around(cm, n0, n1, p0, p1 - p0, shape)
    top = p1 + (p1 - p0).normalized() * 0.01           # перехват и хохолок завязки
    tie = g.mixs(col, WOOD_D, 0.55)
    _cyl(cm, rng, top - Vector((0, 0, 0.06)), top + Vector((0, 0, 0.05)), r * 0.30, tie, tie, segs=8,
         profile=((0.0, 0.8), (0.03, 1.0)), lump=0.04)
    _cyl(cm, rng, top + Vector((0, 0, 0.03)), top + Vector((0, 0, 0.13)), r * 0.42, g.mixs(col, WOOD_D, 0.2),
         tie, segs=8, profile=((0.0, 0.5), (0.04, 1.0)), lump=0.12)


def sack_lying(mb, rng, pos, yaw_deg, L=0.66, r=0.20, col=None):
    cm = cloth_of(mb)
    col = col or g.mixs(SACK, WOOD_D, rng.uniform(0.0, 0.18))
    a = math.radians(yaw_deg)
    d = Vector((math.cos(a), math.sin(a), 0.0)) * (L / 2)
    c = Vector(pos) + Vector((0, 0, r * 0.82))
    _cyl(cm, rng, c - d, c + d, r, col, g.mixs(col, WOOD_D, 0.25), segs=16,
         profile=((0.0, 0.55), (0.09, 0.9), (0.2, 1.0)), lump=0.08)


def rogozha(mb, rng, center, w, d, yaw_deg=0.0, z=0.0):
    """Подстилка из лыка: тонкая плоская пластина, переплетение — из листа рогожи, кайма темнее."""
    cm = cloth_of(mb)
    a = math.radians(yaw_deg)
    ex = (math.cos(a), math.sin(a), 0.0)
    ey = (-math.sin(a), math.cos(a), 0.0)
    col = g.mixs(BAST, WOOD_D, rng.uniform(0.0, 0.1))
    g.add_board(cm, Vector((center[0], center[1], z + 0.008)), ex, ey, (0, 0, 1), w / 2, d / 2, 0.008, 0.003,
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


def poly_area(r, segs):
    """Сечение бревна-многогранника segs граней с вершинами на радиусе r (так строит add_log)."""
    return 0.5 * segs * math.sin(2 * math.pi / segs) * r * r


def _vol(info, v):
    """Оценка объёма дерева для сверки с сеткой (buildings.py: vol_ratio) — то, что легло в сетку дерева."""
    if info is not None:
        info["vol_est"] = info.get("vol_est", 0.0) + v


def kad(mb, rng, pos, r=0.34, h=0.66, info=None):
    """Кадь: 16 клёпок (щели между ними темнее и чуть внутрь), два обруча, зерно горкой вровень с краем.
    info — словарь постройки: в info["vol_est"] прибавится объём кади и обручей (они в сетке дерева)."""
    wm = wood_of(mb)
    x, y, z = pos
    n0 = len(wm.V)
    g.add_log(wm, (x, y, z - 0.02), (x, y, z + h), r, rng, segs=32, profile=((0.0, 0.97), (0.025, 1.0)),
              wobble=0.004, lump=0.0, taper=0.10, sag=0.0, col_side=g.mixs(WOOD_L, WOOD_D, 0.45),
              col_end=g.mixs(END, WOOD_D, 0.35), col_heart=g.mixs(END, WOOD_D, 0.35),
              col_ring=g.mixs(END, WOOD_D, 0.45), cap_rings=0, dome=0.0)
    _vol(info, poly_area(r, 32) * (h + 0.02))
    n1 = len(wm.V)
    tones = [rng.uniform(0.30, 0.62) for _ in range(16)]
    gap = g.lin(g.mixs(WOOD_D, (0.15, 0.11, 0.08), 0.5))

    def staves(i, th, rv):
        j = int(round((th % g.TAU) / g.TAU * 32)) % 32
        if j % 2:                                     # щель между клёпками: внутрь и темнее
            wm.V[i] -= rv.normalized() * 0.004
            wm.C[i] = gap
        else:
            wm.C[i] = g.lin(g.mixs(WOOD_L, WOOD_D, tones[j // 2]))
    _around(wm, n0, n1, (x, y, z), (0, 0, 1), staves)
    hoop = g.mixs(WOOD_D, (0.25, 0.2, 0.15), 0.4)
    for zz in (z + 0.12, z + h - 0.12):
        t = (zz - z) / h
        rr = r * (1 + 0.10 * (0.5 - t)) + 0.012
        g.add_log(wm, (x, y, zz - 0.025), (x, y, zz + 0.025), rr, rng, segs=32, profile=((0.0, 1.0), (0.03, 1.0)),
                  wobble=0.0, lump=0.0, taper=0.0, sag=0.0, col_side=hoop, col_end=hoop, col_heart=hoop,
                  col_ring=hoop, cap_rings=0, dome=0.0)
        _vol(info, poly_area(rr, 32) * 0.05)
    # зерно — горка внутри, чуть выше края (цвет вершин с крапом: зёрна темнее и светлее)
    rt = r * (1 + 0.10 * (0.5 - 1.0)) * 0.93
    n0 = len(mb.V)
    g.add_log(mb, (x, y, z + h - 0.05), (x, y, z + h - 0.005), rt, rng, segs=24, profile=((0.0, 1.0), (0.02, 1.0)),
              wobble=0.0, lump=0.0, taper=0.0, sag=0.0, col_side=RYE, col_end=RYE, col_heart=RYE, col_ring=RYE,
              cap_rings=2, dome=0.06)
    for i in range(n0, len(mb.V)):
        f = 1.0 + rng.uniform(-0.16, 0.12)
        mb.C[i] = tuple(c * f for c in mb.C[i])


def polennitsa(mb, rng, start, along, length=2.4, height=1.3, depth=0.5, r=(0.055, 0.085), info=None):
    """Поленница вдоль стены: поленья depth м торцами наружу (кольца на торцах — лист дерева), рядами вплотную.
    start — угол у стены (x, y), along — направление вдоль стены (x, y); поленья лежат поперёк, от стены наружу —
    по правую руку от along. info — словарь постройки: туда ляжет оценка объёма поленьев. Возвращает число поленьев."""
    wm = wood_of(mb)
    a = Vector((along[0], along[1], 0.0)).normalized()
    out = Vector((a.y, -a.x, 0.0))                   # наружу от стены — вправо от направления вдоль
    p = Vector((start[0], start[1], 0.0))
    n, zrow, k = 0, 0.0, 0
    while zrow < height - 0.05:
        s = rng.uniform(0.0, 0.04) if k % 2 == 0 else rng.uniform(0.04, 0.08)
        rmax = 0.0
        while s < length - 0.04:
            rr = rng.uniform(*r)
            c = p + a * (s + rr) + Vector((0, 0, zrow + rr))
            jit = rng.uniform(-0.05, 0.05)
            p0, p1 = c + out * (0.02 + jit), c + out * (depth + jit)
            tint = rng.uniform(0.15, 0.55)
            g.add_log(wm, p0, p1, rr, rng, segs=7, profile=((0.0, 0.9), (0.02, 1.0)), wobble=0.004, lump=0.06,
                      taper=0.0, sag=0.0, col_side=g.mixs(WOOD_L, WOOD_D, tint), col_end=END,
                      col_heart=g.mixs(WOOD_D, END, 0.45), col_ring=g.mixs(WOOD_D, END, 0.35), cap_rings=0, dome=0.01)
            _vol(info, poly_area(rr, 7) * (depth - 0.02))
            s += 2 * rr * rng.uniform(0.98, 1.06)
            rmax = max(rmax, rr)
            n += 1
        zrow += 2 * rmax * 0.88
        k += 1
    return n
