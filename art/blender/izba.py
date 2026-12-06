"""Изба из брёвен, собранная кодом: 2×2 клетки по 3 м (около 6×6 м), двускатная кровля из тёса,
крыльцо, причелины, дымник. Узлы GLB разложены по стадиям стройки, рядом — json стадий: как в
«Войне и мире», дом растёт снизу вверх по мере того, как подвозят материал.

Запуск из корня проекта, одной командой:
  blender -b --python-exit-code 1 -P art/blender/izba.py -- --seeds 1,2,3 --out art/out --previews art/previews --closeup izba_closeup.png
Пишет: <out>/bld_izba_s<зерно>.glb, .json (числа, хэши) и _stages.json (стадии стройки);
<previews>/<--preview> (три избы), <--closeup> (первая крупно), <--stages> (лист стройки первой избы).
Параметры (одни параметры и одно зерно дают одну и ту же избу):
  --courses 8      число венцов (брёвен в высоту у стены под стрехой)
  --height 2.4     высота стены до верха верхнего венца, м
  --pitch 40       уклон кровли, градусы
  --nboards 8      досок тёса на скат
  (по умолчанию — изба, выбранная владельцем 29.11: ниже и круче, тёс тёмный)
  --door-w 1.0 --window-w 0.7   ширина двери и волокового окошка, м
  --door-courses 5 сколько венцов (над порогом-венцом) прорезано под дверь
  --door-x -0.9 --window-x 1.2 --window-course N   где дверь и волоковое окошко на передней стене; венец окошка
                   по умолчанию — предпоследний (courses − 2): щель в бревно под потолком, дым копится вверху
  --window2 on|off --window2-x 1.3 --window2-w 0.5   второе волоковое окно — в стене под стрехой на левом боку
                   (−X, его камера видит лучше), в 1,3 м от передней стены, тоже под потолком
  --roof dark|silver   цвет тёса (по умолчанию тёмное дерево из палитры)
  --porch on|off       крыльцо у двери: площадка из плах на срубце из колод, две ступени-колоды
  --porch-depth 1.1    глубина площадки крыльца, м
  --porch-roof off|on|auto   навес над крыльцом на двух столбах; по умолчанию off — с камеры игры он
                       закрывает дверь; auto — по зерну, примерно у трети изб
  --barge on|off       причелины: доски по краю фронтона под свесом кровли, снизу лёгкая волна
  --smoke on|off       дымник на скате у конька — по умолчанию нет: избы топили по-чёрному, дым выходил через
                       волоковые окна и дверь (слово владельца 30.11; «дымница» в летописи — только с 1560 г.)
  --no-render      без превью (для замера времени)
  --closeup izba_closeup.png       ещё снимок первой избы крупно и ниже камеры игры
  --stages izba_build_stages.png   лента стройки по кускам, 16 кадров ("" — без неё)
  --build-closeup izba_build_closeup.png   «стройка крупно»: бревно опускается на место ("" — без неё)
  --slegi 2        слег (прогонов под тёсом) на скат
  --grain medium   фактура дерева: weak|medium|strong или 0..1; 0 — без фактуры и развёртки (ровно изба шага 1)
  --tex-size 1024  сторона общего листа фактуры (art/blender/woodtex.py); лист — в <out>/tex/, GLB ссылается на него
  --grain-previews превью трёх сил: grain_closeup_3.png, grain_game_3.png и сам лист wood_sheet.png
Узлы GLB: корень bld_izba_s<зерно>, под ним сетки bld_izba_s<зерно>_stNN_<часть>, NN — номер стадии:
  st00_mark (разметка), st01_base (окладной венец), st02_course1 … (по венцу), дальше gable (фронтон),
  roof_left, roof_right (тёс по скатам), ridge (охлупень), door, window, porch, barge, smoke.
  Разметка (колышки) стоит до кровли, в готовой избе её прячут; под стройкой — голая площадка (plot в json).
Оси: перед избы (фронтон с дверью) смотрит в −Y Blender, после экспорта в glTF это +Z (правило проекта: перед модели +Z).
Начало координат — в центре основания, низ брёвен чуть заглублён (−2 см).
"""
import argparse
import copy
import json
import math
import os
import random
import sys
import time

sys.dont_write_bytecode = True       # не писать __pycache__ в art/blender
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import vgeo as g  # noqa: E402
import vpiles  # noqa: E402
import vbase  # noqa: E402
import vroof  # noqa: E402
import woodtex as wt  # noqa: E402
import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Vector  # noqa: E402

MIDS_PROFILE = ((0.0, 0.84), (0.07, 1.0))
TITLES = {"mark": "разметка: колышки по углам", "slegi": "слеги: прогоны под тёсом", "base": "основание: окладной венец", "gable": "фронтон",
          "roof_left": "тёс, левый скат", "roof_right": "тёс, правый скат", "ridge": "конёк: охлупень",
          "door": "дверь", "window": "волоковое окошко", "porch": "крыльцо", "barge": "причелины",
          "smoke": "дымник", "stones": "цоколь: камни под углы и середины стен"}
# кадры ленты стройки: подпись и до какой стадии видно

class Stage:
    """Стадия стройки: своя сетка и счёт материала по самой модели."""

    def __init__(self, key, title, solo=False, salt=0):
        self.key, self.title, self.solo = key, title, solo
        self.mb = g.MB(salt)              # salt — сдвиги узора на листе фактуры, у каждой стадии свои
        self.logs, self.log_m, self.boards, self.board_m2, self.stakes = 0, 0.0, 0, 0.0, 0


def course_key(c):
    return "base" if c == 0 else "course%d" % c


