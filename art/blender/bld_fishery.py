"""Рыбаки — три варианта по разведке 7 — 01 (§7 «Рыбаки», сводка): участок 2×2 клетки, 6×6 м, сцена без воды.

«У воды» показывают лодка-долблёнка носом к краю двора и снасти: сети на вешалах — частые нити, сквозь них видно
землю (полупрозрачная полоса), поверху берестяные поплавки; у двери — связка поплавков и мережа.
- А — изба у воды с вешалами (реконструкция по снастям и лодкам; вывод разведки): изба, вешала — жердь на
  рогатинах с сетями, долблёнка;
- Б — коптильня и клеть (из раскопок — тип, назначение «вероятно»): сруб с печью и волоковыми окнами в обоих
  фронтонах, копоть; клеть на лагах; рыба вялится на жерди; дрань;
- В — стан на берегу (поздняя аналогия): навес на столбах фронтоном к камере, сети на жерди под ним, избушка,
  кострище с таганом. Кровля по разведке — береста; у нас тёс и дрань (правило вида: кровли тёс или дрань).
Здесь же сети net_curtain(), вешала veshala(), долблёнка dolblenka(), мережа mereja(), поплавки float_bunch() —
охотники берут сеть отсюда для перевеса.
"""
import math

from mathutils import Vector

import bld_mill as bm
import vgeo as g
import vsrub
import woodtex as wt

NAME = "рыбаки"
LOT = (6.0, 6.0)
CHOSEN = 1            # выбран владельцем 30.11; по умолчанию для стройки (bld_game.py)
NET, NET_D = g.hexs("#5E584D"), g.hexs("#3B372F")
FLOAT, FLOAT_D = g.hexs("#E4D8BA"), g.hexs("#B9A37C")         # береста поплавков
FISH, FISH_D = g.hexs("#C49249"), g.hexs("#80582C")           # вяленая и копчёная рыба: золотистая
STONE, ASH = g.hexs("#8A857B"), g.hexs("#3A3632")


def _bar(mb, p0, p1, w, col):
    """Тонкий брусок квадратного сечения w от p0 до p1 (нить, верёвка): 6 граней, нормали наружу."""
    p0, p1 = Vector(p0), Vector(p1)
    a = (p1 - p0).normalized()
    u = Vector((0, 0, 1)).cross(a)
    if u.length < 1e-6:
        u = Vector((1, 0, 0)).cross(a)
    u = u.normalized() * (w / 2)
    v = a.cross(u).normalized() * (w / 2)
    cs = [-u - v, u - v, u + v, -u + v]
    A = [mb.v(p0 + c, col) for c in cs]
    B = [mb.v(p1 + c, col) for c in cs]
    for j in range(4):
        k = (j + 1) % 4
        mb.f(A[j], A[k], B[k], B[j], smooth=False)
    mb.f(A[3], A[2], A[1], A[0], smooth=False)
    mb.f(B[0], B[1], B[2], B[3], smooth=False)


def _cyl(mb, rng, p0, p1, r, col, col_end=None, segs=6, dome=0.0):
    col_end = col_end or col
    g.add_log(mb, p0, p1, r, rng, segs=segs, profile=((0.0, 1.0),), wobble=0.0, lump=0.03, taper=0.0, sag=0.0,
              col_side=col, col_end=col_end, col_heart=col_end, col_ring=col_end, cap_rings=0, dome=dome)


def net_curtain(props, rng, x0, x1, y, z_top, drop=1.25, step=0.09, w=0.03, floats=True):
    """Сеть на жерди: частые нити вниз и редкие поперёк — сквозь них земля (полупрозрачная полоса), нижний край
    волной; поверху поплавки из бересты."""
    n = max(2, int((x1 - x0) / step))
    for i in range(n + 1):
        x = x0 + (x1 - x0) * i / n
        d = drop * (0.90 + 0.10 * math.sin(i * 0.55 + rng.uniform(0.0, 0.4)))
        col = g.mixs(NET, NET_D, rng.uniform(0.0, 0.5))
        _bar(props, (x, y, z_top), (x + rng.uniform(-0.03, 0.03), y + rng.uniform(-0.02, 0.02), z_top - d), w, col)
    for k in range(1, 6):
        z = z_top - drop * 0.88 * k / 5.5
        _bar(props, (x0, y - 0.006, z), (x1, y - 0.006, z), w * 0.8, NET_D)
    if floats:
        nf = max(2, int((x1 - x0) / 0.2))
        for i in range(nf):
            x = x0 + 0.1 + (x1 - x0 - 0.2) * i / max(1, nf - 1)
            _cyl(props, rng, (x - 0.045, y - 0.03, z_top - 0.08), (x + 0.045, y - 0.03, z_top - 0.08), 0.038,
                 g.mixs(FLOAT, FLOAT_D, rng.uniform(0.0, 0.4)), FLOAT_D)


