"""Гумно с овином — три варианта по разведке 7 — 01 (§4 «Гумно с овином», сводка): участок 2×2 клетки, 6×6 м.

Признак с камеры: круг тока и клади снопов; у овина — светлая соломенная кровля, единственная в городе; у входа —
снопы (суслон: снопы стоймя шалашом). Солома — только у овина и риги и только как поздняя аналогия.
- А — открытое гумно (реконструкция по Правде: «гумно», «жито в яме»): ток, жердевая изгородь, две клади, яма под
  крышкой, клеть под дранью; ток Ø 4 м вместо 8–10 — под участок 2×2;
- Б — гумно с малым овином (вывод разведки: А и малый овин Б сбоку): ток, кладь, яма; овин фронтоном к камере
  под соломой, сенцы под навесом, подлаз в яму сбоку, волоковое окно во фронтоне; овин 3,2×3 м вместо 4×4;
- В — рига (поздняя аналогия, Кижи и Витославлицы): высокий сруб в 16 венцов, кровля соломой 47°, ворота
  нараспашку к камере, волоковые окна в западном фронтоне, у ворот суслоны.
Солома, снопы и клади — в сетке дерева: лист даёт волокна вдоль стеблей; ток и пятна земли — цветом вершин.
"""
import math

from mathutils import Vector

import vgeo as g
import vprops
import vsrub
import bld_woodcutters as wc

NAME = "гумно"
LOT = (9.0, 6.0)      # 3×2 клетки (механика 12, «Размеры по физике», 30.11): ток для четырёх цепов рядом с клетью
CHOSEN = 1            # выбран владельцем 30.11; по умолчанию для стройки (bld_game.py)

STRAW, RYE = vprops.STRAW, vprops.RYE
EAR = g.mixs(RYE, wc.DARK, 0.12)                          # колос
THATCH = g.mixs(STRAW, (0.60, 0.55, 0.42), 0.30)          # солома на кровле, выветренная
TOK = g.mixs(g.hexs("#B9A27C"), STRAW, 0.12)              # ток: утоптанная глина с соломенной пылью
TOK_RIM = g.hexs("#8C6F4F")
SNOP = [(0.11, 0.0), (0.13, 0.05), (0.095, 0.40), (0.085, 0.50), (0.10, 0.58), (0.155, 0.74), (0.15, 0.84),
        (0.07, 0.93), (0.0, 0.96)]


def snop(wood, info, rng, base, axis, k=1.0):
    """Сноп: стебли, перевясло посередине, колосья сверху."""
    st = g.mixs(g.mixs(STRAW, RYE, rng.uniform(0.15, 0.35)), wc.DARK, 0.10)
    tie = g.mixs(st, wc.DARK, 0.40)
    ear = g.mixs(EAR, wc.DARK, rng.uniform(0.0, 0.15))
    cols = [g.mixs(st, wc.DARK, 0.15), st, st, tie, st, ear, ear, ear, g.mixs(ear, wc.DARK, 0.1)]
    wc.wlathe(wood, info, rng, base, axis, [(r * k, h * k) for r, h in SNOP], cols, segs=8, bump=0.08)


def suslon(wood, info, rng, c, n=6, lean=0.22):
    """Суслон: снопы стоймя шалашом, колосьями вверх, вершины сходятся; посередине — ещё один."""
    for i in range(n):
        a = math.tau * i / n + rng.uniform(-0.15, 0.15)
        snop(wood, info, rng, (c[0] + 0.24 * math.cos(a), c[1] + 0.24 * math.sin(a), -0.02),
             (-math.cos(a) * lean, -math.sin(a) * lean, 1.0))
    snop(wood, info, rng, (c[0], c[1], -0.02), (0, 0, 1), k=1.05)


def posad(wood, info, rng, c, R1, n, a0=0.0):
    """Снопы на току кругом, колосьями внутрь — посад для молотьбы."""
    for i in range(n):
        a = a0 + math.tau * i / n + rng.uniform(-0.08, 0.08)
        snop(wood, info, rng, (c[0] + R1 * math.cos(a), c[1] + R1 * math.sin(a), 0.13), (-math.cos(a), -math.sin(a), -0.05))


