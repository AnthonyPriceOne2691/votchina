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
  --door-x -0.9 --window-x 1.2 --window-course 4   где дверь и волоковое окошко на передней стене
  --roof dark|silver   цвет тёса (по умолчанию тёмное дерево из палитры)
  --porch on|off       крыльцо у двери: площадка из плах на срубце из колод, две ступени-колоды
  --porch-depth 1.1    глубина площадки крыльца, м
  --porch-roof off|on|auto   навес над крыльцом на двух столбах; по умолчанию off — с камеры игры он
                       закрывает дверь; auto — по зерну, примерно у трети изб
  --barge on|off       причелины: доски по краю фронтона под свесом кровли, снизу лёгкая волна
  --smoke on|off       дымник: дощатый короб на скате у конька (изба курная, дым уходит через него)
  --no-render      без превью (для замера времени)
  --closeup izba_closeup.png       ещё снимок первой избы крупно и ниже камеры игры
  --stages izba_build_stages.png   лист стройки первой избы: все стадии и середины трёх ("" — без него)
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
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vgeo as g  # noqa: E402
import woodtex as wt  # noqa: E402
import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

MIDS_PROFILE = ((0.0, 0.84), (0.07, 1.0))
TITLES = {"mark": "разметка: колышки по углам", "base": "основание: окладной венец", "gable": "фронтон",
          "roof_left": "тёс, левый скат", "roof_right": "тёс, правый скат", "ridge": "конёк: охлупень",
          "door": "дверь", "window": "волоковое окошко", "porch": "крыльцо", "barge": "причелины",
          "smoke": "дымник"}
# кадры ленты стройки: подпись и до какой стадии видно

class Stage:
    """Стадия стройки: своя сетка и счёт материала по самой модели."""

    def __init__(self, key, title, solo=False, salt=0):
        self.key, self.title, self.solo = key, title, solo
        self.mb = g.MB(salt)              # salt — сдвиги узора на листе фактуры, у каждой стадии свои
        self.logs, self.log_m, self.boards, self.board_m2, self.stakes = 0, 0.0, 0, 0.0, 0


def course_key(c):
    return "base" if c == 0 else "course%d" % c


def visible_upto(i, mark_until):
    """Номера стадий, видимых, когда готова стадия i. Разметка (колышки) стоит, пока не готова кровля:
    как в «Войне и мире», площадку сначала размечают и ровняют, дом растёт на голой земле."""
    vis = list(range(1, i + 1))
    return [0] + vis if i <= mark_until else vis


