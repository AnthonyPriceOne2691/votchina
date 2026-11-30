"""Собиратели — три варианта по разведке 7 — 01 (§9 «Собиратели», сводка): участок 2×2 клетки, 6×6 м.

Признак с камеры у всех: берестяные короба и кузов у двери, низки сушёных грибов на жерди перед стеной.
- А — пятистенок с погребом в сенях (из раскопок; вывод разведки): сени спереди, за пятой стеной — изба с
  волоковым окном в боку, ещё одно — во фронтоне сеней к камере; выпуски пятой стены торчат посередине боковых стен; дверь сеней нараспашку,
  в сенях — верх сруба погреба и лаз из плах; низки грибов — на жерди по выпускам венцов под фронтоном;
- Б — изба с сушилом под свесом (реконструкция): фронтон с дверью к камере, свес над дверью 0,9 м, сразу за его
  краем — жердь на кольях с низками грибов (под свесом камера их не видит), волоковые окна у двери, ступень-колода;
- В — клеть с кадками (реконструкция): тонкий лес, сруб на лагах, дрань, шегла, кадки с гнётом, плетень.
Здесь же общее для построек этой волны (изба лечца и огород берут отсюда): тело вращения, бревно и доска со
счётом объёма, жердь с подвесом, волоковое окошко,
пятистенок, плетень. Дымник (dymnik) не зовём: топили по-чёрному, дым шёл в окна (слово владельца 30.11). Дерево — в wood (фактура),
предметы — в props (цвет вершин).
"""
import math

from mathutils import Vector

import vgeo as g
import vprops
import vsrub
from bld_woodcutters import _note, _start

NAME = "собиратели"
LOT = (6.0, 6.0)
CHOSEN = 3            # выбран владельцем 30.11; по умолчанию для стройки (bld_game.py)
TAU = g.TAU

LIGHT, DARK, END = g.hexs(g.PAL["wood_light"]), g.hexs(g.PAL["wood_dark"]), g.hexs(g.PAL["end_grain"])
INTER = g.hexs(g.PAL["interior"])
GREY = g.hexs("#8C8579")                      # выветренное дерево (как тын в vfence)
BARK, BARK_D = g.hexs("#CDB184"), g.hexs("#8A6A44")     # береста короба и тёмная кромка
MUSH, MUSH_L = g.hexs("#5A3F2C"), g.hexs("#7C5B3C")     # сушёные грибы
FILLS = dict(klyukva=g.hexs("#A3303A"), chernika=g.hexs("#3E3C62"), griby=g.hexs("#9B6B3F"),
             brusnika=g.hexs("#B8443A"), repa=g.hexs("#D6BE78"))
STONE = g.hexs("#8A877F")
HOOP = g.mixs(DARK, (0.25, 0.2, 0.15), 0.4)
ROD = g.hexs("#86705A")                       # лоза плетня


# ---------------------------------------------------------------- общие руки
def speckle(rng, c, spots=(), tone=0.0):
    """Рисунок в цвете вершин: пятна spots — [(цвет, доля)], и разный тон ±tone."""
    for col, p in spots:
        if rng.random() < p:
            c = col
            break
    if tone:
        f = 1.0 + tone * (2.0 * rng.random() - 1.0)
        c = tuple(min(1.0, ch * f) for ch in c)
    return c


def lathe(mb, x, y, prof, cols, segs=6, rng=None, jit=0.0, sx=1.0, sy=1.0, spots=(), tone=0.0):
    """Тело вращения вокруг вертикали (x, y): prof — [(z, r), …] снизу вверх, cols — цвет кольца; сетка закрыта
    (торцы — веером). jit — неровность радиуса по вершинам (камень, кочан), sx, sy — овал сечения;
    spots и tone — пятна и разный тон по вершинам (нужен rng)."""
    ph = rng.uniform(0.0, TAU) if rng else 0.0
    rings = []
    for (z, r), c in zip(prof, cols):
        ring = []
        for j in range(segs):
            th = TAU * j / segs + ph
            rr = r * (1.0 + (jit * (rng.random() - 0.5) if jit else 0.0))
            cv = speckle(rng, c, spots, tone) if rng else c
            ring.append(mb.v((x + rr * sx * math.cos(th), y + rr * sy * math.sin(th), z), cv))
        rings.append(ring)
    for A, B in zip(rings, rings[1:]):
        for j in range(segs):
            k = (j + 1) % segs
            mb.f(A[j], A[k], B[k], B[j])
    c0 = mb.v((x, y, prof[0][0]), cols[0])
    c1 = mb.v((x, y, prof[-1][0]), cols[-1])
    for j in range(segs):
        k = (j + 1) % segs
        mb.f(c0, rings[0][k], rings[0][j])
        mb.f(c1, rings[-1][j], rings[-1][k])