def klad(wood, info, rng, c, R=0.95, H=2.8):
    """Кладь снопов: высокий круглый стог, полосы рядов снопов, тёмная шапка, сквозь шапку — кол."""
    prof = [(0.82, 0.0), (0.97, 0.45), (1.0, 0.95), (0.93, 1.45), (0.74, 1.95), (0.48, 2.35), (0.24, 2.62), (0.0, 2.80)]
    st = g.mixs(STRAW, RYE, 0.25)
    cols = [g.mixs(st if i % 2 == 0 else g.mixs(st, EAR, 0.35), wc.DARK, rng.uniform(0.0, 0.18)) for i in range(len(prof))]
    cols[-1] = cols[-2] = cols[-3] = g.mixs(THATCH, wc.DARK, 0.25)
    wc.wlathe(wood, info, rng, (c[0], c[1], -0.03), (0, 0, 1), [(r * R, h * H / 2.8) for r, h in prof], cols, segs=16,
              bump=0.05)
    wc.blog(wood, info, rng, (c[0], c[1], -0.3), (c[0] + 0.03, c[1] - 0.02, H + 0.45), 0.04, side=wc.GREY,
            segs=6)                                            # стожар: кол вкопан, кладь сложена вокруг него


def tok(props, rng, c, R):
    """Ток: утоптанный круг светлее двора, по краю — тёмная кайма земли."""
    wc.patch(props, rng, c[0], c[1], R + 0.15, R + 0.15, TOK_RIM, z0=-0.02, h=0.035, segs=36, bump=0.02)
    wc.patch(props, rng, c[0], c[1], R, R, TOK, z0=-0.01, h=0.040, segs=36, bump=0.015)


def ograda(wood, info, rng, c, R, angles, h=1.05):
    """Жердевая изгородь по кругу тока: колья и две жерди между ними; к камере — проход."""
    wc.role(info, "fence")
    pts = []
    for a in angles:
        x, y = c[0] + R * math.cos(math.radians(a)), c[1] + R * math.sin(math.radians(a))
        wc.blog(wood, info, rng, (x, y, -0.4), (x, y, h + rng.uniform(-0.05, 0.05)), 0.06,
                side=g.mixs(wc.GREY, wc.DARK, rng.uniform(0.0, 0.3)), segs=8, taper=0.06)
        pts.append(Vector((x, y, 0.0)))
    for p, q in zip(pts, pts[1:]):
        d = (q - p).normalized()
        for z in (0.45, 0.88):
            a, b = p - d * 0.12, q + d * 0.12
            wc.blog(wood, info, rng, (a.x, a.y, z + rng.uniform(-0.03, 0.03)), (b.x, b.y, z + rng.uniform(-0.03, 0.03)),
                    0.035, side=g.mixs(wc.GREY, wc.LIGHT, rng.uniform(0.0, 0.3)), segs=6, sag=0.02)


def yama(wood, props, info, rng, c, mound=(0.75, 0.72)):
    """Зерновая яма: низкая насыпь (mound — полуоси, м), крышка из плах на двух поперечинах."""
    wc.role(info, "yama")
    wc.patch(props, rng, c[0], c[1], mound[0], mound[1], g.mixs(TOK_RIM, wc.DARK, 0.2), z0=-0.01, h=0.05, segs=16,
             bump=0.06)
    for i in range(4):
        wc.bboard(wood, info, (c[0], c[1] - 0.45 + 0.3 * i, 0.055), (1, 0, 0), (0, 1, 0), (0, 0, 1), 0.55, 0.14, 0.03,
                  g.mixs(wc.GREY, wc.DARK, rng.uniform(0.0, 0.3)))
    for x in (-0.35, 0.35):
        wc.bboard(wood, info, (c[0] + x, c[1], 0.105), (0, 1, 0), (-1, 0, 0), (0, 0, 1), 0.58, 0.05, 0.02,
                  g.mixs(wc.GREY, wc.DARK, 0.35))


