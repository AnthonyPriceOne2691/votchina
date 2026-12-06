"""Изба лечца — три варианта по разведке 7 — 01 (§11 «Изба лечца», сводка): участок 2×2 клетки, 6×6 м.

Признак с камеры у всех: пучки трав на жерди у двери и на сушиле; жильё — волоковые окна (топили по-чёрному,
дым шёл в окна; дымника нет — слово владельца 30.11).
- А — изба с травами (реконструкция; вывод разведки): изба-эталон 6×6 (визуальный стиль §12) — 8 венцов на 2,4 м,
  кровля 40°, тёс по 8 досок на скат, дверь во фронтоне к камере, крыльцо на срубце; пучки трав на жерди по
  выпускам венцов под фронтоном, сушило на кольях и грядка трав у крыльца;
- Б — пятистенок с сенями для трав (из раскопок — тип): сени спереди нараспашку, за пятой стеной — изба; жердь
  с пучками под фронтоном, сушило у левого бока (его видит камера), вымостка у двери — рабочий двор;
- В — изба на подклете (из раскопок — тип): высокий сруб, дверь на высоте 1,8 м, крыльцо с рундуком на срубике
  и всход вдоль стены; пучки трав под стрехой, тын слева.
Общие руки (тело вращения, бревно со счётом, жердь, окошко, пятистенок) — из bld_foragers.
Здесь и для огорода: пучок трав, грядка трав, тын.
"""
import math

import vgeo as g
import vsrub
from bld_woodcutters import porch as porch_phys
from bld_foragers import (DARK, GREY, LIGHT, boardx, dymnik, lathe, logx, pole, pyatistenok, speckle,  # noqa: F401
                          window)

NAME = "изба лечца"
LOT = (6.0, 6.0)
CHOSEN = 1            # выбран владельцем 30.11; по умолчанию для стройки (bld_game.py)

HERB = [g.hexs("#7F8A4E"), g.hexs("#9A955A"), g.hexs("#6E7A44"), g.hexs("#8C7B4A")]   # сухие травы
GREEN = [g.hexs("#5E8A3E"), g.hexs("#7FA552"), g.hexs("#6B9447")]                       # живые
FLOWER = [g.hexs("#8E5A8E"), g.hexs("#D9B840"), g.hexs("#E8E2D0")]   # душица, зверобой, ромашка
TIE = g.hexs("#A08A5E")
SOIL = g.hexs("#6B5140")                                              # пашня (визуальный стиль)
TIP = ((0.0, 0.35), (0.10, 0.75), (0.18, 1.0))                        # затёс кола тына


def herb(props, rng, x, y, z_top):
    """Пучок сухих трав висит: перевязан под жердью, книзу пушится; цветы пятнами, тон разный."""
    c = rng.choice(HERB)
    L, w = rng.uniform(0.26, 0.36), rng.uniform(0.055, 0.075)
    prof = [(z_top - L, w * 0.7), (z_top - L + 0.07, w), (z_top - L * 0.45, w * 0.72), (z_top - 0.06, 0.024),
            (z_top - 0.03, 0.021), (z_top + 0.012, 0.014)]
    lathe(props, x + rng.uniform(-0.01, 0.01), y, prof, [c, c, c, c, TIE, TIE], segs=6, rng=rng, jit=0.3,
          spots=[(rng.choice(FLOWER), 0.2), (g.mixs(c, DARK, 0.4), 0.2)], tone=0.15)


def tuft(props, rng, x, y, z, s=1.0, flowers=0.25):
    """Кустик живой травы (грядка): низкий купол зелени, цветы пятнами."""
    c = rng.choice(GREEN)
    lathe(props, x, y, [(z, 0.08 * s), (z + 0.08 * s, 0.11 * s), (z + 0.17 * s, 0.075 * s), (z + 0.21 * s, 0.02 * s)],
          [g.mixs(c, DARK, 0.3), c, c, g.mixs(c, (1, 1, 1), 0.1)], segs=6, rng=rng, jit=0.35,
          spots=[(rng.choice(FLOWER), flowers), (g.mixs(c, DARK, 0.35), 0.2)], tone=0.15)


