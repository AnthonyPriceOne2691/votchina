"""Охотники — три варианта по разведке 7 — 01 (§8 «Охотники», сводка): участок 2×2 клетки, 6×6 м, у леса.

Признак с камеры у всех: крупные шкуры на рамах и на стене — тёмные пятна на светлом дереве, лосиные рога
у двери (над дверью их закрыл бы свес); у жилья — волоковые окна с копотью (дыма и дымника нет: топили
по-чёрному, слово владельца 30.11).
- А — изба с клетью (реконструкция: клеть-кладовая; вывод разведки): изба, сени-проход и клеть разной высоты —
  изба из толстого леса выше, клеть из тонкого ниже, кровля избы находит на кровлю клети над сенями; рамы
  со шкурами у клети, рога на стене избы у сеней;
- Б — изба на подклете (из раскопок — тип): внизу кладовая мяса и шкур, наверх всход под 45° на рундук;
- В — изба у опушки и перевес (реконструкция по Правде; облика перевеса не нашёл): малая изба под дранью, за ней
  две высокие жерди с сетью-перевесом, изгородь из жердей.
"""
import math

from mathutils import Vector

import bld_bakery as bb
import bld_fishery as bf
import bld_mill as bm
import vgeo as g
import vsrub

NAME = "охотники"
LOT = (6.0, 6.0)
CHOSEN = 1            # выбран владельцем 30.11; по умолчанию для стройки (bld_game.py)
FUR, FUR_D, FUR_L = g.hexs("#4E3424"), g.hexs("#2F1F16"), g.hexs("#7A5A3E")
BONE, BONE_D = g.hexs("#DCCFB2"), g.hexs("#A8977A")


def slab(mb, pts, o, ex, ey, t, cols, col_back=None):
    """Плоская фигура по контуру pts (x, y в осях ex, ey от точки o) толщиной t: лицо и изнанка — многоугольники,
    цвет вершин по контуру — cols(i); обход выправляется по знаку объёма."""
    o, ex, ey = Vector(o), Vector(ex), Vector(ey)
    ez = ex.cross(ey).normalized()
    f0 = len(mb.F)
    F = [mb.v(o + ex * x + ey * y + ez * t / 2, cols(i)) for i, (x, y) in enumerate(pts)]
    B = [mb.v(o + ex * x + ey * y - ez * t / 2, col_back or cols(i)) for i, (x, y) in enumerate(pts)]
    n = len(pts)
    mb.f(*F, smooth=False)
    mb.f(*reversed(B), smooth=False)
    for i in range(n):
        j = (i + 1) % n
        mb.f(F[j], F[i], B[i], B[j], smooth=False)
    vol = 0.0
    for f in mb.F[f0:]:
        p0 = mb.V[f[0]]
        for i in range(1, len(f) - 1):
            vol += p0.dot(mb.V[f[i]].cross(mb.V[f[i + 1]]))
    if vol < 0:
        for i in range(f0, len(mb.F)):
            mb.F[i] = tuple(reversed(mb.F[i]))
            mb.UV[i] = tuple(reversed(mb.UV[i]))


def hide_outline(rng, a, b, n=30):
    """Контур растянутой шкуры: овал a×b с четырьмя лапами, шеей сверху и хвостом снизу, край неровный."""
    pts = []
    for i in range(n):
        th = 2 * math.pi * i / n
        rr = 1.0 + rng.uniform(-0.04, 0.04)
        for c, k in ((0.62, 0.30), (math.pi - 0.62, 0.30), (math.pi + 0.62, 0.34), (-0.62, 0.34),
                     (math.pi / 2, 0.16), (-math.pi / 2, 0.10)):
            d = math.atan2(math.sin(th - c), math.cos(th - c))
            rr += k * math.exp(-(d / 0.16) ** 2)
        pts.append((a * rr * math.cos(th), b * rr * math.sin(th)))
    return pts