def podlaz(wood, props, info, rng, c):
    """Подлаз в яму овина снаружи: тёмный лаз в земле, обложен брёвнами."""
    x, y = c
    wc.patch(props, rng, x, y, 0.62, 0.72, g.mixs(TOK_RIM, wc.DARK, 0.3), z0=-0.01, h=0.03, segs=14, bump=0.06)
    wc.bboard(props, wc.new_info(), (x, y, 0.045), (1, 0, 0), (0, 1, 0), (0, 0, 1), 0.26, 0.38, 0.01, wc.INTER, c=0.004,
              side=wc.INTER)
    for s in (-1, 1):
        wc.blog(wood, info, rng, (x + s * 0.36, y - 0.5, 0.06), (x + s * 0.36, y + 0.5, 0.06), 0.09, segs=8)
    wc.blog(wood, info, rng, (x - 0.5, y + 0.5, 0.08), (x + 0.5, y + 0.5, 0.08), 0.09, segs=8)


def straw_roof(wood, info, rng, G, rows=5, T=0.20, piece=(0.24, 0.34), extra=0.12):
    """Кровля соломой по плоскости ската сруба (G — info["geom"], сруб без cover): ряды снопиков внахлёст сверху вниз,
    снопик 0,24–0,34 м шириной, ряд — полосой одного тона, нижний край рваный, у стрехи толстый тупой край; по коньку —
    валик соломы. В сетке дерева: волокна листа идут вдоль ската, как стебли. Возвращает высоту конька."""
    p = math.radians(G["pitch"])
    cp, sp = math.cos(p), math.sin(p)
    ox, oy = G["ox"], G["oy"]
    Ls = (G["y_out"] + extra) / cp
    x_lo, x_hi = ox + G["x_lo"] - 0.08, ox + G["x_hi"] + 0.08
    top = Vector((0.0, oy, G["z_ridge_u"]))
    for side in (+1, -1):
        dvec = Vector((0, side * cp, -sp))
        ex = Vector((side * 1.0, 0, 0))
        nrm = ex.cross(dvec)
        for k in range(rows):
            d1 = Ls * (k + 1) / rows
            d0 = max(-0.12, d1 - 1.75 * Ls / rows)
            base = g.mixs(g.mixs(THATCH, STRAW, 0.25), wc.DARK, rng.uniform(0.0, 0.08) + (0.06 if k % 2 else 0.0))
            x = x_lo - rng.uniform(0.0, 0.15)
            while x < x_hi - 0.05:
                w = min(rng.uniform(*piece), x_hi - x)
                if x_hi - x - w < 0.12:
                    w = x_hi - x
                e1 = d1 + rng.uniform(-0.045, 0.045)
                col = g.mixs(base, wc.DARK, rng.uniform(0.0, 0.05))
                ctr = (top + Vector((x + w / 2, 0, 0)) + dvec * ((d0 + e1) / 2)
                       + nrm * (T / 2 + (rows - k) * 0.04 + rng.uniform(0.0, 0.012)))
                wc.bboard(wood, info, ctr, ex, dvec, nrm, w / 2 * 1.06, (e1 - d0) / 2, T / 2, col, c=0.05,
                          side=g.mixs(col, wc.DARK, 0.14))
                x += w
    zk = G["z_ridge_u"] + (T + rows * 0.04) / cp - 0.07
    wc.blog(wood, info, rng, (x_lo - 0.05, oy, zk), (x_hi + 0.05, oy, zk), 0.20, side=g.mixs(THATCH, wc.DARK, 0.12),
            end=g.mixs(THATCH, wc.DARK, 0.3), segs=10, lump=0.06, sag=0.03,
            mids=[(x_hi - x_lo + 0.1) * q / 5 for q in range(1, 5)])
    return zk + 0.20