def herb_bed(wood, info, props, rng, x0, x1, y0, y1):
    """Грядка трав: обвязка из досок на ребро (дерево), тёмная земля и кустики с цветами (цвет вершин)."""
    info["_role"] = "beds"
    cx, cy, hx, hy = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
    for s_ in (-1, 1):
        col = g.mixs(GREY, DARK, rng.uniform(0.1, 0.4))
        boardx(wood, info, (cx, cy + s_ * (hy - 0.025), 0.06), (1, 0, 0), (0, 0, 1), (0, -1, 0), hx, 0.08, 0.025, col)
        boardx(wood, info, (cx + s_ * (hx - 0.025), cy, 0.06), (0, 1, 0), (0, 0, 1), (1, 0, 0), hy - 0.05, 0.08, 0.025,
               col)
    g.add_board(props, (cx, cy, 0.05), (1, 0, 0), (0, 1, 0), (0, 0, 1), hx - 0.05, hy - 0.05, 0.065, 0.03, SOIL,
                g.mixs(SOIL, DARK, 0.3))
    nx, ny = max(1, round((x1 - x0) / 0.36)), max(1, round((y1 - y0) / 0.34))
    for i in range(nx):
        for j in range(ny):
            tuft(props, rng, x0 + (x1 - x0) * (i + 0.5) / nx + rng.uniform(-0.04, 0.04),
                 y0 + (y1 - y0) * (j + 0.5) / ny + rng.uniform(-0.04, 0.04), 0.10, rng.uniform(0.8, 1.15))


def tyn(wood, info, rng, pts, h=2.2, r=(0.07, 0.085), inside=1, gate=None, rail=True):
    """Тын (разведка 7 — 01, «Главное» п. 6): колья 14–17 см вплотную, вкопаны, верх затёсан; жердь изнутри у
    верха (inside — с какой стороны ломаной: +1 слева по ходу). Высоты в источниках нет: 2,2 м (доп.).
    gate=(середина, ширина) — калитка в первом звене: два столба, створка из досок, два бруска изнутри."""
    for si, ((ax_, ay_), (bx, by)) in enumerate(zip(pts, pts[1:])):
        L = math.hypot(bx - ax_, by - ay_)
        ux, uy = (bx - ax_) / L, (by - ay_) / L
        nx, ny = -uy * inside, ux * inside
        d = 0.0 if si == 0 else 0.09
        gap = None
        if gate and si == 0:
            gap = (gate[0] - gate[1] / 2 - 0.11, gate[0] + gate[1] / 2 + 0.11)
        while d < L - 0.04:
            rr = rng.uniform(*r)
            d += rr
            if gap and gap[0] - rr < d < gap[1] + rr:
                d = gap[1] + 0.005
                continue
            x, y = ax_ + ux * d, ay_ + uy * d
            lean = rng.uniform(-0.025, 0.025)
            col = g.mixs(GREY, DARK, rng.uniform(0.05, 0.4))
            logx(wood, info, rng, (x, y, -0.20), (x + ux * lean, y + uy * lean, h + rng.uniform(-0.08, 0.08)), rr, col,
                 segs=6, profile=TIP)
            d += rr + 0.003
        if rail:
            o = 0.085 + 0.045
            zr = h - 0.45
            logx(wood, info, rng, (ax_ + nx * o, ay_ + ny * o, zr), (bx + nx * o, by + ny * o, zr), 0.045,
                 g.mixs(GREY, LIGHT, 0.2), segs=6, mids=[L * k / 4 for k in (1, 2, 3)], sag=0.01)
        if gap:
            gx, gw = gate
            for s_ in (-1, 1):                                     # столбы калитки
                px = gx + s_ * (gw / 2 + 0.11)
                logx(wood, info, rng, (ax_ + ux * px, ay_ + uy * px, -0.25), (ax_ + ux * px, ay_ + uy * px, h + 0.25),
                     0.11, g.mixs(GREY, DARK, 0.3), segs=8)
            nb = 4
            for k in range(nb):                                    # створка: доски стоймя
                px = gx - gw / 2 + gw * (k + 0.5) / nb
                boardx(wood, info, (ax_ + ux * px, ay_ + uy * px, 1.0), (ux, uy, 0), (0, 0, 1), (uy, -ux, 0),
                       gw / nb / 2 * 0.97, 0.85, 0.025, g.mixs(LIGHT, GREY, rng.uniform(0.3, 0.6)))
            for zz in (0.45, 1.55):                                # бруски изнутри
                c = (ax_ + ux * gx + nx * 0.05, ay_ + uy * gx + ny * 0.05, zz)
                boardx(wood, info, c, (ux, uy, 0), (nx, ny, 0), (0, 0, 1 if inside > 0 else -1), gw / 2 - 0.02, 0.03,
                       0.05, g.mixs(LIGHT, GREY, 0.5))