def hide(props, rng, o, ex, ey, a=0.48, b=0.58, t=0.03):
    """Шкура мехом наружу: тёмная, к краю светлее (подпушь), крап по контуру."""
    pts = hide_outline(rng, a, b)
    mx, my = max(abs(x) for x, _ in pts), max(abs(y) for _, y in pts)
    pts = [(x * a / mx, y * b / my) for x, y in pts]          # контур ровно до a и b: в раме — до жердей, не в них
    base = g.mixs(FUR, FUR_D, rng.uniform(0.0, 0.5))
    slab(props, pts, o, ex, ey, t, lambda i: g.mixs(base, FUR_L if i % 3 == 0 else FUR_D, rng.uniform(0.1, 0.45)),
         col_back=g.mixs(FUR_L, BONE_D, 0.5))


def hide_frame(rng, wood, info, props, c, yaw_deg=0.0, w=1.25, h=1.45, lean=14.0):
    """Рама для шкуры: четыре жерди в прямоугольник, прислонена к стене (верх к стене), внутри шкура."""
    log, board, light, dark, end = vsrub._kit(rng, wood, info, (0.0, 0.0, 0.0), 6)
    info["_role"] = "frames"
    ya, la = math.radians(yaw_deg), math.radians(lean)
    ex = Vector((math.cos(ya), math.sin(ya), 0.0))
    out = Vector((math.sin(ya), -math.cos(ya), 0.0))                 # к камере
    up = Vector((0, 0, 1)) * math.cos(la) - out * math.sin(la)
    c = Vector((c[0], c[1], 0.0))
    P = lambda x, z: c + ex * x + up * z
    kw = dict(profile=((0.0, 1.0), (0.01, 1.0)), sag=0.0)
    for z in (0.12, h):
        log(P(-w / 2 - 0.12, z), P(w / 2 + 0.12, z), 0.033, rng.uniform(0.1, 0.4), 6, **kw)
    for x in (-w / 2, w / 2):
        log(P(x, -0.05), P(x, h + 0.14), 0.035, rng.uniform(0.1, 0.4), 6, **kw)
    hide(props, rng, P(0.0, (h + 0.12) / 2) + out * 0.01, ex, up, a=w / 2 - 0.045, b=(h - 0.12) / 2 - 0.045)


def antlers(props, rng, o, span=0.85, tilt=10.0):
    """Лосиные рога на стене: две лопаты с отростками врозь и чуть вверх, между ними кость черепа. Над дверью под
    свесом кровли их с камеры игры не видно (свес закрывает верх стены с 1,2–1,4 м), поэтому вешаю ниже — у двери."""
    o = Vector(o)
    palm = [(0.0, -0.04), (0.18, -0.06), (0.40, -0.10), (0.54, -0.03), (0.62, 0.06), (0.52, 0.10), (0.57, 0.20),
            (0.46, 0.17), (0.47, 0.29), (0.37, 0.20), (0.33, 0.31), (0.27, 0.19), (0.20, 0.25), (0.15, 0.12),
            (0.05, 0.06), (0.0, 0.04)]
    k = span / 1.2
    palm = [(x * k, y * k) for x, y in palm]
    a = math.radians(tilt)
    for sx in (-1, 1):
        ex = Vector((sx * math.cos(a), 0.0, math.sin(a)))
        ey = Vector((-sx * math.sin(a), 0.0, math.cos(a)))
        slab(props, palm, o + Vector((sx * 0.07, 0.0, 0.0)), ex, ey, 0.035,
             lambda i: g.mixs(BONE, BONE_D, rng.uniform(0.0, 0.5) if i % 2 else 0.1))
    g.add_board(props, o + Vector((0, 0.02, -0.02)), (1, 0, 0), (0, 0, 1), (0, -1, 0), 0.09, 0.07, 0.05, 0.02,
                g.mixs(BONE, BONE_D, 0.3), BONE_D)