def logx(mb, info, rng, p0, p1, r, col, segs=8, profile=vsrub.PROFILE, mids=(), sag=0.0, col_end=None, taper=0.05):
    """Бревно, кол, жердь, лоза — в дерево со счётом. Оценка объёма — по многоугольнику сечения (segs граней):
    у тонких жердей граней мало, круг завысил бы оценку против сетки."""
    ce = col_end or END
    n0 = _start(mb)
    g.add_log(mb, p0, p1, r, rng, segs=segs, profile=profile, mids=mids, wobble=min(0.012, 0.3 * r), lump=0.025,
              taper=taper, sag=sag, col_side=col, col_end=ce, col_heart=g.mixs(col, ce, 0.5), col_ring=ce,
              cap_rings=0, dome=0.01)
    L = (Vector(p1) - Vector(p0)).length
    info["logs"] += 1
    info["log_m"] += L
    info["vol_est"] += 0.5 * segs * math.sin(TAU / segs) * r * r * L
    _note(mb, info, "log", n0, L=L, r=r)


def boardx(mb, info, center, ex, ey, ez, hx, hy, hz, col, c=0.01):
    n0 = _start(mb)
    g.add_board(mb, center, ex, ey, ez, hx, hy, hz, c, col, g.mixs(col, DARK, 0.4))
    info["boards"] += 1
    info["vol_est"] += 8 * hx * hy * hz
    _note(mb, info, "board", n0, area=4 * hx * hy, t=2 * hz)


def pole(wood, info, props, rng, a, b, z, item, step=0.26, posts=False, pegs=None, skip=(), over=0.12):
    """Жердь от a до b (x, y) низом на высоте z, подвес item(props, rng, x, y, z) через step м.
    posts — на двух кольях от земли (сушило); pegs — y стены: у концов колышки из стены; иначе жердь лежит
    на выпусках брёвен (z — их верх). skip — промежутки по главной оси без подвеса (дверь)."""
    info["_role"] = "poles"
    (ax_, ay_), (bx, by) = a, b
    L = math.hypot(bx - ax_, by - ay_)
    ux, uy = (bx - ax_) / L, (by - ay_) / L
    rp = 0.035
    col = g.mixs(GREY, LIGHT, rng.uniform(0.2, 0.5))
    zc = z + rp - 0.006
    logx(wood, info, rng, (ax_ - ux * over, ay_ - uy * over, zc), (bx + ux * over, by + uy * over, zc), rp, col,
         segs=6, sag=0.01)
    for (px, py) in (a, b):
        if posts:
            logx(wood, info, rng, (px, py, -0.30), (px, py, z + 0.01), 0.05, g.mixs(GREY, DARK, 0.3), segs=6)
        elif pegs is not None:
            logx(wood, info, rng, (px, pegs + 0.06, z - 0.02), (px, py - (pegs - py) * 0.4, z - 0.02), 0.022, col,
                 segs=6)
    n = max(1, int(L / step))
    for i in range(n):
        t = (i + 0.5) / n
        x, y = ax_ + (bx - ax_) * t, ay_ + (by - ay_) * t
        u = x if abs(ux) > 0.5 else y
        if any(lo < u < hi for lo, hi in skip):
            continue
        item(props, rng, x, y, z - 0.012)          # связка висит на жерди, а не в ней


