"""Хлебня — три варианта по разведке 7 — 01 (§6 «Хлебня», сводка): участок 2×2 клетки, 6×6 м.

Признак с камеры у всех: топят весь день по-чёрному — волоковые окна с копотью над ними (дыма геометрией нет,
дымника нет: слово владельца 30.11); у входа большая поленница и лоток с караваями.
- А — сруб с печью посредине (из раскопок, Новгород XI — первой половины XII века; вывод разведки): квадратный
  сруб без сеней, низкая дверь, волоковые окна в обоих фронтонах и в стене; печь 2×2 м внутри, с камеры не видна;
- Б — пятистенок с печью (из раскопок: хозяйственные пятистенки с центральной печью): спереди сени во всю ширину
  с дверью посередине и прилавком в проёме, за пятой стеной — пекарня; концы брёвен пятой стены видны на боку;
- В — изба хлебника на подклете (реконструкция): внизу кладовая муки с низкой дверью, наверх — всход под 45°
  на рундук у двери.
Здесь же всход с рундуком vshod() и лоток с караваями loaves_tray() — охотники берут их отсюда.
"""
import math

from mathutils import Vector

import bld_mill as bm
import vgeo as g
import vprops
import vsrub

NAME = "хлебня"
LOT = (6.0, 6.0)
CHOSEN = 3            # выбран владельцем 30.11; по умолчанию для стройки (bld_game.py)
CRUST, CRUST_D, CRUMB = g.hexs("#BC7A31"), g.hexs("#7A461B"), g.hexs("#DDAA62")


def loaf(props, rng, x, y, z, r=0.11):
    """Каравай: низкий круг с куполом, корка темнее по бокам, верх светлее кольцами, крап по вершинам."""
    n0 = len(props.V)
    top = g.mixs(CRUST, CRUMB, rng.uniform(0.0, 0.3))
    g.add_log(props, (x, y, z + 0.035), (x, y, z + 0.10), r / 0.7 * rng.uniform(0.93, 1.07), rng, segs=10,
              profile=((0.0, 0.70), (0.035, 0.93), (0.07, 1.0)), wobble=0.004, lump=0.05, taper=0.15, sag=0.0,
              col_side=g.mixs(CRUST, CRUST_D, 0.35), col_end=top, col_heart=g.mixs(top, CRUMB, 0.5),
              col_ring=g.mixs(top, CRUST_D, 0.45), cap_rings=2, dome=0.045)
    for i in range(n0, len(props.V)):
        f = rng.uniform(0.9, 1.08)
        props.C[i] = tuple(min(1.0, c * f) for c in props.C[i])


def loaves_tray(rng, wood, info, props, x, y, z, nx=3, ny=2, bench=True):
    """Лоток с караваями: дощатый лоток с бортиками (дерево) на лавке, на нём караваи (цвет вершин)."""
    log, board, light, dark, end = vsrub._kit(rng, wood, info, (0.0, 0.0, 0.0), 8)
    col = g.mixs(light, dark, 0.35)
    side = g.mixs(col, dark, 0.4)
    if bench:
        board((x, y, z + 0.43), (1, 0, 0), (0, 1, 0), (0, 0, 1), 0.62, 0.17, 0.025, 0.01, col, side, nw=2)
        for sx in (-1, 1):
            board((x + sx * 0.5, y, z + 0.205), (0, 1, 0), (0, 0, 1), (1, 0, 0), 0.15, 0.205, 0.03, 0.008, col, side)
        z = z + 0.455
    hx, hy = nx * 0.13 + 0.03, ny * 0.13 + 0.03
    board((x, y, z + 0.0125), (1, 0, 0), (0, 1, 0), (0, 0, 1), hx, hy, 0.0125, 0.004, col, side, nw=2)
    for sy in (-1, 1):
        board((x, y + sy * (hy - 0.012), z + 0.05), (1, 0, 0), (0, 0, 1), (0, -sy, 0), hx, 0.035, 0.012, 0.004,
              col, side)
    for sx in (-1, 1):
        board((x + sx * (hx - 0.012), y, z + 0.05), (0, 1, 0), (0, 0, 1), (sx, 0, 0), hy - 0.024, 0.035, 0.012,
              0.004, col, side)
    for i in range(nx):
        for j in range(ny):
            loaf(props, rng, x + (i - (nx - 1) / 2) * 0.26, y + (j - (ny - 1) / 2) * 0.26, z + 0.025)


