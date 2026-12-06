"""Земля для крыла моделей «Вотчины» (проба 29.11.2026, docs/визуальный стиль.md §13).

Участок с рельефом; слои (трава, земля, грязь, пашня, снег) смешиваются по высоте, а не
плоской маской. Карта следов — как в игре: вмятина, валик, примятость травы, натоптанность.
Следы штампуются (мягкая кожаная обувь горожан — поршни и сапоги без каблука; копыто, колесо, полоз),
затягиваются со временем, из многих
шагов протаптывается тропа. Пучки травы и камешки — маленькие гладкие формы.

Поля считаются numpy (идёт в составе Blender) на сетке пикселей; сетка Blender и картинки
собираются из массивов через foreach_set, без bpy.ops. Ничего чужого и из сети.
Одно зерно — те же массивы и та же сетка (хэши в отчёте пробы).
"""
import hashlib
import math
import os
from collections import Counter

import numpy as np
import bpy
from mathutils import Vector

from vgeo import draw_label, hexs, lin, load_png, save_png_small, thumb  # картинки превью — общие с избой

TAU = 2.0 * math.pi
LN2 = math.log(2.0)

# ---------------------------------------------------------------- палитра земли
# Визуальный стиль §4 и разведка 08, приложение Б; «прикидка» — своё, на утверждение.
GPAL = {
    "grass": "#759A52",        # трава летом (поправка Б)
    "grass_shade": "#5E7F45",  # трава в тени (§4)
    "grass_light": "#9BBF6A",  # листва берёзы (§4) — кончики пучков, светлые пятна
    "grass_dry": "#A39A5E",    # подсохшая трава на бугорках (прикидка)
    "grass_worn": "#8C8253",   # вытертая трава у тропы (прикидка)
    "earth": "#9C7C58",        # земля и дорога (проба Б)
    "earth_dark": "#7F6448",   # земля в ложбинке, сырая (прикидка)
    "mud": "#5F4936",          # грязь у лужи (прикидка)
    "plow": "#6B5140",         # пашня (проба Б)
    "plow_top": "#806650",     # гребень борозды, подсохший (прикидка)
    "stone": "#ADA8A0",        # камень (поправка Б)
    "water": "#3F7D93",        # вода (§4)
    "snow": "#EEF3F7",         # снег (§4)
    "snow_shade": "#BFCFDC",   # тень на снегу (§4)
    "snow_packed": "#DCDCD4",  # укатанный снег (прикидка)
    "straw": "#EADBA8",        # солома (поправка Б) — сухие стебли из-под снега
    "ice": "#C6DAE3",          # лёд (прикидка)
}


def col(name):
    return np.array(lin(hexs(GPAL[name])), np.float32)


def sstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def qhash(*arrs, q=1e-4):
    """Хэш массивов после округления до q — для проверки «одно зерно — тот же результат»."""
    h = hashlib.sha256()
    for a in arrs:
        h.update(np.rint(np.asarray(a, np.float64) / q).astype(np.int64).tobytes())
    return h.hexdigest()[:16]


# ---------------------------------------------------------------- сетка пикселей
class Grid:
    """Квадрат S×S м, T×T пикселей; строки — y снизу вверх, столбцы — x (как пиксели Blender)."""

    def __init__(self, size_m=22.0, tex=2816):
        self.S = float(size_m)
        self.T = int(tex)
        self.px = self.T / self.S
        self.c = ((np.arange(self.T) + 0.5) / self.px - self.S / 2).astype(np.float32)
        self.X = np.broadcast_to(self.c[None, :], (self.T, self.T))
        self.Y = np.broadcast_to(self.c[:, None], (self.T, self.T))

    def zeros(self):
        return np.zeros((self.T, self.T), np.float32)

    def idx(self, x, y):
        i = np.clip(np.rint((np.asarray(x) + self.S / 2) * self.px - 0.5).astype(np.int64), 0, self.T - 1)
        j = np.clip(np.rint((np.asarray(y) + self.S / 2) * self.px - 0.5).astype(np.int64), 0, self.T - 1)
        return j, i

    def at(self, A, x, y):
        j, i = self.idx(x, y)
        return A[j, i]


# ---------------------------------------------------------------- шум и размытие
_BS = 151.0 / 315.0  # среднее Σw² по оси у кубического B-сплайна: разброс шума известен заранее


def _bs_axis(coord, off, c):
    u = (coord + off) / c
    i = np.floor(u).astype(np.int64)
    f = (u - i).astype(np.float32)
    f2 = f * f
    f3 = f2 * f
    return ((1 - f) ** 3 / 6, (3 * f3 - 6 * f2 + 4) / 6, (-3 * f3 + 3 * f2 + 3 * f + 1) / 6, f3 / 6), i


def noise(G, cell, rng, octaves=1, gain=0.5):
    """Плавный шум: случайная решётка с шагом cell (м), кубический B-сплайн, fBm.
    Среднее 0, разброс около 1 (нормировка постоянной, без подсчёта по данным)."""
    out = np.zeros((G.T, G.T), np.float32)
    coord = (np.arange(G.T, dtype=np.float64) + 0.5) / G.px
    amp, c, var = 1.0, float(cell), 0.0
    for _ in range(octaves):
        n = int(G.S / c) + 6
        g = rng.standard_normal((n, n)).astype(np.float32)
        off = rng.random(2) * c
        wx, ix = _bs_axis(coord, off[0], c)
        wy, iy = _bs_axis(coord, off[1], c)
        row = sum(wx[k][None, :] * g[:, ix + k] for k in range(4))
        val = sum(wy[k][:, None] * row[iy + k, :] for k in range(4))
        out += np.float32(amp) * val
        var += amp * amp
        amp *= gain
        c *= 0.5
    return out / np.float32(_BS * math.sqrt(var))


def _box(a, r, axis):
    pad = [(0, 0), (0, 0)]
    pad[axis] = (r + 1, r)
    c = np.cumsum(np.pad(a, pad, mode="edge"), axis=axis, dtype=np.float64)
    k = 2 * r + 1
    s = c[:, k:] - c[:, :-k] if axis == 1 else c[k:, :] - c[:-k, :]
    return (s / k).astype(np.float32)


def blur(G, a, sigma_m):
    """Три коробки подряд ≈ гаусс с σ = sigma_m (м)."""
    s = sigma_m * G.px
    r = max(1, int(round((math.sqrt(4 * s * s + 1) - 1) / 2)))
    for _ in range(3):
        a = _box(_box(a, r, 0), r, 1)
    return a


# ---------------------------------------------------------------- кривые и раскладка участка
class CurveY:
    """Кривая x = f(y): точка по длине дуги со сдвигом вбок и курс хода (рад, к +y)."""

    def __init__(self, f, y0=-11.5, y1=11.5, n=6000):
        self.f = f
        ys = np.linspace(y0, y1, n)
        xs = f(ys)
        self.ys = ys
        self.s = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(xs), np.diff(ys)))])
        self.length = float(self.s[-1])

    def slope(self, y):
        e = 1e-3
        return (self.f(y + e) - self.f(y - e)) / (2 * e)

    def at(self, s, lateral=0.0):
        y = float(np.interp(s, self.s, self.ys))
        x = float(self.f(y))
        k = float(self.slope(y))
        n = math.hypot(k, 1.0)
        return x + lateral / n, y - lateral * k / n, math.atan2(1.0, k)


class Plot:
    """Раскладка пробы (x вправо, y от камеры вдаль): ложбинка с лужицей слева, тропа
    в обход лужицы, полевая дорога с колеями справа, за ней край пашни с межой."""

    def __init__(self):
        px = -4.3
        self.puddle = (px, float(self.hollow_y(px)))
        py = self.puddle[1]
        self.path = CurveY(lambda y: -4.6 + 0.12 * y + 1.55 * np.exp(-((y - py) / 2.2) ** 2))
        self.road = CurveY(self.road_x)

    @staticmethod
    def hollow_y(x):
        return 1.6 + 0.22 * x + 0.5 * np.sin(0.35 * x + 0.4)

    @staticmethod
    def road_x(y):
        return 2.4 + 0.45 * np.sin(0.22 * y + 0.6)

    @staticmethod
    def field_x(y):
        return Plot.road_x(y) + 1.75 + 0.15 * np.sin(0.5 * y + 1.0)


# цепочки шагов через луг: (подпись, обувь, откуда, куда, изгиб, сколько часов назад)
SUMMER_CHAINS = (
    ("поршни, 1 ч", "porshen", (-4.0, -3.2), (4.3, 0.2), 0.35, 1.0),
    ("сапоги, 14 ч", "sapog", (-3.0, 5.2), (1.55, 3.9), -0.3, 14.0),
    ("поршни, 30 ч", "porshen", (-1.8, -6.0), (1.5, -3.6), 0.25, 30.0),
)
WINTER_CHAINS = (
    ("поршни, 1 ч", "porshen", (-4.0, -3.2), (4.3, 0.2), 0.35, 1.0),
    ("сапоги, 45 ч (до снегопада)", "sapog", (-3.0, 5.2), (1.55, 3.9), -0.3, 45.0),
    ("поршни, 8 ч", "porshen", (-1.8, -6.0), (1.5, -3.6), 0.25, 8.0),
)
# глубина отпечатка (м) на мягкости 1: летом земля, зимой снег
DEPTH_SUMMER = {"porshen": 0.022, "sapog": 0.024, "hoof": 0.030, "wheel": 0.030}
DEPTH_WINTER = {"porshen": 0.060, "sapog": 0.070, "hoof": 0.080, "runner": 0.035}
RUT_BAND = {-1: (-1.05, -0.25), 1: (0.25, 1.05)}