def veshala(rng, wood, info, x0, x1, y, h=1.9, n_posts=3, along="x"):
    """Вешала: жердь на рогатинах — вкопанные столбы с развилкой наверху, жердь лежит в развилках."""
    log, board, light, dark, end = vsrub._kit(rng, wood, info, (0.0, 0.0, 0.0), 8)
    info["_role"] = "veshala"
    P = (lambda t, z, d=0.0: (t, y + d, z)) if along == "x" else (lambda t, z, d=0.0: (y + d, t, z))
    ts = [x0 + (x1 - x0) * i / (n_posts - 1) for i in range(n_posts)]
    for t in ts:
        tint = rng.uniform(0.1, 0.45)
        log(P(t, -0.45), P(t, h - 0.08), 0.065 * rng.uniform(0.92, 1.08), tint, 8, sag=0.0)
        for sd in (-1, 1):
            log(P(t, h - 0.18), P(t, h + 0.12, sd * 0.13), 0.034, tint, 6, profile=((0.0, 1.0), (0.01, 1.0)), sag=0.0)
    L = x1 - x0 + 0.5
    log(P(x0 - 0.25, h), P(x1 + 0.25, h), 0.045, rng.uniform(0.2, 0.4), 8, mids=[L * k / 4 for k in (1, 2, 3)],
        sag=0.04)
    return ts