def dymnik(board, G, xs, sd=-1):
    """Дымник избы (как izba.py): дощатый короб на скате sd у конька, в нём тёмная щель. Конёк — вдоль X."""
    p = math.radians(G["pitch"])
    tp, cp = math.tan(p), math.cos(p)
    dcs, hb, th = 0.66, 0.22, 0.035
    zl = lambda d: G["z_ridge_u"] - d * tp
    z_bot, z_top = zl(dcs + hb) - 0.05, zl(dcs - hb) + 0.064 / cp + 0.55
    zc, hz = (z_bot + z_top) / 2, (z_top - z_bot) / 2
    yc = sd * dcs
    col = g.mixs(DARK, LIGHT, 0.25)
    cs = g.mixs(col, DARK, 0.4)
    for s_ in (-1, 1):
        board((xs, yc + s_ * (hb - th), zc), (-s_, 0, 0), (0, 0, 1), (0, s_, 0), hb, hz, th, 0.01, col, cs)
        board((xs + s_ * (hb - th), yc, zc), (0, s_, 0), (0, 0, 1), (s_, 0, 0), hb - 2 * th, hz, th, 0.01, col, cs)
    board((xs, yc, z_top - 0.10), (1, 0, 0), (0, 1, 0), (0, 0, 1), hb - 2 * th + 0.005, hb - 2 * th + 0.005, 0.01,
          0.004, INTER, INTER)


def window(board, G, wall, c, k, w=0.7, mb=None):
    """Волоковое окно в проёме «open» венца k (в одно бревно): тёмная доска в щели и сдвинутая заслонка."""
    s = G["s"]
    if wall == "x-":
        n, base = Vector((-1.0, 0.0, 0.0)), Vector((-G["ax"], c, G["z0"] + (k - 0.5) * s))
    else:
        sy = -1.0 if wall == "y-" else 1.0
        n, base = Vector((0.0, sy, 0.0)), Vector((c, sy * G["ay"], G["z0"] + k * s))
    ex = Vector((0.0, 0.0, 1.0)).cross(n)
    r = G["r"]
    # щель неглубокая: тёмная доска в 8 см за лицом стены, заслонка — вровень с ним. Глубже (как в izba.py, 27 см)
    # камера игры под 42–48° видит в щели только верх нижнего бревна — проверено лучами от камеры.
    board(base + n * (r - 0.11), ex, (0, 0, 1), n, w / 2 - 0.02, s * 0.44, 0.03, 0.01, INTER, INTER)
    if mb is not None and getattr(mb, "rec", None):
        mb.rec[-1].update(kind="hole", hole=True)          # тёмный проём: не материал, середина — источник дыма
    col = g.mixs(DARK, LIGHT, 0.3)
    board(base + n * (r - 0.035) + ex * (w * 0.30), ex, (0, 0, 1), n, w * 0.33, s * 0.44, 0.035, 0.012, col,
          g.mixs(DARK, LIGHT, 0.1))


def pyatistenok(rng, wood, W, D, x5, **kw):
    """Пятистенок (разведка 7 — 01): сруб W×D (конёк вдоль X) и пятая стена поперёк конька на x5 — её выпуски
    торчат посередине длинных стен. Возвращает info, geom и руки _kit (бревно, доска) для пристроек."""
    info = vsrub.srub(rng, wood, W, D, **kw)
    G = info["geom"]
    log, board, light, dark, end = vsrub._kit(rng, wood, info, kw.get("origin", (0.0, 0.0, 0.0)))
    pr = kw.get("protrude", 0.30)
    tp = math.tan(math.radians(G["pitch"]))
    for j in range(kw.get("courses", 8)):
        zc = G["z0"] + (j - 0.5) * G["s"]
        e = min(G["ay"] + G["r"] + pr + rng.uniform(-0.06, 0.08),          # верхние выпуски — под скат, как фронтон
                G["y_out"] - (zc + 0.86 * G["r"] - G["z_eave"]) / tp + 0.04)
        rr = G["r"] * rng.uniform(0.96, 1.04)
        if j == 0:
            log((x5, -e, zc), (x5, e, zc), rr, rng.uniform(0.0, 0.38), 8, profile=((0.0, 0.90), (0.05, 1.0)), sag=0.0)
        else:
            log((x5, -e, zc), (x5, e, zc), rr, rng.uniform(0.0, 0.38), 12, mids=[e - G["ay"], e + G["ay"], e])
    return info, G, log, board