# силы детализации: разброс цвета, сила рельефа, мягкость перехода слоёв, видимость вмятин,
# затенение в щелях, пучки травы, камешки, рост пучков
LEVELS = {
    "soft": dict(cv=0.45, clump=0.2, bump=0.35, depth=0.30, dentk=0.75, cav=0.55, tufts=120, pebbles=0, tuft_h=0.9),
    "medium": dict(cv=0.80, clump=0.55, bump=0.85, depth=0.17, dentk=1.00, cav=1.00, tufts=700, pebbles=50, tuft_h=1.0),
    "rich": dict(cv=1.00, clump=0.9, bump=1.30, depth=0.10, dentk=1.25, cav=1.25, tufts=1800, pebbles=180, tuft_h=1.1),
}


# ---------------------------------------------------------------- основа: рельеф и маски
class Base:
    pass


def base_fields(G, plot, seed):
    rng = np.random.default_rng([seed, 1])
    B = Base()
    X, Y = G.X, G.Y
    H = 0.12 * noise(G, 4.5, rng, 2) + 0.03 * noise(G, 1.3, rng, 2)            # бугорки
    hol = (0.36 * sstep(4.5, -2.0, X) * sstep(-10.5, -6.5, X)
           * np.exp(-((Y - plot.hollow_y(X)) / 1.4) ** 2))                      # ложбинка, замкнутая слева
    px, py = plot.puddle
    wob = 1.0 + 0.12 * noise(G, 0.9, np.random.default_rng([seed, 2]), 1)      # неровный берег, одно тело
    bowl = np.exp(-(((X - px) / 1.05) ** 2 + ((Y - py) / 0.8) ** 2) / wob ** 2)   # чаша лужицы
    H = H - hol - 0.16 * bowl
    u = X - plot.field_x(Y)                                                     # от края пашни
    B.field = sstep(-0.10, 0.10, u)
    ph = TAU * (u + 0.05 * noise(G, 0.9, rng, 1)) / 0.62
    B.ridge = ((0.5 + 0.5 * np.cos(ph)) ** 1.6).astype(np.float32)              # борозды, шаг 0,62 м
    B.meza = (np.exp(-((u + 0.35) / 0.30) ** 2) * (1 - B.field)).astype(np.float32)
    H = H + B.field * (0.045 * (B.ridge - 0.45)) + 0.025 * B.meza                # гребни и межа
    H = H - 0.015 * np.exp(-((X - plot.road_x(Y)) / 0.9) ** 2)                   # дорога чуть ниже
    B.H = H.astype(np.float32)
    # уровень воды: дно чаши + 5 см, но ниже краёв прямоугольника воды
    hx, hy = 1.6, 1.3
    j0, i0 = G.idx(px - hx, py - hy)
    j1, i1 = G.idx(px + hx, py + hy)
    win = B.H[j0:j1 + 1, i0:i1 + 1]
    rim = min(win[0].min(), win[-1].min(), win[:, 0].min(), win[:, -1].min())
    B.zw = float(min(win.min() + 0.05, rim - 0.012))
    B.water_rect = (px, py, hx, hy)
    B.wet = sstep(B.zw + 0.06, B.zw + 0.004, B.H)
    conc = blur(G, B.H, 0.9) - B.H
    B.conc_n = np.clip(conc / 0.06, 0, 1)
    B.convex = np.clip(-conc / 0.05, 0, 1)
    B.hol_n = np.clip(hol / 0.2, 0, 1).astype(np.float32)
    B.n_clump = noise(G, 0.16, rng, 2)   # пучки травы
    B.n_fine = noise(G, 0.045, rng, 1)
    B.n_clod = noise(G, 0.05, rng, 2)    # комья
    B.n_patch = noise(G, 1.2, rng, 2)    # пятна
    B.n_big = noise(G, 3.5, rng, 2)
    B.n_dry = noise(G, 0.7, rng, 1)
    B.n_drift = noise(G, 2.0, rng, 2)    # снежные надувы
    B.n_snow = noise(G, 0.08, rng, 1)
    return B


# ---------------------------------------------------------------- отпечатки
# длина, ширина, заострение носка, перехват, пятка, носок (подушка стопы), форма края
SOLE = {
    # Город XII века ходил в мягкой кожаной обуви без каблука: мягкие туфли, поршни, мягкие сапоги; каблук —
    # не раньше конца XIV века, лаптей в городских слоях нет, узкий «клювом» нос — мода XV века
    # (разведка 4 — 02; владелец 06.12: лаптей нет, у всех мягкая кожаная обувь). След — ровная мягкая
    # подошва по стопе, 23–26 см: пятка и носок одной глубины, без каблука, плетёнки и гвоздей (справка,
    # «Обувь»); самопроверка — sole_check. До 06.12 пятка была глубже носка: у сапога на 10 %, у поршня на 4 %.
    "porshen": (0.25, 0.100, 0.20, 0.10, 0.28, 0.28, 2.6),   # поршень, мягкая туфля: подошва по стопе
    "sapog": (0.255, 0.094, 0.30, 0.16, 0.29, 0.29, 2.4),    # мягкий сапог: чуть уже, носок мягкий
}
SOLE_EVEN = 0.03    # пятка и носок одной глубины: пики вмятины расходятся не больше чем на 3 %
SOLE_FLAT = 0.01    # дно без рисунка: по всей подошве, у края тоже, след отходит от ровного не больше 1 % глубины
SOLE_BENDS = 3      # вдоль стопы только пятка, свод и носок: три перегиба глубины
SOLE_STEP = 0.002   # м: сетка замера свежего следа
SOLE_REPORT = {}    # итог sole_guard: проверка идёт один раз, при первой карте следов (Trails.__init__)
_SOLE_BUSY = []     # идёт замер: карта следов самого замера проверку не зовёт


def sole_halfwidth(sole, t):
    """Полуширина подошвы в точке t (−1 пятка … +1 носок), м."""
    L, W, tp, wa = sole[:4]
    tt = np.clip((t + 1) / 2, 0, 1)
    hw = (W / 2) * (0.80 + 0.20 * tt) * (1 - wa * np.exp(-((t + 0.1) / 0.28) ** 2))
    return np.maximum(hw * (1 - tp * np.clip((t - 0.35) / 0.65, 0, 1) ** 1.5), 0.004)


def sole_frame(sole, u, v):
    """Координаты подошвы: t — вдоль стопы (−1 пятка … +1 носок), d — доля пути от середины к краю (1 — край)."""
    t = u / (sole[0] / 2)
    hw = sole_halfwidth(sole, t)
    pw = sole[6]
    return t, (np.abs(t) ** pw + np.abs(v / hw) ** pw) ** (1.0 / pw)


def sole_edge(d, soften=0.0):
    """Край подошвы: 1 на дне (d ≤ 0,8), плавно к 0 у края (d = 1); затянутый след — шире и мягче."""
    return sstep(1.0 + 0.30 * soften, 0.8 - 0.45 * soften, d)


def sole_pads(sole, t):
    """Глубина вдоль стопы: пятка, свод, носок (sole[4], sole[5] — пятка и носок)."""
    hp, bp = sole[4], sole[5]
    return np.minimum(0.62 + hp * np.exp(-((t + 0.62) / 0.28) ** 2) + bp * np.exp(-((t - 0.42) / 0.32) ** 2), 1.0)


def shape_sole(kind, u, v, soften=0.0, sole=None):
    """soften 0..1 — насколько след затянулся: край шире и мягче. sole — свои числа вместо SOLE[kind].
    Ровная подошва — край × глубина вдоль стопы: sole_check мерит напечатанный след против этого произведения."""
    sole = sole or SOLE[kind]
    t, d = sole_frame(sole, u, v)
    prof = sole_edge(d, soften) * sole_pads(sole, t)
    ring = np.exp(-((d - 1.12 - 0.10 * soften) / (0.13 + 0.15 * soften)) ** 2) * (d > 0.92)
    return prof, ring


def weave(u, v, wv=0.3):
    """Плетёнка лаптя — только для подсадок sole_guard: в игре лаптей нет."""
    k = TAU / 0.036
    return 1 - wv * (0.5 + 0.5 * np.sin((u + v) * k)) * (0.5 + 0.5 * np.sin((u - v) * k))