def dolblenka(rng, wood, info, c, yaw_deg, L=3.4, B=0.62, H=0.36, nsec=14):
    """Лодка-долблёнка из одного ствола: сечения-корыта вдоль длины, нос и корма сплошные и чуть задраны, внутри
    выдолблено (стенка 5 см), нутро темнее. Дерево с развёрткой как у доски; объём — по площадям сечений."""
    light, dark = g.hexs(g.PAL["wood_light"]), g.hexs(g.PAL["wood_dark"])
    hull, rim, inner = g.mixs(light, dark, 0.6), g.mixs(light, dark, 0.3), g.mixs(dark, bm.INTER, 0.35)
    ca, sa = math.cos(math.radians(yaw_deg)), math.sin(math.radians(yaw_deg))
    W = lambda x, s, z: (c[0] + x * ca - s * sa, c[1] + x * sa + s * ca, z)
    M, Mi = 6, 4
    rings, secs, u0 = [], [], wood.r()
    for i in range(nsec + 1):
        t = -1.0 + 2.0 * i / nsec
        t = math.copysign(abs(t) ** 0.85, t) * 0.97
        x = t * L / 2
        w = B / 2 * max(0.14, math.sqrt(max(0.0, 1.0 - t * t)))
        zk, zr = 0.02 + 0.12 * abs(t) ** 3, H + 0.07 * abs(t) ** 3
        hf = min(1.0, max(0.0, (0.86 - abs(t)) / 0.14))
        wi, zin = max(0.02, w - 0.05), zr - hf * (zr - zk - 0.06)
        pts = []
        for m in range(M + 1):
            th = math.pi * m / M
            pts.append((-w * math.cos(th), zr - (zr - zk) * math.sin(th) ** 0.8, hull if 0 < m < M else rim))
        for m in range(Mi + 1):
            th = math.pi * (1 - m / Mi)
            pts.append((-wi * math.cos(th), zr - (zr - zin) * math.sin(th) ** 0.8, inner if 0 < m < Mi else rim))
        arc = [0.0]
        for a_, b_ in zip(pts, pts[1:]):
            arc.append(arc[-1] + math.hypot(b_[0] - a_[0], b_[1] - a_[1]))
        ring = [wood.v(W(x, s, z), col) for s, z, col in pts]
        rings.append((x, ring, arc))
        secs.append((x, 0.5 * abs(sum(pts[k][0] * pts[k - 1][1] - pts[k - 1][0] * pts[k][1]
                                      for k in range(len(pts))))))
    uv = lambda x, a: (u0 + x / wt.T_BOARD, 1.0 - wt.board_v(min(wt.W_BOARD, 0.05 + a * 0.55)))
    f0 = len(wood.F)
    R = M + Mi + 2
    for (xa, A, aa), (xb, Bv, ab) in zip(rings, rings[1:]):
        for j in range(R):
            k = (j + 1) % R
            ak, bk = (aa[k], ab[k]) if k else (aa[-1] + 0.05, ab[-1] + 0.05)
            wood.f(A[j], A[k], Bv[k], Bv[j], uv=(uv(xa, aa[j]), uv(xa, ak), uv(xb, bk), uv(xb, ab[j])))
    for (x, ring, arc), sign in ((rings[0], -1), (rings[-1], 1)):
        cen = sum((wood.V[i] for i in ring), Vector()) / len(ring)
        cv = wood.v(cen, hull)
        for j in range(R):
            k = (j + 1) % R
            q = (cv, ring[j], ring[k]) if sign > 0 else (cv, ring[k], ring[j])
            wood.f(*q, uv=(uv(x, 0.3), uv(x, arc[j]), uv(x, arc[k] if k else arc[-1])))
    vol = 0.0
    for f in wood.F[f0:]:
        p0 = wood.V[f[0]]
        for i in range(1, len(f) - 1):
            vol += p0.dot(wood.V[f[i]].cross(wood.V[f[i + 1]])) / 6.0
    if vol < 0:
        for i in range(f0, len(wood.F)):
            wood.F[i] = tuple(reversed(wood.F[i]))
            wood.UV[i] = tuple(reversed(wood.UV[i]))
    info["vol_est"] = info.get("vol_est", 0.0) + sum((a[1] + b[1]) / 2 * (b[0] - a[0]) for a, b in zip(secs, secs[1:]))
    log, board, light_, dark_, end = vsrub._kit(rng, wood, info, (0.0, 0.0, 0.0), 6)
    p0, p1 = W(-L * 0.30, 0.10, H * 0.55), W(L * 0.18, -0.12, H * 0.62)          # весло внутри
    log(p0, p1, 0.022, 0.3, 6, profile=((0.0, 1.0), (0.01, 1.0)), sag=0.0)
    d = (Vector(p1) - Vector(p0)).normalized()
    bc = Vector(p1) + d * 0.32
    side = Vector((0, 0, 1)).cross(d).normalized()
    board(bc, d, side, d.cross(side), 0.30, 0.075, 0.012, 0.004, rim, g.mixs(rim, dark, 0.3))
    info["boat_m"] = [L, B, H]


def mereja(props, rng, c, yaw_deg=0.0, L=1.1, R=0.30):
    """Мережа — верша из обручей и сетки: три обруча убывают к хвосту, нити от обручей к хвосту."""
    ca, sa = math.cos(math.radians(yaw_deg)), math.sin(math.radians(yaw_deg))
    ax = Vector((ca, sa, 0.0))
    side = Vector((-sa, ca, 0.0))
    up = Vector((0, 0, 1))
    hoop = g.mixs(g.hexs(g.PAL["wood_light"]), g.hexs(g.PAL["wood_dark"]), 0.5)
    base = Vector((c[0], c[1], 0.0))
    for k, (d, rr) in enumerate(((0.0, R), (0.40, R * 0.82), (0.75, R * 0.6))):
        o = base + ax * d + up * rr
        for i in range(10):
            a0, a1 = 2 * math.pi * i / 10, 2 * math.pi * (i + 1) / 10
            _bar(props, o + (side * math.cos(a0) + up * math.sin(a0)) * rr,
                 o + (side * math.cos(a1) + up * math.sin(a1)) * rr, 0.025, hoop)
    tail = base + ax * L + up * (R * 0.35)
    o = base + up * R
    for i in range(8):
        a0 = 2 * math.pi * (i + 0.5) / 8
        _bar(props, o + (side * math.cos(a0) + up * math.sin(a0)) * R, tail, 0.018, g.mixs(NET, NET_D, 0.3))


