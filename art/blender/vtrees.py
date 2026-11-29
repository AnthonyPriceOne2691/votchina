"""Деревья «Вотчины» — болванки в настоящий рост, кодом (техарт, 29.11.2026).

Ель — ярусы-юбки с тёмным исподом; сосна — высокий ствол, рыжий вверху, кроны-комья наверху;
берёза — белый ствол, крона из мягких комьев; рябина; куст — комья у земли. Цвет в вершинах:
низ кроны темнее, верх и солнечный бок светлее. Высоты — art/scale.json (разведка 4 — 01).
build(kind, x, y, H, seed) -> vgeo.MB. Одно зерно — та же сетка.
"""
import math
import random

from mathutils import Vector

import vgeo as g

TAU = g.TAU
SUN = Vector((-0.45, -0.5, 0.75)).normalized()      # на солнце, как в vgeo.render_png

COL = {
    "spruce": g.hexs("#3E6B4A"),      # хвоя (палитра §4)
    "pine": g.hexs("#4F7A4E"),        # хвоя сосны чуть светлее
    "birch": g.hexs("#9BBF6A"),       # листва берёзы (палитра §4)
    "rowan": g.hexs("#86A85C"),
    "bush": g.hexs("#5F8048"),
    "bark": g.hexs("#6B5444"),
    "pine_hi": g.hexs("#B4784A"),     # верх соснового ствола рыжий
    "birch_bark": g.hexs("#E2DCCF"),
    "birch_base": g.hexs("#5A4A3E"),
}


def shade(col, f):
    return tuple(min(1.0, c * f) for c in col)


def sunf(dx, dy):
    """Светлее с солнечной стороны кроны."""
    n = Vector((dx, dy, 0.25))
    if n.length < 1e-6:
        return 1.0
    return 1.0 + 0.16 * n.normalized().dot(SUN)


def trunk(mb, x, y, h, r, col_lo, col_hi, nu=8):
    rings = [(-0.3, 1.25), (0.0, 1.18), (0.3 * h, 1.0), (h, 0.5)]
    R = []
    for z, f in rings:
        t = max(0.0, z) / h
        col = g.mixs(col_lo, col_hi, min(1.0, t * 1.4))
        R.append([mb.v((x + r * f * math.cos(TAU * k / nu), y + r * f * math.sin(TAU * k / nu), z), col)
                  for k in range(nu)])
    for i in range(len(R) - 1):
        a, b = R[i], R[i + 1]
        for k in range(nu):
            j = (k + 1) % nu
            mb.f(a[k], a[j], b[j], b[k])
    top = mb.v((x, y, h + r * 0.4), col_hi)
    bot = mb.v((x, y, -0.35), col_lo)
    for k in range(nu):
        j = (k + 1) % nu
        mb.f(top, R[-1][k], R[-1][j])
        mb.f(bot, R[0][j], R[0][k])


def blob(mb, c, rx, ry, rz, col, rng, H, nu=12, nv=8, lump=0.10):
    """Гладкий комок кроны: сфера с мягкими буграми. Цвет: низ темнее, верх и солнечный бок светлее."""
    cx, cy, cz = c
    ph = [rng.uniform(0, TAU) for _ in range(4)]

    def P(u, phi):
        lf = 1 + lump * (math.sin(2 * u + ph[0]) * math.cos(phi) + 0.6 * math.sin(3 * u + ph[1] + 2 * phi))
        dx, dy = math.cos(u) * math.cos(phi), math.sin(u) * math.cos(phi)
        p = (cx + rx * lf * dx, cy + ry * lf * dy, cz + rz * lf * math.sin(phi))
        t = (math.sin(phi) + 1) / 2
        f = (0.58 + 0.5 * t ** 0.8) * (0.8 + 0.3 * min(1.0, p[2] / H)) * sunf(dx, dy)
        return p, shade(col, f)

    p, cc = P(0, -math.pi / 2)
    bot = mb.v(p, cc)
    rings = []
    for j in range(1, nv):
        phi = -math.pi / 2 + math.pi * j / nv
        ring = []
        for k in range(nu):
            p, cc = P(TAU * k / nu, phi)
            ring.append(mb.v(p, cc))
        rings.append(ring)
    p, cc = P(0, math.pi / 2)
    top = mb.v(p, cc)
    for k in range(nu):
        j = (k + 1) % nu
        mb.f(bot, rings[0][j], rings[0][k])
        mb.f(top, rings[-1][k], rings[-1][j])
    for i in range(len(rings) - 1):
        a, b = rings[i], rings[i + 1]
        for k in range(nu):
            j = (k + 1) % nu
            mb.f(a[k], a[j], b[j], b[k])