def sole_print(kind, pattern=None, depth=0.02, step=SOLE_STEP):
    """Свежий след одного шага, напечатанный Trails.stamp на малой сетке (2 мм): вмятина P[вдоль, поперёк] и рамка
    подошвы t, d тех же точек. pattern(u, v, t, d) — множитель напечатанного следа (подсадки)."""
    sole = SOLE[kind]
    n = int(round((sole[0] + 0.5) / step))           # окно штампа — 0,2 м вокруг точки
    G = Grid(n * step, n)
    _SOLE_BUSY.append(kind)
    try:
        tr = Trails(G)
    finally:
        _SOLE_BUSY.pop()
    x = y = float(G.c[n // 2])                        # середина пикселя: замер поперёк симметричен
    tr.stamp(kind, x, y, 0.0, depth)                  # курс 0: вдоль стопы — x, поперёк — y
    u32, v32 = G.c - np.float32(x), G.c - np.float32(y)
    t, d = sole_frame(sole, u32[:, None], v32[None, :])   # те же числа, что у штампа
    P = tr.dent.T.astype(np.float64)
    t = np.broadcast_to(t, P.shape).astype(np.float64)
    d = d.astype(np.float64)
    if pattern is not None:
        P = P * pattern(u32.astype(np.float64)[:, None], v32.astype(np.float64)[None, :], t, d)
    return P, t, d


def sole_measure(P, t, d):
    """Замер напечатанного следа (см. sole_check): пятка, носок, even, flat, bends."""
    E = np.broadcast_to(sole_edge(d), P.shape)
    top = float(P.max())
    heel, toe = float(P[t < -1 / 3].max()), float(P[t > 1 / 3].max())
    even = abs(heel - toe) / max(heel, toe)
    w = (E * E).sum(1)
    rows = w > 1e-9 * w.max()                         # ряды поперёк стопы, где есть дно
    A = (P[rows] * E[rows]).sum(1) / w[rows]          # глубина ряда: лучшая A · край
    R = P[rows] - A[:, None] * E[rows]                # чего ровная подошва не объясняет: рисунок, перекос, гвозди
    flat = float((R.max(1) - R.min(1)).max()) / top
    dA = np.diff(A)
    s = np.sign(dA[np.abs(dA) > 1e-6 * top])
    bends = int((s[1:] != s[:-1]).sum())
    return heel, toe, even, flat, bends


def sole_check(kind, pattern=None):
    """Ровная мягкая подошва (справка, «Обувь») по свежему следу, напечатанному Trails.stamp на сетке 2 мм:
    even — пятка против носка: пик вмятины в задней трети стопы против пика в передней, доля от большего;
    flat — по всей подошве, край тоже: след за вычетом ровной подошвы (в каждом ряду поперёк стопы — лучшая
    глубина × край sole_edge), размах остатка в ряду — доля глубины: ловит рисунок, гвозди, рубчики, перекос;
    bends — перегибы глубины рядов вдоль всей стопы: пятка, свод, носок — три, рябь и рубчики дают больше.
    pattern(u, v, t, d) — множитель напечатанного следа (подсадки)."""
    P, t, d = sole_print(kind, pattern)
    heel, toe, even, flat, bends = sole_measure(P, t, d)
    bad = [k for k, b in (("even", even > SOLE_EVEN), ("flat", flat > SOLE_FLAT), ("bends", bends > SOLE_BENDS)) if b]
    return dict(heel_mm=round(heel * 1000, 3), toe_mm=round(toe * 1000, 3), even=round(even, 4), flat=round(flat, 4),
                bends=bends, bad=bad, verdict="ok" if not bad else "мимо")


def edge_check(edge=None):
    """Край без рисунка: дно ровное (1 до d = 0,75), к краю только вниз, за краем 0. Замер берёт край за образец
    ровной подошвы, поэтому чашу или рубец в самом крае он бы не увидел — их ловит эта проверка. Скат края
    (d 0,75–1) — форма края: любой, лишь бы вниз без бугров."""
    dd = np.linspace(0.0, 1.3, 1301)
    e = np.asarray((edge or sole_edge)(dd), np.float64)
    return bool(np.abs(e[dd <= 0.75] - 1.0).max() < 1e-9 and abs(e[-1]) < 1e-9 and (np.diff(e) <= 1e-12).all())


def sole_plants(sole):
    """Подсадки числами решения (справка, «Обувь»; 06.12), записанными прямо, а не от порогов: у каждого порога
    пара — чуть внутри «в порядке», чуть снаружи «мимо»; и порча рисунком. (имя, что обязано поймать, множитель);
    None — след обязан пройти чисто."""
    def heel(a):                                      # пятка глубже на долю a, носок как был
        return lambda u, v, t, d: 1.0 + a * sstep(1 / 3, -1 / 3, t)

    def tilt(a):                                      # перекос поперёк: от края до края на долю a
        return lambda u, v, t, d: 1.0 + 0.5 * a * v / sole_halfwidth(sole, t)

    return (
        ("пятка глубже носка на 2,5 % — в порядке", None, heel(0.025)),
        ("пятка глубже носка на 3,2 % — мимо", "even", heel(0.032)),
        ("перекос поперёк 1 % от края до края — в порядке", None, tilt(0.01)),
        ("перекос поперёк 1,5 % от края до края — мимо", "flat", tilt(0.015)),
        ("рябь только вдоль: 1 см, 0,5 % — мимо", "bends",
         lambda u, v, t, d: 1.0 + 0.005 * np.sin(TAU * u / 0.01)),
        ("бугорок в своде 1 % — мимо", "bends",
         lambda u, v, t, d: 1.0 + 0.01 * np.exp(-((t + 0.12) / 0.04) ** 2)),
        ("задник пятки вдавлен: четвёртый перегиб — мимо", "bends",
         lambda u, v, t, d: 1.0 + 2.0 * sstep(-0.85, -1.0, t)),
        ("плетёнка 2 % — мимо", "flat", lambda u, v, t, d: weave(u, v, 0.02)),
        ("гвозди по краю 3 % — мимо", "flat",
         lambda u, v, t, d: 1.0 + 0.03 * np.exp(-((d - 0.9) / 0.03) ** 2) * np.maximum(np.cos(TAU * u / 0.025), 0) ** 16),
        ("рубчики по краю: шаг 3,6 см, 4 % — мимо", "flat",
         lambda u, v, t, d: 1.0 + 0.04 * sstep(0.7, 0.8, d) * np.sin(TAU * u / 0.036)),
    )


def _stamp_weave_check(kind):
    """Подсадка в сам штамп: Trails.stamp дописывает плетёнку 2 % — замер обязан её увидеть (он мерит след штампа)."""
    orig = Trails.stamp

    def stamp(self, kind_, x, y, hd, depth, *a, **kw):
        orig(self, kind_, x, y, hd, depth, *a, **kw)
        self.dent *= weave(self.G.X - np.float32(x), self.G.Y - np.float32(y), 0.02).astype(np.float32)

    Trails.stamp = stamp
    try:
        return sole_check(kind)
    finally:
        Trails.stamp = orig


def sole_guard():
    """Ровная подошва у каждого штампа обуви — до первого шага (зовёт Trails.__init__; ground_probe пришпиливает
    это пустым SOLE_REPORT после первой карты следов). Замер — по следу Trails.stamp; подсадки — sole_plants у
    каждого вида, плетёнка в самом штампе и рубец в крае. Не так — выход с «мимо» (пробы зовут Blender
    с --python-exit-code 1)."""
    if SOLE_REPORT or _SOLE_BUSY:
        return SOLE_REPORT
    _SOLE_BUSY.append("guard")
    try:
        kinds = {k: sole_check(k) for k in SOLE}
        plants = {}
        for k, sole in SOLE.items():
            for name, key, pat in sole_plants(sole):
                r = sole_check(k, pat)
                plants[k + ": " + name] = (not r["bad"]) if key is None else (key in r["bad"])
            plants[k + ": плетёнка 2 % в самом штампе — мимо"] = "flat" in _stamp_weave_check(k)["bad"]
        edge_ok = edge_check()
        plants["край: рубец 3 % на дне у ската (d = 0,7) — мимо"] = not edge_check(
            lambda d: sole_edge(d) * (1 + 0.03 * np.exp(-((d - 0.7) / 0.02) ** 2)))
        plants["край: чаша — середина глубже на 1 % — мимо"] = not edge_check(
            lambda d: sole_edge(d) * (1 - 0.01 * d * d))
    finally:
        _SOLE_BUSY.pop()
    bad = ["%s: %s" % (k, ", ".join(r["bad"])) for k, r in kinds.items() if r["bad"]]
    bad += [] if edge_ok else ["край подошвы: дно не ровное или скат с буграми"]
    bad += ["подсадка «%s» повела себя не так" % k for k, ok in plants.items() if not ok]
    if bad:
        raise SystemExit("мимо: подошва — " + "; ".join(bad))
    SOLE_REPORT.update(kinds=kinds, plants=plants, edge="ok", even_max=SOLE_EVEN, flat_max=SOLE_FLAT,
                       bends_max=SOLE_BENDS, step_m=SOLE_STEP)
    return SOLE_REPORT


def shape_hoof(u, v, soften=0.0):
    d = np.sqrt((u / 0.066) ** 2 + (v / 0.060) ** 2)
    wall = 0.86 + 0.14 * sstep(0.45, 0.85, d)
    back = np.clip(-u / 0.066, 0, 1)
    frog = 1 - 0.30 * back * np.exp(-(v / (0.006 + 0.03 * back)) ** 2)
    prof = sstep(1.0 + 0.30 * soften, 0.8 - 0.45 * soften, d) * wall * frog
    ring = np.exp(-((d - 1.12 - 0.10 * soften) / (0.15 + 0.15 * soften)) ** 2) * (d > 0.92)
    return prof, ring


class Trails:
    """Карта следов, как в игре. dent — вмятина (м), rim — валик (м), press — примятость (0..1),
    wear — натоптанность (0..1, копится с каждым шагом). soft — мягкость поверхности (множитель
    глубины), tau — за сколько часов вмятина затягивается вдвое. Штамп пишет в окно вокруг точки."""

    def __init__(self, G):
        sole_guard()                                   # ровная подошва — до первого шага
        self.G = G
        self.dent, self.rim, self.press, self.wear = G.zeros(), G.zeros(), G.zeros(), G.zeros()
        self.soft = np.ones((G.T, G.T), np.float32)
        self.tau = np.full((G.T, G.T), 24.0, np.float32)
        self.rimk = np.ones((G.T, G.T), np.float32)   # валик: на траве 0, на земле, грязи и снегу 1
        self.press_tau = 5.0
        self.n = Counter()
        self._bands = {}

    def _win(self, x, y, R):
        G = self.G
        fx = (x + G.S / 2) * G.px
        fy = (y + G.S / 2) * G.px
        r = int(R * G.px) + 2
        i0, i1 = max(0, int(fx) - r), min(G.T, int(fx) + r + 1)
        j0, j1 = max(0, int(fy) - r), min(G.T, int(fy) + r + 1)
        if i0 >= i1 or j0 >= j1:
            return None
        return ((slice(j0, j1), slice(i0, i1)),
                G.c[i0:i1][None, :] - np.float32(x), G.c[j0:j1][:, None] - np.float32(y))

    def wear_blob(self, x, y, sigma, amount):
        w = self._win(x, y, 2.5 * sigma)
        if w is None:
            return
        sl, dx, dy = w
        b = amount * np.exp(-(dx * dx + dy * dy) * np.float32(0.5 / (sigma * sigma)))
        self.wear[sl] = 1 - (1 - self.wear[sl]) * (1 - b)
        self.n["wear"] += 1

    def stamp(self, kind, x, y, hd, depth, age_h=0.0, press=1.0, rim=0.15):
        w = self._win(x, y, 0.11 if kind == "hoof" else 0.2)
        if w is None:
            return
        sl, dx, dy = w
        c, s = math.cos(hd), math.sin(hd)
        u = dx * c + dy * s
        v = dy * c - dx * s
        tc = float(self.G.at(self.tau, x, y))
        soften = 1.0 - math.exp(-age_h * LN2 / tc)          # насколько затянулся след в своей точке
        prof, ring = shape_hoof(u, v, soften) if kind == "hoof" else shape_sole(kind, u, v, soften)
        k = np.exp(np.float32(-age_h * LN2) / self.tau[sl]) * self.soft[sl]
        np.maximum(self.dent[sl], (depth * prof) * k, out=self.dent[sl])
        if rim > 0:
            np.maximum(self.rim[sl], (rim * depth * ring) * k * self.rimk[sl], out=self.rim[sl])
        kp = press * math.exp(-age_h * LN2 / self.press_tau)
        if kp > 0.01:
            np.maximum(self.press[sl], kp * np.minimum(1.0, 1.5 * prof + 0.5 * ring), out=self.press[sl])
        self.n[kind] += 1

    def band(self, curve, lo, hi):
        key = (id(curve), lo, hi)
        if key not in self._bands:
            G = self.G
            yv = G.c.astype(np.float64)
            xs = curve.f(yv)
            nn = np.hypot(curve.slope(yv), 1.0)
            i0 = max(0, int((xs.min() + lo + G.S / 2) * G.px) - 2)
            i1 = min(G.T, int((xs.max() + hi + G.S / 2) * G.px) + 3)
            v = ((G.c[i0:i1][None, :].astype(np.float64) - xs[:, None]) / nn[:, None]).astype(np.float32)
            s = np.interp(yv, curve.ys, curve.s).astype(np.float32)
            self._bands[key] = ((slice(0, G.T), slice(i0, i1)), v, s)
        return self._bands[key]

    def track(self, curve, band, offset, width, depth, age_h, wob, wear=0.0, press=1.0, rim=0.1,
              dent=True, kind="wheel"):
        """Колесо или полоз вдоль кривой: полоса ширины width со сдвигом offset от оси."""
        sl, v, s = self.band(curve, *band)
        off = offset + wob[0] * np.sin(s * np.float32(wob[1]) + np.float32(wob[2]))
        dist = np.abs(v - off[:, None])
        hw = width / 2
        if wear > 0:
            g = wear * np.exp(-(dist / np.float32(0.9 * width)) ** 2)
            self.wear[sl] = 1 - (1 - self.wear[sl]) * (1 - g)
        if dent:
            prof = sstep(hw + 0.012, hw - 0.010, dist) * (0.8 + 0.2 * np.cos(np.minimum(dist / hw, 1.0) * (math.pi / 2)))
            k = np.exp(np.float32(-age_h * LN2) / self.tau[sl]) * self.soft[sl]
            np.maximum(self.dent[sl], (depth * prof) * k, out=self.dent[sl])
            if rim > 0:
                ring = np.exp(-((dist - hw - 0.02) / 0.018) ** 2)
                np.maximum(self.rim[sl], (rim * depth * ring) * k * self.rimk[sl], out=self.rim[sl])
            kp = press * math.exp(-age_h * LN2 / self.press_tau)
            if kp > 0.01:
                np.maximum(self.press[sl], kp * np.minimum(1.0, prof * 1.5), out=self.press[sl])
            self.n[kind] += 1

    def stats(self):
        a = 1.0 / self.G.px ** 2
        return dict(stamps=dict(sorted(self.n.items())),
                    dent_max_cm=round(float(self.dent.max()) * 100, 2),
                    rim_max_cm=round(float(self.rim.max()) * 100, 2),
                    path_m2_wear_over_0_5=round(float(np.count_nonzero(self.wear > 0.5)) * a, 1),
                    pressed_m2_over_0_3=round(float(np.count_nonzero(self.press > 0.3)) * a, 1))


def path_walkers(curve, n, every_h, rng, spread=0.13):
    """Прохожие по тропе: один в every_h часов, у каждого свой сдвиг, шаг и обувь."""
    ev = []
    for i in range(n):
        age = (n - i) * every_h - 0.6 * every_h + rng.uniform(0, 0.4 * every_h)
        shoe = "porshen" if rng.random() < 0.5 else "sapog"   # мягкая кожаная обувь (разведка 4 — 02)
        down = rng.random() < 0.5
        off = rng.normal(0, spread)
        step = rng.uniform(0.62, 0.74)
        wa, wf, wp = rng.uniform(0.03, 0.08), rng.uniform(0.3, 0.8), rng.uniform(0, TAU)
        side = 1 if rng.random() < 0.5 else -1
        s = rng.uniform(0, step)
        while s < curve.length:
            lw = side * 0.085 + rng.normal(0, 0.012)
            x, y, hd = curve.at(s, off + wa * math.sin(wf * s + wp) + (-lw if down else lw))
            if down:
                hd += math.pi
            ev.append((age, shoe, x, y, hd - side * 0.10 + rng.normal(0, 0.04)))
            s += step + rng.normal(0, 0.03)
            side = -side
    return ev


def walk_line(p0, p1, bend, step, rng):
    """Цепочка шагов от p0 к p1 с изгибом: (x, y, курс ступни)."""
    x0, y0 = p0
    x1, y1 = p1
    L = math.hypot(x1 - x0, y1 - y0)
    h0 = math.atan2(y1 - y0, x1 - x0)
    nx, ny = math.sin(h0), -math.cos(h0)
    out = []
    s, side = rng.uniform(0, step), (1 if rng.random() < 0.5 else -1)
    while s < L:
        t = s / L
        b = bend * math.sin(math.pi * t)
        hd = h0 - math.atan(bend * math.pi * math.cos(math.pi * t) / L)
        lw = side * 0.085 + rng.normal(0, 0.012)
        out.append((x0 + (x1 - x0) * t + nx * b + math.sin(hd) * lw,
                    y0 + (y1 - y0) * t + ny * b - math.cos(hd) * lw,
                    hd - side * 0.10 + rng.normal(0, 0.04)))
        s += step + rng.normal(0, 0.03)
        side = -side
    return out


def cart_passes(curve, n, every_h, last_h, rng, gauge, hoof_step):
    """Проезды телеги или саней: колея с разбросом, лошадь посередине."""
    passes, hooves = [], []
    for i in range(n):
        age = (n - 1 - i) * every_h + last_h + (rng.uniform(0, 0.3 * every_h) if i < n - 1 else 0.0)
        off = rng.normal(0, 0.03)
        g = gauge + rng.normal(0, 0.012)
        wob = (rng.uniform(0.01, 0.025), rng.uniform(0.15, 0.45), rng.uniform(0, TAU))
        passes.append((age, off, g, wob))
        down = rng.random() < 0.5
        s, k = rng.uniform(0, hoof_step), 0
        while s < curve.length:
            lat = off + wob[0] * math.sin(s * wob[1] + wob[2]) + (0.07 if k % 2 else -0.07) + rng.normal(0, 0.015)
            x, y, hd = curve.at(s, lat)
            hooves.append((age, x, y, hd + (math.pi if down else 0.0)))
            s += hoof_step + rng.normal(0, 0.03)
            k += 1
    return passes, hooves


def _chain_depth(G, tr, chains):
    return {lab: round(float(np.mean([G.at(tr.dent, x, y) for x, y, _ in st])) * 100, 2)
            for lab, _, _, st in chains}


def summer_trails(G, plot, base, seed):
    """Лето: тропа из 240 прохожих за 25 дней, три цепочки шагов разной давности,
    36 проездов телеги за 20 дней (последний 3 ч назад) с копытами посередине."""
    rng = np.random.default_rng([seed, 101])
    tr = Trails(G)
    walk = path_walkers(plot.path, 240, 2.5, rng, spread=0.15)
    chains = [(lab, age, shoe, walk_line(p0, p1, bend, 0.68, rng)) for lab, shoe, p0, p1, bend, age in SUMMER_CHAINS]
    passes, hooves = cart_passes(plot.road, 36, 13.0, 3.0, rng, gauge=1.30, hoof_step=0.42)
    # 1) натоптанность: каждый шаг и проезд добавляет понемногу
    for _, _, x, y, _ in walk:
        tr.wear_blob(x, y, 0.10, 0.03)
    for _, _, _, st in chains:
        for x, y, _ in st:
            tr.wear_blob(x, y, 0.10, 0.03)
    for age, off, g, wob in passes:
        for sd in (-1, 1):
            tr.track(plot.road, RUT_BAND[sd], off + sd * g / 2, 0.075, 0.0, age, wob, wear=0.06, dent=False)
    for _, x, y, _ in hooves:
        tr.wear_blob(x, y, 0.09, 0.05)
    # 2) мягкость и затягивание: трава пружинит (10 ч), земля 60 ч, грязь 120 ч; тропа плотнее
    soil = np.clip(0.40 * base.conc_n + 0.15 * base.hol_n + 1.35 * tr.wear - 0.12, 0, 1)
    dry = (1 - base.field) * (1 - base.wet)
    gr, so, mud = dry * (1 - soil), dry * soil, (1 - base.field) * base.wet
    tr.soft = ((0.6 * gr + 1.0 * so + 1.3 * base.field) * (1 - 0.55 * tr.wear) + 1.8 * mud).astype(np.float32)
    tr.tau = (10 * gr + 60 * so + 120 * mud + 80 * base.field).astype(np.float32)
    tr.rimk = np.clip(1.0 - gr, 0, 1).astype(np.float32)
    # 3) вмятины с поправкой на давность
    for age, shoe, x, y, hd in walk:
        if age < 240:
            tr.stamp(shoe, x, y, hd, DEPTH_SUMMER[shoe], age, rim=0.08)
    for lab, age, shoe, st in chains:
        for x, y, hd in st:
            tr.stamp(shoe, x, y, hd, DEPTH_SUMMER[shoe], age, rim=0.08)
    for age, off, g, wob in passes:
        if age < 300:
            for sd in (-1, 1):
                tr.track(plot.road, RUT_BAND[sd], off + sd * g / 2, 0.075, DEPTH_SUMMER["wheel"], age, wob, rim=0.06)
    for age, x, y, hd in hooves:
        if age < 160:
            tr.stamp("hoof", x, y, hd, DEPTH_SUMMER["hoof"], age, rim=0.08)
    tr.trough = (0.035 * blur(G, tr.wear, 0.035) ** 1.5).astype(np.float32)
    tr.chain_cm = _chain_depth(G, tr, chains)
    tr.chains = [(lab, [(x, y) for x, y, _ in st]) for lab, _, _, st in chains]
    tr.events = dict(walkers=240, path_steps=len(walk), chain_steps=sum(len(c[3]) for c in chains),
                     cart_passes=len(passes), hooves=len(hooves))
    return tr


def winter_trails(G, plot, base, seed, snow_age=30.0):
    """Зима: снег не затягивает следы сам — их заметает снегопад (snow_age часов назад).
    Новые следы — в new, старые (до снегопада) — в old, их потом присыпаем."""
    rng = np.random.default_rng([seed, 301])
    new, old = Trails(G), Trails(G)
    walk = path_walkers(plot.path, 90, 3.0, rng, spread=0.11)
    chains = [(lab, age, shoe, walk_line(p0, p1, bend, 0.66, rng)) for lab, shoe, p0, p1, bend, age in WINTER_CHAINS]
    passes, hooves = cart_passes(plot.road, 24, 11.0, 2.0, rng, gauge=0.95, hoof_step=0.45)
    for _, _, x, y, _ in walk:
        new.wear_blob(x, y, 0.10, 0.04)
    for _, _, _, st in chains:
        for x, y, _ in st:
            new.wear_blob(x, y, 0.10, 0.03)
    for age, off, g, wob in passes:
        for sd in (-1, 1):
            new.track(plot.road, RUT_BAND[sd], off + sd * g / 2, 0.075, 0.0, age, wob, wear=0.07, dent=False)
    for _, x, y, _ in hooves:
        new.wear_blob(x, y, 0.09, 0.04)
    old.wear = new.wear
    soft = (1 - 0.7 * new.wear).astype(np.float32)          # укатанный снег твёрже
    for t in (new, old):
        t.soft = soft
        t.tau = np.full((G.T, G.T), 1e6, np.float32)        # время снег не лечит
        t.press_tau = 1e6
    for age, shoe, x, y, hd in walk:
        if age < 400:
            (new if age < snow_age else old).stamp(shoe, x, y, hd, DEPTH_WINTER[shoe], age, press=0.0, rim=0.3)
    for lab, age, shoe, st in chains:
        for x, y, hd in st:
            (new if age < snow_age else old).stamp(shoe, x, y, hd, DEPTH_WINTER[shoe], age, press=0.0, rim=0.3)
    for age, off, g, wob in passes:
        for sd in (-1, 1):
            (new if age < snow_age else old).track(plot.road, RUT_BAND[sd], off + sd * g / 2, 0.075,
                                                   DEPTH_WINTER["runner"], age, wob, press=1.0, rim=0.25,
                                                   kind="runner")
    for age, x, y, hd in hooves:
        if age < 200:
            (new if age < snow_age else old).stamp("hoof", x, y, hd, DEPTH_WINTER["hoof"], age, press=0.0, rim=0.3)
    both = Trails(G)
    both.dent = np.maximum(new.dent, 0.3 * old.dent)   # как после присыпки в compose_winter (без размытия)
    new.chain_cm = _chain_depth(G, both, chains)
    new.chains = [(lab, [(x, y) for x, y, _ in st]) for lab, _, _, st in chains]
    new.events = dict(walkers=90, path_steps=len(walk), chain_steps=sum(len(c[3]) for c in chains),
                      sled_passes=len(passes), hooves=len(hooves), snowfall_h_ago=snow_age)
    return new, old


# ---------------------------------------------------------------- смешивание по высоте
def height_blend(h, a, depth):
    """Слои с картами высоты h (0..1) и долями a: побеждает тот, что выше (h + a);
    в полосе depth переход мягкий. Земля проступает между пучками, а не по линейке."""
    s = [hi + ai for hi, ai in zip(h, a)]
    m = np.maximum.reduce(s) - np.float32(depth)
    w = [np.maximum(si - m, 0) for si in s]
    tot = w[0].copy()
    for x in w[1:]:
        tot += x
    return [x / tot for x in w]


def clean_weights(G, b, sigma_m=0.05, gamma=4.0):
    """Доли слоёв без крошки: размываем каждую долю (σ), поднимаем в степень и нормируем.
    Островок слоя мельче ~2σ гаснет до лёгкого оттенка, край большого пятна становится мягким."""
    s = [np.maximum(blur(G, x, sigma_m), 0.0) ** np.float32(gamma) for x in b]
    tot = s[0].copy()
    for x in s[1:]:
        tot += x
    tot = np.maximum(tot, np.float32(1e-6))
    return [(x / tot).astype(np.float32) for x in s]


PRESS_TINT = (0.34, 0.26, 0.42)  # примятая трава темнее и оливковее (свежий след читается с камеры)


def compose_summer(G, base, tr, lv):
    cv, bump, dk = lv["cv"], lv["bump"], lv["dentk"]
    f, wet = base.field, base.wet
    soil = np.clip(0.45 * base.conc_n + 0.20 * base.hol_n + 1.35 * tr.wear + 0.18 * base.n_patch - 0.12, 0, 1)
    a = [(1 - f) * (1 - wet) * (1 - soil), (1 - f) * (1 - wet) * soil, (1 - f) * wet, f]
    h = [np.clip(0.56 + 0.20 * base.n_clump, 0, 1),                            # трава
         np.clip(0.42 + 0.12 * base.n_clod, 0, 1),                              # земля
         np.clip(0.30 + 0.05 * base.n_clod, 0, 1),                              # грязь
         np.clip(0.28 + 0.42 * base.ridge + 0.10 * base.n_clod, 0, 1)]          # пашня
    b = clean_weights(G, height_blend(h, a, lv["depth"]), lv.get("clean", 0.05))
    Hf = (b[0] * (h[0] - 0.56) * 0.03 + b[1] * (h[1] - 0.42) * 0.014
          + b[2] * (h[2] - 0.30) * 0.004 + b[3] * (h[3] - 0.5) * 0.02) * bump
    Hg = base.H - tr.trough + dk * (tr.rim - tr.dent) + Hf
    # затенение в щелях: размытие шире отпечатка, чтобы темнело всё дно, а не только край
    cav = np.clip((blur(G, Hg, 0.07) - Hg) / 0.010, 0, 1) * lv["cav"]
    macro = base.convex - base.conc_n          # бугор +, ложбинка −: сверху суше и светлее, внизу сочнее
    tg = np.clip(0.5 + cv * (0.16 * base.n_big + 0.16 * base.n_patch) + lv["clump"] * 0.9 * (h[0] - 0.56)
                 + 0.3 * macro, 0, 1)
    dry = np.clip(cv * 0.22 * base.n_dry + 0.8 * base.convex, 0, 1) * 0.4
    ts = np.clip(0.80 + cv * (0.10 * base.n_clod + 0.12 * base.n_patch) - 0.35 * base.hol_n, 0, 1)
    worn = b[0] * sstep(0.12, 0.6, tr.wear) * 0.55
    presk = tr.press * b[0]
    dd = np.clip(tr.dent / 0.02, 0, 1) * dk
    ddk = dd * (0.22 + 0.15 * (1 - b[0]))
    big = (1 + 0.05 * cv * base.n_big) * (1 + 0.07 * macro)
    P = {k: col(k) for k in ("grass_shade", "grass", "grass_light", "grass_dry", "grass_worn",
                             "earth", "earth_dark", "mud", "plow", "plow_top")}
    alb = np.empty((G.T, G.T, 3), np.float32)
    t2 = np.minimum(2 * tg, 1)
    t3 = 0.5 * np.maximum(2 * tg - 1, 0)
    for ch in range(3):
        gs, gg, gl = P["grass_shade"][ch], P["grass"][ch], P["grass_light"][ch]
        cg = gs + (gg - gs) * t2 + (gl - gg) * t3
        cg = cg + (P["grass_dry"][ch] - cg) * dry
        cs = P["earth_dark"][ch] + (P["earth"][ch] - P["earth_dark"][ch]) * ts
        cm = P["mud"][ch] * (0.92 + 0.08 * base.n_clod)
        cp = (P["plow"][ch] + (P["plow_top"][ch] - P["plow"][ch]) * (0.85 * base.ridge)) * (0.93 + 0.07 * cv * base.n_clod)
        c = b[0] * cg + b[1] * cs + b[2] * cm + b[3] * cp
        c = c + (P["grass_worn"][ch] - c) * worn
        alb[..., ch] = c * (1 - presk * PRESS_TINT[ch]) * (1 - ddk) * (1 - 0.30 * cav) * big
    wl = sstep(base.zw + 0.03, base.zw + 0.003, base.H)          # мокрая полоса у воды
    alb *= (1 - 0.35 * wl)[..., None]
    rough = np.clip(b[0] * 0.9 + b[1] * 0.95 + b[2] * 0.5 + b[3] * 0.97 - 0.35 * dd * wet - 0.3 * wl, 0.2, 1)
    Hm = blur(G, Hg, 0.016)
    return dict(alb=alb, rough=rough, Hg=Hg, Hm=Hm, Hb=Hg - Hm, b=b)


def compose_winter(G, base, new, old, lv):
    cv, bump, dk = lv["cv"], lv["bump"], lv["dentk"]
    ice = sstep(base.zw + 0.02, base.zw - 0.01, base.H)
    depth = np.clip(0.15 + 0.035 * base.n_drift - 0.07 * base.convex + 0.05 * base.hol_n, 0.05, 0.3)
    depth = depth * (1 - ice) + ice * np.clip(0.004 + 0.025 * base.n_patch, 0.0, 0.04)
    dent = np.maximum(new.dent, 0.3 * blur(G, old.dent, 0.04))      # старые следы присыпало
    rim = np.maximum(new.rim, 0.25 * blur(G, old.rim, 0.045))
    wear = new.wear
    trough = 0.06 * blur(G, wear, 0.04) ** 1.3                       # тропа утоптана
    berm = 0.07 * np.clip(blur(G, wear, 0.3) - wear, 0, 1)          # снег откинут к краям
    Hg = blur(G, base.H, 0.12) + depth - trough + berm + dk * (rim - dent) + 0.004 * bump * base.n_snow
    cav = np.clip((blur(G, Hg, 0.04) - Hg) / 0.012, 0, 1) * lv["cav"]
    sn, ss, sp, ed = col("snow"), col("snow_shade"), col("snow_packed"), col("earth_dark")
    tsn = np.clip(0.10 * cv * (0.5 * base.n_drift + 0.5), 0, 0.2)
    pk = sstep(0.15, 0.75, wear)
    blue = np.clip(np.clip(dent / 0.05, 0, 1) * 0.45 * dk + 0.5 * cav, 0, 0.8)
    specks = sstep(1.3, 2.2, base.n_fine) * wear ** 2 * 0.55 * cv
    alb = np.empty((G.T, G.T, 3), np.float32)
    for ch in range(3):
        c = sn[ch] + (ss[ch] - sn[ch]) * tsn
        c = c + (sp[ch] - c) * pk
        c = c + (ss[ch] * 0.9 - c) * blue
        alb[..., ch] = c + (ed[ch] - c) * specks
    rough = np.clip(0.82 - 0.22 * pk - 0.4 * new.press, 0.3, 1)
    Hm = blur(G, Hg, 0.016)
    return dict(alb=alb, rough=rough, Hg=Hg, Hm=Hm, Hb=Hg - Hm, depth=depth, ice=ice)


# ---------------------------------------------------------------- пучки и камешки
def tuft_cands(G, seed, n=40000):
    rng = np.random.default_rng([seed, 201])
    xy = rng.uniform(-G.S / 2 + 0.3, G.S / 2 - 0.3, size=(n, 2))
    return xy, rng.random(n), rng.random((n, 6))


def blades_mesh(base_xyz, dirv, h, lean, r0, c_root, c_tip, S=5, rings=(0.0, 0.35, 0.7), round_tip=False):
    """Травинки: гладкие, сужаются к кончику, клонятся по dirv. Всё массивами.
    round_tip — кончик закруглён (профиль четверть эллипса): пучок мягкий, без колючек."""
    nb = len(h)
    R = len(rings)
    t = np.array(rings + (1.0,), np.float32)
    horiz = (h * np.sin(lean))[:, None] * t[None, :] ** 1.5
    vert = (h * np.cos(lean))[:, None] * t[None, :]
    sp = np.empty((nb, R + 1, 3), np.float32)
    sp[..., 0] = base_xyz[:, None, 0] + dirv[:, None, 0] * horiz
    sp[..., 1] = base_xyz[:, None, 1] + dirv[:, None, 1] * horiz
    sp[..., 2] = base_xyz[:, None, 2] + vert
    th = np.arange(S) * (TAU / S)
    circ = np.stack([np.cos(th), np.sin(th), np.zeros(S)], -1).astype(np.float32)
    rr = r0[:, None] * (np.sqrt(np.maximum(1 - t[None, :R] ** 2, 0)) if round_tip else (1 - t[None, :R]) ** 0.85)
    ring = sp[:, :R, None, :] + circ[None, None, :, :] * rr[:, :, None, None]
    V = np.concatenate([ring.reshape(nb, R * S, 3), sp[:, R:R + 1, :]], axis=1)
    tri = []
    for k in range(R - 1):
        for j in range(S):
            a, b = k * S + j, k * S + (j + 1) % S
            c, d = (k + 1) * S + (j + 1) % S, (k + 1) * S + j
            tri += [(a, b, c), (a, c, d)]
    for j in range(S):
        tri.append(((R - 1) * S + j, (R - 1) * S + (j + 1) % S, R * S))
    tri = np.array(tri, np.int32)
    nv = R * S + 1
    F = (tri[None, :, :] + (np.arange(nb, dtype=np.int32) * nv)[:, None, None]).reshape(-1, 3)
    tc = np.concatenate([np.repeat(t[:R], S), [1.0]]).astype(np.float32) ** 0.8
    C = c_root[:, None, :] + (c_tip - c_root)[:, None, :] * tc[None, :, None]
    return V.reshape(-1, 3), F, C.reshape(-1, 3)


def summer_tufts(G, base, tr, comp, cands, P, seed):
    xy, u, prm = cands
    x, y = xy[:, 0], xy[:, 1]
    p = np.clip(G.at(comp["b"][0], x, y) ** 1.5 * (1 - G.at(tr.wear, x, y)) ** 2 + 0.7 * G.at(base.meza, x, y), 0, 1)
    p = p * (1 - G.at(base.wet, x, y))
    sel = np.nonzero(u < p)[0][:P["tufts"]]
    nt = len(sel)
    if nt == 0:
        return None
    x, y, q = x[sel], y[sel], prm[sel]
    pr, we, mz = G.at(tr.press, x, y), G.at(tr.wear, x, y), G.at(base.meza, x, y)
    z = G.at(comp["Hm"], x, y)
    alb = comp["alb"][G.idx(x, y)]
    K = 7 + (q[:, 0] * 5).astype(np.int64)
    h = (0.09 + 0.11 * q[:, 1]) * P["tuft_h"] * (1 + 0.6 * mz) * (1 - 0.72 * pr) * (1 - 0.5 * we)
    spread = 0.6 + 0.8 * q[:, 2]
    pdir = q[:, 3] * TAU
    tid = np.repeat(np.arange(nt), K)
    r = np.random.default_rng([seed, 203]).random((len(tid), 5))
    ang = r[:, 0] * TAU
    rad = (0.015 + 0.045 * r[:, 1]) * spread[tid]
    prt = pr[tid]
    lean = np.radians(10 + 26 * r[:, 3]) * (1 - prt) + np.radians(62 + 12 * r[:, 3]) * prt
    dang = ang * (1 - prt) + (pdir[tid] + (r[:, 4] - 0.5) * 0.8) * prt
    base_xyz = np.stack([x[tid] + np.cos(ang) * rad, y[tid] + np.sin(ang) * rad, z[tid] - 0.012], -1)
    c_root = alb[tid] * 0.8
    c_tip = (np.minimum(alb[tid] * 1.3, 1.0) * 0.6 + col("grass_light")[None, :] * 0.4) * (1 - 0.25 * prt[:, None])
    V, F, C = blades_mesh(base_xyz, np.stack([np.cos(dang), np.sin(dang)], -1), h[tid] * (0.6 + 0.4 * r[:, 2]),
                          lean, 0.020 + 0.010 * r[:, 2], c_root, c_tip, S=6, rings=(0.0, 0.35, 0.7, 0.9),
                          round_tip=True)
    return V, F, C, nt


def winter_stalks(G, base, wear, comp, cands, seed, count):
    """Сухие стебли из-под снега: где снег тоньше (бугорки) и по меже."""
    xy, u, prm = cands
    x, y = xy[:, 0], xy[:, 1]
    p = np.clip(0.10 + 0.9 * G.at(base.meza, x, y) + 2.5 * (0.13 - G.at(comp["depth"], x, y)), 0, 1)
    p = p * (1 - G.at(wear, x, y)) ** 3 * (1 - G.at(comp["ice"], x, y))
    sel = np.nonzero(u < p)[0][:count]
    nt = len(sel)
    if nt == 0:
        return None
    x, y, q = x[sel], y[sel], prm[sel]
    mz = G.at(base.meza, x, y)
    z = G.at(comp["Hm"], x, y)
    K = 3 + (q[:, 0] * 3).astype(np.int64)
    h = 0.18 + 0.16 * q[:, 1] + 0.12 * mz
    tid = np.repeat(np.arange(nt), K)
    r = np.random.default_rng([seed, 303]).random((len(tid), 4))
    ang = r[:, 0] * TAU
    rad = 0.008 + 0.025 * r[:, 1]
    base_xyz = np.stack([x[tid] + np.cos(ang) * rad, y[tid] + np.sin(ang) * rad, z[tid] - 0.03], -1)
    st, ed = col("straw"), col("earth_dark")
    c_root = np.broadcast_to(st * 0.45 + ed * 0.55, (len(tid), 3))
    c_tip = st[None, :] * (0.8 + 0.2 * r[:, 2:3])
    V, F, C = blades_mesh(base_xyz, np.stack([np.cos(ang), np.sin(ang)], -1), h[tid] * (0.7 + 0.3 * r[:, 2]),
                          np.radians(4 + 18 * r[:, 3]), 0.009 + 0.004 * r[:, 2], c_root, c_tip)
    return V, F, C, nt


def pebbles(G, base, tr, comp, n, seed, seg=8, nr=5):
    """Камешки у тропы и колей: сплюснутые гладкие эллипсоиды, низ темнее."""
    if n <= 0:
        return None
    rng = np.random.default_rng([seed, 401])
    m = 60 * n
    xy = rng.uniform(-G.S / 2 + 0.3, G.S / 2 - 0.3, (m, 2))
    u, q = rng.random(m), rng.random((m, 5))
    we = G.at(tr.wear, xy[:, 0], xy[:, 1])
    p = (sstep(0.1, 0.4, we) * (1 - sstep(0.75, 0.95, we)) * 0.6 + 0.02)
    p = p * (1 - G.at(base.field, xy[:, 0], xy[:, 1])) * (1 - G.at(base.wet, xy[:, 0], xy[:, 1]))
    sel = np.nonzero(u < p)[0][:n]
    k = len(sel)
    if k == 0:
        return None
    x, y, q = xy[sel, 0], xy[sel, 1], q[sel]
    phi = np.linspace(0, math.pi, nr + 1)[1:-1]
    th = np.arange(seg) * (TAU / seg)
    tm = [(0.0, 0.0, -1.0)] + [(math.sin(a) * math.cos(b), math.sin(a) * math.sin(b), -math.cos(a))
                               for a in phi for b in th] + [(0.0, 0.0, 1.0)]
    tm = np.array(tm, np.float32)
    nrg = len(phi)
    tri = [(0, 1 + (j + 1) % seg, 1 + j) for j in range(seg)]
    for i in range(nrg - 1):
        for j in range(seg):
            a, b = 1 + i * seg + j, 1 + i * seg + (j + 1) % seg
            tri += [(a, b, b + seg), (a, b + seg, a + seg)]
    top = len(tm) - 1
    tri += [(1 + (nrg - 1) * seg + j, 1 + (nrg - 1) * seg + (j + 1) % seg, top) for j in range(seg)]
    tri = np.array(tri, np.int32)
    size = 0.025 + 0.045 * q[:, 0]
    sx, sy, sz = size * (1 + 0.3 * q[:, 1]), size * (0.75 + 0.2 * q[:, 2]), size * (0.45 + 0.25 * q[:, 3])
    rot = q[:, 4] * TAU
    cr, sr = np.cos(rot), np.sin(rot)
    lx, ly, lz = tm[None, :, 0] * sx[:, None], tm[None, :, 1] * sy[:, None], tm[None, :, 2] * sz[:, None]
    z = G.at(comp["Hm"], x, y)
    V = np.stack([x[:, None] + lx * cr[:, None] - ly * sr[:, None],
                  y[:, None] + lx * sr[:, None] + ly * cr[:, None],
                  z[:, None] + lz + (0.25 * sz)[:, None]], -1)
    base_c = col("stone")[None, :] * (0.72 + 0.35 * q[:, 1:2]) * 0.8 + col("earth")[None, :] * 0.2
    shade = (0.55 + 0.5 * (tm[:, 2] + 1) / 2).astype(np.float32)
    C = base_c[:, None, :] * shade[None, :, None]
    F = (tri[None, :, :] + (np.arange(k, dtype=np.int32) * len(tm))[:, None, None]).reshape(-1, 3)
    return V.reshape(-1, 3), F, C.reshape(-1, 3), k


# ---------------------------------------------------------------- Blender: сетки, картинки, материалы
def np_object(name, V, F, C=None, uv=None, mat=None, smooth=True):
    me = bpy.data.meshes.new(name)
    nv, nf, k = len(V), len(F), F.shape[1]
    me.vertices.add(nv)
    me.vertices.foreach_set("co", np.ascontiguousarray(V, np.float32).ravel())
    me.loops.add(nf * k)
    me.polygons.add(nf)
    me.polygons.foreach_set("loop_start", np.arange(0, nf * k, k, dtype=np.int32))
    me.polygons.foreach_set("vertices", np.ascontiguousarray(F, np.int32).ravel())
    me.update(calc_edges=True)
    if uv is not None:
        ul = me.uv_layers.new(name="UVMap")
        ul.data.foreach_set("uv", np.ascontiguousarray(uv[F.ravel()], np.float32).ravel())
    if C is not None:
        a = me.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="POINT")
        rgba = np.ones((nv, 4), np.float32)
        rgba[:, :3] = C
        a.data.foreach_set("color", rgba.ravel())
        me.color_attributes.active_color = a
    if smooth:
        try:
            me.shade_smooth()
        except Exception:
            me.polygons.foreach_set("use_smooth", [True] * nf)
    if mat is not None:
        me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def np_image(name, rgba, colorspace):
    h, w = rgba.shape[:2]
    im = bpy.data.images.new(name, w, h, alpha=True, float_buffer=True)
    try:
        im.colorspace_settings.name = colorspace
    except Exception:
        pass
    im.alpha_mode = "CHANNEL_PACKED"
    im.pixels.foreach_set(np.ascontiguousarray(rgba, np.float32).ravel())
    im.update()
    return im


def _nodes(name):
    m = bpy.data.materials.new(name)
    try:
        m.use_nodes = True
    except Exception:
        pass
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bs = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bs.outputs["BSDF"], out.inputs["Surface"])
    for key in ("Specular IOR Level", "Specular"):
        if key in bs.inputs:
            bs.inputs[key].default_value = 0.2
            break
    return m, nt, bs