def float_bunch(props, rng, x, y, z, n=6):
    """Связка поплавков на колышке у стены: берестяные катушки на верёвке."""
    _bar(props, (x, y, z), (x, y - 0.02, z - 0.08 - n * 0.075), 0.015, NET_D)
    for i in range(n):
        zz = z - 0.10 - i * 0.075
        dx = rng.uniform(-0.015, 0.015)
        _cyl(props, rng, (x + dx - 0.05, y - 0.04, zz), (x + dx + 0.05, y - 0.04, zz), 0.03,
             g.mixs(FLOAT, FLOAT_D, rng.uniform(0.0, 0.4)), FLOAT_D)


def fish(props, rng, x, y, z_top, L=0.46):
    """Рыбина на бечёвке: сплющенное веретено, голова сверху, хвост тоньше."""
    n0 = len(props.V)
    col = g.mixs(FISH, FISH_D, rng.uniform(0.0, 0.5))
    g.add_log(props, (x, y, z_top - 0.04), (x, y, z_top - 0.04 - L * rng.uniform(0.85, 1.1)), 0.065, rng, segs=6,
              profile=((0.0, 0.5), (0.06, 1.0)), wobble=0.004, lump=0.05, taper=0.55, sag=0.0, col_side=col,
              col_end=FISH_D, col_heart=FISH_D, col_ring=FISH_D, cap_rings=0, dome=0.0)
    for i in range(n0, len(props.V)):
        v = props.V[i]
        v.y = y + (v.y - y) * 0.45
    _bar(props, (x, y, z_top + 0.03), (x, y, z_top - 0.06), 0.012, NET_D)


POT, POT_D = g.hexs("#5B4636"), g.hexs("#2E241C")


def kostrishche(rng, wood, info, props, x, y):
    """Кострище стана: круг камней, зола; над ним таган — три жерди, на верёвке котелок."""
    for i in range(9):
        a = 2 * math.pi * i / 9 + rng.uniform(-0.1, 0.1)
        px, py = x + 0.42 * math.cos(a), y + 0.42 * math.sin(a)
        col = g.mixs(STONE, ASH, rng.uniform(0.0, 0.4))
        g.add_log(props, (px, py, -0.04), (px, py, 0.10 + rng.uniform(0.0, 0.05)), 0.10 * rng.uniform(0.8, 1.2), rng,
                  segs=7, profile=((0.0, 0.7), (0.04, 1.0)), wobble=0.01, lump=0.15, taper=0.2, sag=0.0, col_side=col,
                  col_end=g.mixs(col, STONE, 0.3), col_heart=col, col_ring=col, cap_rings=0, dome=0.03)
    g.add_log(props, (x, y, -0.01), (x, y, 0.025), 0.36, rng, segs=12, profile=((0.0, 1.0),), wobble=0.0, lump=0.05,
              taper=0.0, sag=0.0, col_side=ASH, col_end=ASH, col_heart=g.mixs(ASH, (0.1, 0.08, 0.07), 0.5),
              col_ring=g.mixs(ASH, STONE, 0.3), cap_rings=1, dome=0.01)
    log, board, light, dark, end = vsrub._kit(rng, wood, info, (0.0, 0.0, 0.0), 6)
    for i in range(3):
        a = 2 * math.pi * i / 3 + 0.4
        log((x + 0.62 * math.cos(a), y + 0.62 * math.sin(a), -0.1), (x, y, 1.45), 0.028, 0.35, 6,
            profile=((0.0, 1.0), (0.01, 1.0)), sag=0.0)
    _bar(props, (x, y, 1.42), (x, y, 0.78), 0.012, NET_D)
    g.add_log(props, (x, y, 0.50), (x, y, 0.78), 0.17, rng, segs=12, profile=((0.0, 0.75), (0.06, 1.0)), wobble=0.0,
              lump=0.02, taper=-0.1, sag=0.0, col_side=POT, col_end=POT_D, col_heart=POT_D, col_ring=POT,
              cap_rings=0, dome=0.02)


def _add(info, other):
    for k in ("logs", "boards", "log_m", "vol_est"):
        info[k] = info.get(k, 0) + other.get(k, 0)