def vshod(rng, wood, info, xc, face_y, z_deck, side=-1, width=0.85, land=(1.3, 1.0), run_k=1.0):
    """Всход под 45° вдоль стены (лицо стены y = face_y) и рундук у двери (середина xc, верх плах z_deck):
    рундук на столбах с прогонами, марш шириной width уходит вбок (side −1 — влево) до земли: косоуры и ступени."""
    log, board, light, dark, end = vsrub._kit(rng, wood, info, (0.0, 0.0, 0.0), 10)
    info["_role"] = "porch"
    lw, ld = land
    plank = lambda: g.mixs(light, dark, rng.uniform(0.15, 0.45))
    npl = 4
    for i in range(npl):                                           # плахи рундука вдоль стены
        c = plank()
        board((xc + rng.uniform(-0.02, 0.02), face_y - ld * (i + 0.5) / npl, z_deck - 0.03), (1, 0, 0), (0, 1, 0),
              (0, 0, 1), lw / 2, ld / npl / 2 * 0.97, 0.03, 0.01, c, g.mixs(c, dark, 0.4))
    zb = z_deck - 0.06 - 0.09
    for sx in (-1, 1):                                             # прогоны в стену и столбы под ними
        xb = xc + sx * (lw / 2 - 0.12)
        log((xb, face_y + 0.15, zb), (xb, face_y - ld + 0.02, zb), 0.09, rng.uniform(0.1, 0.4), 10, sag=0.0)
        log((xb, face_y - ld + 0.14, -0.4), (xb, face_y - ld + 0.14, zb - 0.06), 0.09, rng.uniform(0.1, 0.4), 10,
            sag=0.0)
    log((xc - lw / 2 + 0.05, face_y - ld + 0.14, z_deck - 0.06 - 0.24), (xc + lw / 2 - 0.05, face_y - ld + 0.14,
        z_deck - 0.06 - 0.24), 0.07, 0.3, 8, sag=0.0)              # связь между столбами
    xt = xc + side * lw / 2                                        # край рундука, от него вниз марш
    nst = max(3, round(z_deck / 0.21))
    rise = z_deck / nst
    run = rise * run_k                                             # шаг вбок: run_k = 1 — марш 45°, меньше — круче
    for i in range(1, nst):
        c = plank()
        board((xt + side * (i - 0.5) * run, face_y - width / 2 - 0.01, z_deck - i * rise - 0.025), (1, 0, 0),
              (0, 1, 0), (0, 0, 1), run / 2 + 0.03, width / 2, 0.025, 0.008, c, g.mixs(c, dark, 0.4))
    ang = math.atan2(1.0, run_k)
    cs, sn = math.cos(ang), math.sin(ang)
    ex, ey, ez = Vector((side * cs, 0, -sn)), Vector((side * sn, 0, cs)), Vector((0, -side, 0))
    L = z_deck / sn
    for yy in (face_y - 0.07, face_y - width + 0.05):              # косоуры
        c = g.mixs(light, dark, rng.uniform(0.3, 0.5))
        mid = Vector((xt + side * z_deck * run_k / 2, yy, z_deck / 2 - 0.03)) - ey * 0.10
        board(mid, ex, ey, ez, L / 2 + 0.04, 0.11, 0.035, 0.01, c, g.mixs(c, dark, 0.4))
    info["vshod"] = dict(deck_m=round(z_deck, 2), steps=nst - 1, run_m=round(z_deck * run_k, 2))
    return info["vshod"]


def inner_wall_x(rng, wood, info, G, y_in, origin=(0.0, 0.0, 0.0), protrude=0.28):
    """Пятая стена вдоль конька (вдоль X) на y = y_in: венцы на высотах стен под стрехой, концы брёвен выходят за
    фронтонные стены — видны на боку."""
    log, board, light, dark, end = vsrub._kit(rng, wood, info, origin)
    z0, s, r, ax = G["z0"], G["s"], G["r"], G["ax"]
    for k in range(bm.courses_of(G)):
        h0 = ax + r + protrude + rng.uniform(-0.05, 0.08)
        h1 = ax + r + protrude + rng.uniform(-0.05, 0.08)
        ms = [m + h0 for m in (-ax, ax)] + [(h0 + h1) / 2]
        log((-h0, y_in, z0 + k * s), (h1, y_in, z0 + k * s), r * rng.uniform(0.96, 1.04), rng.uniform(0.0, 0.38),
            12, mids=ms, sag=0.0 if k == 0 else 0.008)