def v_otkrytoe(rng, wood, props):
    # участок 9×6 (механика 12, «Размеры по физике», 30.11): ток Ø 4,8 м слева — четверо с цепами по 2,1×2,1 м (размах
    # 1,05 м: друг друга и изгородь не задевают); справа клеть, две клади, яма и суслон. Изгородь — не ближе 5 см к
    # концам брёвен клети и к кладям (сводка дыр физики: заходила в угол клети и в низ клади).
    T, R, Rf = (-1.64, 0.0), 2.4, 2.75                          # изгородь в участке (строго)
    ex = wc.new_info()
    gw = wc.goods(props, wood)                                   # снопы и клади — вещи двора
    tok(props, rng, T, R)
    posad(gw, ex, rng, T, 1.5, 10, a0=0.2)
    ograda(wood, ex, rng, T, Rf, [-60, -20, 20, 60, 100, 140, 180, 220])
    info = vsrub.srub(rng, wood, 2.4, 2.4, height=1.9, courses=9, pitch=36.0, eave=0.4, gable_over=0.3,
                      roof_kind="dran", openings=[("y-", 0.0, 0.75, 1, 7)], origin=(2.86, 1.37, 0.0))
    klads = [(1.9, -1.55, 0.85, 2.8), (3.88, -1.25, 0.55, 2.3)]      # не в проходе к двери клети
    for x, y, r_, h_ in klads:
        klad(gw, ex, rng, (x, y), R=r_, H=h_)
    yama(wood, props, ex, rng, (3.8, -2.36), mound=(0.62, 0.55))     # крышка ямы — в участке (строго)
    suslon(gw, ex, rng, (1.05, -2.48))
    tot = wc.merge(wc.new_info(), info, ex)
    q = 1.5 / math.sqrt(2.0)
    tot.update(ridge_m=info["ridge_m"], wall_top_m=info["wall_top_m"], geom=info["geom"], srubs=[info["geom"]],
               flails=dict(center=T, tok_r=R, fence_r=Rf, reach=1.05,
                           at=[(T[0] + sx * q, T[1] + sy * q) for sx in (-1, 1) for sy in (-1, 1)],
                           klads=[(x, y, r_) for x, y, r_, _ in klads]))
    tot["facts"] = ("ток Ø 4,8 м для четырёх цепов (в разведке 8–10), жердевая изгородь, две клади снопов до 2,8 м, яма "
                    "под крышкой; клеть 2,4×2,4 м, 9 венцов на 1,9 м, конёк %.1f м, дрань; суслон" % info["ridge_m"])
    tot["figure"] = (0.6, -2.9, -25.0)
    return tot


def v_s_ovinom(rng, wood, props):
    T, R = (-1.25, -1.1), 1.85
    ex = wc.new_info()
    tok(props, rng, T, R)
    posad(wood, ex, rng, T, 1.1, 6, a0=0.5)
    W, D, n = 3.2, 3.0, 8
    n0, p0 = len(wood.V), len(props.V)
    info = vsrub.srub(rng, wood, W, D, height=1.7, courses=n, pitch=45.0, eave=0.45, gable_over=(0.55, 0.30),
                      openings=[("x-", 0.0, 0.75, 1, 6), ("x-", 0.0, 0.45, 9, 9, "open")], cover=False)
    G = info["geom"]
    wc.volok(wood, props, ex, rng, G, "x-", 0.0, 9, 0.45)              # волоковое окно во фронтоне
    ridge = straw_roof(wood, ex, rng, G)
    vsrub.rotate_from(wood, n0, 90.0)                           # фронтон с дверью — к камере
    vsrub.rotate_from(props, p0, 90.0)
    X, Y = 1.5, 1.5
    vsrub.move_from(wood, n0, X, Y)
    vsrub.move_from(props, p0, X, Y)
    face_y = Y - (G["ax"] + G["r"])
    cn = vsrub.canopy(rng, wood, 1.7, 1.1, h_eave=1.45, pitch=15.0, kind="shed", overhang=0.3,
                      origin=(X, face_y - 0.65, 0.0))           # сенцы — навес перед дверью
    podlaz(wood, props, ex, rng, (X - D / 2 - 0.45, Y + 0.2))
    klad(wood, ex, rng, (-2.3, 2.3), R=0.9)
    yama(wood, props, ex, rng, (2.4, -2.6))
    suslon(wood, ex, rng, (2.95, -1.3))
    tot = wc.merge(wc.new_info(), info, ex, cn)
    tot.update(ridge_m=round(ridge, 2), wall_top_m=info["wall_top_m"])
    tot["facts"] = ("ток Ø 3,7 м, кладь, яма под крышкой; малый овин 3,2×3 м фронтоном к камере, 8 венцов на 1,7 м, "
                    "солома 45°, конёк %.1f м, волоковое окно во фронтоне; сенцы под навесом, подлаз в яму; у входа суслон" % ridge)
    tot["figure"] = (0.6, -2.4, -25.0)
    return tot