def build_izba(A, seed, mat, name):
    t0 = time.perf_counter()
    rng = random.Random(seed * 1000003 + 12345)   # брёвна, дверь, окошко, кровля — тот же поток, что в волне 1
    rng2 = random.Random(seed * 7919 + 424242)    # детали волны 2 — свой поток, прежняя изба не сдвигается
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
    keys += ["gable", "roof_left", "roof_right", "ridge", "door", "window"]
    keys += [k for k in ("porch", "barge", "smoke") if getattr(A, k) == "on"]
    S = {k: Stage(k, TITLES.get(k, "венец %s" % k[6:]), solo=(k == "mark"), salt=seed * 1009 + i)
         for i, k in enumerate(keys)}

    def put(key, p0, p1, rr, segs, mids, tint, **kw):
        col = g.mixs(light, dark, tint)
        g.add_log(S[key].mb, p0, p1, rr, rng, segs=segs, profile=kw.pop("profile", MIDS_PROFILE), mids=mids,
                  wobble=A.wobble, lump=0.025, taper=0.05, sag=kw.pop("sag", 0.008),
                  col_side=col, col_end=end, col_heart=g.mixs(dark, end, 0.45),
                  col_ring=g.mixs(dark, end, 0.35), cap_rings=A.cap_rings, dome=0.012, **kw)
        S[key].logs += 1
        S[key].log_m += (Vector(p1) - Vector(p0)).length

    def put_seg(key, ax, c1, z, lo, hi, rr, segs, tint, **kw):
        """Бревно вдоль оси ax ('x' или 'y') на линии c1, от lo до hi; кольца вершин — у пересечений с поперечными."""
        ms = [m for m in (a, -a) if lo + 0.15 < m < hi - 0.15]
        P = (lambda t: (t, c1, z)) if ax == "x" else (lambda t: (c1, t, z))
        if rng.random() < 0.5:
            put(key, P(hi), P(lo), rr, segs, [hi - m for m in ms] + [(hi - lo) / 2], tint, **kw)
        else:
            put(key, P(lo), P(hi), rr, segs, [m - lo for m in ms] + [(hi - lo) / 2], tint, **kw)

    def board(key, center, ex, ey, ez, hx, hy, hz, c, ct, cs, mat=True, nw=1):
        g.add_board(S[key].mb, center, ex, ey, ez, hx, hy, hz, c, ct, cs, nw=nw)
        if mat:
            S[key].boards += 1
            S[key].board_m2 += 4 * hx * hy

    def nlog(key, p0, p1, rr, tint, segs=8):
        """Бревно деталей волны 2: свой поток rng2, без колец посередине (дёшево)."""
        col = g.mixs(light, dark, tint)
        g.add_log(S[key].mb, p0, p1, rr, rng2, segs=segs, profile=MIDS_PROFILE, mids=(),
                  wobble=A.wobble, lump=0.025, taper=0.05, sag=0.0,
                  col_side=col, col_end=end, col_heart=g.mixs(dark, end, 0.45),
                  col_ring=g.mixs(dark, end, 0.35), cap_rings=0, dome=0.012)
        S[key].logs += 1
        S[key].log_m += (Vector(p1) - Vector(p0)).length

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
    for k in range(n):
        for sy in (-1, +1):
            e0 = a + r + A.protrude + rng.uniform(-0.06, 0.10)
            e1 = a + r + A.protrude + rng.uniform(-0.06, 0.10)
            put_seg(course_key(k), "x", sy * a, z0 + k * s, -e0, e1, r * rng.uniform(0.96, 1.04), A.segs,
                    rng.uniform(0.0, 0.38))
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
                    if j == A.window_course + 1:
                        gaps.append(win_gap)
                n0 = len(S[key].mb.V)
                for ya, yb in cut(-e0, e1, gaps):
                    put_seg(key, "y", sx * a, zc, ya, yb, rr, max(8, A.segs - 2) if gable else A.segs, tint)
                if not jit and A.gable_cut == "slope":
                    slope_cut(S[key].mb, n0)
            j += 1

    # ---- дверь: три плахи в проёме, порог — нерезаный венец под ней
    z_lo = z0 + 0.5 * s + r - 0.01
    z_hi = z0 + (A.door_courses + 0.5) * s + r - 0.02
    dw = A.door_w
    for i in range(3):
        pw = dw / 3
        col = g.mixs(dark, light, rng.uniform(0.22, 0.42))
        board("door", (-a - 0.02, yd + dw / 2 - pw * (i + 0.5), (z_hi + z_lo) / 2),
              (0, -1, 0), (0, 0, 1), (-1, 0, 0), pw / 2 * 1.02, (z_hi - z_lo) / 2, 0.045, 0.012, col, g.mixs(col, dark, 0.4))
    # ---- волоковое окошко: тёмный проём и сдвинутая заслонка
    zw = z0 + (A.window_course + 0.5) * s
    board("window", (-a + 0.10, yw, zw), (0, -1, 0), (0, 0, 1), (-1, 0, 0),
          A.window_w / 2 - 0.02, s * 0.46, 0.03, 0.01, inter, inter, mat=False)
    board("window", (-a - 0.04, yw - A.window_w * 0.30, zw), (0, -1, 0), (0, 0, 1), (-1, 0, 0),
          A.window_w * 0.33, s * 0.46, 0.035, 0.012, g.mixs(dark, light, 0.3), g.mixs(dark, light, 0.1))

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
    # охлупень — бревно по коньку, чуть провисшее
    ridge_z = z_ridge_u + 0.09
    g.add_log(S["ridge"].mb, (-Lx / 2 - 0.30, 0, ridge_z), (Lx / 2 + 0.30, 0, ridge_z), 0.20, rng,
              segs=max(8, A.segs - 2), profile=MIDS_PROFILE, mids=[Lx * k / 6 - Lx / 2 for k in range(1, 6)],
              wobble=0.008, sag=0.05, col_side=g.mixs(light, dark, 0.15), col_end=end,
              col_heart=g.mixs(dark, end, 0.45), col_ring=g.mixs(dark, end, 0.35), cap_rings=0, dome=0.012)
    S["ridge"].logs += 1
    S["ridge"].log_m += Lx + 0.60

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
                g.add_ribbon(S["barge"].mb, top, bot, (1, 0, 0), 0.018, col, col)
                S["barge"].boards += 1
                S["barge"].board_m2 += y_end * (d0 + amp / 2)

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
              hb - 2 * th + 0.005, 0.01, 0.004, inter, inter, mat=False)

    # разметка: четыре колышка по углам (снаружи выпусков). Шнура нет: линия в 1–2 пикселя мерцает
    # с камеры игры; границу площадки показывает голая земля (plot) — карта натоптанности земли
    dm = a + 0.75
    plot_half = dm + 0.6
    stake = g.mixs(light, end, 0.35)
    for sx in (-1, 1):
        for sy in (-1, 1):
            board("mark", (sx * dm, sy * dm, 0.20), (1, 0, 0), (0, 1, 0), (0, 0, 1), 0.035, 0.035, 0.28, 0.025,
                  stake, stake, mat=False)
            S["mark"].stakes += 1

    keys = [k for k in keys if S[k].mb.F]
    groups = [S[k].mb for k in keys]
    for m in groups:                      # поворот на 90° вокруг Z: (x,y) -> (-y,x)
        m.V = [Vector((-v.y, v.x, v.z)) for v in m.V]

    errs = sum(g.manifold_errors(m) for m in groups)
    vol_min = min(g.signed_volume(m) for m in groups)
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
    nodes = ["%s_st%02d_%s" % (name, i, k) for i, k in enumerate(keys)]
    objs = [root] + [g.make_object(nd, S[k].mb, mat, root, uv=tex) for nd, k in zip(nodes, keys)]

    fin = [S[k].mb for k in keys if k != "mark"]
    allv = [v for m in fin for v in m.V]
    lo = [min(v[i] for v in allv) for i in range(3)]
    hi = [max(v[i] for v in allv) for i in range(3)]
    part = lambda ks: sum(S[k].mb.tris() for k in ks if k in keys)
    walls_k = ["base"] + ["course%d" % c for c in range(1, n)] + ["gable"]
    by_part = dict(walls=part(walls_k), roof=part(["roof_left", "roof_right", "ridge"]), fit=part(["door", "window"]),
                   porch=part(["porch"]), barge=part(["barge"]), smoke=part(["smoke"]), mark=part(["mark"]))
    stats = dict(
        name=name, seed=seed,
        params={k: v for k, v in vars(A).items() if k not in ("out", "previews", "preview", "seeds", "stages")},
        triangles=sum(m.tris() for m in fin), triangles_with_mark=sum(m.tris() for m in groups),
        triangles_by_part=by_part, triangles_by_stage={nd: S[k].mb.tris() for nd, k in zip(nodes, keys)},
        porch_roof=porch_roof, vertices=len(allv), gable_logs=gable_logs,
        bbox_size_m=[round(hi[i] - lo[i], 3) for i in range(3)],
        bbox_min_m=[round(x, 3) for x in lo], bbox_max_m=[round(x, 3) for x in hi],
        hash_positions_faces=hpos, hash_vertex_colors=hcol,
        manifold_bad_edges=errs, min_signed_volume_m3=round(vol_min, 5),
        ao_min=round(min(min(k) for k in ao), 3),
        color_min_linear=round(min(min(c) for m in groups for c in m.C), 4),
        seconds=dict(geometry=round(t1 - t0, 2), ao=round(t2 - t1, 2)))

    tot_lm = sum(S[k].log_m for k in keys) or 1.0
    tot_bm = sum(S[k].board_m2 for k in keys) or 1.0
    cl = cb = 0.0
    st_list = []
    for i, k in enumerate(keys):
        St = S[k]
        cl += St.log_m
        cb += St.board_m2
        zs = [v.z for v in St.mb.V]
        kind = "+".join(x for x, c in (("брёвна", St.logs), ("доски", St.boards)) if c) or "нет"
        st_list.append(dict(n=i, node=nodes[i], key=k, title=St.title, material=kind,
                            logs=St.logs, log_m=round(St.log_m, 2), boards=St.boards, board_m2=round(St.board_m2, 2),
                            stakes=St.stakes, triangles=St.mb.tris(), z_m=[round(min(zs), 3), round(max(zs), 3)],
                            logs_share_after=round(cl / tot_lm, 4), boards_share_after=round(cb / tot_bm, 4),
                            visible=[nodes[j] for j in visible_upto(i, keys.index("ridge") - 1)]))
    doc = dict(
        model=name, glb=name + ".glb", seed=seed, porch_roof=porch_roof,
        rule=("Стадии идут по порядку n. Стадия n готова, когда подвезено и сработано не меньше logs_share_after "
              "брёвен и boards_share_after досок (доли — по длине брёвен и площади досок самой модели). Видны узлы "
              "из visible последней готовой стадии. Узел стадии, которая строится сейчас, можно открывать снизу "
              "вверх в пределах z_m. Разметка (stakes — колышки) — не материал, стоит до кровли. Под стройкой — "
              "выровненная площадка голой земли (plot), её рисует карта натоптанности земли, а не модель."),
        plot=dict(half_m=round(plot_half, 2), shape="квадрат со скруглёнными углами вокруг колышков"),
        totals=dict(logs=sum(S[k].logs for k in keys), log_m=round(tot_lm, 2), boards=sum(S[k].boards for k in keys),
                    board_m2=round(tot_bm, 2), triangles=stats["triangles"],
                    triangles_with_mark=stats["triangles_with_mark"]),
        stages=st_list)
    return root, objs, stats, doc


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
    ap.add_argument("--window-course", dest="window_course", type=int, default=4)
    ap.add_argument("--roof", default="dark")
    ap.add_argument("--porch", choices=("on", "off"), default="on")
    ap.add_argument("--porch-depth", dest="porch_depth", type=float, default=1.1)
    ap.add_argument("--porch-roof", dest="porch_roof", choices=("auto", "on", "off"), default="off",
                    help="навес над крыльцом; по умолчанию нет: с камеры игры (55° сверху) он закрывает дверь")
    ap.add_argument("--barge", choices=("on", "off"), default="on")
    ap.add_argument("--smoke", choices=("on", "off"), default="on")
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
    ap.add_argument("--stages", default="izba_build_stages.png",
                    help="лист стройки первой избы с камеры игры: все стадии по порядку и середины трёх стадий "
                         "(обрезка по высоте), на голой площадке; имя PNG в --previews; пусто — без него")
    A = ap.parse_args(g.script_args())
    A.grain = wt.LEVELS[A.grain] if A.grain in wt.LEVELS else max(0.0, min(1.0, float(A.grain)))
    os.makedirs(A.out, exist_ok=True)
    os.makedirs(A.previews, exist_ok=True)
    seeds = [int(x) for x in A.seeds.split(",") if x]
    jobs = [(sd, A, "bld_izba_s%d" % sd) for sd in seeds]
    if A.variants:                        # история: снимок решения волны 1 (izba_variants.png)
        w1 = dict(porch="off", barge="off", smoke="off", grain=0.0, roof_split=1, gable_cut="step")
        presets = [dict(w1, courses=9, height=2.7, pitch=34.0, nboards=10, door_w=0.85, window_w=0.55),
                   dict(w1, roof="silver", courses=10, height=3.0, pitch=30.0, nboards=10),
                   dict(w1)]   # третья — выбранная владельцем 29.11 (тогда — по умолчанию)
        A.grain = 0.0
        A.stages = ""                     # история: лист стройки главной избы не трогаем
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
    roots, docs = [], []
    for sd, Ai, name in jobs:
        root, objs, st, doc = build_izba(Ai, sd, mat, name)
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
              "minvol", st["min_signed_volume_m3"], "stages", len(doc["stages"]))
        roots.append(root)
        docs.append(doc)
    if not A.no_render:
        t = time.perf_counter()
        for ob in bpy.data.objects:       # разметка в готовой избе не видна
            if ob.name.endswith("_mark"):
                ob.hide_render = True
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
        if A.stages:
            # лист стройки, как в «ВиМ»: площадку размечают и ровняют, дом растёт снизу вверх по стадиям;
            # у трёх стадий есть и середина — стадия открыта до половины высоты (в игре так режет шейдер)
            t = time.perf_counter()
            doc, nc = docs[0], jobs[0][1].courses
            st = doc["stages"]
            idx = {x["key"]: x["n"] for x in st}
            mid = {idx[course_key(max(1, nc // 2 - 1))], idx["gable"], idx["roof_left"]}
            plot = g.plot_object(doc["plot"]["half_m"])
            fdir = os.path.join(A.out, "stage_frames")
            os.makedirs(fdir, exist_ok=True)
            seq = []
            for x in st:
                seq += ([(x["n"], 0.5)] if x["n"] in mid else []) + [(x["n"], None)]
            paths = []
            for fi, (n, frac) in enumerate(seq):
                vis = set(st[n]["visible"]) if frac is None else set(st[max(0, n - 1)]["visible"]) | {st[n]["node"]}
                for x in st:
                    bpy.data.objects[x["node"]].hide_render = x["node"] not in vis
                ob = bpy.data.objects[st[n]["node"]]
                keep = ob.data.materials[0]
                if frac is not None:
                    z0, z1 = st[n]["z_m"]
                    ob.data.materials[0] = g.clip_material(keep, z0 + frac * (z1 - z0))
                pth = os.path.join(fdir, "%s_frame%02d.png" % (doc["model"], fi + 1))
                g.render_png(pth, target=(0, -0.45, 1.4), half_width=7.4, az=24.0, el=55.0, res=(256, 192),
                             engine=A.engine, samples=32)
                ob.data.materials[0] = keep
                paths.append(pth)
                print("FRAME", fi + 1, st[n]["node"], "середина" if frac is not None else "готова")
            info = g.compose_png(paths, 6, os.path.join(A.previews, A.stages))
            plot.hide_render = True
            print("STAGES frames", len(paths), info, "seconds", round(time.perf_counter() - t, 2))
        if A.grain_previews and sheet is not None:
            # три силы фактуры на первой избе: крупно и с камеры игры; кадры по отдельности — <out>/grain_frames
            t = time.perf_counter()
            lv = (("weak", wt.LEVELS["weak"]), ("medium", wt.LEVELS["medium"]), ("strong", wt.LEVELS["strong"]))
            infos = [wt.build_sheet(os.path.join(A.out, "tex"), A.tex_size, gv) for _, gv in lv]
            mats = [g.make_material_tex("mat_wood_" + nm, inf["col"], inf["nrm"]) for (nm, _), inf in zip(lv, infos)]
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
