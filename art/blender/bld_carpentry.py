"""Плотницкий двор — три варианта по разведке 7 — 01 (§3 «Плотницкий двор», сводка); с 02.12 участок 9×9 (3×3 клетки),
выбранный вариант В строится в настоящий размер (решение геймдизайнера 30.11).

Признак с камеры у всех: штабель свежего тёса, светлее брёвен, и бревно, расколотое вдоль, на козлах — «здесь
делают доски»; стружка и щепа ковром. Пилы нет: из бревна — две доски, кололи и тесали топором (справка §7).
- А — пятистенок с мастерской в сенях (из раскопок, вывод разведки): фронтоном к камере, спереди мастерская во всю
  ширину, створки нараспашку, сзади изба с волоковыми окнами на запад; концы брёвен внутренней стены торчат из боковых стен — знак
  пятистенка; 7,5×5,5 м уменьшен до 5,4×4,2 под участок 2×2;
- Б — большая мастерская в один сруб (из раскопок, но это токарь начала XI века): широкий низкий фронтон к камере,
  ворота 1,8 м, одна створка открыта, стружка ковром; около 7×7 м уменьшен до 5,6×5;
- В — тесаница у стройки (реконструкция): избы нет, клеть для снасти 2,8×2,6 м под дранью, козлы под бревно 6 м,
  штабель 20 брёвен и штабель тёса по 6 м — честные (лежат на подкладках, в ложбинах и на брусках; vpiles.pile_check).
Общие куски (козлы, половина бревна, штабели, створки, щепа) — в bld_woodcutters.py.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # и для запуска листом владельцу (-P, внизу)

from mathutils import Vector  # noqa: E402

import vgeo as g  # noqa: E402
import vpiles  # noqa: E402
import vsrub  # noqa: E402
import bld_woodcutters as wc  # noqa: E402

NAME = "плотницкий двор"
LOT = (9.0, 9.0)      # 3×3 клетки (геймдизайнер 30.11, ночь): клеть 2,8×2,6, козлы под бревно 6 м, штабели 20 брёвен и тёса
CHOSEN = 3            # выбран владельцем 30.11; по умолчанию для стройки (bld_game.py)


def raskol(wood, info, rng, c, L=2.2, along=(1.0, 0.0), r=0.17):
    """Козлы и на них бревно, расколотое вдоль: одна половина светлой плоскостью раскола вверх, другая — корой."""
    za = wc.kozly(wood, info, rng, c, L=L, along=along)
    ax = Vector((along[0], along[1], 0.0)).normalized()
    cr = Vector((-ax.y, ax.x, 0.0))
    c = Vector((c[0], c[1], 0.0))
    for s in (-1, 1):
        q = c + cr * (s * (r + 0.03))
        j = rng.uniform(-0.06, 0.06)
        wc.half_log(wood, info, rng, q - ax * (L / 2 + 0.15 + j), q + ax * (L / 2 + 0.15 - j), r * rng.uniform(0.95, 1.05),
                    za, up=(s < 0))


def teska(wood, props, info, rng, c, L=2.0, along=(0.0, 1.0)):
    """Козлы и на них плаха в теске — будущая доска тёса, в ней топор."""
    za = wc.kozly(wood, info, rng, c, L=L, along=along)
    ax = Vector((along[0], along[1], 0.0)).normalized()
    cr = Vector((-ax.y, ax.x, 0.0))
    up = Vector((0.0, 0.0, 1.0))
    c = Vector((c[0], c[1], 0.0))
    wc.bboard(wood, info, (c.x, c.y, za + 0.05), ax, cr, up, L / 2 + 0.2, 0.17, 0.05, wc.FRESH, c=0.012)
    head = c + ax * (L * 0.2) + Vector((0, 0, za + 0.11))
    d = (cr * 0.45 + up * 0.9).normalized()
    hd = Vector((d.x, d.y, 0.0)).normalized()
    wc.bboard(props, wc.new_info(), head, hd, up, hd.cross(up), 0.09, 0.055, 0.016, wc.IRON, c=0.004)
    wc.blog(wood, info, rng, head + d * 0.03, head + d * 0.6, 0.02, side=g.mixs(wc.LIGHT, wc.END, 0.3), segs=6,
            taper=0.0, lump=0.0, wobble=0.0)


def v_pyatistenok(rng, wood, props):
    W, D, n = 5.4, 4.2, 9                     # вдоль конька (после поворота — к камере) и поперёк
    n0, p0 = len(wood.V), len(props.V)
    win = [("y+", c, 0.45, 6, 6, "open") for c in (0.6, 1.9)]           # окна избы — на запад: другой видной стены нет
    info = vsrub.srub(rng, wood, W, D, height=2.4, courses=n, pitch=38.0, eave=0.5, gable_over=(0.9, 0.45),
                      openings=[("x-", 0.0, 1.6, 2, 7, "open")] + win, ridge_over=(0.10, 0.30))
    G = info["geom"]
    z0, s, r, ax, ay = G["z0"], G["s"], G["r"], G["ax"], G["ay"]
    ex = wc.new_info()
    log, board, light, dark, end = vsrub._kit(rng, wood, ex, (0.0, 0.0, 0.0), 12)
    xi = -W / 2 + 2.0                          # внутренняя стена: спереди мастерская в сенях, сзади изба
    for j in range(1, n):
        h0 = ay + r + 0.42 + rng.uniform(-0.06, 0.10)       # концы внутренней стены — знак пятистенка
        h1 = ay + r + 0.42 + rng.uniform(-0.06, 0.10)
        log((xi, -h0, z0 + (j - 0.5) * s), (xi, h1, z0 + (j - 0.5) * s), r * rng.uniform(0.96, 1.04),
            rng.uniform(0.0, 0.38), 12, mids=[h0 - ay, h0 + ay, (h0 + h1) / 2])
    z_lo, z_hi = z0 + 0.5 * s + r - 0.01, z0 + 6.5 * s + r - 0.02
    xf = -(ax + r)
    for sg in (-1, 1):                         # створки нараспашку
        wc.leaf(wood, ex, rng, (xf - 0.03, sg * 0.83, 0.0), (-math.cos(0.26), sg * math.sin(0.26)), 0.8, z_lo, z_hi)
    wc.plate(props, wc.new_info(), (-ax + 0.55, 0.0, (z_lo + z_hi) / 2), (-1, 0, 0), 0.95, (z_hi - z_lo) / 2 + 0.05,
             wc.INTER)
    log((xf - 0.30, -0.75, 0.10), (xf - 0.30, 0.75, 0.10), 0.13, 0.3, 10, sag=0.0)     # ступень-колода
    for op in win:
        wc.volok(wood, props, ex, rng, G, op[0], op[1], op[3], op[2])
    vsrub.rotate_from(wood, n0, 90.0)
    vsrub.rotate_from(props, p0, 90.0)
    dy = 0.3
    vsrub.move_from(wood, n0, 0.0, dy)
    vsrub.move_from(props, p0, 0.0, dy)
    face_y = dy - (ax + r)
    raskol(wood, ex, rng, (-2.35, face_y - 0.8), L=2.0)
    top = wc.tes_stack(wood, ex, rng, (-3.0, 1.4), L=2.4, along=(0.0, 1.0), n=3, layers=4)
    wc.patch(props, rng, 0.2, face_y - 0.75, 1.4, 0.65, wc.CHIP)
    wc.chips(wood, ex, rng, 0.2, face_y - 0.75, 1.3, 0.45, n=12)        # щепа не дальше 0,8 м за край
    wc.tyn(wood, ex, rng, (3.35, -3.3), (3.35, 0.9), pole_side=+1)
    tot = wc.merge(wc.new_info(), info, ex)
    tot.update(ridge_m=info["ridge_m"], wall_top_m=info["wall_top_m"])
    tot["facts"] = ("пятистенок 5,4×4,2 м (в раскопе 7,5×5,5), фронтоном к камере: спереди мастерская 2 м, створки "
                    "нараспашку, сзади изба; 9 венцов на 2,4 м, конёк %.1f м, тёс, волоковые окна; козлы с расколотым бревном, "
                    "штабель тёса высотой %.1f м, тын" % (info["ridge_m"], top))
    tot["figure"] = (1.35, face_y - 0.95, -25.0)
    return tot


def v_masterskaya(rng, wood, props):
    W, D, n = 5.0, 5.6, 10                    # широкий фронтон — к камере
    n0, p0 = len(wood.V), len(props.V)
    win = [("x-", c, 0.45, 7, 7, "open") for c in (-1.75, 1.75)]        # волоковые окна во фронтоне, ниже тени свеса
    info = vsrub.srub(rng, wood, W, D, height=2.5, courses=n, pitch=33.0, eave=0.55, gable_over=(0.7, 0.45),
                      openings=[("x-", 0.0, 1.8, 1, 8, "open")] + win, ridge_over=(0.10, 0.30))
    G = info["geom"]
    z0, s, r, ax = G["z0"], G["s"], G["r"], G["ax"]
    ex = wc.new_info()
    z_lo, z_hi = z0 - 0.5 * s + r - 0.01, z0 + 7.5 * s + r - 0.02
    xf = -(ax + r)
    wc.leaf(wood, ex, rng, (xf - 0.03, 0.93, 0.0), (-math.cos(0.26), math.sin(0.26)), 0.9, z_lo, z_hi)   # левая открыта
    for i in range(3):                         # правая створка закрыта — в плоскости стены
        col = g.mixs(wc.DARK, wc.LIGHT, rng.uniform(0.22, 0.42))
        wc.bboard(wood, ex, (-(ax + 0.02), -0.9 + 0.3 * (i + 0.5), (z_lo + z_hi) / 2), (0, -1, 0), (0, 0, 1),
                  (-1, 0, 0), 0.153, (z_hi - z_lo) / 2, 0.045, col)
    wc.plate(props, wc.new_info(), (-ax + 0.6, 0.45, (z_lo + z_hi) / 2), (-1, 0, 0), 0.5, (z_hi - z_lo) / 2 + 0.05,
             wc.INTER)
    for op in win:
        wc.volok(wood, props, ex, rng, G, op[0], op[1], op[3], op[2])
    vsrub.rotate_from(wood, n0, 90.0)
    vsrub.rotate_from(props, p0, 90.0)
    dy = 0.5
    vsrub.move_from(wood, n0, 0.0, dy)
    vsrub.move_from(props, p0, 0.0, dy)
    face_y = dy - (ax + r)
    vsrub.vymostka(rng, wood, ex, -1.0, 1.0, face_y - 0.95, face_y - 0.06, along="x")
    top = wc.tes_stack(wood, ex, rng, (2.25, face_y - 1.15), L=2.3, along=(1.0, 0.0), n=3, layers=4)
    raskol(wood, ex, rng, (-2.5, face_y - 1.1), L=2.0)
    wc.patch(props, rng, -0.2, face_y - 0.95, 2.0, 0.85, wc.CHIP)
    wc.chips(wood, ex, rng, -0.2, face_y - 0.85, 1.9, 0.6, n=16)
    tot = wc.merge(wc.new_info(), info, ex)
    tot.update(ridge_m=info["ridge_m"], wall_top_m=info["wall_top_m"])
    tot["facts"] = ("мастерская 5,6×5 м (в раскопе около 7×7), широкий фронтон к камере, кровля 33°, 10 венцов на 2,5 м, "
                    "конёк %.1f м, тёс, волоковые окна во фронтоне; ворота 1,8 м, створка открыта; стружка ковром, козлы, штабель тёса "
                    "высотой %.1f м" % (info["ridge_m"], top))
    tot["figure"] = (0.6, face_y - 1.35, -25.0)
    return tot


def stock_logs(gw, info, rng, c, n=20, L=vpiles.LOG_L, radius=(0.13, 0.15), along=(1.0, 0.0), rs=0.08):
    """Штабель брёвен двора — честная пирамида «в замок», как куча стройки (vpiles.pyramid_pos): толстые вниз, каждое
    бревно выше лежит в ложбине двух нижних, нижние — на трёх подкладках поперёк. Кольца сетки — над подкладками.
    Возвращает (рамка в плане (x0, x1, y0, y1), высота, куски для vpiles.pile_check)."""
    wc.role(info, "stack")
    ax = Vector((along[0], along[1], 0.0)).normalized()
    cr = Vector((-ax.y, ax.x, 0.0))
    c = Vector((c[0], c[1], 0.0))
    radii = sorted((rng.uniform(*radius) for _ in range(n)), reverse=True)
    pos, _ = vpiles.pyramid_pos(radii)
    hw = max(abs(x) + r for x, _, r in pos[0]) + 0.10          # подкладки на 10 см шире нижнего ряда
    ts = (-L / 2 + 0.45, 0.0, L / 2 - 0.45)
    parts, pts = [], []
    for t in ts:
        p = c + ax * t + Vector((0.0, 0.0, rs))
        v0 = len(gw.V)
        wc.blog(gw, info, rng, p - cr * hw, p + cr * hw, rs, side=g.mixs(wc.GREY, wc.DARK, 0.3), segs=8, wobble=0.0)
        parts.append(dict(kind="skid", slot=0, v0=v0, v1=len(gw.V)))
    for x, z, r in (q for row in pos for q in row):
        j0, j1 = rng.uniform(-0.02, 0.02), rng.uniform(-0.02, 0.02)
        p0, p1 = c + cr * x + ax * (-L / 2 + j0), c + cr * x + ax * (L / 2 + j1)
        v0 = len(gw.V)
        wc.blog(gw, info, rng, (p0.x, p0.y, 2 * rs + z), (p1.x, p1.y, 2 * rs + z), r,
                side=g.mixs(wc.BARK, wc.DARK, rng.uniform(0.0, 0.35)), segs=10, mids=[tt + L / 2 - j0 for tt in ts],
                wobble=0.0, lump=0.015)
        parts.append(dict(kind="log", slot=0, v0=v0, v1=len(gw.V)))
    P = [v for v in gw.V[parts[0]["v0"]:]]
    rect = (min(v.x for v in P), max(v.x for v in P), min(v.y for v in P), max(v.y for v in P))
    return rect, max(v.z for v in P), parts


def stock_tes(gw, info, rng, c, nb=4, layers=6, L=vpiles.PLANK_L, w=vpiles.PLANK_W, t=vpiles.PLANK_T, gap=0.02,
              along=(1.0, 0.0), rs=0.06):
    """Штабель тёса двора: доски — ноша тёса (длина из balance/goods.json, сечение как у куч, vpiles.PLANK_W × PLANK_T)
    слоями по nb на трёх брусках-прокладках, снизу три подкладки; зазор опоры — как у кучи стройки (vpiles.SITE_GAP),
    щель между досками gap. Возвращает (рамка, высота, куски для pile_check)."""
    wc.role(info, "stack")
    ax = Vector((along[0], along[1], 0.0)).normalized()
    cr = Vector((-ax.y, ax.x, 0.0))
    up = Vector((0.0, 0.0, 1.0))
    c = Vector((c[0], c[1], 0.0))
    pitch = w + gap
    half = (nb * pitch - gap) / 2
    ts = (-L / 2 + 0.35, 0.0, L / 2 - 0.35)
    parts = []
    for tt in ts:
        p = c + ax * tt + Vector((0.0, 0.0, rs))
        v0 = len(gw.V)
        wc.blog(gw, info, rng, p - cr * (half + 0.10), p + cr * (half + 0.10), rs, side=g.mixs(wc.GREY, wc.DARK, 0.3),
                segs=8, wobble=0.0)
        parts.append(dict(kind="skid", slot=0, v0=v0, v1=len(gw.V)))
    z = 2 * rs + vpiles.SITE_GAP                                   # низ слоя
    for k in range(layers):
        if k:                                                       # бруски-прокладки на слой ниже
            zt = z + t + vpiles.SITE_GAP
            for tt in ts:
                p = c + ax * tt
                v0 = len(gw.V)
                wc.bboard(gw, info, (p.x, p.y, zt + 0.02), cr, -ax, up, half + 0.01, 0.02, 0.02,
                          g.mixs(wc.GREY, wc.DARK, 0.2), c=0.004)
                parts.append(dict(kind="bat", slot=0, v0=v0, v1=len(gw.V)))
            z = zt + 0.04 + vpiles.SITE_GAP
        for i in range(nb):
            q = c + cr * ((i - (nb - 1) / 2) * pitch) + ax * rng.uniform(-0.03, 0.03)
            v0 = len(gw.V)
            wc.bboard(gw, info, (q.x, q.y, z + t / 2), ax, cr, up, L / 2 * rng.uniform(0.99, 1.0), w / 2, t / 2,
                      g.mixs(wc.FRESH, wc.LIGHT, rng.uniform(0.0, 0.45)), c=0.01)
            parts.append(dict(kind="board", slot=0, v0=v0, v1=len(gw.V)))
    P = [v for v in gw.V[parts[0]["v0"]:]]
    rect = (min(v.x for v in P), max(v.x for v in P), min(v.y for v in P), max(v.y for v in P))
    return rect, z + t, parts


def v_tesanitsa(rng, wood, props):
    # участок 9×9 (геймдизайнер 30.11, ночь): слева вдоль участка — козлы под бревно 6 м и по метру с концов; справа
    # спереди назад — штабель 20 брёвен по 6 м, проход, штабель тёса по 6 м (24 доски), проход, клеть для снасти
    # 2,8×2,6 м в правом заднем углу, дверью к проходу. Проходы между штабелями — вдоль брёвен и открыты к правому краю
    # участка: пара с бревном заходит гуськом, не поворачивая его; к козлам — спереди, вдоль бревна.
    ox, oy = 2.62, 2.75                                         # концы брёвен клети — в участке (строго)
    info = vsrub.srub(rng, wood, 2.8, 2.6, height=1.9, courses=9, pitch=36.0, eave=0.45, gable_over=0.35,
                      roof_kind="dran", openings=[("y-", 0.0, 0.8, 1, 7)], origin=(ox, oy, 0.0))
    ex = wc.new_info()
    gw = wc.goods(props, wood)                                   # вещи двора: у готовой постройки
    xk, y0, y1, R = -3.9, -3.0, 3.0, 0.17
    za = wc.trestles(wood, ex, rng, [(xk, y0 + 0.8), (xk, y1 - 0.8)], along=(0.0, 1.0), R=R)   # козлы — стройка двора
    wc.half_log(gw, ex, rng, (xk, y0), (xk, y1), R, za, up=True,   # половина бревна плоскостью раскола вверх — в теске;
                mids=(0.8, y1 - y0 - 0.8))                        # кольца над козлами: лежит на них
    up = Vector((0.0, 0.0, 1.0))
    head = Vector((xk + 0.02, -0.6, za + 0.06))                    # топор в плахе: лезвие в дереве, топорище вверх
    d = Vector((0.45, 0.25, 0.86)).normalized()
    hd = Vector((d.x, d.y, 0.0)).normalized()
    wc.bboard(props, wc.new_info(), head, hd, up, hd.cross(up), 0.09, 0.055, 0.016, wc.IRON, c=0.004)
    wc.blog(gw, ex, rng, head + d * 0.03, head + d * 0.6, 0.02, side=g.mixs(wc.LIGHT, wc.END, 0.3), segs=6,
            taper=0.0, lump=0.0, wobble=0.0)
    xs = 0.85                                                    # середина штабелей по x: слева проход к козлам
    rl, hl, pl = stock_logs(gw, ex, rng, (xs, -3.3))
    # середина штабеля тёса — по раскладке варианта 3 (доски тогда 0,27 м); с досками 0,22 проходы у него шире
    rt, ht, pt = stock_tes(gw, ex, rng, (xs, rl[3] + 0.85 + 0.68))
    wc.koloda(gw, props, ex, rng, -1.7, 2.6)
    wc.patch(props, rng, xk, 0.0, 0.55, 3.2, wc.CHIP)              # щепа ковром под тесаницей — в участке
    wc.chips(gw, ex, rng, xk + 0.05, 0.0, 0.4, 3.0, n=22)
    tot = wc.merge(wc.new_info(), info, ex)
    tot.update(ridge_m=info["ridge_m"], wall_top_m=info["wall_top_m"], geom=info["geom"], srubs=[info["geom"]],
               yard=[dict(kind="козлы с бревном", rect=(xk - 0.42, xk + 0.42, y0 - 1.0, y1 + 1.0), along="y", ends=1.0),
                     dict(kind="штабель брёвен", rect=rl, along="x"),
                     dict(kind="штабель тёса", rect=rt, along="x")],
               stacks=[dict(kind="штабель брёвен", parts=pl), dict(kind="штабель тёса", parts=pt)])
    # вход во двор (геймдизайнер 02.12): спереди слева, коридор между козлами и штабелем брёвен — от края участка
    # вглубь до заднего края штабеля; пара с бревном 6 м заходит по нему прямо
    xa, xb = xk + 0.42, rl[0]
    tot["yard_entry"] = dict(at=((xa + xb) / 2, -LOT[1] / 2), width=xb - xa, normal=(0.0, -1.0), depth_to=rl[3],
                             between=("козлами с бревном", "штабелем брёвен"))
    tot["facts"] = ("участок 9×9: клеть для снасти 2,8×2,6 м, тонкий лес — 9 венцов на 1,9 м, конёк %.1f м, дрань; "
                    "козлы под половиной бревна 6 м в теске, по метру с концов; штабель 20 брёвен по 6 м высотой %.1f м, "
                    "штабель тёса по 6 м — 24 доски, высотой %.1f м; проходы между ними по 0,8 м и шире"
                    % (info["ridge_m"], hl, ht))
    tot["figure"] = (-2.9, -3.9, -25.0)
    return tot


VARIANTS = [
    dict(title="Пятистенок с мастерской в сенях",
         src="из раскопок: пятистенок с мастерской в сенях, Новгород, 1220–1230-е годы (разведка 7 — 01, НС); 7,5×5,5 м "
             "уменьшен до 5,4×4,2 — доп., под участок 2×2; вывод разведки", build=v_pyatistenok),
    dict(title="Большая мастерская в один сруб",
         src="из раскопок, но ранний: дом токаря 50 м² со стружкой и бобышками, начало XI века (разведка 7 — 01, НС); "
             "около 7×7 м уменьшен до 5,6×5 — доп., под участок 2×2", build=v_masterskaya),
    dict(title="Тесаница у стройки",
         src="реконструкция: плотники работали на месте стройки, тёс кололи и тесали — из бревна две доски "
             "(разведка 7 — 01, НС, Спр §7); клеть для снасти 2,8×2,6 м и площадка — доп.", build=v_tesanitsa),
]


def sheet(page, out):
    """Лист владельцу «плотники 9×9»: выбранный вариант камерой игры с 28 и с 14 м, свет «день» — кадры страницы
    выбора (buildings.py) рядом. Запуск после buildings.py --only carpentry:
    blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/bld_carpentry.py"""
    name = "carpentry_v%d" % CHOSEN
    return g.compose_png([os.path.join(page, name + ".png"), os.path.join(page, name + "_close.png")], 2, out)


if __name__ == "__main__":
    HERE = os.path.dirname(os.path.abspath(__file__))
    print("SHEET", sheet(os.path.join(HERE, "..", "previews", "buildings"),
                         os.path.join(HERE, "..", "previews", "carpentry_9x9.png")))