def pleten(wood, info, rng, pts, h=1.0, sp=0.65, rr=0.028, rp=0.045, dz=0.088):
    """Плетень по ломаной pts: колья через ~sp м, между ними лоза змейкой — каждый ряд проходит кол то спереди,
    то сзади, соседние ряды — наоборот. Высоты плетня в источниках нет — 1 м (доп.)."""
    info["_role"] = "fence"
    first = True
    for (ax_, ay_), (bx, by) in zip(pts, pts[1:]):
        L = math.hypot(bx - ax_, by - ay_)
        n = max(1, round(L / sp))
        nx, ny = -(by - ay_) / L, (bx - ax_) / L
        P = [(ax_ + (bx - ax_) * i / n, ay_ + (by - ay_) * i / n) for i in range(n + 1)]
        for i, (x, y) in enumerate(P):
            if i == 0 and not first:
                continue
            logx(wood, info, rng, (x, y, -0.25), (x, y, h + 0.10 + rng.uniform(-0.05, 0.06)), rp * rng.uniform(0.9, 1.1),
                 g.mixs(GREY, DARK, rng.uniform(0.1, 0.4)), segs=6)
        first = False
        k, z = 0, 0.10
        while z < h:
            zj = [z + rng.uniform(-0.012, 0.012) for _ in P]
            col = g.mixs(ROD, GREY, rng.uniform(0.0, 0.5))
            for i in range(n):
                o = (rp + rr) * (1 if (i + k) % 2 == 0 else -1)
                p0 = (P[i][0] + nx * o, P[i][1] + ny * o, zj[i])
                p1 = (P[i + 1][0] - nx * o, P[i + 1][1] - ny * o, zj[i + 1])
                logx(wood, info, rng, p0, p1, rr, col, segs=6, profile=((0.0, 1.0),), col_end=col, taper=0.0)
            z += dz
            k += 1


# ---------------------------------------------------------------- предметы собирателей
def nizka(props, rng, x, y, z_top, n=6):
    """Низка сушёных грибов: бусины на нитке, верх — под жердью."""
    col = g.mixs(MUSH, MUSH_L, rng.uniform(0.3, 1.0))
    neck = g.mixs(col, BARK, 0.35)
    prof, cols = [(z_top + 0.012, 0.009)], [neck]
    z = z_top - 0.03
    for i in range(n):
        prof += [(z, 0.010), (z - 0.032, 0.040 * rng.uniform(0.85, 1.15))]
        cols += [neck, g.mixs(col, MUSH, rng.uniform(0.0, 0.5))]
        z -= 0.066
    prof.append((z + 0.02, 0.008))
    cols.append(neck)
    prof.reverse()
    cols.reverse()
    lathe(props, x + rng.uniform(-0.01, 0.01), y, prof, cols, segs=5, rng=rng, spots=[(g.hexs("#B8936A"), 0.25), (MUSH, 0.15)], tone=0.12)


def heap(props, rng, x, y, z, r, fill):
    """Сбор горкой в коробе (цвет вершин с пятнами): ягоды — тёмные и светлые, грибы — шляпки и ножки."""
    c = FILLS[fill]
    sp = [(g.mixs(c, (0.08, 0.05, 0.08), 0.45), 0.3), (g.mixs(c, (1, 1, 1), 0.25), 0.15)]
    if fill == "griby":
        sp = [(g.hexs("#D9C29A"), 0.25), (g.hexs("#5E3C24"), 0.25)]
    lathe(props, x, y, [(z - 0.04, r * 0.92), (z + 0.012, r * 0.92), (z + 0.04, r * 0.62), (z + 0.055, r * 0.2)],
          [c] * 4, segs=10, rng=rng, jit=0.12, spots=sp, tone=0.15)