def ground_material(G, comp, name="mat_ground"):
    """Цвет + шероховатость одной картинкой (RGB + A), мелкий рельеф — картинкой высот через Bump.
    Крупное (вмятины, колеи, борозды) — в самой сетке."""
    T = G.T
    rgba = np.empty((T, T, 4), np.float32)
    rgba[..., :3] = comp["alb"]
    rgba[..., 3] = comp["rough"]
    im_a = np_image(name + "_alb", rgba, "Linear Rec.709")
    rgba[..., 0] = rgba[..., 1] = rgba[..., 2] = comp["Hb"]
    rgba[..., 3] = 1.0
    im_h = np_image(name + "_h", rgba, "Non-Color")
    m, nt, bs = _nodes(name)
    ta = nt.nodes.new("ShaderNodeTexImage")
    ta.image, ta.interpolation, ta.extension = im_a, "Linear", "EXTEND"
    th = nt.nodes.new("ShaderNodeTexImage")
    th.image, th.interpolation, th.extension = im_h, "Cubic", "EXTEND"
    bp = nt.nodes.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = 1.0
    if "Distance" in bp.inputs:
        bp.inputs["Distance"].default_value = 1.0
    L = nt.links
    L.new(ta.outputs["Color"], bs.inputs["Base Color"])
    L.new(ta.outputs["Alpha"], bs.inputs["Roughness"])
    L.new(th.outputs["Color"], bp.inputs["Height"])
    L.new(bp.outputs["Normal"], bs.inputs["Normal"])
    return m