def kryltso_vdol(wood, info, rng, face, x0, x1, z_deck, depth=1.0, rise=0.225, run=0.25, stair_w=0.9):
    """Крыльцо с рундуком на срубике: площадка у двери (x0…x1, от стены y=face на depth к камере) на срубце из
    бревён, всход вдоль стены к +X — ступени из плах на двух косоурах-брёвнах."""
    rr = 0.11
    sc = 2 * rr / 1.16
    n = int((z_deck - 0.05 - rr) / sc) + 1
    zb = z_deck - 0.05 - rr - (n - 1) * sc                        # верх срубца — под плахами площадки
    ya, yb = face - 0.14, face - depth + 0.14
    for k in range(n):
        col = g.mixs(LIGHT, DARK, rng.uniform(0.1, 0.45))
        for yy in (ya, yb):
            logx(wood, info, rng, (x0 - 0.10, yy, zb + k * sc), (x1 + 0.10, yy, zb + k * sc), rr, col, segs=8)
        if zb + (k - 0.5) * sc > -0.05:
            for xx in (x0 + 0.14, x1 - 0.14):
                logx(wood, info, rng, (xx, face + 0.05, zb + (k - 0.5) * sc), (xx, face - depth - 0.10,
                     zb + (k - 0.5) * sc), rr, col, segs=8)
    npl = max(3, round(depth / 0.24))
    for i in range(npl):                                           # плахи площадки — вдоль стены
        boardx(wood, info, (0.5 * (x0 + x1), face + 0.08 - (depth + 0.08) * (i + 0.5) / npl, z_deck - 0.03),
               (1, 0, 0), (0, 1, 0), (0, 0, 1), (x1 - x0) / 2 + 0.05, (depth + 0.08) / npl / 2 * 0.97, 0.03,
               g.mixs(LIGHT, DARK, rng.uniform(0.15, 0.45)))
    nst = max(1, round(z_deck / rise) - 1)
    rise = z_deck / (nst + 1)
    ym = face - 0.05 - stair_w / 2
    for i in range(nst):
        zt = z_deck - rise * (i + 1)
        boardx(wood, info, (x1 + run * (i + 0.5), ym, zt - 0.03), (0, 1, 0), (-1, 0, 0), (0, 0, 1), stair_w / 2,
               run / 2 * 1.06, 0.03, g.mixs(LIGHT, DARK, rng.uniform(0.15, 0.45)))
    zline = lambda x: z_deck - rise * ((x - x1) / run + 0.5) - 0.06 - 0.05     # ось косоура: под низом ступеней
    xa = x1 - 0.05
    xb = x1 + run * ((z_deck - 0.11) / rise - 0.5)
    for yy in (ym - stair_w / 2 + 0.10, ym + stair_w / 2 - 0.10):
        logx(wood, info, rng, (xa, yy, zline(xa)), (xb, yy, max(0.04, zline(xb))), 0.08,
             g.mixs(LIGHT, DARK, rng.uniform(0.2, 0.5)), segs=8)
    return dict(deck_m=round(z_deck, 3), steps=nst, run_m=round(xb - x1, 2))