def tier(mb, c, r, h, col, rng, H, nu=12):
    """Ярус ели: юбка-конус с вогнутым тёмным исподом, край чуть провисает и неровный."""
    cx, cy, z0 = c
    ph = [rng.uniform(0, TAU) for _ in range(3)]
    droop = 0.10 * r

    def ring(rad, z, fcol, wob=1.0):
        out = []
        for k in range(nu):
            u = TAU * k / nu + ph[2]
            lf = 1 + wob * (0.12 * math.sin(3 * u + ph[0]) + 0.07 * math.sin(5 * u + ph[1]))
            dx, dy = math.cos(u), math.sin(u)
            f = fcol * (0.78 + 0.32 * min(1.0, z / H)) * sunf(dx, dy)
            out.append(mb.v((cx + rad * lf * dx, cy + rad * lf * dy, z), shade(col, f)))
        return out

    e0 = ring(r, z0 - droop, 0.86)
    c1 = ring(r * 0.64, z0 + 0.33 * h, 1.0)
    c2 = ring(r * 0.32, z0 + 0.66 * h, 1.06, 0.6)
    apex = mb.v((cx, cy, z0 + h), shade(col, 1.1 * (0.78 + 0.32 * min(1.0, (z0 + h) / H))))
    u1 = ring(r * 0.55, z0 + 0.06 * h, 0.55, 0.5)
    u2 = ring(r * 0.2, z0 + 0.18 * h, 0.45, 0.2)
    cb = mb.v((cx, cy, z0 + 0.22 * h), shade(col, 0.4))
    for k in range(nu):
        j = (k + 1) % nu
        mb.f(e0[k], e0[j], c1[j], c1[k])
        mb.f(c1[k], c1[j], c2[j], c2[k])
        mb.f(c2[k], c2[j], apex)
        mb.f(e0[j], e0[k], u1[k], u1[j])
        mb.f(u1[j], u1[k], u2[k], u2[j])
        mb.f(cb, u2[j], u2[k])


def spruce(mb, x, y, H, rng):
    trunk(mb, x, y, 0.55 * H, 0.011 * H + 0.06, COL["bark"], COL["bark"])
    n = 8 if H > 18 else 6
    zb = 0.11 * H
    Rb = 0.125 * H * rng.uniform(0.9, 1.1)
    span = H - zb
    for i in range(n):
        t0 = i / n
        z0 = zb + span * t0 * 0.9
        r = Rb * (1 - t0) ** 0.85 + 0.25
        h = H - z0 if i == n - 1 else min(span / n * 2.4 * (1 - 0.3 * t0), H - z0)
        tier(mb, (x, y, z0), r, h, COL["spruce"], rng, H)


def pine(mb, x, y, H, rng):
    trunk(mb, x, y, 0.86 * H, 0.012 * H + 0.06, COL["bark"], COL["pine_hi"])
    n = rng.randint(3, 5)
    for i in range(n):
        a = rng.uniform(0, TAU)
        d = rng.uniform(0.02, 0.07) * H
        rx = 0.085 * H * rng.uniform(0.85, 1.15)
        cz = H * rng.uniform(0.72, 0.86)
        blob(mb, (x + d * math.cos(a), y + d * math.sin(a), cz), rx, rx * rng.uniform(0.85, 1.1), rx * 0.5,
             COL["pine"], rng, H)
    rx = 0.075 * H
    blob(mb, (x, y, H - rx * 0.5), rx, rx, rx * 0.5, COL["pine"], rng, H)


def leafy(mb, x, y, H, rng, col, bark_lo, bark_hi, trunk_k=0.62):
    trunk(mb, x, y, trunk_k * H, 0.010 * H + 0.04, bark_lo, bark_hi)
    rx = 0.17 * H * rng.uniform(0.85, 1.1)
    rz = 0.28 * H
    blob(mb, (x, y, H - rz), rx, rx * rng.uniform(0.85, 1.05), rz, col, rng, H)
    for i in range(2):
        a = rng.uniform(0, TAU)
        d = 0.08 * H
        r2 = rx * rng.uniform(0.55, 0.7)
        blob(mb, (x + d * math.cos(a), y + d * math.sin(a), H - rz * rng.uniform(1.1, 1.4)), r2, r2, r2 * 1.2,
             col, rng, H)


def birch(mb, x, y, H, rng):
    leafy(mb, x, y, H, rng, COL["birch"], COL["birch_base"], COL["birch_bark"])


def rowan(mb, x, y, H, rng):
    leafy(mb, x, y, H, rng, COL["rowan"], COL["bark"], COL["bark"], trunk_k=0.5)


def bush(mb, x, y, H, rng):
    n = rng.randint(3, 4)
    for i in range(n):
        a = rng.uniform(0, TAU)
        d = rng.uniform(0.2, 0.6) * H * 0.5
        r = H * rng.uniform(0.3, 0.42)
        blob(mb, (x + d * math.cos(a), y + d * math.sin(a), r * 0.75), r, r * rng.uniform(0.8, 1.1), r * 0.8,
             COL["bush"], rng, H * 3.0, nu=10, nv=6)


KIND = {"spruce": spruce, "pine": pine, "birch": birch, "rowan": rowan, "bush": bush}


TWIGS = g.hexs("#9F948B")          # голые ветви зимой: серо-бурая дымка вместо листвы


def build(kind, x, y, H, seed, season="summer"):
    """Дерево вида kind в точке (x, y) высотой H, своё зерно; возвращает сетку vgeo.MB.
    Зимой у берёзы, рябины и куста листвы нет — крона цвета голых ветвей; ель и сосна те же
    (снег на ярусах кладёт материал vgeo.snow_material)."""
    mb = g.MB()
    keep = dict(COL)
    if season == "winter":
        for k in ("birch", "rowan", "bush"):
            COL[k] = TWIGS
    try:
        KIND[kind](mb, x, y, H, random.Random(seed))
    finally:
        COL.update(keep)
    return mb