def korob(wood, info, props, rng, x, y, r=0.2, h=0.32, fill=None, lid=False, z=0.0):
    """Берестяной короб (дерево — с фактурой): стоит, сверху ягоды или грибы горкой; с крышкой — тёмная кромка."""
    body = g.mixs(BARK, BARK_D, rng.uniform(0.0, 0.3))
    rim = g.mixs(BARK_D, body, 0.3)
    logx(wood, info, rng, (x, y, z - 0.01), (x, y, z + h), r, body, segs=12, profile=((0.0, 0.94), (0.025, 1.0)),
         col_end=rim, taper=-0.06)
    if lid:
        logx(wood, info, rng, (x, y, z + h - 0.035), (x, y, z + h + 0.045), r * 1.08, rim, segs=12,
             profile=((0.0, 0.95), (0.015, 1.0)), col_end=g.mixs(rim, body, 0.5), taper=0.0)
    elif fill:
        heap(props, rng, x, y, z + h, r * 1.02, fill)


def kuzov(wood, info, props, rng, x, y, fill="griby", h=0.5, r=0.15):
    """Заплечный кузов: высокий, книзу уже; сверху — сбор."""
    body = g.mixs(BARK, BARK_D, rng.uniform(0.1, 0.35))
    logx(wood, info, rng, (x, y, -0.01), (x, y, h), r, body, segs=12, profile=((0.0, 0.95), (0.02, 1.0)),
         col_end=g.mixs(body, BARK_D, 0.6), taper=-0.30)
    heap(props, rng, x, y, h, r * 1.12, fill)


def korobs(wood, info, props, rng, x, y, items):
    """Кучка у двери: items — (dx, dy, вид, сбор): вид "k" — короб, "kl" — с крышкой, "kz" — кузов."""
    for dx, dy, kind, fill in items:
        if kind == "kz":
            kuzov(wood, info, props, rng, x + dx, y + dy, fill)
        else:
            korob(wood, info, props, rng, x + dx, y + dy, r=rng.uniform(0.17, 0.22), h=rng.uniform(0.26, 0.34),
                  fill=None if kind == "kl" else fill, lid=kind == "kl")


def kadka(wood, info, props, rng, x, y, r=0.30, h=0.62):
    """Кадка с соленьями: кадь из vprops (клёпки, обручи), сверху вместо зерна — грибы в рассоле пятнами,
    кружок-крышка и камень-гнёт. Объём кади (она в wood) — в оценку."""
    n0 = len(props.V)
    vprops.kad(props, rng, (x, y, 0.0), r=r, h=h)
    info["vol_est"] += math.pi * r * r * (h + 0.02) + 2 * math.pi * (r + 0.012) ** 2 * 0.05
    for i in range(n0, len(props.V)):
        props.C[i] = g.lin(speckle(rng, MUSH_L, [(MUSH, 0.4), (g.hexs("#B08A5A"), 0.2)], 0.12))
    logx(wood, info, rng, (x, y, h - 0.03), (x, y, h + 0.075), r * 0.62, g.mixs(LIGHT, DARK, 0.65), segs=12,
         profile=((0.0, 0.9), (0.02, 1.0)), taper=0.0)
    st = g.mixs(STONE, DARK, rng.uniform(0.0, 0.3))
    lathe(props, x + rng.uniform(-0.05, 0.05), y + rng.uniform(-0.05, 0.05),
          [(h + 0.06, 0.07), (h + 0.11, 0.12), (h + 0.17, 0.10), (h + 0.20, 0.04)], [st] * 4, segs=7, rng=rng,
          jit=0.18, spots=[(g.mixs(st, (1, 1, 1), 0.2), 0.25)], tone=0.1)


def pogreb(log, board, rng, cx, cy, a=0.6, rr=0.11):
    """Верх сруба погреба над землёй сеней: два венца и лаз из плах поверх (сам сруб — в земле)."""
    z1 = 0.02 + 1.7 * rr
    for s_ in (-1, 1):
        log((cx - a - 0.12, cy + s_ * a, 0.02), (cx + a + 0.12, cy + s_ * a, 0.02), rr, rng.uniform(0.1, 0.4), 10, sag=0.0)
        log((cx + s_ * a, cy - a - 0.12, z1), (cx + s_ * a, cy + a + 0.12, z1), rr, rng.uniform(0.1, 0.4), 10, sag=0.0)
    for i in range(4):
        col = g.mixs(LIGHT, DARK, rng.uniform(0.2, 0.5))
        board((cx, cy - a + 2 * a * (i + 0.5) / 4, z1 + rr + 0.015), (1, 0, 0), (0, 1, 0), (0, 0, 1), a + 0.08,
              a / 4 * 0.95, 0.025, 0.008, col, g.mixs(col, DARK, 0.4))