# ---------------------------------------------------------------- варианты
def v_izba_s_travami(rng, wood, props):
    # конёк вдоль X, потом поворот: фронтон x− с дверью — к камере. Сруб 6×6 по осям — серединой в участке, dy = 0
    # (было 0,38): ось задней стены на границе (опора в участке, механика 14.9, геймдизайнер 02.12), спереди крыльцо
    # до 2,2; сушило, грядка и фигура сдвинуты вместе с избой (yd)
    dy = 0.0
    yd = dy - 0.38
    info = vsrub.srub(rng, wood, 6.0, 6.0, height=2.4, courses=8, pitch=40.0, eave=0.5, gable_over=0.5, nboards=8,
                      protrude_x=(0.30, 0.20), ridge_over=(0.15, 0.30),
                      openings=[("x-", 0.0, 1.0, 2, 6), ("x-", -1.5, 0.45, 5, 5, "open"),
                                ("x-", 1.5, 0.45, 5, 5, "open")])
    G = info["geom"]
    log, board, light, dark, end = vsrub._kit(rng, wood, info, (0.0, 0.0, 0.0))
    info["_role"] = "window"
    for c in (-1.5, 1.5):                      # волоковые окна по сторонам двери, на венце окошка эталона
        window(board, G, "x-", c, 5, w=0.45, mb=wood)
    z_deck = G["z0"] + 0.5 * G["s"] + G["r"] - 0.03
    porch = porch_phys(rng, wood, info, G, "x-", 0.0, 1.7, 0.95, z_deck, stair_w=1.2)   # плахи не в пороге, ступень на земле
    vsrub.rotate_from(wood, 0, 90.0)
    vsrub.move_from(wood, 0, 0.0, dy)
    face = dy - (G["ax"] + G["r"])
    zk = G["z0"] + 6 * G["s"] + G["r"] - 0.012                     # верх выпусков венца 6 у фронтона
    pole(wood, info, props, rng, (-G["ay"] - 0.1, face - 0.13), (G["ay"] + 0.1, face - 0.13), zk, herb, step=0.22,
         skip=[(-0.66, 0.66), (-1.85, -1.15), (1.15, 1.85), (-3.2, -2.5), (2.5, 3.2)])   # не над концами брёвен
    pole(wood, info, props, rng, (-2.75, -3.3 + yd), (-1.3, -3.3 + yd), 1.55, herb, step=0.2, posts=True)      # сушило
    herb_bed(wood, info, props, rng, 1.0, 2.6, -3.65 + yd, -3.0 + yd)
    info["deck_m"], info["steps"] = porch["deck_m"], porch["steps"]
    info["facts"] = ("изба-эталон 6×6 м, 8 венцов на 2,4 м, кровля 40°, конёк %.1f м, тёс; волоковые окна у двери, "
                     "пучки трав под фронтоном, сушило и грядка трав" % info["ridge_m"])
    info.update(geom=G, srubs=[G], frame=(90.0, 0.0, dy))
    info["figure"] = (-0.95, -3.95 + yd, -25.0)
    return info


def v_pyatistenok_s_senyami(rng, wood, props):
    W, D, x5, dy = 6.6, 5.0, -0.7, 0.2
    info, G, log, board = pyatistenok(rng, wood, W, D, x5, height=2.4, courses=8, pitch=40.0, eave=0.5,
                                      gable_over=(0.55, 0.4), protrude_x=(0.30, 0.15), ridge_over=(0.12, 0.30),
                                      openings=[("x-", 0.0, 1.0, 1, 5, "open"), ("y+", 1.6, 0.45, 5, 5, "open"),
                                                ("x-", 0.45, 0.45, 8, 8, "open")])
    window(board, G, "y+", 1.6, 5, w=0.45)     # волоковое окно избы — в левом боку, под свесом
    window(board, G, "x-", 0.45, 8, w=0.45)     # и во фронтоне сеней к камере
    vsrub.rotate_from(wood, 0, 90.0)
    vsrub.move_from(wood, 0, 0.0, dy)
    face = dy - (G["ax"] + G["r"])
    vsrub.vymostka(rng, wood, info, -0.95, 0.95, face - 0.62, face - 0.05, along="x")
    zk = G["z0"] + 5 * G["s"] + G["r"] - 0.012
    pole(wood, info, props, rng, (-G["ay"] - 0.1, face - 0.13), (G["ay"] + 0.1, face - 0.13), zk, herb, step=0.22,
         skip=[(-0.72, 0.72)])
    pole(wood, info, props, rng, (-3.3, -2.65), (-3.3, -0.95), 1.6, herb, step=0.2, posts=True)    # сушило у бока
    info["facts"] = ("пятистенок %.0f×%.1f м: холодные сени %.1f м для трав и изба, конёк %.1f м, тёс; волоковое "
                     "окно во фронтоне, сушило у бока, вымостка у двери" % (D, W, x5 + W / 2, info["ridge_m"]))
    info["figure"] = (1.35, face - 0.9, -25.0)
    return info