def flat_material(name, rgb_lin, rough, ior=None):
    m, nt, bs = _nodes(name)
    bs.inputs["Base Color"].default_value = (float(rgb_lin[0]), float(rgb_lin[1]), float(rgb_lin[2]), 1.0)
    bs.inputs["Roughness"].default_value = rough
    if ior and "IOR" in bs.inputs:
        bs.inputs["IOR"].default_value = ior
    return m


def vcol_material(name, rough=0.85):
    m, nt, bs = _nodes(name)
    vc = nt.nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "Col"
    nt.links.new(vc.outputs["Color"], bs.inputs["Base Color"])
    bs.inputs["Roughness"].default_value = rough
    return m


def ground_object(G, comp, mat, step=4, name="ground"):
    """Сетка 3,1 см (каждые step пикселей): вершина — среднее высоты по блоку, UV — центр блока."""
    T = G.T
    n = T // step
    hb = comp["Hm"][:n * step, :n * step].reshape(n, step, n, step).mean(axis=(1, 3))
    cc = ((np.arange(n) + 0.5) * step / G.px - G.S / 2).astype(np.float32)
    V = np.empty((n, n, 3), np.float32)
    V[..., 0] = cc[None, :]
    V[..., 1] = cc[:, None]
    V[..., 2] = hb
    idx = np.arange(n * n, dtype=np.int32).reshape(n, n)
    F = np.stack([idx[:-1, :-1], idx[:-1, 1:], idx[1:, 1:], idx[1:, :-1]], -1).reshape(-1, 4)
    uc = ((np.arange(n) + 0.5) * step / T).astype(np.float32)
    UV = np.empty((n, n, 2), np.float32)
    UV[..., 0] = uc[None, :]
    UV[..., 1] = uc[:, None]
    np_object(name, V.reshape(-1, 3), F, uv=UV.reshape(-1, 2), mat=mat)
    return dict(vertices=n * n, tris=2 * (n - 1) * (n - 1), spacing_cm=round(100 * step / G.px, 2))