def build_izba(A, seed, mat, name):
    t0 = time.perf_counter()
    rng = random.Random(seed * 1000003 + 12345)   # брёвна, дверь, окошко, кровля — тот же поток, что в волне 1
    rng2 = random.Random(seed * 7919 + 424242)    # детали волны 2 — свой поток, прежняя изба не сдвигается
    rng3 = random.Random(seed * 104729 + 31337)   # слеги — свой поток
    n = A.courses
    s = A.height / n                      # шаг венцов
    r = 0.5 * s * A.overlap               # радиус бревна (брёвна чуть перекрываются, щелей нет)
    W = A.cells * A.cell                  # внешний размер стены
    a = W / 2 - r                         # ось бревна стены
    z0 = r - 0.02
    p = math.radians(A.pitch)
    tp, cp, sp = math.tan(p), math.cos(p), math.sin(p)
    oe, og = A.eave, A.gable_over
    y_out = a + r + oe                    # вынос стрехи от оси
    z_top = z0 + (n - 1) * s + r
    z_eave = z_top + 0.03 - (r + oe) * tp
    z_ridge_u = z_eave + y_out * tp       # низ тёса на коньке
    Lx = 2 * (a + r + og)

    light, dark, end = g.hexs(g.PAL["wood_light"]), g.hexs(g.PAL["wood_dark"]), g.hexs(g.PAL["end_grain"])
    inter = g.hexs(g.PAL["interior"])
    if A.roof == "silver":
        roof_a, roof_b = g.hexs("#8C8579"), g.hexs("#A9A194")   # выветренный серый тёс (вариант для владельца)
    else:
        roof_a, roof_b = g.mixs(dark, light, 0.08), g.mixs(dark, light, 0.28)

    keys = ["mark", "base"] + ["course%d" % c for c in range(1, n)]
    keys += ["gable"] + (["slegi"] if A.slegi > 0 else []) + ["roof_left", "roof_right", "ridge", "door", "window"]
    keys += [k for k in ("porch", "barge", "smoke") if getattr(A, k) == "on"]
    keys += ["stones"]                    # в конце списка: соли сеток остальных стадий прежние, вид не меняется
    S = {k: Stage(k, TITLES.get(k, "венец %s" % k[6:]), solo=(k == "mark"), salt=seed * 1009 + i)
         for i, k in enumerate(keys)}

    pieces = []                           # куски стройки в порядке создания; порядок стройки — ниже

    def newp(key, kind):
        pieces.append(dict(key=key, kind=kind, logs=0, log_m=0.0, boards=0, board_m2=0.0))
        S[key].mb.cur = len(pieces) - 1
        return pieces[-1]

    def put(key, p0, p1, rr, segs, mids, tint, **kw):
        pc = newp(key, "бревно")
        col = g.mixs(light, dark, tint)
        g.add_log(S[key].mb, p0, p1, rr, rng, segs=segs, profile=kw.pop("profile", MIDS_PROFILE), mids=mids,
                  wobble=A.wobble, lump=0.025, taper=0.05, sag=kw.pop("sag", 0.008),
                  col_side=col, col_end=end, col_heart=g.mixs(dark, end, 0.45),
                  col_ring=g.mixs(dark, end, 0.35), cap_rings=A.cap_rings, dome=0.012, **kw)
        S[key].logs += 1
        S[key].log_m += (Vector(p1) - Vector(p0)).length
        pc["logs"] += 1
        pc["log_m"] += (Vector(p1) - Vector(p0)).length

    def put_seg(key, ax, c1, z, lo, hi, rr, segs, tint, **kw):
        """Бревно вдоль оси ax ('x' или 'y') на линии c1, от lo до hi; кольца вершин — у пересечений с поперечными."""
        ms = [m for m in (a, -a) if lo + 0.15 < m < hi - 0.15]
        P = (lambda t: (t, c1, z)) if ax == "x" else (lambda t: (c1, t, z))
        if rng.random() < 0.5:
            put(key, P(hi), P(lo), rr, segs, [hi - m for m in ms] + [(hi - lo) / 2], tint, **kw)
        else:
            put(key, P(lo), P(hi), rr, segs, [m - lo for m in ms] + [(hi - lo) / 2], tint, **kw)

    def board(key, center, ex, ey, ez, hx, hy, hz, c, ct, cs, mat=True, nw=1, piece="new", kind=None):
        """piece="new" — новый кусок стройки; "same" — та же деталь, что предыдущая доска (проём окошка, нутро)."""
        pc = newp(key, kind or ("колышек" if key == "mark" else "доска")) if piece == "new" else pieces[S[key].mb.cur]
        g.add_board(S[key].mb, center, ex, ey, ez, hx, hy, hz, c, ct, cs, nw=nw)
        if mat:
            S[key].boards += 1
            S[key].board_m2 += 4 * hx * hy
            pc["boards"] += 1
            pc["board_m2"] += 4 * hx * hy

    def nlog(key, p0, p1, rr, tint, segs=8):
        """Бревно деталей волны 2: свой поток rng2, без колец посередине (дёшево)."""
        pc = newp(key, "бревно")
        col = g.mixs(light, dark, tint)
        g.add_log(S[key].mb, p0, p1, rr, rng2, segs=segs, profile=MIDS_PROFILE, mids=(),
                  wobble=A.wobble, lump=0.025, taper=0.05, sag=0.0,
                  col_side=col, col_end=end, col_heart=g.mixs(dark, end, 0.45),
                  col_ring=g.mixs(dark, end, 0.35), cap_rings=0, dome=0.012)
        S[key].logs += 1
        S[key].log_m += (Vector(p1) - Vector(p0)).length
        pc["logs"] += 1
        pc["log_m"] += (Vector(p1) - Vector(p0)).length

    def cut(x0, x1, gaps):
        segs, cur = [], x0
        for lo, hi in sorted(gaps):
            if lo > cur:
                segs.append((cur, lo))
            cur = max(cur, hi)
        if x1 > cur:
            segs.append((cur, x1))
        return [sg for sg in segs if sg[1] - sg[0] > 0.30]

    # Строим с кровлей вдоль X, потом всю избу поворачиваем на 90°: перед (дверь) = фронтон, смотрит в −Y.
    # Стены вдоль X (y=±a) — под стрехой, венцы на уровне z0+k*s. Стены вдоль Y (x=±a) — фронтонные,
    # на полвенца ниже, выше стрех их брёвна укорачиваются до кровли. Дверь — в фронтоне x=-a.
    # Венец c = бревно фронтонной стены j=c и бревно стены под стрехой k=c (оно на полвенца выше);
    # венец 0 — окладной (нижние брёвна наполовину в земле). Брёвна фронтонных стен с j >= n — фронтон.
    yd, yw = -A.door_x, -A.window_x          # после поворота x' = -y
    door_gap = (yd - (A.door_w + 0.10) / 2, yd + (A.door_w + 0.10) / 2)
    win_gap = (yw - A.window_w / 2, yw + A.window_w / 2)
    wc = A.window_course if A.window_course is not None else n - 2   # окошко — щель в бревно под потолком
    wc2 = n - 2                                                       # второе окно — под потолком в стене под стрехой
    xw2 = -a + A.window2_x                                            # от передней стены (x = −a до поворота)
    win2_gap = (xw2 - A.window2_w / 2, xw2 + A.window2_w / 2)
    for k in range(n):
        for sy in (-1, +1):
            e0 = a + r + A.protrude + rng.uniform(-0.06, 0.10)
            e1 = a + r + A.protrude + rng.uniform(-0.06, 0.10)
            rr_k, tint_k = r * rng.uniform(0.96, 1.04), rng.uniform(0.0, 0.38)
            if A.window2 == "on" and sy == +1 and k == wc2:       # до поворота y = +a — после него левый бок (−X)
                for xa, xb in cut(-e0, e1, [win2_gap]):
                    put_seg(course_key(k), "x", sy * a, z0 + k * s, xa, xb, rr_k, A.segs, tint_k)
            else:
                put_seg(course_key(k), "x", sy * a, z0 + k * s, -e0, e1, rr_k, A.segs, tint_k)
    ymax = lambda zc: y_out - (zc + 0.86 * r - z_eave) / tp + 0.04
    ylim = lambda z: y_out - (z - z_eave) / tp + 0.04          # плоскость ската над фронтоном

    def slope_cut(mb, n0):
        """Концы брёвен фронтона стёсаны по скату: точки за плоскостью ската ложатся на неё."""
        for v in mb.V[n0:]:
            lim = ylim(v.z)
            if abs(v.y) > lim:
                v.y = math.copysign(max(lim, 0.0), v.y)

    gable_logs = 0
    for sx in (-1, +1):
        j = 0
        while True:
            zc = z0 + (j - 0.5) * s
            half = min(a + r + A.protrude, ymax(zc))
            if half < 0.40:
                break
            gable = j > n
            gable_logs += gable
            key = course_key(j) if j < n else "gable"
            jit = (half >= a + r + A.protrude - 0.01)
            if not jit and A.gable_cut == "slope":   # бревно упирается в скат: длиннее, потом срез по скату
                half = min(a + r + A.protrude, ymax(zc - 1.8 * r))
            e0 = half + (rng.uniform(-0.06, 0.10) if jit else 0.0)
            e1 = half + (rng.uniform(-0.06, 0.10) if jit else 0.0)
            tint = rng.uniform(0.0, 0.38)
            rr = r * rng.uniform(0.96, 1.04)
            if j == 0:                       # нижний венец, наполовину в земле: дешёвый
                put_seg(key, "y", sx * a, zc, -e0, e1, rr, 8, tint, profile=((0.0, 0.90), (0.05, 1.0)), sag=0.0)
            else:
                gaps = []
                if sx == -1:
                    if 2 <= j <= 1 + A.door_courses:
                        gaps.append(door_gap)
                    if j == wc + 1:
                        gaps.append(win_gap)
                n0 = len(S[key].mb.V)
                for ya, yb in cut(-e0, e1, gaps):
                    put_seg(key, "y", sx * a, zc, ya, yb, rr, max(8, A.segs - 2) if gable else A.segs, tint)
                if not jit and A.gable_cut == "slope":
                    slope_cut(S[key].mb, n0)
            j += 1

    # ---- цоколь на камнях (физика, слово владельца 30.11: «всё стоит на опоре, на склоне тоже»; сводка дыр физики):
    # камни под окладным венцом — под углами и посередине стен; верх — под нижним бревном, низ — на 0,45 м ниже
    # земли: запас на остаток перепада, когда окно выровняет площадку на склоне. На ровном их почти не видно.
    rng_st = random.Random(seed * 7919 + 4243)            # свой поток: остальная изба не меняется
    wall_v = [v for k in keys if k == "base" or k.startswith("course") for v in S[k].mb.V]
    for x, y, zb, _ in vbase.plinth_specs([vroof.Box(-(a + r), a + r, -(a + r), a + r, 0.0, 0.0)], r, z0 - r):
        near = [v.z for v in wall_v if abs(v.x - x) < 0.25 and abs(v.y - y) < 0.25]
        newp("stones", "камень")
        vbase.stone(S["stones"].mb, (x, y, zb, min(near) if near else z0 - r), rng_st, getattr(A, "sheet_col", None))

    # ---- дверь: три плахи в проёме, порог — нерезаный венец под ней
    z_lo = z0 + 0.5 * s + r - 0.01
    z_hi = z0 + (A.door_courses + 0.5) * s + r - 0.02
    dw = A.door_w
    for i in range(3):
        pw = dw / 3
        col = g.mixs(dark, light, rng.uniform(0.22, 0.42))
        board("door", (-a - 0.02, yd + dw / 2 - pw * (i + 0.5), (z_hi + z_lo) / 2),
              (0, -1, 0), (0, 0, 1), (-1, 0, 0), pw / 2 * 1.02, (z_hi - z_lo) / 2, 0.045, 0.012, col, g.mixs(col, dark, 0.4))
    # ---- волоковые окна: тёмный проём и сдвинутая заслонка; вершины проёмов — для точек дыма в json
    holes = []
    zw = z0 + (wc + 0.5) * s
    v0 = len(S["window"].mb.V)
    board("window", (-a + 0.10, yw, zw), (0, -1, 0), (0, 0, 1), (-1, 0, 0),
          A.window_w / 2 - 0.02, s * 0.46, 0.03, 0.01, inter, inter, mat=False, kind="окошко")
    holes.append(("волоковое окно", v0, len(S["window"].mb.V)))
    board("window", (-a - 0.04, yw - A.window_w * 0.30, zw), (0, -1, 0), (0, 0, 1), (-1, 0, 0),
          A.window_w * 0.33, s * 0.46, 0.035, 0.012, g.mixs(dark, light, 0.3), g.mixs(dark, light, 0.1),
          piece="same")
    if A.window2 == "on":                 # в стене под стрехой y = +a, наружу +y (после поворота — левый бок, −X)
        z2 = z0 + wc2 * s
        v0 = len(S["window"].mb.V)
        board("window", (xw2, a - 0.10, z2), (1, 0, 0), (0, 0, 1), (0, 1, 0),
              A.window2_w / 2 - 0.02, s * 0.46, 0.03, 0.01, inter, inter, mat=False, kind="окошко")
        holes.append(("волоковое окно", v0, len(S["window"].mb.V)))
        board("window", (xw2 + A.window2_w * 0.30, a + 0.04, z2), (1, 0, 0), (0, 0, 1), (0, 1, 0),
              A.window2_w * 0.33, s * 0.46, 0.035, 0.012, g.mixs(dark, light, 0.3), g.mixs(dark, light, 0.1),
              piece="same")

    # ---- кровля: доски тёса вдоль ската со сдвигом по высоте и неровным нижним краем
    Ls = y_out / cp
    nb = A.nboards
    bw = Lx / nb
    for side in (+1, -1):                 # +1 — скат к +y (после поворота левый), -1 — к -y (правый)
        rkey = "roof_left" if side > 0 else "roof_right"
        dvec = Vector((0, side * cp, -sp))
        ex = Vector((side * 1.0, 0, 0))
        nrm = ex.cross(dvec)
        for i in range(nb):
            lift = 0.0 if i % 2 == 0 else 0.028 + rng.uniform(-0.006, 0.006)
            ls = Ls * (1 - rng.uniform(0.0, 0.045))
            s0, s1 = -0.05, ls
            hz = 0.032
            ctr = (Vector((-Lx / 2 + bw * (i + 0.5), 0, z_ridge_u)) + dvec * ((s0 + s1) / 2) + nrm * (hz + lift))
            col = g.mixs(roof_a, roof_b, rng.uniform(0.0, 1.0))
            board(rkey, ctr, ex, dvec, nrm, bw / 2 * 1.04, (s1 - s0) / 2, hz, 0.016, col, g.mixs(col, dark, 0.5),
                  nw=A.roof_split)            # полосы поперёк: затенение не ложится полосой вдоль доски
    # слеги: прогоны под тёсом, лежат на брёвнах фронтонов (самцовая кровля), концы видны под причелинами
    if A.slegi > 0:
        rs = 0.10
        for side in (+1, -1):
            dvec = Vector((0, side * cp, -sp))
            nrm = Vector((side * 1.0, 0, 0)).cross(dvec)
            for k in range(A.slegi):
                c = Vector((0, 0, z_ridge_u)) + dvec * (Ls * (k + 1) / (A.slegi + 1)) - nrm * (rs + 0.005)
                p0, p1 = (-(Lx / 2 - 0.06), c.y, c.z), (Lx / 2 - 0.06, c.y, c.z)
                pc = newp("slegi", "бревно")
                g.add_log(S["slegi"].mb, p0, p1, rs, rng3, segs=8, profile=MIDS_PROFILE, mids=[Lx / 2 - 0.06],
                          wobble=A.wobble, lump=0.025, taper=0.05, sag=0.02, col_side=g.mixs(light, dark, 0.3),
                          col_end=end, col_heart=g.mixs(dark, end, 0.45), col_ring=g.mixs(dark, end, 0.35),
                          cap_rings=0, dome=0.012)
                S["slegi"].logs += 1
                S["slegi"].log_m += Lx - 0.12
                pc["logs"] += 1
                pc["log_m"] += Lx - 0.12

    # охлупень — бревно по коньку, чуть провисшее
    ridge_z = z_ridge_u + 0.09
    pc_r = newp("ridge", "бревно")
    g.add_log(S["ridge"].mb, (-Lx / 2 - 0.30, 0, ridge_z), (Lx / 2 + 0.30, 0, ridge_z), 0.20, rng,
              segs=max(8, A.segs - 2), profile=MIDS_PROFILE, mids=[Lx * k / 6 - Lx / 2 for k in range(1, 6)],
              wobble=0.008, sag=0.05, col_side=g.mixs(light, dark, 0.15), col_end=end,
              col_heart=g.mixs(dark, end, 0.45), col_ring=g.mixs(dark, end, 0.35), cap_rings=0, dome=0.012)
    S["ridge"].logs += 1
    S["ridge"].log_m += Lx + 0.60
    pc_r["logs"] += 1
    pc_r["log_m"] += Lx + 0.60

    # ================= волна 2: крыльцо, причелины, дымник, разметка (поток rng2) =================
    porch_roof = False
    if "porch" in S:
        xw = -(a + r) + 0.10                  # от стены, чуть заходя в бревно — без щели
        zp = z0 + 0.5 * s + r - 0.03          # верх площадки чуть ниже порога
        pd, pw, yc = A.porch_depth, A.door_w + 0.7, yd
        xo = xw - pd                          # внешний край площадки
        rs = 0.13
        zl1 = zp - 0.06 - rs
        for yy in (yc - pw / 2 + 0.17, yc + pw / 2 - 0.17):      # срубец: верхний ярус поперёк стены
            nlog("porch", (xw + 0.06, yy, zl1), (xo - 0.06, yy, zl1), rs, rng2.uniform(0.0, 0.35))
        for xx in (xw - 0.22, xo + 0.20):                          # нижний ярус вдоль стены, полуврыт
            nlog("porch", (xx, yc - pw / 2 + 0.02, zl1 - 0.20), (xx, yc + pw / 2 - 0.02, zl1 - 0.20), rs,
                 rng2.uniform(0.0, 0.35))
        npl = 5
        for i in range(npl):                                       # площадка из плах
            col = g.mixs(light, dark, rng2.uniform(0.15, 0.45))
            board("porch", (xw - pd * (i + 0.5) / npl, yc + rng2.uniform(-0.03, 0.03), zp - 0.03),
                  (0, 1, 0), (-1, 0, 0), (0, 0, 1), pw / 2 + rng2.uniform(-0.02, 0.04), pd / npl / 2 * 0.97,
                  0.03, 0.012, col, g.mixs(col, dark, 0.4))
        for i, (dx, zt) in enumerate(((0.13, zp - 0.15), (0.36, zp - 0.30))):   # две ступени-колоды внахлёст
            hl = pw / 2 - 0.12 - 0.06 * i
            nlog("porch", (xo - dx, yc - hl, zt - 0.14), (xo - dx, yc + hl, zt - 0.14), 0.14, rng2.uniform(0.0, 0.35))
        porch_roof = A.porch_roof == "on" or (A.porch_roof == "auto" and random.Random(seed * 31 + 11).random() < 0.4)
        if porch_roof:                                             # навес на двух столбах
            zb = z0 + (A.door_courses + 0.5) * s + r + 0.20        # верх столбов — над притолокой
            xp, yp = xo + 0.12, pw / 2 - 0.12
            for yy in (yc - yp, yc + yp):
                nlog("porch", (xp, yy, zp - 0.04), (xp, yy, zb), 0.075, rng2.uniform(0.0, 0.3))
            for yy in (yc - yp, yc + yp):                          # прогоны от столба до стены
                nlog("porch", (xp - 0.10, yy, zb + 0.06), (-(a + r) + 0.12, yy, zb + 0.06), 0.085,
                     rng2.uniform(0.0, 0.3))
            hpr = math.radians(A.pitch)
            hw = pw / 2 + 0.22                                     # полуширина кровельки
            z_e = zb + 0.06 + 0.085 - (hw - yp) * math.tan(hpr)    # скаты лежат на прогонах
            z_r = z_e + hw * math.tan(hpr)
            x_in, x_fr = -(a + r) + 0.12, xo - 0.20
            nbc = 3
            bwc = (x_in - x_fr) / nbc
            for sd in (+1, -1):
                dv = Vector((0, sd * math.cos(hpr), -math.sin(hpr)))
                exv = Vector((sd * 1.0, 0, 0))
                nr = exv.cross(dv)
                lsc = hw / math.cos(hpr)
                for i in range(nbc):
                    col = g.mixs(roof_a, roof_b, rng2.uniform(0.0, 1.0))
                    ctr = Vector((x_fr + bwc * (i + 0.5), yc, z_r)) + dv * ((lsc - 0.04) / 2) + nr * 0.025
                    board("porch", ctr, exv, dv, nr, bwc / 2 * 1.03, (lsc + 0.04) / 2, 0.025, 0.012,
                          col, g.mixs(col, dark, 0.5))

    if "barge" in S:                      # причелины: по две на фронтон, сходятся под коньком
        nw, per, d0, amp = 4, 4, 0.24, 0.05
        y_end = y_out * 0.965
        N = nw * per
        for sx in (-1, +1):
            xb = sx * (Lx / 2 - 0.012)
            for side in (+1, -1):
                top, bot = [], []
                for i in range(N + 1):
                    yy = y_end * i / N
                    zl = z_ridge_u - yy * tp
                    wv = 0.5 - 0.5 * math.cos(g.TAU * i / per)
                    top.append((xb, side * yy, zl + 0.035))
                    bot.append((xb, side * yy, zl - d0 - amp * wv))
                col = g.mixs(roof_b, light, rng2.uniform(0.15, 0.35))
                pc_b = newp("barge", "доска")
                g.add_ribbon(S["barge"].mb, top, bot, (1, 0, 0), 0.018, col, col)
                S["barge"].boards += 1
                S["barge"].board_m2 += y_end * (d0 + amp / 2)
                pc_b["boards"] += 1
                pc_b["board_m2"] += y_end * (d0 + amp / 2)

    if "smoke" in S:                      # дымник: короб из досок на правом скате (к камере игры) у конька
        sd = -1
        xs = rng2.uniform(-0.9, 0.5)
        dcs, hb, th = 0.66, 0.22, 0.035
        zl = lambda d: z_ridge_u - d * tp
        z_bot = zl(dcs + hb) - 0.05
        z_top = zl(dcs - hb) + 0.064 / cp + 0.55
        zc, hzz = (z_bot + z_top) / 2, (z_top - z_bot) / 2
        ycs = sd * dcs
        colb = g.mixs(dark, light, rng2.uniform(0.15, 0.35))
        cs_ = g.mixs(colb, dark, 0.4)
        for sg in (-1, +1):
            board("smoke", (xs, ycs + sg * (hb - th), zc), (-sg, 0, 0), (0, 0, 1), (0, sg, 0), hb, hzz, th, 0.01,
                  colb, cs_)
        for sg in (-1, +1):
            board("smoke", (xs + sg * (hb - th), ycs, zc), (0, sg, 0), (0, 0, 1), (sg, 0, 0), hb - 2 * th, hzz, th,
                  0.01, colb, cs_)
        board("smoke", (xs, ycs, z_top - 0.10), (1, 0, 0), (0, 1, 0), (0, 0, 1), hb - 2 * th + 0.005,
              hb - 2 * th + 0.005, 0.01, 0.004, inter, inter, mat=False, piece="same")

    # разметка: четыре колышка по углам, в 0,12 м от наружных плоскостей — мимо выпусков и углового камня; за участком
    # не дальше 0,235 м (колышек вбит в землю — опора в участке, механика 14.9, 02.12; было a + 0,75 — снаружи
    # выпусков, 0,61 м за участком). Шнура нет: линия в 1–2 пикселя мерцает с камеры игры; границу площадки показывает
    # голая земля (plot) — карта натоптанности земли, её размер прежний
    dm = a + r + 0.12
    plot_half = a + 0.75 + 0.6
    stake = g.mixs(light, end, 0.35)
    for sx in (-1, 1):
        for sy in (-1, 1):
            board("mark", (sx * dm, sy * dm, 0.20), (1, 0, 0), (0, 1, 0), (0, 0, 1), 0.035, 0.035, 0.28, 0.025,
                  stake, stake, mat=False)
            S["mark"].stakes += 1

    keys = [k for k in keys if S[k].mb.F]
    groups = [S[k].mb for k in keys]

    # ---- порядок стройки по кускам, как клали плотники: колышки, окладной венец, венцы снизу вверх
    # и вкруговую, фронтоны (оба по очереди), слеги, тёс от фронтона к фронтону по обоим скатам,
    # охлупень, дверь, окошко, крыльцо снизу вверх, причелины, дымник
    acc = {}
    for k in keys:
        for pid, v in zip(S[k].mb.P, S[k].mb.V):
            q = acc.setdefault(pid, [1e9, -1e9, 0.0, 0.0, 0])
            q[0], q[1] = min(q[0], v.z), max(q[1], v.z)
            q[2] += v.x
            q[3] += v.y
            q[4] += 1
    gorder = ["mark", "stones", "base"] + ["course%d" % c for c in range(1, n)] + ["gable", "slegi", "roof", "ridge",
                                                                         "door", "window", "porch", "barge", "smoke"]
    corner = math.atan2(-1.0, -1.0)

    def okey(pid):
        q, key = acc[pid], pieces[pid]["key"]
        cx, cy = q[2] / q[4], q[3] / q[4]
        if key in ("roof_left", "roof_right"):
            return (gorder.index("roof"), round(cx, 2), 0 if cy > 0 else 1, pid)
        return (gorder.index(key), round(q[0] / 0.05), round((math.atan2(cy, cx) - corner) % g.TAU, 3), pid)

    order = sorted(acc, key=okey)
    final = {pid: i for i, pid in enumerate(order)}
    for k in keys:
        S[k].mb.P = [final[pid] for pid in S[k].mb.P]
    for m in groups:                      # поворот на 90° вокруг Z: (x,y) -> (-y,x)
        m.V = [Vector((-v.y, v.x, v.z)) for v in m.V]

    errs = sum(g.manifold_errors(m) for m in groups)
    vol_min = min(g.signed_volume(m) for m in groups)
    pvol = {}                             # объём дерева каждого куска по самой сетке, м³ (куски замкнуты)
    for m in groups:
        for f in m.F:
            p0, pn = m.V[f[0]], m.P[f[0]]
            for i in range(1, len(f) - 1):
                pvol[pn] = pvol.get(pn, 0.0) + p0.dot(m.V[f[i]].cross(m.V[f[i + 1]])) / 6.0
    t1 = time.perf_counter()
    ao = g.bake_ao(groups, samples=A.ao_samples, max_dist=1.1, solo=[S[k].solo for k in keys])
    for m, kk in zip(groups, ao):
        g.apply_ao(m, kk, floor=0.42, grad=0.10, zref=5.0)
    tex = A.grain > 0
    if tex:                               # лист фактуры в среднем темнит до wt.MEAN: цвет вершин заранее светлее
        for m in groups:
            m.C = [tuple(x / wt.MEAN for x in c) for c in m.C]
    t2 = time.perf_counter()
    hpos, hcol = g.geom_hashes(groups)
    root = g.make_root(name)
    allmb = g.merge_mb(groups)            # одна сетка: один вызов отрисовки; номер куска — во втором UV
    stake_ids = sorted({final[pid] for pid, pc in enumerate(pieces) if pc["key"] == "mark" and pid in final})
    objs = [root, g.make_object(name + "_mesh", allmb, mat, root, uv=tex, piece_uv=True, stakes=stake_ids)]

    fin = [S[k].mb for k in keys if k != "mark"]
    allv = [v for m in fin for v in m.V]
    lo = [min(v[i] for v in allv) for i in range(3)]
    hi = [max(v[i] for v in allv) for i in range(3)]
    part = lambda ks: sum(S[k].mb.tris() for k in ks if k in keys)
    walls_k = ["base"] + ["course%d" % c for c in range(1, n)] + ["gable"]
    by_part = dict(walls=part(walls_k), roof=part(["roof_left", "roof_right", "ridge"]), fit=part(["door", "window"]),
                   porch=part(["porch"]), barge=part(["barge"]), smoke=part(["smoke"]), mark=part(["mark"]),
                   stones=part(["stones"]))
    stats = dict(
        name=name, seed=seed,
        params={k: v for k, v in vars(A).items() if k not in ("out", "previews", "preview", "seeds", "stages")},
        triangles=sum(m.tris() for m in fin), triangles_with_mark=sum(m.tris() for m in groups),
        triangles_by_part=by_part, triangles_by_stage={k: S[k].mb.tris() for k in keys}, pieces=len(order),
        porch_roof=porch_roof, vertices=len(allv), gable_logs=gable_logs,
        bbox_size_m=[round(hi[i] - lo[i], 3) for i in range(3)],
        bbox_min_m=[round(x, 3) for x in lo], bbox_max_m=[round(x, 3) for x in hi],
        hash_positions_faces=hpos, hash_vertex_colors=hcol,
        manifold_bad_edges=errs, min_signed_volume_m3=round(vol_min, 5),
        ao_min=round(min(min(k) for k in ao), 3),
        color_min_linear=round(min(min(c) for m in groups for c in m.C), 4),
        seconds=dict(geometry=round(t1 - t0, 2), ao=round(t2 - t1, 2)))

    # Доли материала — соглашение о показе (сверка этапа 1 с «ВиМ», пункт 19, с геймдизайнером 29.11): сначала
    # все брёвна, потом тёс (механика 14.3). Брёвна кончаются стенами, фронтонами и слегами: куски до первого
    # куска тёса — в доле брёвен, по длине брёвен. С первого куска тёса всё — в доле тёса, по объёму дерева
    # самой сетки: доска — площадь × толщина, охлупень и брёвна крыльца — свой объём (иначе тяжёлый охлупень
    # весил бы как одна доска). Так нет паузы, когда брёвна ещё кладут, а открывать нечего.
    seq = [pieces[pid] for pid in order]
    first_board = next(i for i, pc in enumerate(seq) if pc["boards"] > 0)
    tot_lm = sum(pc["log_m"] for pc in seq[:first_board]) or 1.0
    tot_bv = sum(pvol.get(i, 0.0) for i, pc in enumerate(seq) if i >= first_board and (pc["logs"] or pc["boards"])) or 1.0
    tot_bm = sum(pc["board_m2"] for pc in pieces) or 1.0
    cl = cb = 0.0
    plist = []
    for i, pid in enumerate(order):
        pc, q = pieces[pid], acc[pid]
        if i < first_board:
            cl += pc["log_m"]
        elif pc["logs"] or pc["boards"]:
            cb += pvol.get(i, 0.0)
        plist.append(dict(n=i, stage=pc["key"], what=pc["kind"], logs=pc["logs"], log_m=round(pc["log_m"], 2),
                          boards=pc["boards"], board_m2=round(pc["board_m2"], 2), wood_m3=round(pvol.get(i, 0.0), 4),
                          z_m=[round(q[0], 3), round(q[1], 3)],
                          logs_share_after=round(cl / tot_lm, 4), boards_share_after=round(cb / tot_bv, 4)))
    st_list = []
    for k in sorted(keys, key=lambda k_: (gorder.index("roof" if k_.startswith("roof") else k_), keys.index(k_))):
        ns = sorted({x["n"] for x in plist if x["stage"] == k})
        St = S[k]
        st_list.append(dict(key=k, title=St.title, pieces=[ns[0], ns[-1]], logs=St.logs, log_m=round(St.log_m, 2),
                            boards=St.boards, board_m2=round(St.board_m2, 2), stakes=St.stakes,
                            triangles=St.mb.tris()))
    # Кучи материала на площадке (сверка с «ВиМ», пункт 18, геймдизайнер 29.11): вдоль боковых стен, в 0,3–1,3 м
    # от края клеток избы; брёвна слева от входа, тёс справа, если стоять лицом к входу. Не ближе 5 см к концам
    # брёвен «в обло» (они торчат за клетки). Место — в осях Godot (x, вверх, z), низ кучи на земле, поворот 0:
    # куча лежит вдоль z, вдоль боковой стены.
    dv = [v for v in S["door"].mb.V]
    dside = 1.0 if sum(v.y for v in dv) / len(dv) > 0 else -1.0          # дверь на +y или −y (Blender)
    # С 30.11 (сводка дыр физики: концы брёвен заходили в кучу брёвен на 5 см) — по рамке самой кучи из её GLB:
    # подкладки шире штабеля; зазор до концов брёвен — vbase.PILE_GAP.
    # С 02.12 кучи честные (геймдизайнер 30.11): мест — по цене избы в balance/buildings.json, GLB на это число мест;
    # рамка — по GLB своей кучи (только места, что есть у избы); вынос сруба — по своей стороне кучи.
    half = A.cells * A.cell / 2
    left_x = dside                                    # смотрим на дверь снаружи: левая рука — по +x при двери на +y
    low_v = [v.x for k in keys if k != "mark" for v in S[k].mb.V if v.z < 1.5]   # свес кровли выше кучи
    pdir = os.path.join(HERE, "..", "..", "game", "art", "models")
    piles, pboxes, spans = dict(rule=vpiles.SITE_RULE), {}, []
    for kind, slots, side in zip(("logs", "planks"), vpiles.site_cost("house"), (left_x, -left_x)):
        if not slots:
            continue
        pb = vbase.pile_box(os.path.join(pdir, vpiles.site_glb(kind, slots)))
        hw = max(-pb[0][0], pb[1][0])
        x = max(half + 0.3 + hw, max(side * v for v in low_v) + vbase.PILE_GAP + hw)
        piles[kind] = vpiles.site_doc(kind, slots, (side * x, 0.0, 0.0), 0.0)
        pboxes[kind] = pb
        spans.append((x - hw - half, x + hw - half))
    piles["clear_from_cells_m"] = [round(min(a for a, _ in spans), 3), round(max(b for _, b in spans), 3)]
    pb_l = pboxes["logs"]
    # Дверь — точка входа (геймдизайнер 30.11, механика 14.5): середина двери в осях избы Godot (x, вверх, z; перед —
    # +z) и сдвиг вдоль передней стены, если смотреть на дверь снаружи: плюс — вправо, минус — влево.
    dcx = sum(v.x for v in dv) / len(dv)
    dcy = sum(v.y for v in dv) / len(dv)
    door = dict(center=[round(dcx, 3), round(min(v.z for v in dv), 3), round(-dcy, 3)],
                offset_m=round(dcx * -dside, 3), width_m=A.door_w,
                rule="середина двери на пороге, оси Godot; offset_m — вдоль передней стены, плюс — вправо, если "
                     "смотреть на дверь снаружи")
    # Тело постройки для дыма (vroof; слово владельца 30.11 по кадрам дыма: «Главное избежать дефекта, где дым идет
    # через крышу»): грани низа кровли — по доскам кровли самой сетки, сруб — по брёвнам стен; в json — поля roof
    # и walls (оси Godot). Комок не входит ни в кровлю, ни в сруб: из окна дым идёт по стене, под стрехой и встаёт
    # только за её краем (визуальный стиль §12).
    inv = {i: pid for pid, i in final.items()}
    by_piece = {}
    for k in keys:
        for i, v in zip(S[k].mb.P, S[k].mb.V):
            by_piece.setdefault(i, []).append(v)
    body = vroof.Body(
        vroof.faces_from_pieces([dict(pts=pts, what=pieces[inv[i]]["kind"]) for i, pts in by_piece.items()]),
        vroof.boxes_from_logs([pts for i, pts in by_piece.items()
                               if pieces[inv[i]]["key"] in walls_k and pieces[inv[i]]["kind"] == "бревно"]))
    roof_doc, walls_doc = vroof.to_json(body, max(v.z for k in keys if k != "mark" for v in S[k].mb.V))
    # Источники дыма (клиент 30.11: комки дыма пачкой; вид комка — шейдер техарта). Изба курная, топят по-чёрному
    # (слово владельца 30.11): дым выходит через волоковые окна и верхнюю треть открытой двери. Середина — в осях
    # Godot; normal — наружу из стены (дым сначала прижат к стене). Середина — снаружи наружной плоскости стены на
    # радиус молодого комка и 3 см (vroof.R_OUT): комок рождается целиком снаружи. Дымник — только с --smoke on.
    # width — ширина проёма вдоль стены, м (клиент 06.12): окно — по тёмному проёму, дверь — как width_m в doors;
    # середины комков — по ширине до ±(width/2 − 0,25), край комка доходит до косяка (окно игры и vsmoke).
    smoke = []
    if "smoke" in S and S["smoke"].mb.V:
        sv = S["smoke"].mb.V
        zt = max(v.z for v in sv)
        top = [v for v in sv if v.z > zt - 0.06]
        smoke.append(dict(center=[round(sum(v.x for v in top) / len(top), 3), round(zt, 3),
                                  round(-sum(v.y for v in top) / len(top), 3)], kind="дымник",
                          width=round(max(v.x for v in top) - min(v.x for v in top), 3)))
    for kind, h0, h1 in holes:
        wv = S["window"].mb.V[h0:h1]
        wx, wy, wz = (sum(v[i] for v in wv) / len(wv) for i in range(3))
        nx, ny = (1.0 if wx > 0 else -1.0, 0.0) if abs(wx) > abs(wy) else (0.0, 1.0 if wy > 0 else -1.0)
        c = vroof.source_point(body, (wx, wy, wz), (nx, ny))
        along = [v.x * -ny + v.y * nx for v in wv]            # вдоль стены
        smoke.append(dict(center=[round(c.x, 3), round(c.z, 3), round(-c.y, 3)], kind=kind, normal=[nx, 0.0, -ny],
                          width=round(max(along) - min(along), 3)))
    dz = max(v.z for v in dv)                              # дверь: верхняя треть проёма, снаружи стены
    c = vroof.source_point(body, (dcx, dcy, dz - 0.25), (0.0, dside))
    smoke.append(dict(center=[round(c.x, 3), round(c.z, 3), round(-c.y, 3)], kind="дверь", normal=[0.0, 0.0, -dside],
                      width=round(A.door_w, 3)))
    # Контур основания (vbase; ядро займёт клетки, окно вытолкнет фигуры): сруб с концами брёвен, дверью, окнами и
    # цоколем; крыльцо; кучи — по рамкам их GLB на своих местах. Куча — не ближе 3 см к срубу и крыльцу (физика:
    # «ничто не проходит сквозь другое»), подсадка — куча брёвен, сдвинутая к срубу, обязана попасться.
    def pile_part(kind, pos, pb):
        return (kind, vbase.box_corners(pos[0] + pb[0][0], pos[0] + pb[1][0], -(pos[2] + pb[1][2]),
                                        -(pos[2] + pb[0][2])))
    fparts = [("сруб", [v for k in walls_k + [k for k in ("door", "window", "stones") if k in keys]
                       for v in S[k].mb.V])]
    if "porch" in keys:
        fparts.append(("крыльцо", list(S["porch"].mb.V), True))
    # всё, что ниже 1,8 м и не вошло в сруб и крыльцо (свесы кровли, причелины), — стена (механика §12, 02.12)
    used = set(walls_k) | {"door", "window", "stones", "porch", "mark"}
    fparts += vpiles.low_parts([np.array([tuple(v) for v in S[k].mb.V]) for k in keys if k not in used and S[k].mb.V])
    pparts = [pile_part({"logs": "куча брёвен", "planks": "куча тёса"}[k], piles[k]["pos"], pboxes[k]) for k in pboxes]
    foot = vbase.footprint(fparts + pparts)
    nm = len(foot["parts"]) - len(pparts)
    gap = vbase.gap_check(foot["parts"][:nm], foot["parts"][nm:])
    moved = list(piles["logs"]["pos"])
    moved[0] -= left_x * (gap + 0.1)
    fp_plant = vbase.footprint(fparts + [pile_part("подсадка", moved, pb_l)])
    gap_plant = vbase.gap_check(fp_plant["parts"][:nm], fp_plant["parts"][nm:])
    if gap < 0.03 or gap_plant >= 0.03:
        raise SystemExit("мимо: %s — куча ближе 3 см к срубу или крыльцу (%.3f м), подсадка %.3f" % (name, gap, gap_plant))
    # Кучи — в своей полосе зазора (механика 14.9, геймдизайнер 30.11): обвод со стройкой не дальше half + 1,5 м.
    # Подсадка — куча брёвен, отодвинутая наружу на 0,1 м за край полосы.
    lim = {"-x": half + 1.5, "+x": half + 1.5, "-z": half + 1.5, "+z": half + 3.0}   # перед дверью полоса 3 м

    def pile_over(parts):
        pts = [q for p_ in parts if p_["kind"].startswith(vbase.SITE_ONLY) for q in p_["poly"]]
        ext_ = {"-x": -min(q[0] for q in pts), "+x": max(q[0] for q in pts),
                "-z": -min(q[1] for q in pts), "+z": max(q[1] for q in pts)}
        return max(ext_[k] - lim[k] for k in lim)
    over = pile_over(foot["parts"])
    far = list(piles["logs"]["pos"])
    far[0] = left_x * (lim["+x"] - pb_l[0][0] + 0.1)
    plant_over = pile_over(vbase.footprint(fparts + [pile_part("куча-подсадка", far, pb_l)])["parts"])
    if over > 1e-6 or plant_over <= 0:
        raise SystemExit("мимо: %s — куча за своей полосой на %.3f м, подсадка %.3f" % (name, over, plant_over))
    # готовая изба за участком (механика §12 «Проходы», геймдизайнер 02.12 и 06.12): сбоку и сзади не дальше 0,6 м,
    # спереди — 2,1 м, по box_built_m; подсадки — изба сдвинута назад, вперёд и вбок на 0,1 м за предел
    lot_ = (2 * half, 2 * half)
    lot_over_m, lbad = vpiles.lot_over(foot, lot_)
    lot_plants = vpiles.lot_over_plants(foot, lot_, fparts)
    if lbad or not all(lot_plants.values()):
        raise SystemExit("мимо: %s — %s; подсадки %s" % (name, "; ".join(lbad) or "выступ в пределе", lot_plants))
    foot["lot_over_m"] = lot_over_m
    vpiles.foot_rule(foot)
    # опора в участке (механика 14.9, геймдизайнер 02.12) — как bld_game.py: ось стены и середины камней — внутри
    # участка или на границе, всё на земле (ниже 0,1 м) — не дальше vpiles.GROUND_OVER_M, спереди — до 2,1 м; концы
    # брёвен за наружной плоскостью стен висят; кучи не в счёт, колышки разметки — в счёт
    axes_ = [("сруб", -a, a, -a, a)]
    stones_ = [("камень", x, y) for x, y, _, _ in
               vbase.plinth_specs([vroof.Box(-(a + r), a + r, -(a + r), a + r, 0.0, 0.0)], r, z0 - r)]
    gnm = {"stones": "камень", "base": "нижний венец", "porch": "крыльцо", "mark": "колышек разметки"}
    on_, hang_ = vpiles.ground_parts([(gnm.get(k, k), [tuple(v) for v in S[k].mb.V], k in walls_k) for k in keys
                                      if S[k].mb.V], [(-(a + r), a + r, -(a + r), a + r)])
    ground_doc, gbad = vpiles.ground_check(lot_, on_, axes_, stones_, hang_)
    ground_doc["plants"] = vpiles.ground_plants(lot_, on_, axes_, stones_)
    if gbad or not all(ground_doc["plants"].values()):
        raise SystemExit("мимо: %s — %s; подсадки %s" % (name, "; ".join(gbad) or "опора в участке",
                                                         ground_doc["plants"]))
    # куча стройки не входит ни в один кусок избы (геймдизайнер 02.12): все куски, без разбора стадий; подсадка — куча
    # брёвен серединой у ближайшей вершины избы
    Vz, Fz = [], []
    for k in keys:
        off = len(Vz)
        Vz += list(S[k].mb.V)
        Fz += [tuple(i + off for i in f) for f in S[k].mb.F]
    pmesh = {k: vpiles.pile_mesh(os.path.join(pdir, piles[k]["glb"]), piles[k]["pos"], piles[k]["yaw_deg"])
             for k in pboxes}
    into, ibad = vpiles.into_check(Vz, Fz, pmesh)
    into_plants = vpiles.into_plants(Vz, Fz, pmesh)
    if ibad or not all(into_plants.values()):
        raise SystemExit("мимо: %s — %s; подсадки %s" % (name, "; ".join(ibad) or "кучи не в избе", into_plants))
    av = [v for k in keys if k != "mark" for v in S[k].mb.V]     # вся постройка на любой высоте: кровля, концы брёвен
    foot["box_any_height_m"] = {"-x": round(-min(v.x for v in av), 3), "+x": round(max(v.x for v in av), 3),
                                "-z": round(max(v.y for v in av), 3), "+z": round(-min(v.y for v in av), 3)}
    foot["rule"] += (" box_any_height_m — вынос всей постройки на любой высоте (свесы кровли, концы верхних брёвен): "
                     "для зазора между соседними постройками.")
    stats["footprint"] = dict(box_m=foot["box_m"], box_built_m=foot["box_built_m"], lot_over_m=lot_over_m,
                              lot_over_plants=lot_plants, piles_into=into, piles_into_plants=into_plants,
                              ground=ground_doc,
                              pile_strip_over_m=round(over, 3),
                              plant_strip_over_m=round(plant_over, 3),
                              box_any_height_m=foot["box_any_height_m"], pile_gap_m=round(gap, 3),
                              plant_gap_m=round(gap_plant, 3))
    doc = dict(
        model=name, glb=name + ".glb", mesh=name + "_mesh", seed=seed, porch_roof=porch_roof, piles=piles, door=door,
        smoke=smoke, roof=roof_doc, walls=walls_doc, footprint=foot,
        params=dict(height=A.height, courses=n, door_courses=A.door_courses, wall_top_m=round(z_top, 3),
                    rule="height — стена до верха верхнего венца, м; wall_top_m — верх верхнего бревна от основания; "
                         "для лупы окна (вырез выше верха стен) и убранства аниматора"),
        rule=("Изба — одна сетка, у каждой вершины номер куска стройки: второй UV, u = n (glTF TEXCOORD_1, "
              "в Godot UV2.x). Куски идут по порядку n, как клали плотники. Кусок n открыт, когда сработано не "
              "меньше logs_share_after брёвен и boards_share_after тёса. Сначала все брёвна, потом тёс (механика "
              "14.3): доля брёвен — по длине брёвен кусков до первого куска тёса (logs_until — последний из них), "
              "доля тёса — по объёму дерева кусков с первого куска тёса; охлупень и брёвна крыльца — в доле тёса "
              "(соглашение о показе с геймдизайнером). Шейдер: вершина видна, если её n меньше числа открытых "
              "кусков; следующий кусок за долю секунды опускается на место с высоты drop_m. Колышки (what = "
              "колышек, не материал) ставят первыми и убирают, когда открыт кусок stakes_until — последний кусок "
              "брёвен, как забор в «ВиМ» убирают с началом камня. Под стройкой — выровненная площадка голой земли "
              "(plot): её рисует карта натоптанности земли, а не модель."),
        drop_m=0.6, stakes_until=first_board - 1, logs_until=first_board - 1,
        plot=dict(half_m=round(plot_half, 2), shape="квадрат со скруглёнными углами вокруг колышков"),
        totals=dict(pieces=len(plist), logs=sum(pc["logs"] for pc in pieces), log_m=round(tot_lm, 2),
                    boards=sum(pc["boards"] for pc in pieces), board_m2=round(tot_bm, 2),
                    wood_m3=round(sum(pvol.values()), 3), wood_m3_board_stage=round(tot_bv, 3),
                    triangles=stats["triangles"], triangles_with_mark=stats["triangles_with_mark"]),
        stages=st_list, pieces=plist)
    return root, objs, stats, doc, allmb.P    # номера кусков вершин — для превью стройки


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", default="1,2,3")
    ap.add_argument("--out", default="art/out")
    ap.add_argument("--previews", default="art/previews")
    ap.add_argument("--preview", default="izba_seeds_1_2_3.png")
    ap.add_argument("--courses", type=int, default=8)
    ap.add_argument("--height", type=float, default=2.4)
    ap.add_argument("--cells", type=int, default=2)
    ap.add_argument("--cell", type=float, default=3.0)
    ap.add_argument("--pitch", type=float, default=40.0)
    ap.add_argument("--eave", type=float, default=0.50)
    ap.add_argument("--gable-over", dest="gable_over", type=float, default=0.50)
    ap.add_argument("--protrude", type=float, default=0.30)
    ap.add_argument("--overlap", type=float, default=1.16)
    ap.add_argument("--wobble", type=float, default=0.012)
    ap.add_argument("--segs", type=int, default=12)
    ap.add_argument("--cap-rings", dest="cap_rings", type=int, default=0)
    ap.add_argument("--nboards", type=int, default=8)
    ap.add_argument("--roof-split", dest="roof_split", type=int, default=3,
                    help="полос поперёк доски тёса (затенение по ширине); 1 — как в волнах 1–2")
    ap.add_argument("--gable-cut", dest="gable_cut", choices=("slope", "step"), default="slope",
                    help="концы брёвен фронтона: slope — стёсаны по скату; step — лесенкой, как в волнах 1–2")
    ap.add_argument("--door-courses", dest="door_courses", type=int, default=5)
    ap.add_argument("--door-w", dest="door_w", type=float, default=1.0)
    ap.add_argument("--door-x", dest="door_x", type=float, default=-0.9)
    ap.add_argument("--window-x", dest="window_x", type=float, default=1.2)
    ap.add_argument("--window-w", dest="window_w", type=float, default=0.7)
    ap.add_argument("--window-course", dest="window_course", type=int, default=None,
                    help="венец волокового окошка; по умолчанию courses − 2 — щель в бревно под потолком")
    ap.add_argument("--window2", choices=("on", "off"), default="on")
    ap.add_argument("--window2-x", dest="window2_x", type=float, default=1.3)
    ap.add_argument("--window2-w", dest="window2_w", type=float, default=0.5)
    ap.add_argument("--roof", default="dark")
    ap.add_argument("--porch", choices=("on", "off"), default="on")
    ap.add_argument("--porch-depth", dest="porch_depth", type=float, default=1.1)
    ap.add_argument("--porch-roof", dest="porch_roof", choices=("auto", "on", "off"), default="off",
                    help="навес над крыльцом; по умолчанию нет: с камеры игры (55° сверху) он закрывает дверь")
    ap.add_argument("--barge", choices=("on", "off"), default="on")
    ap.add_argument("--smoke", choices=("on", "off"), default="off",
                    help="дымник на кровле; по умолчанию нет — избы топили по-чёрному (слово владельца 30.11)")
    ap.add_argument("--grain", default="medium",
                    help="сила фактуры дерева: weak|medium|strong или число 0..1; 0 — без фактуры и развёртки (как шаг 1)")
    ap.add_argument("--tex-size", dest="tex_size", type=int, default=1024, help="сторона листа фактуры, px")
    ap.add_argument("--grain-previews", dest="grain_previews", action="store_true",
                    help="превью трёх сил фактуры: grain_closeup_3.png, grain_game_3.png и лист wood_sheet.png")
    ap.add_argument("--ao-samples", dest="ao_samples", type=int, default=32)
    ap.add_argument("--engine", default="eevee")
    ap.add_argument("--variants", action="store_true",
                    help="вместо трёх зёрен — три разных набора параметров на одной картинке (вопросы по виду)")
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--closeup", default="",
                    help="ещё снимок: первая изба одна, крупно и ниже камеры игры (стены, дверь, окошко), имя PNG в --previews")
    ap.add_argument("--slegi", type=int, default=2, help="слег (прогонов под тёсом) на скат; 0 — как в волнах 1–2")
    ap.add_argument("--build-closeup", dest="build_closeup", default="izba_build_closeup.png",
                    help="«стройка крупно»: бревно четвёртого венца опускается на место, 4 кадра; пусто — без него")
    ap.add_argument("--stages", default="izba_build_stages.png",
                    help="лента стройки первой избы по кускам: 16 кадров с камеры игры, от площадки до готовой "
                         "избы, в трёх кадрах кусок опускается на место; имя PNG в --previews; пусто — без неё")
    A = ap.parse_args(g.script_args())
    A.grain = wt.LEVELS[A.grain] if A.grain in wt.LEVELS else max(0.0, min(1.0, float(A.grain)))
    if not A.stages and A.build_closeup == "izba_build_closeup.png":
        A.build_closeup = ""              # без ленты стройки — и без крупного плана (не затирать превью главной избы)
    os.makedirs(A.out, exist_ok=True)
    os.makedirs(A.previews, exist_ok=True)
    seeds = [int(x) for x in A.seeds.split(",") if x]
    jobs = [(sd, A, "bld_izba_s%d" % sd) for sd in seeds]
    if A.variants:                        # история: снимок решения волны 1 (izba_variants.png)
        w1 = dict(porch="off", barge="off", smoke="off", grain=0.0, roof_split=1, gable_cut="step", slegi=0)
        presets = [dict(w1, courses=9, height=2.7, pitch=34.0, nboards=10, door_w=0.85, window_w=0.55),
                   dict(w1, roof="silver", courses=10, height=3.0, pitch=30.0, nboards=10),
                   dict(w1)]   # третья — выбранная владельцем 29.11 (тогда — по умолчанию)
        A.grain = 0.0
        A.stages = A.build_closeup = ""   # история: листы стройки главной избы не трогаем
        jobs = []
        for i, pr in enumerate(presets):
            Ai = copy.copy(A)
            for k, v in pr.items():
                setattr(Ai, k, v)
            jobs.append((i + 1, Ai, "bld_izba_var%d" % (i + 1)))
        A.preview = "izba_variants.png" if A.preview == "izba_seeds_1_2_3.png" else A.preview

    g.fresh_scene()
    sheet = None
    if A.grain > 0:                       # общий лист фактуры: бока брёвен, доски, торцы
        sheet = wt.build_sheet(os.path.join(A.out, "tex"), A.tex_size, A.grain)
        mat = g.make_material_tex("mat_wood_grain", sheet["col"], sheet["nrm"])
        print("SHEET", sheet["tag"], sheet["N"], "png", sheet["bytes"], "sec", sheet["seconds"], "mean", sheet["mean"],
              "contrast", sheet["contrast"], "slope_deg", sheet["slope_deg"], "vram_kib", sheet["vram"])
    else:
        mat = g.make_material("mat_vcol_wood")
    roots, docs, meshes, pvs = [], [], [], []
    for sd, Ai, name in jobs:
        Ai.sheet_col = sheet["col"] if sheet is not None else None      # камни цоколя — в ровную точку листа
        root, objs, st, doc, pv = build_izba(Ai, sd, mat, name)
        meshes.append(objs[1])
        pvs.append(np.array(pv))
        t = time.perf_counter()
        glb = os.path.join(A.out, name + ".glb")
        g.export_glb(glb, objs, tex=sheet is not None)
        uris = [] if sheet is None else ["tex/" + os.path.basename(sheet[k]) for k in ("col", "nrm", "flow")]
        if sheet is not None:             # картинки — общим листом рядом (tex/), в GLB только ссылки на них
            g.glb_textures(glb, uris[:2])
        st["seconds"]["export"] = round(time.perf_counter() - t, 2)
        st["glb"] = g.glb_info(glb)
        st["texture"] = None if sheet is None else dict(
            sheet=sheet["tag"], size_px=sheet["N"], grain=A.grain, files=uris, png_bytes=sheet["bytes"],
            mean_linear=sheet["mean"], contrast=sheet["contrast"], slope_deg=sheet["slope_deg"], vram_kib=sheet["vram"],
            uv="U вдоль волокна (ось бревна, длина доски), V поперёк; касательные glTF — вдоль U")
        print("GLB", name, {k: st["glb"][k] for k in ("bytes", "vertices", "triangles", "primitives", "uv_in_every_primitive",
                                                      "tangents_in_every_primitive", "images", "materials")})
        with open(os.path.join(A.out, name + ".json"), "w") as fh:
            json.dump(st, fh, indent=1, ensure_ascii=False)
        with open(os.path.join(A.out, name + "_stages.json"), "w") as fh:
            json.dump(doc, fh, indent=1, ensure_ascii=False)
        print("IZBA", name, "tris", st["triangles"], "+mark", st["triangles_with_mark"], st["triangles_by_part"],
              "porch_roof", st["porch_roof"], "glb", st["glb"]["bytes"], "bytes", "glb_tris", st["glb"]["triangles"],
              "sec", st["seconds"], "bbox", st["bbox_size_m"], "bad_edges", st["manifold_bad_edges"],
              "minvol", st["min_signed_volume_m3"], "stages", len(doc["stages"]), "pieces", len(doc["pieces"]))
        roots.append(root)
        docs.append(doc)
    if not A.no_render:
        t = time.perf_counter()
        done = g.piece_material(mat, "mat_done")   # готовая изба: все куски, колышков нет
        for mo in meshes:
            mo.data.materials[0] = done
        # расставляем избы рядом, каждую чуть повёрнутой; камера игры: 30°, наклон 55° сверху
        spacing = 9.6
        for i, rt in enumerate(roots):
            rt.location = ((i - (len(roots) - 1) / 2) * spacing, 0, 0)
            rt.rotation_euler = (0, 0, math.radians([0, 9, -7, 5, -4][i % 5]))
        if A.preview:
            g.render_png(os.path.join(A.previews, A.preview), target=(0, 0, 1.6),
                         half_width=spacing * len(roots) / 2 + 3.0, az=24.0, el=55.0, res=(1280, 720),
                         engine=A.engine, samples=32, small=True)
        print("RENDER seconds", round(time.perf_counter() - t, 2))
        for rt in roots[1:]:
            for ob in [rt] + list(rt.children_recursive):
                ob.hide_render = True
        roots[0].location, roots[0].rotation_euler = (0, 0, 0), (0, 0, 0)
        if A.closeup:
            t = time.perf_counter()
            g.render_png(os.path.join(A.previews, A.closeup), target=(0, 0, 2.2), half_width=7.2,
                         az=32.0, el=18.0, res=(1280, 720), engine=A.engine, samples=32, small=True)
            print("CLOSEUP seconds", round(time.perf_counter() - t, 2))
        if A.stages or A.build_closeup:
            # стройка по кускам, как в «ВиМ»: площадку ровняют, дом растёт бревно за бревном, доска за доской;
            # кусок, который кладут сейчас, опускается на место (в игре так делает шейдер, тут — сдвиг вершин)
            t = time.perf_counter()
            doc, pv, mo = docs[0], pvs[0], meshes[0]
            me = mo.data
            pm = g.piece_material(mat, "mat_build", open_pieces=0.0, stakes_on=1.0)
            mo.data.materials[0] = pm
            thr, son = pm.node_tree.nodes["thr"].outputs[0], pm.node_tree.nodes["stakes_on"].outputs[0]
            co0 = np.empty(len(me.vertices) * 3, np.float32)
            me.vertices.foreach_get("co", co0)
            co0 = co0.reshape(-1, 3)
            plot = g.plot_object(doc["plot"]["half_m"])
            pcs = doc["pieces"]
            fdir = os.path.join(A.out, "stage_frames")
            os.makedirs(fdir, exist_ok=True)

            def span(*ks):
                ns = [x["n"] for x in pcs if x["stage"] in ks]
                return (min(ns), max(ns)) if ns else None

            def frame(path, open_n, drop_t, view):
                thr.default_value = open_n + (0.5 if drop_t is not None else -0.5)
                son.default_value = 1.0 if open_n <= doc["stakes_until"] else 0.0
                co = co0.copy()
                if drop_t is not None:
                    co[pv == open_n, 2] += doc["drop_m"] * (1.0 - drop_t)
                me.vertices.foreach_set("co", co.ravel())
                me.update()
                g.render_png(path, engine=A.engine, samples=32, **view)

            nc = jobs[0][1].courses
            ck = lambda c: course_key(min(c, nc - 1))
            mid = lambda sp: sp[0] + (sp[1] - sp[0] + 1) // 2
            if A.stages:
                plan = [(0, None), (span("mark")[1] + 1, None), (span("base")[1] + 1, None),
                        (mid(span(ck(2))), 0.5), (span(ck(3))[1] + 1, None), (span(ck(5))[1] + 1, None),
                        (span(ck(nc - 1))[1] + 1, None), (mid(span("gable")), 0.5), (span("gable")[1] + 1, None)]
                if span("slegi"):
                    plan.append((span("slegi")[1] + 1, None))
                roof = span("roof_left", "roof_right")
                plan += [(mid(roof), 0.5), (roof[1] + 1, None), (span("ridge")[1] + 1, None),
                         (span("door", "window")[1] + 1, None)]
                if span("porch"):
                    plan.append((span("porch")[1] + 1, None))
                plan.append((len(pcs), None))
                view = dict(target=(0, -0.45, 1.4), half_width=7.4, az=24.0, el=55.0, res=(320, 240))
                paths = []
                for fi, (open_n, drop_t) in enumerate(plan):
                    pth = os.path.join(fdir, "%s_build%02d.png" % (doc["model"], fi + 1))
                    frame(pth, open_n, drop_t, view)
                    paths.append(pth)
                info = g.compose_png(paths, 4, os.path.join(A.previews, A.stages))
                print("BUILD frames", len(paths), [o for o, _ in plan], info)
            if A.build_closeup:          # крупно: бревно четвёртого венца опускается на место
                k = span(ck(4))[0]
                c = co0[pv == k].mean(0)
                view = dict(target=(float(c[0]), float(c[1]), float(c[2]) + 0.25), half_width=2.8, az=24.0, el=28.0,
                            res=(480, 320))
                paths = []
                for fi, (open_n, drop_t) in enumerate(((k, 0.0), (k, 0.4), (k, 0.75), (k + 1, None))):
                    pth = os.path.join(fdir, "%s_close%02d.png" % (doc["model"], fi + 1))
                    frame(pth, open_n, drop_t, view)
                    paths.append(pth)
                info = g.compose_png(paths, 2, os.path.join(A.previews, A.build_closeup))
                print("BUILD closeup piece", k, info)
            me.vertices.foreach_set("co", co0.ravel())
            me.update()
            mo.data.materials[0] = done
            plot.hide_render = True
            print("BUILD seconds", round(time.perf_counter() - t, 2))
        if A.grain_previews and sheet is not None:
            # три силы фактуры на первой избе: крупно и с камеры игры; кадры по отдельности — <out>/grain_frames
            t = time.perf_counter()
            lv = (("weak", wt.LEVELS["weak"]), ("medium", wt.LEVELS["medium"]), ("strong", wt.LEVELS["strong"]))
            infos = [wt.build_sheet(os.path.join(A.out, "tex"), A.tex_size, gv) for _, gv in lv]
            mats = [g.piece_material(g.make_material_tex("mat_wood_" + nm, inf["col"], inf["nrm"]), "mat_done_" + nm)
                    for (nm, _), inf in zip(lv, infos)]
            light, dark = g.hexs(g.PAL["wood_light"]), g.hexs(g.PAL["wood_dark"])
            wt.sheet_preview(infos[1], os.path.join(A.previews, "wood_sheet.png"),
                             dict(log=g.mixs(light, dark, 0.19), board=g.mixs(dark, light, 0.18),
                                  end=g.hexs(g.PAL["end_grain"])))
            parts = [o for o in roots[0].children_recursive if o.type == "MESH"]
            keep = [o.data.materials[0] for o in parts]
            fdir = os.path.join(A.out, "grain_frames")
            os.makedirs(fdir, exist_ok=True)
            views = (("grain_closeup_3.png", dict(target=(0, -0.5, 2.0), half_width=5.6, az=32.0, el=18.0, res=(960, 720))),
                     ("grain_game_3.png", dict(target=(0, -0.45, 1.4), half_width=7.4, az=24.0, el=55.0, res=(800, 600))))
            for fname, cam in views:
                paths = []
                for (nm, _), m in zip(lv, mats):
                    for o in parts:
                        o.data.materials[0] = m
                    pth = os.path.join(fdir, "%s_%s" % (nm, fname))
                    g.render_png(pth, engine=A.engine, samples=32, **cam)
                    paths.append(pth)
                g.compose_png(paths, 3, os.path.join(A.previews, fname))
            for o, m in zip(parts, keep):
                o.data.materials[0] = m
            print("GRAIN levels", [(nm, inf["contrast"], inf["slope_deg"], inf["bytes"]) for (nm, _), inf in zip(lv, infos)])
            print("GRAIN previews seconds", round(time.perf_counter() - t, 2))


main()