def jerdi_fence(rng, wood, info, pts, rails=(0.5, 1.0)):
    """Изгородь из жердей: вкопанные столбики по точкам pts, между ними по две жерди."""
    log, board, light, dark, end = vsrub._kit(rng, wood, info, (0.0, 0.0, 0.0), 6)
    for x, y in pts:
        log((x, y, -0.4), (x, y, max(rails) + 0.18), 0.055 * rng.uniform(0.9, 1.1), rng.uniform(0.15, 0.5), 6,
            sag=0.0)
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        for z in rails:
            zz = z + rng.uniform(-0.04, 0.04)
            log((x0, y0, zz), (x1, y1, zz + rng.uniform(-0.05, 0.05)), 0.04, rng.uniform(0.2, 0.5), 6, sag=0.03)


# ---------------------------------------------------------------- варианты
def v_izba_klet(rng, wood, props):
    D, oy, Wi, Ws, Wk = 4.4, 0.55, 2.6, 1.02, 2.6
    xi, xk = -(Ws / 2 + Wi / 2), Ws / 2 + Wk / 2
    oi, ok = (xi, oy, 0.0), (xk, oy, 0.0)
    wins = [("y-", -0.45, 6), ("x-", 0.0, 10)]
    op = [("x+", 0.0, 0.9, 1, 5)] + [(w, c, 0.35, k, k, "open") for w, c, k in wins]
    n0 = len(wood.V)
    # сени 1,02 м (было 1,4) посередине: оси торцов избы и клети — в участке 6 м (опора, механика 14.9, 02.12). Кровли
    # над сенями не лежат одна на другой (сводка дыр физики, 30.11): сени не меньше суммы свесов и 5 см — свесы над
    # сенями 0,48 и 0,44 м (край тёса дальше свеса на 3,5 см), охлупни вровень с тёсом со стороны сеней.
    # Клеть — 10 венцов на 2,17 м: стреха выше 1,8 м (свес ниже 1,8 м — стена, механика §12, геймдизайнер 02.12)
    kc = (10, 1.95 * 10 / 9)                                         # венцов клети и её высота
    go_i, go_k = (0.45, 0.48), (0.44, 0.40)                          # свесы торцов: x− и x+
    info = vsrub.srub(rng, wood, Wi, D, height=2.4, courses=8, pitch=40.0, eave=0.5, gable_over=go_i,
                      protrude_x=(0.30, 0.12), openings=op, origin=oi, ridge_over=(0.30, 0.0))
    G = info["geom"]
    for w, c, k in wins:
        p = bm.volok(rng, wood, info, G, w, c, k, origin=oi, shutter=(w == "y-"))
        rx, ry = (0.5, 0.35) if w == "y-" else (0.35, 0.5)
        bm.soot(wood, n0, (p.x, p.y, p.z + 0.25), rx, ry, 0.7, G=G, oy=oy)
    kl = vsrub.srub(rng, wood, Wk, D, height=kc[1], courses=kc[0], pitch=34.0, eave=0.45, gable_over=go_k,
                    protrude_x=(0.12, 0.30), openings=[("x-", 0.0, 0.85, 1, 7)], origin=ok,   # просвет ≥ 1,40 м
                    ridge_over=(0.0, 0.30))
    bf._add(info, kl)
    Gk = kl["geom"]
    log, board, light, dark, end = vsrub._kit(rng, wood, info, (0.0, oy, 0.0))
    info["_role"] = "wall"                                           # брёвна сеней — по высоте в венцы
    for k in range(kc[0]):                                           # сени: сзади глухая стенка, спереди притолока
        zk = Gk["z0"] + k * Gk["s"]
        log((-Ws / 2 - 0.12, Gk["ay"], zk), (Ws / 2 + 0.12, Gk["ay"], zk), Gk["r"] * rng.uniform(0.95, 1.03),
            rng.uniform(0.0, 0.38), 10, sag=0.004)
    z_lin = Gk["z0"] + (kc[0] - 1) * Gk["s"]
    log((-Ws / 2 - 0.12, -Gk["ay"], z_lin), (Ws / 2 + 0.12, -Gk["ay"], z_lin), Gk["r"], 0.2, 10, sag=0.004)
    face_y = oy - (G["ay"] + G["r"])
    vsrub.vymostka(rng, wood, info, -(Ws / 2 - 0.28), Ws / 2 - 0.28, face_y + 0.05, oy + Gk["ay"] - 0.1,
                   along="y", role="floor")                          # мимо выпусков: зазор 0,16 м
    vsrub.vymostka(rng, wood, info, -(Ws / 2 + 0.05), Ws / 2 + 0.05, face_y - 1.1, face_y - 0.02,
                   along="y")                                        # у входа: шире сеней на 5 см с боков
    antlers(props, rng, (xi + 0.4, face_y - 0.05, 1.0))                # рога на стене избы у сеней, не в концах брёвен
    yk = oy - (Gk["ay"] + Gk["r"])
    # рамы — между выпусками углов клети (не в концах брёвен), шкура натянута до жердей рамы (держится на ней)
    hide_frame(rng, wood, info, props, (xk - 0.53, yk - 0.42), yaw_deg=0.0, w=0.75)
    hide_frame(rng, wood, info, props, (xk + 0.5, yk - 0.40), yaw_deg=-6.0, w=0.7, h=1.25)
    hide(props, rng, (xi - 0.55, face_y - 0.035, 1.0), (1, 0, 0), (0, 0, 1), a=0.36, b=0.44)  # шкура прибита к стене
    info["facts"] = ("изба 2,6×4,4 м (8 венцов на 2,4 м, конёк %.1f м), сени-проход 1,02 м и клеть 2,6×4,4 м "
                     "из тонкого "
                     "леса (%d венцов на %s м, конёк %.1f м); тёс; волоковые окна; рамы со шкурами, рога у сеней"
                     % (info["ridge_m"], kc[0], ("%.2f" % kc[1]).replace(".", ","), kl["ridge_m"]))
    info.update(geom=G, srubs=[G, Gk], smoke_from=dict(at=(0.0, face_y + 0.3), normal=(0.0, -1.0),   # дым из сеней:
                                                       width=Ws - G["r"] - Gk["r"]))              # меж брёвен срубов
    info["figure"] = (-1.1, face_y - 1.45, -25.0)
    return info