def v_riga(rng, wood, props):
    W, D, n, oy = 5.8, 4.6, 16, 0.5
    win = [("x-", c, 0.45, 14, 14, "open") for c in (-1.0, 1.0)]       # волоковые окна в западном фронтоне
    info = vsrub.srub(rng, wood, W, D, height=3.4, courses=n, pitch=47.0, eave=0.6, gable_over=0.45, segs=10,
                      openings=[("y-", 0.0, 2.0, 1, 10, "open")] + win, cover=False, origin=(0.0, oy, 0.0))
    G = info["geom"]
    z0, s, r, ay = G["z0"], G["s"], G["r"], G["ay"]
    ex = wc.new_info()
    ridge = straw_roof(wood, ex, rng, G, rows=6, T=0.22)
    face_y = oy - (ay + r)
    z_lo, z_hi = z0 + r - 0.01, z0 + 10 * s + r - 0.02
    for sg in (-1, 1):                                          # ворота нараспашку
        wc.leaf(wood, ex, rng, (sg * 1.03, face_y - 0.03, 0.0), (sg * math.sin(0.26), -math.cos(0.26)), 1.0, z_lo, z_hi,
                th=0.045)
    wc.plate(props, wc.new_info(), (0.0, oy - ay + 0.55, (z_lo + z_hi) / 2), (0, -1, 0), 1.1, (z_hi - z_lo) / 2 + 0.05,
             wc.INTER)
    for op in win:
        wc.volok(wood, props, ex, rng, G, op[0], op[1], op[3], op[2])
    vsrub.vymostka(rng, wood, ex, -1.1, 1.1, face_y - 1.25, face_y - 0.05, along="y")
    suslon(wood, ex, rng, (-2.25, face_y - 0.95), n=5)
    suslon(wood, ex, rng, (2.3, face_y - 1.05), n=5)
    tot = wc.merge(wc.new_info(), info, ex)
    tot.update(ridge_m=round(ridge, 2), wall_top_m=info["wall_top_m"])
    tot["facts"] = ("рига 5,8×4,6 м, 16 венцов на 3,4 м, кровля соломой 47°, конёк %.1f м; ворота 2×2,1 м нараспашку, "
                    "волоковые окна в западном фронтоне; у ворот два суслона" % ridge)
    tot["figure"] = (1.35, face_y - 1.55, -25.0)
    return tot


VARIANTS = [
    dict(title="Открытое гумно",
         src="реконструкция по Правде: гумно и «жито в яме», ст. 39 и 79 (разведка 7 — 01, РП); ток Ø 4 м вместо 8–10, "
             "изгородь и клеть — доп., под участок 2×2", build=v_otkrytoe),
    dict(title="Гумно с малым овином",
         src="вывод разведки: открытое гумно и малый овин сбоку; овин — поздняя аналогия, до 1237 года не подтверждён, "
             "кровля соломой (разведка 7 — 01, Ов, Спр); овин 3,2×3 м вместо 4×4 — доп., под участок 2×2",
         build=v_s_ovinom),
    dict(title="Рига",
         src="поздняя аналогия: рига — крытый ток с печью, высокий сруб до 20 венцов, кровля соломой; Кижи, гумно с ригой "
             "в Витославлицах (разведка 7 — 01, Рг, Вт)", build=v_riga),
]