def water_object(G, base, Hm, name="water", step=0.025):
    """Лужица сеткой по прямоугольнику воды: у берега мелко — видно тёмное мокрое дно,
    к середине — отражение неба. Берег лужицы рисует сама земля (вода ниже её краёв)."""
    px, py, hx, hy = base.water_rect
    nx, ny = int(2 * hx / step) + 1, int(2 * hy / step) + 1
    X, Y = np.meshgrid(np.linspace(px - hx, px + hx, nx, dtype=np.float32),
                       np.linspace(py - hy, py + hy, ny, dtype=np.float32))
    d = np.clip(base.zw - G.at(Hm, X, Y), 0, None)
    t = sstep(0.002, 0.025, d)[..., None]
    edge = col("mud") * 0.5
    mid = col("water") * 0.45 + np.array(lin(hexs("#BFD3E0")), np.float32) * 0.55
    C = edge + (mid - edge) * t
    V = np.stack([X, Y, np.full_like(X, base.zw)], -1)
    idx = np.arange(nx * ny, dtype=np.int32).reshape(ny, nx)
    F = np.stack([idx[:-1, :-1], idx[:-1, 1:], idx[1:, 1:], idx[1:, :-1]], -1).reshape(-1, 4)
    m, nt, bs = _nodes("mat_water")
    vc = nt.nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "Col"
    nt.links.new(vc.outputs["Color"], bs.inputs["Base Color"])
    bs.inputs["Roughness"].default_value = 0.04
    if "IOR" in bs.inputs:
        bs.inputs["IOR"].default_value = 1.33
    for key in ("Specular IOR Level", "Specular"):
        if key in bs.inputs:
            bs.inputs[key].default_value = 0.5
            break
    np_object(name, V.reshape(-1, 3), F, C=C.reshape(-1, 3), mat=m, smooth=False)
    return dict(vertices=nx * ny, depth_cm_max=round(float(d.max()) * 100, 1))