# ---------------------------------------------------------------- варианты
def v_izba_veshala(rng, wood, props):
    W, D, cx, oy = 4.4, 4.0, -0.7, 0.9
    o = (cx, oy, 0.0)
    wins = [("y-", 1.35, 6), ("x-", 0.0, 10)]
    op = [("y-", 0.0, 0.95, 1, 5)] + [(w, c, 0.35, k, k, "open") for w, c, k in wins]
    n0 = len(wood.V)
    info = vsrub.srub(rng, wood, W, D, height=2.4, courses=8, pitch=40.0, eave=0.5, gable_over=0.45, openings=op,
                      origin=o)
    G = info["geom"]
    for w, c, k in wins:
        p = bm.volok(rng, wood, info, G, w, c, k, origin=o, shutter=(w == "y-"))
        rx, ry = (0.5, 0.35) if w == "y-" else (0.35, 0.5)
        bm.soot(wood, n0, (p.x, p.y, p.z + 0.25), rx, ry, 0.7, G=G, oy=oy)
    z_sill = G["z0"] + G["r"] - 0.01
    face_y = oy - (G["ay"] + G["r"])
    vsrub.porch(rng, wood, info, G, "y-", 0.0, 1.5, 0.8, z_sill, origin=o, stair_w=1.1)
    # вешала с сетями — на 0,2 м к избе (было 0,85–3,35): рогатины на земле не дальше 0,25 м за участком (опора в
    # участке, механика 14.9, геймдизайнер 02.12)
    veshala(rng, wood, info, 0.65, 3.15, -1.75, h=1.9)
    net_curtain(props, rng, 0.77, 1.8, -1.81, 1.86)
    net_curtain(props, rng, 2.0, 3.03, -1.81, 1.86)
    dolblenka(rng, getattr(props, "wood", None) or wood, info, (1.75, -2.55), 4.0)        # лодка — вещь двора, в участке
    float_bunch(props, rng, cx - 1.05, face_y - 0.02, 1.75)
    mereja(props, rng, (-2.6, -2.45), yaw_deg=70.0)
    info["facts"] = ("изба 4,4×4 м, 8 венцов на 2,4 м, конёк %.1f м, тёс; волоковые окна; вешала — жердь 3 м на "
                     "рогатинах 1,9 м, сети; долблёнка 3,4 м" % info["ridge_m"])
    info.update(geom=G, srubs=[G])
    info["figure"] = (-1.75, face_y - 1.5, -25.0)
    return info


def v_koptilnya(rng, wood, props):
    o1 = (-1.4, -0.95, 0.0)
    wins = [("x-", 0.0, 10), ("x+", 0.0, 10)]
    op = [("y-", 0.0, 0.85, 1, 5)] + [(w, c, 0.35, k, k, "open") for w, c, k in wins]
    n0 = len(wood.V)
    info = vsrub.srub(rng, wood, 3.4, 3.4, height=2.0, courses=8, pitch=38.0, eave=0.4, gable_over=0.35,
                      roof_kind="dran", openings=op, origin=o1)
    G = info["geom"]
    for w, c, k in wins:
        p = bm.volok(rng, wood, info, G, w, c, k, origin=o1, shutter=False)
        bm.soot(wood, n0, (p.x, p.y, p.z + 0.3), 0.35, 0.55, 0.95, k=0.4, G=G, oy=o1[1])
    face1 = o1[1] - (G["ay"] + G["r"])
    vsrub.vymostka(rng, wood, info, -2.15, -0.65, face1 - 1.0, face1 - 0.05, along="x")
    o2 = (1.95, 1.6, 0.0)
    k2 = vsrub.srub(rng, wood, 2.4, 2.4, height=1.8, courses=8, pitch=36.0, eave=0.35, gable_over=0.3, lift=0.12,
                    stulya_r=0.13, stulya_span=2.0, roof_kind="dran", openings=[("y-", 0.0, 0.8, 1, 6)], origin=o2)
    _add(info, k2)
    G2 = k2["geom"]
    vsrub.shegla(rng, wood, info, G2, "y-", 0.0, G2["z0"] + G2["r"] - 0.01, origin=o2, reach=0.85)
    face2 = o2[1] - (G2["ay"] + G2["r"])
    veshala(rng, wood, info, 0.95, 2.55, -1.95, h=1.65, n_posts=2)   # не за коптильней
    for i in range(8):
        fish(props, rng, 1.1 + i * 0.19, -1.98, 1.6)
    dolblenka(rng, wood, info, (1.75, -2.75), -5.0, L=3.2)
    float_bunch(props, rng, 1.25, face2 - 0.02, 1.35)
    mereja(props, rng, (2.75, -0.2), yaw_deg=160.0)
    info["facts"] = ("коптильня 3,4×3,4 м с печью внутри, 8 венцов на 2 м, конёк %.1f м, дрань; волоковые окна в обоих "
                     "фронтонах, копоть; клеть 2,4×2,4 м на лагах; рыба на жерди, долблёнка" % info["ridge_m"])
    info["figure"] = (-0.25, face1 - 1.2, -25.0)
    return info