# ---------------------------------------------------------------- варианты
def v_pyatistenok(rng, wood, props):
    W, D, x5, dy = 5.8, 4.8, -0.5, 0.5        # строим конёк вдоль X, потом поворот: x− (сени) — к камере
    info, G, log, board = pyatistenok(rng, wood, W, D, x5, height=2.4, courses=8, pitch=40.0, eave=0.5,
                                      gable_over=(0.6, 0.4), protrude_x=(0.30, 0.15), ridge_over=(0.12, 0.30),
                                      openings=[("x-", 0.0, 1.0, 1, 5, "open"), ("y+", 1.3, 0.45, 5, 5, "open"),
                                                ("x-", 0.8, 0.45, 8, 8, "open")])
    window(board, G, "y+", 1.3, 5, w=0.45)     # волоковое окно избы — в боку (под свесом камера его не видит)
    window(board, G, "x-", 0.8, 8, w=0.45)     # и во фронтоне сеней к камере: дым шёл в окна
    pogreb(log, board, rng, -1.6, 0.45)
    vsrub.rotate_from(wood, 0, 90.0)
    vsrub.move_from(wood, 0, 0.0, dy)
    face = dy - (G["ax"] + G["r"])
    vsrub.vymostka(rng, wood, info, -1.0, 1.0, face - 1.25, face - 0.05, along="x")   # рабочий двор у двери
    zk = G["z0"] + 5 * G["s"] + G["r"] - 0.012                       # верх выпусков венца 5 у фронтона
    pole(wood, info, props, rng, (-G["ay"] - 0.1, face - 0.13), (G["ay"] + 0.1, face - 0.13), zk, nizka, step=0.24,
         skip=[(-0.72, 0.72)])
    korobs(wood, info, props, rng, -1.45, face - 0.45, [(0.0, 0.0, "kz", "griby"), (0.42, -0.12, "k", "klyukva"),
                                             (-0.4, -0.2, "k", "chernika")])
    korobs(wood, info, props, rng, 1.3, face - 0.42, [(0.0, 0.0, "k", "griby"), (0.43, 0.05, "kl", None),
                                           (0.2, -0.42, "k", "brusnika")])
    info["facts"] = ("пятистенок %.1f×%.1f м: сени %.1f м и изба за пятой стеной, конёк %.1f м, тёс; волоковое окно во фронтоне, в сенях погреб "
                     "1,2×1,2 м" % (D, W, x5 + W / 2, info["ridge_m"]))
    info["figure"] = (2.05, face - 1.25, -25.0)
    return info


def v_izba_s_sushilom(rng, wood, props):
    W = D = 5.0
    dy = 0.3                                   # конёк вдоль X, потом поворот: фронтон с дверью и свесом — к камере
    info = vsrub.srub(rng, wood, W, D, height=2.6, courses=9, pitch=38.0, eave=0.5, gable_over=(0.9, 0.4),
                      protrude_x=(0.30, 0.20), ridge_over=(0.10, 0.30),
                      openings=[("x-", 0.0, 1.0, 2, 6), ("x-", -1.45, 0.45, 6, 6, "open"),
                                ("x-", 1.45, 0.45, 6, 6, "open")])
    G = info["geom"]
    log, board, light, dark, end = vsrub._kit(rng, wood, info, (0.0, 0.0, 0.0))
    for c in (-1.45, 1.45):                    # волоковые окна по сторонам двери, под потолком
        window(board, G, "x-", c, 6, w=0.45)
    vsrub.rotate_from(wood, 0, 90.0)
    vsrub.move_from(wood, 0, 0.0, dy)
    face = dy - (G["ax"] + G["r"])
    z_sill = G["z0"] + 0.5 * G["s"] + G["r"] - 0.01                # порог — верх венца 1 фронтонной стены
    logx(wood, info, rng, (-0.62, face - 0.15, z_sill - 0.33), (0.62, face - 0.15, z_sill - 0.33), 0.13,
         g.mixs(LIGHT, DARK, rng.uniform(0.2, 0.5)), segs=10)       # ступень-колода
    y_e = face - 0.9                                                 # край свеса над дверью
    pole(wood, info, props, rng, (-2.1, y_e - 0.2), (2.1, y_e - 0.2), 1.62, nizka, posts=True,
         skip=[(-0.62, 0.62)])
    korobs(wood, info, props, rng, -1.35, face - 0.5, [(0.0, 0.0, "k", "chernika"), (0.4, 0.1, "k", "klyukva"),
                                                        (-0.38, 0.12, "kl", None)])
    korobs(wood, info, props, rng, 1.3, face - 0.5, [(0.0, 0.0, "kz", "griby"), (0.42, -0.05, "k", "griby")])
    info["facts"] = ("изба %.0f×%.0f м, 9 венцов на 2,6 м, свес над дверью 0,9 м, сушило с низками грибов у края "
                     "свеса, конёк %.1f м, тёс; волоковые окна у двери" % (W, D, info["ridge_m"]))
    info["figure"] = (1.0, y_e - 0.65, -25.0)
    return info