def quad_object(name, cx, cy, hx, hy, z, mat):
    V = np.array([(cx - hx, cy - hy, z), (cx + hx, cy - hy, z), (cx + hx, cy + hy, z), (cx - hx, cy + hy, z)], np.float32)
    return np_object(name, V, np.array([[0, 1, 2, 3]], np.int32), mat=mat, smooth=False)


def lights(sun_dir, sun=2.3, ambient=0.6, sun_col=(1.0, 0.93, 0.82), sky="#BFD3E0"):
    """Небо и солнце как в vgeo.render_png (тот же свет, что у изб)."""
    sc = bpy.context.scene
    w = bpy.data.worlds.new("w")
    try:
        w.use_nodes = True
    except Exception:
        pass
    sk = lin(hexs(sky))
    bg = w.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (sk[0], sk[1], sk[2], 1)
    bg.inputs[1].default_value = ambient
    sc.world = w
    ld = bpy.data.lights.new("sun", "SUN")
    ld.energy = sun
    ld.angle = math.radians(4.0)
    ld.color = sun_col
    lo = bpy.data.objects.new("sun", ld)
    sc.collection.objects.link(lo)
    aim_sun(lo, sun_dir)
    return lo


def aim_sun(lo, d, energy=None):
    lo.rotation_euler = Vector(d).normalized().to_track_quat("Z", "Y").to_euler()
    if energy is not None:
        lo.data.energy = energy