def v_podklet(rng, wood, props):
    W, D, oy = 5.0, 4.8, 0.55
    o = (0.0, oy, 0.0)
    op = [("y-", 0.0, 1.0, 6, 10), ("y-", -1.25, 0.9, 1, 4), ("y-", -1.55, 0.35, 11, 11, "open"),
          ("x-", 0.0, 0.35, 15, 15, "open")]
    n0 = len(wood.V)
    info = vsrub.srub(rng, wood, W, D, height=3.77, courses=13, pitch=42.0, eave=0.5, gable_over=0.45, openings=op,
                      origin=o)
    G = info["geom"]
    for w, c, k in (("y-", -1.55, 11), ("x-", 0.0, 15)):
        p = bm.volok(rng, wood, info, G, w, c, k, origin=o, shutter=(w == "y-"))
        rx, ry = (0.55, 0.35) if w == "y-" else (0.35, 0.55)
        bm.soot(wood, n0, (p.x, p.y, p.z + 0.25), rx, ry, 0.8, G=G, oy=oy)
    face_y = oy - (G["ay"] + G["r"])
    z_deck = G["z0"] + 5 * G["s"] + G["r"] - 0.01
    bb.vshod(rng, wood, info, 0.0, face_y, z_deck, side=1, land=(1.3, 0.95))
    antlers(props, rng, (-1.25, face_y - 0.05, 1.5))                  # над дверью подклета
    hide_frame(rng, wood, info, props, (-2.4, face_y - 1.3), yaw_deg=8.0, w=1.0, h=1.3, lean=8.0)
    hide(props, rng, (-2.2, face_y - 0.05, 1.05), (1, 0, 0), (0, 0, 1), a=0.30, b=0.40)
    for i in range(3):                                               # стопка шкур у двери подклета
        hide(props, rng, (-1.2 + 0.03 * i, face_y - 0.8, 0.03 + 0.035 * i), (1, 0, 0), (0, 1, 0), a=0.30, b=0.36)
    info["facts"] = ("изба 5×4,8 м на подклете 1,5 м: 13 венцов на 3,8 м, конёк %.1f м, тёс; всход под 45° маршем "
                     "0,85 м на рундук %.2f м; волоковые окна в стене и во фронтоне; "
                     "внизу кладовая мяса и шкур" % (info["ridge_m"], z_deck))
    info["figure"] = (-0.7, face_y - 1.75, -25.0)
    return info