def v_stan(rng, wood, props):
    n0 = len(wood.V)
    info = vsrub.canopy(rng, wood, 5.4, 2.6, h_eave=2.0, pitch=24.0, kind="gable", overhang=0.4)
    vsrub.rotate_from(wood, n0, 90.0)                       # конёк к камере: передний торец навеса открыт
    vsrub.move_from(wood, n0, -1.5, 0.0)
    top = info["top_m"]
    o2 = (1.8, 1.5, 0.0)
    n1 = len(wood.V)
    k2 = vsrub.srub(rng, wood, 2.6, 2.4, height=1.9, courses=7, pitch=38.0, eave=0.4, gable_over=0.35,
                    roof_kind="dran", openings=[("y-", 0.0, 0.8, 1, 5), ("y-", 0.8, 0.35, 5, 5, "open")], origin=o2)
    _add(info, k2)
    G2 = k2["geom"]
    p = bm.volok(rng, wood, info, G2, "y-", 0.8, 5, origin=o2)
    bm.soot(wood, n1, (p.x, p.y, p.z + 0.25), 0.5, 0.35, 0.7, k=0.5, G=G2, oy=o2[1])
    face2 = o2[1] - (G2["ay"] + G2["r"])
    vsrub.porch(rng, wood, info, G2, "y-", 0.0, 1.1, 0.6, G2["z0"] + G2["r"] - 0.01, origin=o2, stair_w=0.9)
    log, board, light, dark, end = vsrub._kit(rng, wood, info, (0.0, 0.0, 0.0), 8)
    yf = -2.55
    log((-2.78, yf - 0.12, 1.78), (-0.22, yf - 0.12, 1.78), 0.04, 0.3, 8, mids=[1.28], sag=0.03)   # жердь у столбов
    net_curtain(props, rng, -2.55, -1.62, yf - 0.17, 1.74, drop=1.15)
    net_curtain(props, rng, -1.38, -0.45, yf - 0.17, 1.74, drop=1.15)
    kostrishche(rng, wood, info, props, 0.95, -1.1)
    dolblenka(rng, wood, info, (1.8, -2.7), 7.0, L=3.0)
    float_bunch(props, rng, 1.05, face2 - 0.02, 1.3)
    mereja(props, rng, (2.95, -0.35), yaw_deg=150.0)
    info["facts"] = ("навес 5,4×2,6 м на столбах торцом к камере, верх %.1f м, сети на жерди; избушка 2,6×2,4 м, "
                     "7 венцов на 1,9 м, дрань, волоковое окно; кострище с таганом, долблёнка 3 м" % top)
    info["figure"] = (-0.15, -3.2, -25.0)
    return info


VARIANTS = [
    dict(title="Изба у воды с вешалами", src="реконструкция по снастям и лодкам: поплавки, мережи, вёсла Новгорода, "
         "«лодья» в Правде (разведка 7 — 01, НС, РП); вывод разведки; изба 4,4×4 м и вешала 3 м вместо 5×5 и 6–8 м — "
         "доп., под участок 2×2", build=v_izba_veshala),
    dict(title="Коптильня и клеть", src="из раскопок — тип: односрубные постройки с печью в центре, «вероятно, "
         "коптильни» (разведка 7 — 01, АР); 3,4×3,4 и 2,4×2,4 м вместо 4×4 и 3×3 — доп., под участок 2×2",
         build=v_koptilnya),
    dict(title="Стан на берегу", src="поздняя аналогия: сезонные постройки (разведка 7 — 01, Св, Ам), прямого "
         "источника нет; навес 5,4×2,6 м, избушка 2,6×2,4 м — доп.; береста на кровле заменена тёсом и дранью",
         build=v_stan),
]