def v_klet_s_kadkami(rng, wood, props):
    W, D, oy = 4.0, 3.0, 0.55
    info = vsrub.srub(rng, wood, W, D, height=2.0, courses=9, pitch=38.0, eave=0.4, gable_over=0.35, lift=0.14,
                      stulya_r=0.14, stulya_span=2.0, roof_kind="dran", segs=10, openings=[("y-", 0.0, 0.85, 1, 7)],
                      origin=(0.0, oy, 0.0))                     # дверь на венцах 1–7: просвет не меньше 1,40 м
    G = info["geom"]
    face = oy - (G["ay"] + G["r"])
    vsrub.shegla(rng, wood, info, G, "y-", 0.0, G["z0"] + G["r"] - 0.01, origin=(0.0, oy, 0.0), reach=0.95)
    pleten(wood, info, rng, [(-2.85, -2.55), (-2.85, 2.85), (2.85, 2.85), (2.85, -2.55)], h=1.0)
    gw = getattr(props, "wood", None) or wood                    # кадки и короба — вещи двора
    for x, y in ((-1.2, face - 0.62), (-2.1, face - 1.1), (-0.85, face - 1.3)):    # не у концов брёвен угла
        kadka(gw, info, props, rng, x, y, r=rng.uniform(0.27, 0.32), h=rng.uniform(0.56, 0.66))
    korobs(gw, info, props, rng, 1.05, face - 0.45, [(0.0, 0.0, "k", "griby"), (0.42, 0.05, "kz", "chernika"),
                                            (0.15, -0.42, "k", "klyukva")])
    pole(wood, info, props, rng, (0.75, -2.75), (2.5, -2.75), 1.45, nizka, posts=True)
    info["facts"] = ("клеть %.0f×%.0f м на лагах, тонкий лес — 9 венцов на 2 м, конёк %.1f м, дрань; три кадки, "
                     "плетень 1 м" % (W, D, info["ridge_m"]))
    info.update(geom=G, srubs=[G])
    info["figure"] = (-0.35, -3.0, -25.0)
    return info


VARIANTS = [
    dict(title="Пятистенок с погребом в сенях",
         src="из раскопок: погреба-срубы в сенях X–XI вв. [АР], погреб XII в. [НС] (разведка 7 — 01, §9); вывод "
             "разведки. Размер 5×8 м — доп., ужат под участок до 4,8×5,8 м (доп., под участок)",
         build=v_pyatistenok),
    dict(title="Изба с сушилом под свесом",
         src="реконструкция: сушка грибов и ягод [Спр §5] (разведка 7 — 01, §9); изба 5×5 м и широкий свес — доп.; "
             "жердь с низками — у края свеса, чтобы её видела камера (доп.)",
         build=v_izba_s_sushilom),
    dict(title="Клеть с кадками",
         src="реконструкция: соление и квашение [Спр §5], службы на лагах [Ф10]; плетень — редко и рано [НС] "
             "(разведка 7 — 01, §9); клеть 3×4 м и высота плетня — доп.",
         build=v_klet_s_kadkami),
]