def v_pereves(rng, wood, props):
    W, D, cx, oy = 4.0, 3.8, -0.6, 0.45
    o = (cx, oy, 0.0)
    wins = [("y-", 1.15, 5), ("x-", 0.0, 9)]
    op = [("y-", 0.0, 0.9, 1, 5)] + [(w, c, 0.35, k, k, "open") for w, c, k in wins]
    n0 = len(wood.V)
    info = vsrub.srub(rng, wood, W, D, height=2.1, courses=7, pitch=38.0, eave=0.45, gable_over=0.4, roof_kind="dran",
                      openings=op, origin=o)
    G = info["geom"]
    for w, c, k in wins:
        p = bm.volok(rng, wood, info, G, w, c, k, origin=o, shutter=(w == "y-"))
        rx, ry = (0.5, 0.35) if w == "y-" else (0.35, 0.5)
        bm.soot(wood, n0, (p.x, p.y, p.z + 0.25), rx, ry, 0.7, G=G, oy=oy)
    z_sill = G["z0"] + G["r"] - 0.01
    face_y = oy - (G["ay"] + G["r"])
    vsrub.porch(rng, wood, info, G, "y-", 0.0, 1.3, 0.7, z_sill, origin=o, stair_w=1.0)
    log, board, light, dark, end = vsrub._kit(rng, wood, info, (0.0, 0.0, 0.0), 8)
    yp = 3.15
    for x in (-2.75, 2.75):                                          # жерди перевеса, вкопаны на 0,8 м
        log((x, yp, -0.8), (x, yp, 6.1), 0.095, rng.uniform(0.2, 0.4), 8, mids=[1.7, 3.4, 5.1], sag=0.0)
    bf._bar(props, (-2.75, yp - 0.1, 5.75), (2.75, yp - 0.1, 5.75), 0.022, bf.NET_D)
    bf.net_curtain(props, rng, -2.6, 2.6, yp - 0.12, 5.72, drop=2.9, step=0.12, w=0.03, floats=False)
    jerdi_fence(rng, wood, info, [(-3.55, 1.6), (-3.55, 0.0), (-3.55, -1.6), (-3.55, -3.3), (-2.3, -3.3)])
    antlers(props, rng, (cx - 1.2, face_y - 0.05, 1.05))              # рога у двери, ниже свеса
    hide_frame(rng, wood, info, props, (cx + 1.35, face_y - 0.42), yaw_deg=0.0, w=1.1, h=1.3)
    xg = cx - (G["ax"] + G["r"])                                     # шкура на боковой стене к камере
    hide(props, rng, (xg - 0.05, oy - 0.5, 1.05), (0, 1, 0), (0, 0, 1), a=0.40, b=0.46)
    info["facts"] = ("изба 4×3,8 м, 7 венцов на 2,1 м, конёк %.1f м, дрань; волоковые окна; перевес — сеть 5,2×2,9 м "
                     "на двух жердях 6,1 м; изгородь из жердей" % info["ridge_m"])
    info["figure"] = (-2.0, face_y - 1.3, -25.0)
    return info


VARIANTS = [
    dict(title="Изба с клетью и рамами для шкур", src="реконструкция: клеть-кладовая за сенями (разведка 7 — 01, АР); "
         "вывод разведки; изба и клеть 2,6×4,4 м вместо 5×5 и 3×4 — доп., под участок 2×2; тын не ставил",
         build=v_izba_klet),
    dict(title="Изба на подклете", src="из раскопок — тип: подклеты (разведка 7 — 01, НС); 5×4,8 м — доп.",
         build=v_podklet),
    dict(title="Изба у опушки и перевес", src="реконструкция по Правде: перевес — сеть-ловушка (разведка 7 — 01, РП); "
         "облик перевеса не найден — доп.; изгородь — доп.", build=v_pereves),
]