def save_png(arr_rgb01, path):
    """Массив (h, w, 3) в 0..1 (уже sRGB) — в PNG через картинку Blender, без преобразований цвета."""
    h, w = arr_rgb01.shape[:2]
    rgba = np.ones((h, w, 4), np.float32)
    rgba[..., :3] = np.clip(arr_rgb01, 0, 1)
    im = bpy.data.images.new("png_out", w, h, alpha=False)
    im.pixels.foreach_set(rgba.ravel())
    im.filepath_raw = path
    im.file_format = "PNG"
    im.save()
    bpy.data.images.remove(im)


def stitch(paths, out, cols=None, gap=6, gap_col=(0.914, 0.867, 0.761), labels=True):
    """Панели сеткой (cols в ряд; по умолчанию все в ряд) через полоску цвета бересты, в углу
    панели — её номер. Пишет лёгкий PNG (save_png_small). Возвращает хэш пикселей (8 бит),
    ширину, высоту, сведения о файле и уменьшенную копию для сверки с допуском."""
    arrs = [np.flipud(load_png(p)) for p in paths]          # строки сверху вниз
    cols = cols or len(arrs)
    rows = (len(arrs) + cols - 1) // cols
    h, w = max(a.shape[0] for a in arrs), max(a.shape[1] for a in arrs)
    W, H = cols * w + (cols - 1) * gap, rows * h + (rows - 1) * gap
    full = np.empty((H, W, 3), np.float32)
    full[:] = np.array(gap_col, np.float32)
    for n, a in enumerate(arrs):
        r, c = divmod(n, cols)
        y0, x0 = r * (h + gap), c * (w + gap)
        full[y0:y0 + a.shape[0], x0:x0 + a.shape[1]] = a
        if labels and len(arrs) > 1:
            draw_label(full, str(n + 1), x0, y0, max(3, h // 64), np.array(gap_col, np.float32),
                       np.array(hexs("#2B1E14"), np.float32))
    full = np.flipud(full)                                   # обратно снизу вверх
    info = save_png_small(full, out)
    sha = hashlib.sha256(np.rint(full * 255).astype(np.uint8).tobytes()).hexdigest()[:16]
    return sha, W, H, info, thumb(np.flipud(full))


def save_trailmap(G, tr, path, step=2):
    """Карта следов картинкой: красный — вмятина (до 4 см), зелёный — натоптанность, синий — примятость."""
    rgb = np.stack([np.clip(tr.dent[::step, ::step] / 0.04, 0, 1), tr.wear[::step, ::step],
                    tr.press[::step, ::step]], -1)
    save_png(rgb, path)