def _sooty(wood, n0, p, wall, G=None, oy=0.0):
    if wall == "y-":
        bm.soot(wood, n0, (p.x, p.y, p.z + 0.25), 0.55, 0.35, 0.75, G=G, oy=oy)
    else:
        bm.soot(wood, n0, (p.x, p.y, p.z + 0.30), 0.35, 0.55, 0.95, G=G, oy=oy)


# ---------------------------------------------------------------- варианты
def v_pech_posredine(rng, wood, props):
    W = D = 5.0
    oy = 0.45
    o = (0.0, oy, 0.0)
    wins = [("y-", -1.45, 6), ("x-", 0.0, 10), ("x+", 0.0, 10)]
    op = [("y-", 0.0, 0.9, 1, 4)] + [(w, c, 0.35, k, k, "open") for w, c, k in wins]
    n0 = len(wood.V)
    info = vsrub.srub(rng, wood, W, D, height=2.4, courses=8, pitch=40.0, eave=0.5, gable_over=0.45, openings=op,
                      origin=o)
    G = info["geom"]
    for w, c, k in wins:
        p = bm.volok(rng, wood, info, G, w, c, k, origin=o, shutter=(w == "y-"))
        _sooty(wood, n0, p, w, G, o[1])
    face_y = oy - (G["ay"] + G["r"])
    bm.wood_props(info, wood, vprops.polennitsa, props, rng, (0.7, face_y), (1.0, 0.0), length=1.75, height=1.25)
    loaves_tray(rng, wood, info, props, -1.55, face_y - 0.5, 0.0)
    vsrub.vymostka(rng, wood, info, -0.6, 0.6, face_y - 1.0, face_y - 0.05, along="x")
    info["facts"] = ("сруб 5×5 м, 8 венцов на 2,4 м, конёк %.1f м, тёс; печь 2×2 м посредине (внутри); низкая дверь "
                     "1,2 м; волоковые окна в обоих фронтонах и в стене, над ними копоть" % info["ridge_m"])
    info["figure"] = (-0.35, face_y - 1.45, -25.0)
    return info


def v_pyatistenok(rng, wood, props):
    W, D, oy, seni = 6.4, 4.8, 0.45, 1.85
    o = (0.0, oy, 0.0)
    y_in = -D / 2 + seni                                            # пятая стена: сени спереди | пекарня сзади
    wins = [("x-", 1.0, 7), ("x+", 1.0, 7)]
    op = [("y-", 0.0, 0.9, 1, 6), ("y-", -1.9, 1.3, 3, 6, "open")] + [(w, c, 0.35, k, k, "open") for w, c, k in wins]
    n0 = len(wood.V)
    info = vsrub.srub(rng, wood, W, D, height=2.4, courses=9, pitch=38.0, eave=0.55, gable_over=0.45, openings=op,
                      origin=o)
    G = info["geom"]
    inner_wall_x(rng, wood, info, G, y_in, origin=o)
    for w, c, k in wins:
        _sooty(wood, n0, bm.volok(rng, wood, info, G, w, c, k, origin=o, shutter=False), w, G, o[1])
    log, board, light, dark, end = vsrub._kit(rng, wood, info, (0.0, 0.0, 0.0), 8)
    face_y = oy - (G["ay"] + G["r"])
    z_cnt = G["z0"] + 2 * G["s"] + G["r"] + 0.015                   # прилавок — на венце под проёмом
    c = g.mixs(light, dark, 0.3)
    board((-1.9, face_y - 0.05, z_cnt), (1, 0, 0), (0, 1, 0), (0, 0, 1), 0.72, 0.27, 0.03, 0.01, c,
          g.mixs(c, dark, 0.4), nw=2)
    for i in range(3):
        loaf(props, rng, -2.3 + i * 0.4, face_y - 0.12, z_cnt + 0.03)
    bm.wood_props(info, wood, vprops.polennitsa, props, rng, (0.8, face_y), (1.0, 0.0), length=2.1, height=1.3)
    vsrub.vymostka(rng, wood, info, -2.75, 0.65, face_y - 1.25, face_y - 0.05, along="x")
    loaves_tray(rng, wood, info, props, -1.75, face_y - 0.85, 0.0, nx=2, ny=2, bench=False)
    info["facts"] = ("пятистенок 6,4×4,8 м: сени 1,85 м во всю ширину, дверь посередине и прилавок в проёме 1,3 м; "
                     "сзади пекарня с печью; 9 венцов на 2,4 м, конёк %.1f м, тёс; волоковые окна в стенах пекарни"
                     % info["ridge_m"])
    info["figure"] = (0.15, face_y - 1.7, -25.0)
    return info