def v_izba_na_podklete(rng, wood, props):
    dy = 0.45
    info = vsrub.srub(rng, wood, 6.0, 6.0, height=3.9, courses=13, pitch=40.0, eave=0.4, gable_over=0.5, nboards=8,
                      protrude=0.22, openings=[("y-", 0.0, 1.0, 6, 10), ("y-", -1.7, 0.45, 9, 9, "open"),
                                               ("y-", 1.7, 0.45, 9, 9, "open")], origin=(0.0, dy, 0.0))
    G = info["geom"]
    log, board, light, dark, end = vsrub._kit(rng, wood, info, (0.0, dy, 0.0))
    window(board, G, "y-", -1.7, 9, w=0.45)    # волоковые окна: в передней стене у двери
    window(board, G, "y-", 1.7, 9, w=0.45)     # и справа от двери (в стене −X камера щель не видит)
    face = dy - (G["ay"] + G["r"])
    z_sill = G["z0"] + 5 * G["s"] + G["r"] - 0.01                  # порог двери — верх венца 5
    porch = kryltso_vdol(wood, info, rng, face, -0.7, 0.7, z_sill - 0.02)
    zj = G["z0"] + (10 - 0.5) * G["s"] + G["r"] - 0.012            # верх выпусков фронтонных стен, венец 10
    for a, b, sk in (((-G["ax"] - 0.05, face - 0.10), (-0.75, face - 0.10), [(-2.2, -1.2)]),
                     ((0.75, face - 0.10), (G["ax"] + 0.05, face - 0.10), [(1.2, 2.2)])):
        pole(wood, info, props, rng, a, b, zj, herb, step=0.22, pegs=face, skip=sk)
    tyn(wood, info, rng, [(-3.65, -3.7), (-3.65, 3.7)], inside=-1)
    info.update(deck_m=porch["deck_m"], steps=porch["steps"])
    info["facts"] = ("изба 6×6 м на подклете 1,5 м: 13 венцов на 3,9 м, рундук %.2f м над землёй, всход вдоль стены "
                     "%d ступеней, конёк %.1f м, тёс; волоковые окна, тын слева" % (porch["deck_m"], porch["steps"], info["ridge_m"]))
    info["figure"] = (-1.4, face - 1.3, -25.0)
    return info


VARIANTS = [
    dict(title="Изба с травами",
         src="реконструкция: лечец жил в обычной избе — изба-эталон (визуальный стиль §12; разведка 7 — 01, §11); "
             "вывод разведки. Пучки трав, сушило и грядка трав — доп., признак с камеры",
         build=v_izba_s_travami),
    dict(title="Пятистенок с сенями для трав",
         src="из раскопок — тип: пятистенок, холодные сени 2,5–3,5 м [НС]; назначение — игра (разведка 7 — 01, §11). "
             "Размер 6×9 м — доп., ужат под участок до 5×6,6 м (доп., под участок)",
         build=v_pyatistenok_s_senyami),
    dict(title="Изба на подклете",
         src="из раскопок — тип: изба на подклете, крыльцо с рундуком на срубике с начала XI в. [НС] (разведка 7 — 01, "
             "§11); всход вдоль стены — доп., под участок; тын только слева — шире участок не пускает (доп.)",
         build=v_izba_na_podklete),
]