def v_podklet(rng, wood, props):
    W, D, oy = 5.2, 5.0, 0.5
    o = (0.0, oy, 0.0)
    # двери по физике (30.11): просвет не меньше 1,40 м — верхняя на венцах 6–11, нижняя (кладовая) на 1–6
    op = [("y-", 0.0, 1.0, 6, 11), ("y-", 1.45, 0.9, 1, 6), ("y-", 1.6, 0.35, 11, 11, "open"),
          ("x-", 0.0, 0.35, 15, 15, "open")]
    n0 = len(wood.V)
    info = vsrub.srub(rng, wood, W, D, height=3.77, courses=13, pitch=40.0, eave=0.55, gable_over=0.45, openings=op,
                      origin=o)
    G = info["geom"]
    _sooty(wood, n0, bm.volok(rng, wood, info, G, "y-", 1.6, 11, origin=o), "y-", G, o[1])
    p = bm.volok(rng, wood, info, G, "x-", 0.0, 15, origin=o, shutter=False)        # во фронтоне: видно с камеры
    _sooty(wood, n0, p, "x-", G, o[1])
    face_y = oy - (G["ay"] + G["r"])
    z_deck = G["z0"] + 5 * G["s"] + G["r"] - 0.01                  # порог верхней двери
    vshod(rng, wood, info, 0.0, face_y, z_deck, side=-1, run_k=0.8)   # круче 45°: низ марша не в выпуске угла
    sill = G["z0"] + G["r"] - 0.01                # нижняя дверь: порог — верх венца 0, выше 0,25 м — ступень-колода
    log, board, light, dark, end = vsrub._kit(rng, wood, info, (0.0, 0.0, 0.0), 10)
    info["_role"] = "porch"
    rs = (sill / 2 + 0.03) / 2                    # колода лежит на земле, верх — посередине между землёй и порогом
    log((1.45 - 0.5, face_y - rs - 0.02, sill / 2 - rs), (1.45 + 0.5, face_y - rs - 0.02, sill / 2 - rs), rs, 0.3, 10,
        sag=0.0)
    bm.wood_props(info, wood, vprops.polennitsa, props, rng, (-0.52, face_y - 0.04), (1.0, 0.0), length=1.04,
                  height=1.3, depth=0.70)                         # поленница под рундуком, не в стене
    loaves_tray(rng, getattr(props, "wood", None) or wood, info, props, -1.3, face_y - 0.45, 0.0, nx=2, ny=2,
                bench=False)                       # лоток на земле под маршем: на рундуке он загораживал дверь
    # мешков муки у фасада больше нет: справа их место заняли концы брёвен угла и проход к нижней двери (физика 30.11)
    info["facts"] = ("изба 5,2×5 м на подклете 1,5 м: 13 венцов на 3,8 м, конёк %.1f м, тёс; всход под 45° маршем "
                     "0,85 м на рундук %.2f м; волоковые окна в стене и во фронтоне; "
                     "внизу кладовая муки" % (info["ridge_m"], z_deck))
    info.update(geom=G, srubs=[G])
    info["figure"] = (1.0, face_y - 1.7, -25.0)
    return info


VARIANTS = [
    dict(title="Сруб с печью посредине", src="из раскопок: односрубные постройки с печью в центре, «вероятно, "
         "пекарни», Новгород XI — первой половины XII века (разведка 7 — 01, АР, Ф10); вывод разведки; 5×5 м — доп.",
         build=v_pech_posredine),
    dict(title="Пятистенок: пекарня и сени с прилавком", src="из раскопок: хозяйственные пятистенки с центральной "
         "печью (разведка 7 — 01, Ф10); прилавок — доп.; 6,4×4,8 м вместо 5×9 — доп., под участок 2×2",
         build=v_pyatistenok),
    dict(title="Изба хлебника на подклете", src="реконструкция: хлебники (разведка 7 — 01, НС), подклеты (НС, Ф10); "
         "5,2×5 м вместо 6×6 — доп., под участок 2×2: всходу и рундуку нужен двор; тын не ставил",
         build=v_podklet),
]
