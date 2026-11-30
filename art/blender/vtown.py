"""Земля для мини-диорамы уголка Руссы (крыло моделей «Вотчины», 29.11.2026).

Город — бурая земля со щепой (культурный слой Руссы — «тёмно-коричневый гумус с включениями щепы»,
разведка 4 — 01): щепа пятнами, гуще у изб; тропы от дверей к улице со следами мягкой кожаной
обуви; сырые места двора замощены обрезками досок; трава — редкими пучками у тынов и в углах.
За городом луг (сила «средне», как в vground), под лесом подстилка с хвоей и мхом. Река: берег
низкий и пологий (1:3–1:5), пойма ниже луга, у воды мокрая полоса, песок, камешки, осока пучками;
вода плоская, цвет по глубине. Зимой снег на всём, тропы и улица утоптаны, река подо льдом.

Поля считает vground (сетка, шум, размытие, карта следов, смешивание по высоте, луг, снег, пучки,
камешки); здесь — раскладка, город, лес, берег, река и сборка объектов. Участок W×H считается на
квадратной сетке vground.Grid со стороной max(W, H); сетка земли и вода — только окно W×H.

    build_ground(layout, season="summer"|"winter", seed=1, px_per_m=32, keep=False) -> словарь чисел

layout (Blender: x вправо, y вглубь, z вверх; метры; участок с центром в 0):
    size=(W, H)                       участок, по умолчанию 64×48
    town=[(x, y), …]                  многоугольник города (сглаживается): внутри бурая земля
    plots=[(cx, cy, hx, hy, rot), …]  площадки под избами: ровная голая земля (полуразмеры, градусы)
    street=dict(pts=[…], width=2.2)   улица: под мостовой голая утоптанная земля
    paths=[[(x, y), …], …]            тропы; первая точка — дверь (там топчутся)
    forest=[[(x, y), …], …]           многоугольники леса: подстилка
    river=dict(pts=[…], width=7, level=-0.5, depth=1.2)   река по ломаной (уровень воды, глубина)
    fences=[[(x, y), …], …]           (необяз.) линии тынов внутри города: пучки у оснований
    walks=[(обувь, (x0, y0), (x1, y1), изгиб, часов назад), …]   (необяз.) свежие цепочки шагов
    scraps=3                          (необяз.) сколько вымосток из обрезков во дворах
    roads=[dict(pts=[…], width=3.0, passes=36, gauge=1.30), …]   (необяз.) грунтовые дороги: полотно утоптанной
                                      земли, колея телеги и копыта посередине; зимой санный след (sled_gauge=0.95)
    fields=[dict(poly=[…], rows_deg=0.0, kind="garden"|"field"), …]   (необяз.) пашенная земля: огород — гряды
                                      около 1 м вдоль rows_deg, по краю тропка; поле — борозды плуга, по краю межа
                                      (edge="path"|"meza"|"none" — поменять край)
    real=True                         (необяз.) тропы и земля «как в жизни» (слово владельца 30.11): край троп
                                      неровный, ширина плавает, середина темнее, трава у края, грязь в низинке,
                                      камень или корень на тропе; вытоптано у дверей; край города языками; щепа
                                      гуще у изб; камешки. real=dict(tongues=False, …) — без части (REAL)
    sites=[(x, y, r), …]              (необяз.) стройки: щепа почти сплошь, свежая
    obstacles=[(x, y, r), …]          (необяз.) камни, пни, кучи: тропы их огибают
Без этих ключей массивы земли побайтно те же, что до них (хэши в отчёте build_ground). Для всех меняется
только мелкий слой в материале (ground_material: зерно почвы, комья, крошка щепы, камешки) — нарочно.
"""
import ctypes
import math
import os
import resource
import time

import numpy as np
import bpy

import vground as vg
from vgeo import hexs, lin

TAU = 2.0 * math.pi
sstep = vg.sstep

# ---------------------------------------------------------------- палитра города, леса и берега
# Всё здесь — «прикидка» на утверждение (визуальный стиль §4); луг, снег, грязь, вода — из vground.GPAL.
TPAL = {
    "humus": "#866B55",        # бурая земля города, гумус (L* 47: на 8,7 светлее тёмного дерева, темнее дороги)
    "humus_dark": "#6F5847",   # сырой гумус в ложбинках и под вымосткой
    "trod": "#715A48",         # утоптанная земля троп и улицы в городе
    "chip_fresh": "#D4B78C",   # свежая щепа (между светлым деревом и торцом)
    "chip_old": "#A39580",     # старая серая щепа
    "scrap": "#8F7A62",        # обрезки досок вымостки, сырые
    "scrap_grey": "#8C8478",   # обрезки старые, серые
    "litter": "#6A5741",       # лесная подстилка
    "litter_dark": "#4F4133",  # подстилка в тени, сырая
    "needles": "#8E6A45",      # рыжая хвоя
    "moss": "#5B7247",         # мох
    "sand": "#BCA77F",         # речной песок
    "bed": "#4E4032",          # дно у берега
    "shallow": "#6FA6B3",      # мелководье (§4)
    "sedge": "#7F9450",        # осока и тростник летом
    "sedge_root": "#4F5E34",   # низ стеблей
    "ice_dark": "#64808C",     # тёмный лёд посередине реки
    "sky": "#BFD3E0",
}

TUFTS_PER_M2 = 0.6      # пучков на м² чистого луга (vground «средне» — около 1,8 на ближнем плане)
STALKS = 420            # сухих стеблей из-под снега
PEBBLES = 70            # камешков у воды
MESH_STEP = 4           # сетка земли: вершина через столько пикселей (12,5 см при 32 пикс/м)


def col(name):
    return np.array(lin(hexs(TPAL[name])), np.float32) if name in TPAL else vg.col(name)


def mix(a, b, t):
    return a + (b - a) * t


def smin(a, b, r):
    """Мягкий минимум (без излома на бровке берега)."""
    h = np.clip(0.5 + 0.5 * (b - a) / r, 0.0, 1.0)
    return b + (a - b) * h - r * h * (1.0 - h)


def rss_mb():
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2 ** 20, 1)   # macOS: байты


def _libc():
    try:
        return ctypes.CDLL("/usr/lib/libSystem.B.dylib")
    except OSError:
        return None


def footprint_mb():
    """Пик «следа памяти» процесса (как peak memory footprint у /usr/bin/time -l), только macOS."""
    lib = _libc()
    if lib is None:
        return None
    buf = (ctypes.c_uint64 * 64)()
    if lib.proc_pid_rusage(os.getpid(), 4, ctypes.byref(buf)) != 0:   # RUSAGE_INFO_V4
        return None
    return round(buf[2 + 28] / 2 ** 20, 1)                            # ri_lifetime_max_phys_footprint


def mem_now():
    """Сейчас: RSS и след памяти процесса; и пик следа за всю жизнь процесса (МБ), только macOS."""
    lib = _libc()
    buf = (ctypes.c_uint64 * 64)()
    if lib is None or lib.proc_pid_rusage(os.getpid(), 4, ctypes.byref(buf)) != 0:
        return None
    return dict(rss=round(buf[2 + 6] / 2 ** 20, 1), footprint=round(buf[2 + 7] / 2 ** 20, 1),
                footprint_max=round(buf[2 + 28] / 2 ** 20, 1))


def give_back():
    """Вернуть системе память, которую numpy уже освободил (malloc macOS держит её у процесса)."""
    lib = _libc()
    if lib is not None:
        lib.malloc_zone_pressure_relief.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        lib.malloc_zone_pressure_relief.restype = ctypes.c_size_t
        lib.malloc_zone_pressure_relief(None, 0)


# ---------------------------------------------------------------- участок внутри квадратной сетки
class Frame:
    """Участок W×H м с центром в 0 — окно в квадратной сетке vground.Grid (сторона max(W, H))."""

    def __init__(self, size=(64.0, 48.0), px_per_m=32):
        W, H = float(size[0]), float(size[1])
        T = int(round(max(W, H) * px_per_m))
        self.G = G = vg.Grid(T / px_per_m, T)
        self.TW, self.TH = min(T, int(round(W * px_per_m))), min(T, int(round(H * px_per_m)))
        self.oi, self.oj = (T - self.TW) // 2, (T - self.TH) // 2
        self.win = (slice(self.oj, self.oj + self.TH), slice(self.oi, self.oi + self.TW))
        h = 0.5 / G.px
        self.x0, self.x1 = float(G.c[self.oi]) - h, float(G.c[self.oi + self.TW - 1]) + h
        self.y0, self.y1 = float(G.c[self.oj]) - h, float(G.c[self.oj + self.TH - 1]) + h
        ins = np.zeros((T, T), np.float32)       # край окна — 0: точки за окном отсекаются через G.at
        ins[self.oj + 1:self.oj + self.TH - 1, self.oi + 1:self.oi + self.TW - 1] = 1.0
        self.inside = ins
        self.pa = 1.0 / G.px ** 2                # площадь пикселя, м²

    def uniform(self, rng, n, pad=0.3):
        return np.stack([rng.uniform(self.x0 + pad, self.x1 - pad, n), rng.uniform(self.y0 + pad, self.y1 - pad, n)], -1)


class Line:
    """Ломаная, сглаженная Чайкиным, с длиной дуги. at(s, lateral) -> (x, y, курс) — как у
    vground.CurveY, поэтому по ней ходят vground.path_walkers. lateral > 0 — вправо по ходу."""

    def __init__(self, pts, smooth=3, closed=False, step=0.25):
        P = np.asarray(pts, np.float64)
        for _ in range(smooth):
            A, Q = (P, np.roll(P, -1, 0)) if closed else (P[:-1], P[1:])
            mid = np.stack([0.75 * A + 0.25 * Q, 0.25 * A + 0.75 * Q], 1).reshape(-1, 2)
            P = mid if closed else np.concatenate([P[:1], mid, P[-1:]])
        if closed:
            P = np.concatenate([P, P[:1]])
        s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(P, axis=0).T))])
        ss = np.linspace(0.0, s[-1], max(2, int(s[-1] / step) + 1))
        self.P = np.stack([np.interp(ss, s, P[:, 0]), np.interp(ss, s, P[:, 1])], -1)
        self.s, self.length = ss, float(ss[-1])
        d = np.gradient(self.P, axis=0)
        self.t = d / np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-9)[:, None]

    def at(self, s, lateral=0.0):
        s = min(max(float(s), 0.0), self.length)
        x, y = (float(np.interp(s, self.s, self.P[:, k])) for k in (0, 1))
        tx, ty = (float(np.interp(s, self.s, self.t[:, k])) for k in (0, 1))
        n = math.hypot(tx, ty) or 1.0
        tx, ty = tx / n, ty / n
        return x + lateral * ty, y - lateral * tx, math.atan2(ty, tx)


def dist_field(G, line, R):
    """Расстояние до ломаной (м), не больше R: окна вокруг хорд по ~1 м, минимум."""
    D = np.full((G.T, G.T), R, np.float32)
    P = line.P
    k = max(1, int(round(1.0 / max(line.s[1] - line.s[0], 1e-6))))
    ids = list(range(0, len(P) - 1, k)) + [len(P) - 1]
    for a, b in zip(ids[:-1], ids[1:]):
        (xa, ya), (xb, yb) = P[a], P[b]
        j0, i0 = (int(v) for v in G.idx(min(xa, xb) - R, min(ya, yb) - R))
        j1, i1 = (int(v) + 1 for v in G.idx(max(xa, xb) + R, max(ya, yb) + R))
        xs, ys = G.c[i0:i1][None, :], G.c[j0:j1][:, None]
        dx, dy = xb - xa, yb - ya
        t = np.clip(((xs - xa) * dx + (ys - ya) * dy) / max(dx * dx + dy * dy, 1e-12), 0.0, 1.0)
        np.minimum(D[j0:j1, i0:i1], np.hypot(xs - xa - t * dx, ys - ya - t * dy), out=D[j0:j1, i0:i1])
    return D


def poly_sdf(G, pts, R, smooth=3):
    """Знаковое расстояние до сглаженного многоугольника (м): внутри < 0, дальше R — ±R.
    Внутренность — чёт-нечет по строкам (каждое ребро трогает только свои строки). smooth=0 — углы острые."""
    line = Line(pts, smooth=smooth, closed=True)
    D = dist_field(G, line, R)
    ins = np.zeros((G.T, G.T), bool)
    for (xa, ya), (xb, yb) in zip(line.P[:-1], line.P[1:]):
        if ya == yb:
            continue
        j0, j1 = (int(np.searchsorted(G.c, v)) for v in (min(ya, yb), max(ya, yb)))
        if j1 > j0:
            xc = xa + (G.c[j0:j1].astype(np.float64) - ya) * ((xb - xa) / (yb - ya))
            ins[j0:j1] ^= G.c[None, :] < xc[:, None]
    D[ins] *= -1.0
    return D


def box_sd(x, y, plot):
    """Знаковое расстояние до площадки (cx, cy, hx, hy, rot°) — для массивов и для точек."""
    cx, cy, hx, hy, rot = plot
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    u = (x - cx) * c + (y - cy) * s
    v = -(x - cx) * s + (y - cy) * c
    qx, qy = np.abs(u) - hx, np.abs(v) - hy
    return np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0)


def plot_corners(plot, out=0.45):
    cx, cy, hx, hy, rot = plot
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    return [(cx + (a * (hx + out)) * c - (b * (hy + out)) * s, cy + (a * (hx + out)) * s + (b * (hy + out)) * c)
            for a in (-1, 1) for b in (-1, 1)]


# ---------------------------------------------------------------- раскладка: маски
class Masks:
    pass


def _window(G, x, y, R):
    j0, i0 = (int(v) for v in G.idx(x - R, y - R))
    j1, i1 = (int(v) + 1 for v in G.idx(x + R, y + R))
    return (slice(j0, j1), slice(i0, i1)), G.c[i0:i1][None, :], G.c[j0:j1][:, None]


def layout_masks(F, lay, seed):
    """Маски раскладки на квадратной сетке (0..1): город, лес, площадки, улица, тыны, углы; река — расстояние."""
    G, T = F.G, F.G.T
    rng = np.random.default_rng([seed, 21])
    M = Masks()
    M.real = real_opts(lay)
    z = lambda: np.zeros((T, T), np.float32)  # noqa: E731
    M.tin, M.tin_h, M.tband = z(), z(), z()
    if lay.get("town"):
        sdf = poly_sdf(G, lay["town"], 6.0)
        edge = 0.35 * vg.noise(G, 1.5, rng, 1)
        if "tongues" in M.real:                                            # край языками (real)
            edge += town_tongues(G, Line(lay["town"], closed=True), np.random.default_rng([seed, 29]))
        M.tin = sstep(0.6, -0.6, sdf + edge)                               # бурая земля; край — смешиванием по высоте
        M.tin_h = sstep(2.5, -1.5, sdf)                                    # высота: город ровный, переход шире
        M.tband = np.exp(-((sdf + 0.35) / 0.3) ** 2).astype(np.float32)    # у основания городского тына, изнутри
        del sdf
    M.fin = z()
    for poly in lay.get("forest", []):
        sdf = poly_sdf(G, poly, 6.0)
        np.maximum(M.fin, sstep(1.5, -1.5, sdf + 1.0 * vg.noise(G, 3.0, rng, 1)), out=M.fin)
        del sdf
    M.fin *= 1 - M.tin
    M.plots = [tuple(float(v) for v in p) for p in lay.get("plots", [])]
    M.pm, M.near, M.cband = z(), z(), z()
    for p in M.plots:
        sl, xs, ys = _window(G, p[0], p[1], max(p[2], p[3]) + 3.6)
        sd = box_sd(xs, ys, p)
        np.maximum(M.pm[sl], sstep(0.3, -0.05, sd), out=M.pm[sl])        # площадка с отмосткой
        np.maximum(M.near[sl], sstep(3.2, 0.2, sd), out=M.near[sl])      # у избы: щепы гуще
    M.corners = [c for p in M.plots for c in plot_corners(p)]
    for x, y in M.corners:
        sl, xs, ys = _window(G, x, y, 0.9)
        np.maximum(M.cband[sl], np.exp(-((xs - x) ** 2 + (ys - y) ** 2) / (2 * 0.3 ** 2)), out=M.cband[sl])
    M.street, M.street_line, M.street_w = z(), None, 0.0
    if lay.get("street"):
        st = lay["street"]
        M.street_line, M.street_w = Line(st["pts"]), float(st.get("width", 2.2))
        d = dist_field(G, M.street_line, M.street_w / 2 + 2.0)
        M.street = sstep(M.street_w / 2 + 0.45, M.street_w / 2 - 0.05, d)   # голая утоптанная земля: под мостовой и по краям
        del d
    M.fband = z()
    for fl in lay.get("fences", []):
        d = dist_field(G, Line(fl, smooth=0), 1.0)
        np.maximum(M.fband, sstep(0.5, 0.12, d), out=M.fband)
        del d
    M.tz = np.maximum(np.maximum(M.tband, M.fband), M.cband)              # где в городе могут расти пучки
    M.tband = M.fband = M.cband = None
    M.paths = [Line(p, smooth=2) for p in lay.get("paths", [])]
    M.obstacles = [tuple(float(v) for v in o) for o in lay.get("obstacles", [])]
    if M.obstacles:                                                         # тропы огибают препятствия
        M.paths = [bypass(p, M.obstacles, margin=BYPASS_MARGIN) for p in M.paths]
    M.lv = None
    if lay.get("river"):
        rv = lay["river"]
        M.lv, M.rw, M.rdepth = float(rv.get("level", -0.5)), float(rv.get("width", 7.0)) / 2, float(rv.get("depth", 1.2))
        M.river_line = Line(rv["pts"])
        M.dr = dist_field(G, M.river_line, M.rw + 14.0)
    road_masks(F, M, lay, seed)          # без новых ключей — только пустые списки и None
    field_masks(F, M, lay, seed)
    real_masks(F, M, lay, seed)
    return M


# ---------------------------------------------------------------- рельеф и основа для vground
def relief(F, M, seed):
    """Город почти ровный (±5 см), площадки — ровно; за городом пологие бугры; у реки пойма ниже,
    берег 1:3–1:5 до воды и дальше до дна."""
    G = F.G
    rng = np.random.default_rng([seed, 31])
    H = 0.16 * vg.noise(G, 7.0, rng, 2) + 0.035 * vg.noise(G, 1.6, rng, 2)
    H += (0.022 * vg.noise(G, 5.0, rng, 1) + 0.008 * vg.noise(G, 1.2, rng, 1) - H) * M.tin_h
    H += 0.05 * vg.noise(G, 0.9, rng, 1) * M.fin                        # кочки и корни в лесу
    if M.lv is not None:
        fp = sstep(13.0, 3.0, M.dr - M.rw) * (1 - M.tin_h)              # пойма: ниже и ровнее
        H = H * (1 - 0.6 * fp) - 0.22 * fp
        del fp
    for p in M.plots:
        sl, xs, ys = _window(G, p[0], p[1], max(p[2], p[3]) + 1.6)
        sd = box_sd(xs, ys, p)
        hp = float(H[sl][sd < 0].mean())
        H[sl] += (hp - H[sl]) * sstep(1.2, 0.0, sd)
    H -= 0.015 * M.street
    if M.roads:                                     # полотно дороги ровнее: бугорки сглажены
        H += (vg.blur(G, H, 0.6) - H) * (0.8 * M.road)
    if M.fields:                                    # гряды и борозды; межа чуть выше луга
        H += M.f_rel + 0.025 * M.f_meza * (1 - M.fld)
    if M.path_w is not None and "paths" in M.real:  # грязь в низинке, камень или корень на тропе (real)
        path_hollows(F, M, H, seed)
    if M.lv is not None:
        wr = M.rw + 0.5 * vg.noise(G, 4.0, rng, 1)
        k = np.clip(4.0 + 0.8 * vg.noise(G, 6.0, rng, 1), 3.0, 5.0)       # уклон берега 1:3–1:5
        bank = -smin(-(M.lv + (M.dr - wr) / k), -(M.lv - M.rdepth), 0.4)  # склон до дна, дно ровное
        H = smin(H, bank, 0.3)
        del wr, k, bank
    return H.astype(np.float32)


NOISES = (("n_clump", 0.16, 2), ("n_fine", 0.045, 1), ("n_clod", 0.05, 2), ("n_patch", 1.2, 2),
          ("n_big", 3.5, 2), ("n_dry", 0.7, 1), ("n_drift", 2.0, 2), ("n_snow", 0.08, 1))
SEASON_NOISES = {"summer": ("n_clump", "n_clod", "n_patch", "n_big", "n_dry"),
                 "winter": ("n_fine", "n_patch", "n_big", "n_drift", "n_snow")}


def base_shim(F, M, H, seed, season="summer"):
    """Основа в форме vground.Base: шумы, вогнутость, мокрая полоса, уровень воды. Пашни и ложбинки
    vground здесь нет (0). meza — где растут пучки в городе (заполняется после следов)."""
    G = F.G
    B = vg.Base()
    B.H = H
    B.field, B.ridge, B.hol_n = 0.0, 0.0, 0.0
    B.zw = M.lv if M.lv is not None else -1e3
    conc = vg.blur(G, H, 0.9) - H
    B.conc_n, B.convex = np.clip(conc / 0.06, 0, 1), np.clip(-conc / 0.05, 0, 1)
    del conc
    for k, (name, cell, octv) in enumerate(NOISES):     # свой поток у каждого шума: пора берёт только свои
        setattr(B, name, vg.noise(G, cell, np.random.default_rng([seed, 41, k]), octv)
                if name in SEASON_NOISES.get(season, ()) else None)
    B.wet = (sstep(B.zw + 0.14, B.zw + 0.01, H + 0.03 * B.n_patch) if M.lv is not None
             else np.zeros_like(H))
    B.meza = np.zeros_like(H)
    return B


def tuft_band(F, M, wear, seed):
    """Пучки в городе: у основания тынов (городского и дворовых) и в углах у изб — редкими пятнами."""
    G = F.G
    patch = sstep(-0.1, 0.9, vg.noise(G, 0.7, np.random.default_rng([seed, 51]), 1))
    m = M.tz * patch
    return np.clip(m * (1 - wear) ** 2 * (1 - M.street) * (1 - M.pm) * F.inside, 0, 1).astype(np.float32)


# ---------------------------------------------------------------- дороги с колеёй, пашня, тропы «как в жизни»
# Код ниже зовётся только при ключах roads, fields, real, sites, obstacles; у него свои потоки случайных чисел.
# Дорога — как полевая дорога пробы vground: проезды телеги (vground.cart_passes по Line), два следа колёс шагом
# gauge, вмятины с поправкой на давность, копыта посередине; от многих проездов колея промята — темнее и сырее.
# Зимой — укатанный снег и санный след (полозья, как runner в vground.winter_trails). Пашня — тёмная земля
# с комьями: у огорода гряды около 1 м и борозды между ними, у поля — борозды плуга, чаще и мельче.
ROAD_DEFAULTS = dict(width=3.0, passes=36, gauge=1.30, sled_gauge=0.95)
CART = dict(every_h=13.0, last_h=3.0, hoof_step=0.42, wheel=0.075, wear=0.06, hoof_wear=0.05,
            dent_h=300.0, hoof_h=160.0)                    # как в vground.summer_trails
SLED = dict(share=2.0 / 3.0, every_h=11.0, last_h=2.0, hoof_step=0.45, runner=0.075, wear=0.07, hoof_wear=0.04,
            hoof_h=200.0)                                  # как в vground.winter_trails: 24 проезда на 36 летних
RUT = dict(summer=0.055, winter=0.022, grow=0.07, sigma=0.09, lip=0.45)   # промятая колея, м; прибавка за проезд
ROAD_WEAR = dict(summer=0.92, winter=0.75)                 # натоптанность полотна (у улицы 0,9 и 0,7)
ROAD_EDGE = dict(press=0.5, wear=0.3)                      # трава у края дороги примята и вытерта
GARDEN = dict(pitch=1.4, furrow=0.30, slope=0.20, height=0.12, sink=0.035, fade=0.40)   # гряды огорода, м
FIELD = dict(pitch=0.42, height=0.040, fade=0.9)           # борозды поля, м
FIELD_SNOW = 0.3                                           # доля рельефа гряд, что ещё проступает под снегом
REAL = dict(paths=True, doors=True, tongues=True, chips=True, pebbles=True, props=True)
PATH = dict(hw=0.30, vary=0.30, edge=0.09, mud_depth=0.035, mud_min_m=4.0, prop_min_m=2.5, pebbles_m2=0.08,
            edge_tufts_m2=14.0)
# Ходовая полоса тропы (физика, слово владельца 30.11: «ничто не проходит сквозь другое»; разведка физики по кадрам:
# камень и трава на тропе): от оси до WALK[0]·полуширины — 1, к WALK[1] — 0. Там не рассеивается ничего: ни пучки
# травы, ни камень и корень — они у края тропы (path_hollows). Камешки в пыли — часть земли, их можно.
WALK = (0.6, 0.85)
# Тропа огибает препятствие так, чтобы весь её край с рваной кромкой прошёл в 10 см от него: полуширина бывает до
# hw·(1 + 1,6·vary), край — ещё 0,10 (real_masks)
BYPASS_MARGIN = PATH["hw"] * (1 + 1.6 * PATH["vary"]) + 0.10 + 0.10


def real_opts(lay):
    """Ключ real: True — вся доработка, dict — с выключенными частями (real=dict(tongues=False)). Набор частей."""
    r = lay.get("real")
    if not r:
        return set()
    o = dict(REAL, **r) if isinstance(r, dict) else dict(REAL)
    return {k for k, v in o.items() if v}


def wave(s, rng, lam=(2.0, 5.0), n=4, period=None):
    """Плавная волна вдоль линии (среднее 0, разброс около 1): сумма синусов; period — длина замкнутой линии."""
    out = np.zeros(len(s), np.float32)
    for _ in range(n):
        L = rng.uniform(*lam)
        if period:
            L = period / max(1, round(period / L))
        out += np.sin(s * np.float32(TAU / L) + np.float32(rng.uniform(0, TAU)))
    return out * np.float32(math.sqrt(2.0 / n))


def road_band(G, line, R):
    """Пиксели не дальше R от ломаной: номера в листе (ids), расстояние до оси d, сдвиг вбок v (вправо по ходу > 0,
    как lateral у Line.at), длина дуги s ближайшей точки; cap — 1 вдоль линии, за её концами гаснет за 0,3 м."""
    T = G.T
    D = np.full((T, T), R, np.float32)
    V, S, O = (np.zeros((T, T), np.float32) for _ in range(3))
    P = line.P
    k = max(1, int(round(0.5 / max(line.s[1] - line.s[0], 1e-6))))
    ids = list(range(0, len(P) - 1, k)) + [len(P) - 1]
    last = len(ids) - 2
    for n, (a, b) in enumerate(zip(ids[:-1], ids[1:])):
        (xa, ya), (xb, yb) = P[a], P[b]
        j0, i0 = (int(v) for v in G.idx(min(xa, xb) - R, min(ya, yb) - R))
        j1, i1 = (int(v) + 1 for v in G.idx(max(xa, xb) + R, max(ya, yb) + R))
        xs, ys = G.c[i0:i1][None, :] - np.float32(xa), G.c[j0:j1][:, None] - np.float32(ya)
        L = max(math.hypot(xb - xa, yb - ya), 1e-6)
        tx, ty = np.float32((xb - xa) / L), np.float32((yb - ya) / L)
        tu = xs * tx + ys * ty
        t = np.clip(tu, np.float32(0.0), np.float32(L))
        d = np.hypot(xs - t * tx, ys - t * ty)
        ov = np.zeros_like(d)
        if n == 0:
            ov = np.maximum(ov, -tu)
        if n == last:
            ov = np.maximum(ov, tu - np.float32(L))
        sl = (slice(j0, j1), slice(i0, i1))
        m = d < D[sl]
        D[sl][m] = d[m]
        V[sl][m] = (xs * ty - ys * tx)[m]
        S[sl][m] = (t + np.float32(line.s[a]))[m]
        O[sl][m] = ov[m]
    f = np.flatnonzero(D < R)
    return dict(ids=f, d=D.reshape(-1)[f], v=V.reshape(-1)[f], s=S.reshape(-1)[f],
                cap=sstep(0.3, 0.0, O.reshape(-1)[f]).astype(np.float32))


def _flat_max(A, ids, val):
    f = A.reshape(-1)
    f[ids] = np.maximum(f[ids], val)


def road_masks(F, M, lay, seed):
    """Дороги: полоса пикселей у оси (road_band), полотно с мягким рваным краем (M.road), примятая полоса травы
    у края (M.road_edge), середина, взбитая копытами (M.road_hoof). Ширина чуть плавает."""
    G, T = F.G, F.G.T
    M.roads, M.road, M.road_edge, M.road_hoof = [], None, None, None
    if not lay.get("roads"):
        return
    rng = np.random.default_rng([seed, 23])
    n_lobe, n_fray, n_wide = vg.noise(G, 1.1, rng, 1), vg.noise(G, 0.15, rng, 1), vg.noise(G, 6.0, rng, 1)
    M.road, M.road_edge, M.road_hoof = (np.zeros((T, T), np.float32) for _ in range(3))
    for k, rd in enumerate(lay["roads"]):
        o = dict(ROAD_DEFAULTS, **rd)
        line, hw = Line(o["pts"]), float(o["width"]) / 2
        b = road_band(G, line, hw + 1.3)
        ids, d = b["ids"], b["d"]
        hwe = hw * (1 + 0.06 * n_wide.reshape(-1)[ids])
        edge = 0.20 * n_lobe.reshape(-1)[ids] + 0.07 * n_fray.reshape(-1)[ids]   # край — плавные языки и мелкая бахрома
        surf = sstep(hwe + 0.40, hwe - 0.35, d + edge)
        _flat_max(M.road, ids, surf)
        _flat_max(M.road_edge, ids, np.exp(-((d - hwe - 0.3) / 0.3) ** 2) * (1 - surf))
        _flat_max(M.road_hoof, ids, np.exp(-(b["v"] / 0.25) ** 2) * b["cap"] * surf)
        M.roads.append(dict(b, k=k, line=line, hw=hw, passes=int(o["passes"]), gauge=float(o["gauge"]),
                            sled_gauge=float(o["sled_gauge"])))
    M.road_edge *= 1 - M.road


def field_masks(F, M, lay, seed):
    """Пашенная земля: доля (M.fld), рельеф гряд или борозд (M.f_rel, м), гребень 1 — борозда 0 (M.f_top),
    тропка по краю огорода (M.f_path), межа по краю поля (M.f_meza). Углы многоугольника острые."""
    G, T = F.G, F.G.T
    M.fields, M.fld = [], None
    if not lay.get("fields"):
        return
    rng = np.random.default_rng([seed, 25])
    n_edge, n_row, n_bed = vg.noise(G, 0.3, rng, 2), vg.noise(G, 1.8, rng, 2), vg.noise(G, 2.5, rng, 1)
    M.fld, M.f_rel, M.f_top, M.f_path, M.f_meza = (np.zeros((T, T), np.float32) for _ in range(5))
    for k, fd in enumerate(lay["fields"]):
        kind = fd.get("kind", "garden")
        edge = fd.get("edge", "path" if kind == "garden" else "meza")
        poly = [(float(x), float(y)) for x, y in fd["poly"]]
        th = math.radians(float(fd.get("rows_deg", 0.0)))
        nx, ny = -math.sin(th), math.cos(th)                       # поперёк рядов
        us = [x * nx + y * ny for x, y in poly]
        xs_, ys_ = [p[0] for p in poly], [p[1] for p in poly]
        j0, i0 = (int(v) for v in G.idx(min(xs_) - 1.5, min(ys_) - 1.5))
        j1, i1 = (int(v) + 1 for v in G.idx(max(xs_) + 1.5, max(ys_) + 1.5))
        sl = (slice(j0, j1), slice(i0, i1))
        sd = poly_sdf(G, poly, 2.0, smooth=0)[sl]
        u = G.c[i0:i1][None, :] * np.float32(nx) + G.c[j0:j1][:, None] * np.float32(ny) - np.float32(min(us))
        if kind == "garden":                                       # гряды: плоский верх, скаты, борозда
            W = max(us) - min(us)
            nb = max(1, int(round(W / GARDEN["pitch"])))
            pitch = W / nb
            e = np.abs(np.mod((u + 0.05 * n_row[sl]) / np.float32(pitch), 1.0) - 0.5) * np.float32(pitch)
            top_hw = max(pitch / 2 - GARDEN["furrow"] / 2 - GARDEN["slope"], 0.1)
            top = sstep(top_hw + GARDEN["slope"], top_hw, e)
            dome = np.clip(1 - (e / np.float32(top_hw)) ** 2, 0, 1)
            fade = sstep(0.05, -GARDEN["fade"], sd)
            rel = (GARDEN["height"] * (1 + 0.15 * n_bed[sl]) * (top + 0.12 * dome) - GARDEN["sink"]) * fade
        else:                                                      # борозды плуга
            nb, pitch = 0, FIELD["pitch"]
            top = (0.5 + 0.5 * np.cos((u + 0.03 * n_row[sl]) * np.float32(TAU / pitch))) ** 1.6
            fade = sstep(0.05, -FIELD["fade"], sd)
            rel = FIELD["height"] * (top - 0.45) * fade * (1 + 0.2 * n_bed[sl])
        w = sstep(0.10, -0.10, sd + 0.07 * n_edge[sl])
        np.maximum(M.fld[sl], w, out=M.fld[sl])
        M.f_rel[sl] += rel.astype(np.float32)
        np.maximum(M.f_top[sl], top * w, out=M.f_top[sl])
        if edge == "path":
            np.maximum(M.f_path[sl], np.exp(-((sd - 0.35) / 0.2) ** 2), out=M.f_path[sl])
        elif edge == "meza":
            np.maximum(M.f_meza[sl], np.exp(-((sd - 0.40) / 0.28) ** 2), out=M.f_meza[sl])
        M.fields.append(dict(k=k, kind=kind, edge=edge, rows_deg=float(fd.get("rows_deg", 0.0)), beds=nb,
                             pitch_m=round(pitch, 3), sl=sl, w=w))


def town_tongues(G, line, rng, R=3.5):
    """Край города языками (real): граница сдвинута на off(s) — редкие узкие языки луга в город и голой земли
    наружу, до 2 м; волна вдоль края замкнута."""
    b = road_band(G, line, R)
    a, c = wave(b["s"], rng, (2.0, 5.0), 4, line.length), wave(b["s"], rng, (2.0, 5.0), 4, line.length)
    off = (0.9 * np.clip(a - 0.4, 0, 1.6) ** 2 - 0.8 * np.clip(c - 0.4, 0, 1.6) ** 2) * sstep(R, R - 1.0, b["d"])
    out = np.zeros((G.T, G.T), np.float32)
    out.reshape(-1)[b["ids"]] = off
    return out


def bypass(line, obstacles, margin=0.35, iters=12):
    """Тропа огибает препятствия (x, y, r): точки ближе r + margin уходят вбок — в ту сторону, где ось тропы
    ближе к краю препятствия; ломаная сглаживается; концы (дверь и куда идут) на месте."""
    P = line.P.astype(np.float64).copy()
    hit = False
    for it in range(iters + 1):
        t = np.gradient(P, axis=0)
        t /= np.maximum(np.hypot(t[:, 0], t[:, 1]), 1e-9)[:, None]
        for x, y, r in obstacles:
            dx, dy = P[:, 0] - x, P[:, 1] - y
            push = np.clip(r + margin - np.hypot(dx, dy), 0, None)
            if not push[1:-1].any():
                continue
            hit = True
            i = int(np.argmax(push))
            side = 1.0 if dx[i] * -t[i, 1] + dy[i] * t[i, 0] >= 0 else -1.0     # по левой нормали
            P[1:-1, 0] += -t[1:-1, 1] * side * push[1:-1]
            P[1:-1, 1] += t[1:-1, 0] * side * push[1:-1]
        if it < iters:
            P[1:-1] = 0.25 * P[:-2] + 0.5 * P[1:-1] + 0.25 * P[2:]
    return Line(P, smooth=0) if hit else line


def real_masks(F, M, lay, seed):
    """Стройки (sites): щепа гуще. Тропы (real): полоса с плавающей шириной и рваным краем (M.path_w), середина
    вытоптана (M.path_core), край, где растут пучки (M.path_edge); у дверей вытоптанный пятачок."""
    G, T = F.G, F.G.T
    M.sites, M.site = [tuple(float(v) for v in s) for s in lay.get("sites", [])], None
    if M.sites:
        M.site = np.zeros((T, T), np.float32)
        for x, y, r in M.sites:
            sl, xs, ys = _window(G, x, y, r + 2.5)
            np.maximum(M.site[sl], sstep(r + 2.0, 0.4 * r, np.hypot(xs - x, ys - y)), out=M.site[sl])
    M.path_w = M.path_core = M.path_edge = M.path_walk = M.mud = None
    M.props, M.muds = [], []
    if not ({"paths", "doors"} & M.real) or not M.paths:
        return
    rng = np.random.default_rng([seed, 27])
    n_e = vg.noise(G, 0.22, rng, 2)
    M.path_w, M.path_core, M.path_edge, M.path_walk = (np.zeros((T, T), np.float32) for _ in range(4))
    for line in M.paths:
        if "paths" in M.real:
            b = road_band(G, line, 1.0)
            ids = b["ids"]
            hw = np.float32(PATH["hw"]) * (1 + PATH["vary"] * np.clip(wave(b["s"], rng, (2.0, 6.0), 3), -1.6, 1.6))
            av = np.abs(b["v"]) + PATH["edge"] * n_e.reshape(-1)[ids]
            _flat_max(M.path_w, ids, sstep(hw + 0.10, hw - 0.12, av) * b["cap"])
            _flat_max(M.path_core, ids, sstep(0.6 * hw, 0.15 * hw, np.abs(b["v"])) * b["cap"])
            _flat_max(M.path_edge, ids, np.exp(-((av - hw) / 0.09) ** 2) * b["cap"])
            _flat_max(M.path_walk, ids, sstep(WALK[1] * hw, WALK[0] * hw, np.abs(b["v"])) * b["cap"])
        if "doors" in M.real:                                      # вытоптанный пятачок у двери, край неровный
            x0, y0, h0 = line.at(0.0)
            sl, xs, ys = _window(G, x0, y0, 1.6)
            u = (xs - x0) * math.cos(h0) + (ys - y0) * math.sin(h0) - 0.3
            v = -(xs - x0) * math.sin(h0) + (ys - y0) * math.cos(h0)
            r = np.hypot(u / 0.85, v / 1.05) + 0.15 * n_e[sl]
            np.maximum(M.path_w[sl], sstep(1.0, 0.55, r), out=M.path_w[sl])
            np.maximum(M.path_core[sl], 0.45 * sstep(0.6, 0.1, r), out=M.path_core[sl])
            np.maximum(M.path_walk[sl], sstep(0.85, 0.6, r), out=M.path_walk[sl])
            np.maximum(M.path_edge[sl], 0.7 * np.exp(-((r - 1.0) / 0.12) ** 2), out=M.path_edge[sl])


def path_hollows(F, M, H, seed):
    """Грязь в низинке, камень или корень на тропе (real). На тропе от 4 м — самое низкое место против соседних
    ±2 м: там ямка глубже (PATH["mud_depth"]) и грязь (M.mud). Камень — на чётных тропах, корень — на нечётных,
    в другом месте тропы (M.props; сетку ставит path_props)."""
    G = F.G
    rng = np.random.default_rng([seed, 33])
    M.mud = np.zeros((G.T, G.T), np.float32)
    for k, line in enumerate(M.paths):
        L, sm = line.length, None
        if L >= PATH["mud_min_m"]:
            ss = np.arange(1.8, L - 1.0, 0.25)                     # не у самой двери
            xy = np.array([line.at(s)[:2] for s in ss])
            h = G.at(H, xy[:, 0], xy[:, 1]).astype(np.float64)
            w = 8
            hm = np.convolve(np.pad(h, w, mode="edge"), np.ones(2 * w + 1) / (2 * w + 1), mode="valid")
            sm = float(ss[int(np.argmin(h - hm + 0.003 * rng.standard_normal(len(h))))])
            x, y, hd = line.at(sm, rng.normal(0, 0.04))
            sl, xs, ys = _window(G, x, y, 1.5)
            u = (xs - x) * math.cos(hd) + (ys - y) * math.sin(hd)
            v = -(xs - x) * math.sin(hd) + (ys - y) * math.cos(hd)
            ph, lm, wm = rng.uniform(0, TAU), rng.uniform(0.6, 0.9), rng.uniform(0.40, 0.55)
            r = np.hypot(u / lm, v / wm) * (1 + 0.15 * np.sin(3 * np.arctan2(v, u) + ph))
            H[sl] -= (PATH["mud_depth"] * sstep(1.3, 0.0, r)).astype(np.float32)
            np.maximum(M.mud[sl], sstep(1.0, 0.6, r), out=M.mud[sl])
            M.muds.append(dict(path=k, s_m=round(sm, 2), xy=[round(x, 2), round(y, 2)]))
        if L >= PATH["prop_min_m"] and "props" in M.real:
            for _ in range(16):
                sp = rng.uniform(0.3 * L, 0.8 * L)
                if sm is None or abs(sp - sm) > 1.5:
                    break
            side = 1.0 if rng.random() < 0.5 else -1.0     # у края тропы, не на ходовой полосе (WALK)
            x, y, hd = line.at(sp, side * (PATH["hw"] * (1 + 1.6 * PATH["vary"]) + 0.08))
            M.props.append(dict(kind="stone" if k % 2 == 0 else "root", path=k, s_m=round(sp, 2), x=x, y=y, hd=hd))


def _band_dist(R, offset, wob):
    off = offset + wob[0] * np.sin(R["s"] * np.float32(wob[1]) + np.float32(wob[2]))
    return np.abs(R["v"] - off)


def _band_wear(t, R, dist, width, wear):
    g = wear * np.exp(-(dist / np.float32(0.9 * width)) ** 2) * R["cap"]
    f, ids = t.wear.reshape(-1), R["ids"]
    f[ids] = 1 - (1 - f[ids]) * (1 - g)


def _band_dent(t, R, dist, soft, tau, rimk, width, depth, age_h, press=1.0, rim=0.1, kind="wheel"):
    """Колесо или полоз по полосе дороги — как vground.Trails.track (dent=True), только пиксели полосы."""
    ids, cap, hw = R["ids"], R["cap"], width / 2
    prof = sstep(hw + 0.012, hw - 0.010, dist) * (0.8 + 0.2 * np.cos(np.minimum(dist / hw, 1.0) * (math.pi / 2))) * cap
    k = np.exp(np.float32(-age_h * vg.LN2) / tau) * soft
    _flat_max(t.dent, ids, (depth * prof) * k)
    if rim > 0:
        ring = np.exp(-((dist - hw - 0.02) / 0.018) ** 2) * cap
        _flat_max(t.rim, ids, (rim * depth * ring) * k * rimk)
    kp = press * math.exp(-age_h * vg.LN2 / t.press_tau)
    if kp > 0.01:
        _flat_max(t.press, ids, kp * np.minimum(1.0, prof * 1.5))
    t.n[kind] += 1


def road_wear(F, M, tr, seed, winter):
    """До мягкости: полотно натоптано, проезды (колёса или полозья) и копыта добавляют своё, колея промята многими
    проездами (R["groove"], 0..1); летом трава у края примята и вытерта."""
    season = "winter" if winter else "summer"
    np.maximum(tr.wear, ROAD_WEAR[season] * M.road, out=tr.wear)
    if not winter:
        np.maximum(tr.wear, ROAD_EDGE["wear"] * M.road_edge, out=tr.wear)
        np.maximum(tr.press, ROAD_EDGE["press"] * M.road_edge, out=tr.press)
    for R in M.roads:
        rng = np.random.default_rng([seed, 311 if winter else 111, R["k"]])
        if winter:
            n, C, g = max(1, int(round(R["passes"] * SLED["share"]))), SLED, R["sled_gauge"]
            width = SLED["runner"]
        else:
            n, C, g, width = R["passes"], CART, R["gauge"], CART["wheel"]
        passes, hooves = vg.cart_passes(R["line"], n, C["every_h"], C["last_h"], rng, g, C["hoof_step"])
        acc = np.zeros(len(R["ids"]), np.float32)
        for age, off, gg, wob in passes:
            for sd in (-1, 1):
                dist = _band_dist(R, off + sd * gg / 2, wob)
                _band_wear(tr, R, dist, width, C["wear"])
                acc = 1 - (1 - acc) * (1 - RUT["grow"] * np.exp(-(dist / np.float32(RUT["sigma"])) ** 2) * R["cap"])
        for _, x, y, _ in hooves:
            tr.wear_blob(x, y, 0.09, C["hoof_wear"])
        R["groove"], R["ev"], R["n_passes"], R["n_hooves"] = acc, (passes, hooves), len(passes), len(hooves)


def road_dents(F, M, tr, winter, old=None, snow_age=30.0):
    """Вмятины проездов с поправкой на давность, как в vground: летом колёса — до 300 ч, копыта — до 160 ч;
    зимой полозья и копыта в свежем снегу (tr) или под снегопадом (old)."""
    for R in M.roads:
        ids = R["ids"]
        soft, tau, rimk = (a.reshape(-1)[ids] for a in (tr.soft, tr.tau, tr.rimk))
        passes, hooves = R["ev"]
        for age, off, g, wob in passes:
            if not winter and age >= CART["dent_h"]:
                continue
            t = tr if (not winter or age < snow_age) else old
            for sd in (-1, 1):
                dist = _band_dist(R, off + sd * g / 2, wob)
                if winter:
                    _band_dent(t, R, dist, soft, tau, rimk, SLED["runner"], vg.DEPTH_WINTER["runner"], age,
                               press=1.0, rim=0.25, kind="runner")
                else:
                    _band_dent(t, R, dist, soft, tau, rimk, CART["wheel"], vg.DEPTH_SUMMER["wheel"], age, rim=0.06)
        for age, x, y, hd in hooves:
            if winter and age < SLED["hoof_h"]:
                (tr if age < snow_age else old).stamp("hoof", x, y, hd, vg.DEPTH_WINTER["hoof"], age, press=0.0, rim=0.3)
            elif not winter and age < CART["hoof_h"]:
                tr.stamp("hoof", x, y, hd, vg.DEPTH_SUMMER["hoof"], age, rim=0.08)
        R["ev"] = None


def road_groove(F, M, tr, season):
    """Промятая колея: доля 0..1 (tr.rut) — для цвета; летом сразу в рельеф (tr.trough) с выдавленной по бокам
    землёй. Зимой рельеф правит overlay_winter (у снега свой trough в vground.compose_winter)."""
    G = F.G
    tr.rut = np.zeros((G.T, G.T), np.float32)
    for R in M.roads:
        _flat_max(tr.rut, R["ids"], R["groove"])
        R["groove"] = None
    if season == "summer":
        lip = np.clip(vg.blur(G, tr.rut, 0.08) - tr.rut, 0, 1)
        tr.trough += (RUT["summer"] * (tr.rut - RUT["lip"] * lip)).astype(np.float32)


def extra_wear(F, M, tr, seed, winter):
    """Натоптанность новых частей до мягкости: дороги, тропка вокруг огорода, тропы и пятачки у дверей (real)."""
    if M.roads:
        road_wear(F, M, tr, seed, winter)
    if M.fields:
        np.maximum(tr.wear, (0.55 if winter else 0.7) * M.f_path, out=tr.wear)
    if M.path_w is not None:
        np.maximum(tr.wear, 0.5 * M.path_w + 0.45 * M.path_core, out=tr.wear)


def more_meza(F, M, B, tr, seed):
    """Где ещё растут пучки (зимой — торчат стебли): межа поля; край троп и пятачков у дверей (real) — пятнами,
    трава наползает на тропу с краёв."""
    G = F.G
    if M.fields:
        np.maximum(B.meza, M.f_meza * (1 - M.fld) * (1 - tr.wear) * F.inside, out=B.meza)
    if M.path_edge is not None:
        patch = sstep(-0.3, 0.7, vg.noise(G, 0.6, np.random.default_rng([seed, 53]), 1))
        m = 0.85 * M.path_edge * patch * (1 - M.street) * (1 - M.pm) * F.inside
        if M.roads:
            m *= 1 - M.road
        np.maximum(B.meza, m, out=B.meza)
    if "tongues" in M.real:                       # у края города трава заходит пучками
        patch = sstep(-0.2, 0.8, vg.noise(G, 0.9, np.random.default_rng([seed, 57]), 1))
        band = 4 * M.tin * (1 - M.tin) * patch * (1 - tr.wear) ** 2 * (1 - M.pm) * (1 - M.street) * F.inside
        np.maximum(B.meza, 0.8 * band, out=B.meza)


def more_chips(M, cd, tw):
    """Щепа гуще: real — у изб; sites — у стройки, почти сплошь."""
    if "chips" in M.real:
        cd = cd + 0.25 * M.near * (1 - tw)
    if M.site is not None:
        cd = np.maximum(cd, 1.35 * M.site * (1 - 0.6 * tw))
    return np.clip(cd, 0, 1.4).astype(np.float32)


def overlay_summer(F, M, B, tr, P, comp, extra, seed):
    """Лето, поверх зон: тропы (середина темнее, грязь в низинке), пашня, дорога. Пашня — тёмная (#6B5140):
    гребни суше и светлее, в бороздах сыро и темнее, мелкие комья. Дорога — земля (#9C7C58): в колее темнее и
    сырее, середина взбита копытами. На полотне, пашне и в грязи трава не растёт."""
    G = F.G
    dk, cv = P["dentk"], P["cv"]
    alb, Hg, rough = comp["alb"], comp["Hg"], comp["rough"]
    dd = np.clip(tr.dent / 0.02, 0, 1) * dk
    if M.path_core is not None:
        core, ed, hdk = M.path_core * F.inside, vg.col("earth_dark"), col("humus_dark")
        for ch in range(3):
            tc = ed[ch] + (hdk[ch] - ed[ch]) * M.tin
            alb[..., ch] += (tc * 0.92 - alb[..., ch]) * (0.24 * core)
        rough -= 0.08 * core
    if M.mud is not None and M.mud.any():
        mm, md = M.mud, vg.col("mud")
        for ch in range(3):
            alb[..., ch] += (md[ch] * (0.85 + 0.1 * B.n_clod) - alb[..., ch]) * mm
        rough += (0.42 - 0.27 * sstep(0.7, 1.0, mm) - rough) * mm
        extra["b_grass_w"] *= 1 - mm
    if M.fields:
        wf, top = M.fld, M.f_top
        n_cl = vg.noise(G, 0.07, np.random.default_rng([seed, 27]), 2)             # комья
        Hf = B.H - tr.trough + dk * (tr.rim - tr.dent) + (0.012 * n_cl + 0.004 * B.n_clod) * P["bump"]
        cav = np.clip((vg.blur(G, Hf, 0.07) - Hf) / 0.010, 0, 1) * P["cav"]
        lit = sstep(1.0, 2.0, n_cl) * 0.35                                          # сухие макушки комьев
        pl, pt, md = vg.col("plow"), vg.col("plow_top"), vg.col("mud")
        for ch in range(3):
            c = pl[ch] + (pt[ch] - pl[ch]) * (0.5 * top)
            c = c + (md[ch] - c) * (0.45 * (1 - top))
            c = (c + (pt[ch] - c) * lit) * (0.93 + 0.07 * cv * n_cl)
            alb[..., ch] += (c * (1 - 0.25 * dd) * (1 - 0.30 * cav) - alb[..., ch]) * wf
        Hg += (Hf - Hg) * wf
        rough += (np.clip(0.97 - 0.15 * (1 - top), 0.3, 1) - rough) * wf
        extra["b_grass_w"] *= 1 - wf
        del n_cl, Hf, cav, lit
    if M.roads:
        wr, rut, hoof = sstep(0.25, 0.9, M.road), tr.rut, M.road_hoof
        ts = np.clip(0.80 + cv * (0.12 * B.n_patch + 0.08 * B.n_clod) - 0.45 * B.conc_n + 0.10 * B.convex, 0, 1)
        Hr = B.H - tr.trough + dk * (tr.rim - tr.dent) + 0.004 * B.n_clod * P["bump"]
        cav = np.clip((vg.blur(G, Hr, 0.07) - Hr) / 0.010, 0, 1) * P["cav"]
        ea, ed, md = vg.col("earth"), vg.col("earth_dark"), vg.col("mud")
        for ch in range(3):
            c = ed[ch] + (ea[ch] - ed[ch]) * ts
            c = c + (ed[ch] - c) * (0.35 * hoof)                                   # середину взбили копыта
            c = c + (md[ch] - c) * (0.65 * rut)                                    # в колее темнее и сырее
            alb[..., ch] += (c * (1 - 0.22 * dd) * (1 - 0.30 * cav) - alb[..., ch]) * wr
        Hg += (Hr - Hg) * wr
        rough += (np.clip(0.95 - 0.35 * rut, 0.4, 1) - rough) * wr
        extra["b_grass_w"] *= 1 - M.road
        del ts, Hr, cav


def overlay_winter(F, M, comp, new):
    """Зима: санный след промят и накатан до блеска — чуть темнее и голубее; середина дороги буроватая от копыт
    и сена; гряды огорода проступают под снегом сильнее (FIELD_SNOW)."""
    G = F.G
    alb, Hg = comp["alb"], comp["Hg"]
    if M.fields:
        Hg += (FIELD_SNOW * vg.blur(G, M.f_rel, 0.12)).astype(np.float32)
    if M.roads:
        rut, hoof = new.rut, M.road_hoof * sstep(0.35, 0.85, M.road)
        Hg -= (RUT["winter"] * rut).astype(np.float32)
        ss, dirt = vg.col("snow_shade"), mix(vg.col("straw"), vg.col("earth_dark"), 0.55)
        for ch in range(3):
            a = alb[..., ch]
            a += (ss[ch] * 0.9 - a) * (0.40 * rut)
            a += (dirt[ch] - a) * (0.12 * hoof)
        comp["rough"] = np.clip(comp["rough"] - 0.35 * rut, 0.15, 1).astype(np.float32)


def road_numbers(F, M, comp, tr, winter):
    """Глубина колеи по готовой земле, см: гребни по бокам колеи (±0,3 м от её середины) против дна (самое низкое
    на ±0,1 м) — по полной высоте (сетка и Bump, Hg) и по сетке (Hm); через 0,5 м, только на участке."""
    G = F.G
    lats = np.array([-0.30, -0.10, -0.05, 0.0, 0.05, 0.10, 0.30])
    out = []
    for R in M.roads:
        line, g = R["line"], (R["sled_gauge"] if winter else R["gauge"])
        pts = np.array([line.at(s, sd * g / 2 + dl)[:2] for s in np.arange(0.25, line.length, 0.5)
                        for sd in (-1, 1) for dl in lats]).reshape(-1, len(lats), 2)
        ok = G.at(F.inside, pts[..., 0], pts[..., 1]).min(axis=1) > 0.5
        dep = {}
        for key in ("Hg", "Hm"):
            h = G.at(comp[key], pts[..., 0], pts[..., 1])[ok].astype(np.float64)
            dep[key] = (0.5 * (h[:, 0] + h[:, -1]) - h[:, 1:-1].min(axis=1)) * 100
        q = lambda a, p: round(float(np.percentile(a, p)), 2) if len(a) else None  # noqa: E731
        ids = R["ids"]
        out.append(dict(length_m=round(line.length, 1), width_m=round(2 * R["hw"], 2), gauge_m=g,
                        passes=R["n_passes"], hooves=R["n_hooves"], samples=int(ok.sum()),
                        rut_cm=dict(p50=q(dep["Hg"], 50), p90=q(dep["Hg"], 90), mesh_p50=q(dep["Hm"], 50)),
                        fresh_dent_cm=round(float(tr.dent.reshape(-1)[ids].max()) * 100, 2),
                        groove_cm=round(RUT["winter" if winter else "summer"] * float(tr.rut.reshape(-1)[ids].max())
                                        * 100, 2)))
    return out


def field_numbers(F, M, comp):
    """Пашня: площадь, гряды, перепад рельефа по готовой земле (между 3 и 97 % отклонения от сглаженной), см."""
    G = F.G
    Hs = vg.blur(G, comp["Hg"], 0.8)
    out = []
    for fd in M.fields:
        sl, w = fd["sl"], fd["w"]
        m = (w > 0.95) & (F.inside[sl] > 0)
        d = (comp["Hg"][sl] - Hs[sl])[m]
        out.append(dict(kind=fd["kind"], edge=fd["edge"], rows_deg=fd["rows_deg"], beds=fd["beds"],
                        pitch_m=fd["pitch_m"], area_m2=round(float((w * F.inside[sl]).sum()) * F.pa, 1),
                        relief_cm=round(float(np.percentile(d, 97) - np.percentile(d, 3)) * 100, 1) if m.any() else None))
    return out


def new_masks(F, M, tr, winter):
    """Маски для сверки середины слоя с палитрой (как в town_probe): дорога, пашня; колея и зима — справкой."""
    ins = F.inside > 0
    out = {}
    if M.roads:
        core = (M.road > 0.95) & ins
        quiet = core & (tr.rut < 0.05) & (M.road_hoof < 0.15) & (tr.dent < 0.002)
        if winter:
            out["дорога, снег"] = (quiet, vg.GPAL["snow_packed"], None, True)
            out["санный след"] = (core & (tr.rut > 0.6), vg.GPAL["snow_shade"], None, True)
        else:
            out["дорога"] = (quiet, vg.GPAL["earth"], None, False)
            out["колея"] = (core & (tr.rut > 0.6), vg.GPAL["mud"], None, True)
    if M.fields:
        m = (M.fld > 0.95) & ins
        out["пашня, снег" if winter else "пашня"] = (m, vg.GPAL["snow" if winter else "plow"], None, winter)
    return out


# ---------------------------------------------------------------- камень и корень на тропе, камешки
def _sphere(seg=14, nr=7):
    """Единичная сфера: вершины (полюс внизу, кольца, полюс вверху) и треугольники — как в vground.pebbles."""
    phi = np.linspace(0, math.pi, nr + 1)[1:-1]
    th = np.arange(seg) * (TAU / seg)
    V = ([(0.0, 0.0, -1.0)] + [(math.sin(a) * math.cos(b), math.sin(a) * math.sin(b), -math.cos(a))
                               for a in phi for b in th] + [(0.0, 0.0, 1.0)])
    nrg = len(phi)
    tri = [(0, 1 + (j + 1) % seg, 1 + j) for j in range(seg)]
    for i in range(nrg - 1):
        for j in range(seg):
            a, b = 1 + i * seg + j, 1 + i * seg + (j + 1) % seg
            tri += [(a, b, b + seg), (a, b + seg, a + seg)]
    top = len(V) - 1
    tri += [(1 + (nrg - 1) * seg + j, 1 + (nrg - 1) * seg + (j + 1) % seg, top) for j in range(seg)]
    return np.array(V, np.float32), np.array(tri, np.int32)


def stone_mesh(G, Hm, x, y, sx, sy, sz, rot, rng, sink=0.6, col_hex="#ADA8A0"):
    """Камень: сплюснутый неровный эллипсоид, на долю sink по высоте в земле; макушка стёрта и светлее, низ темнее."""
    U, Fc = _sphere()
    a, b, c = rng.uniform(0, TAU, 3)
    nrm = 1 + 0.08 * np.sin(2.3 * U[:, 0] + a) * np.cos(1.7 * U[:, 1] + b) + 0.05 * np.sin(3.1 * U[:, 2] + c)
    Pp = U * nrm[:, None]
    Pp[:, 2] = np.where(Pp[:, 2] > 0, 0.75 * Pp[:, 2], Pp[:, 2])
    cr, sr = math.cos(rot), math.sin(rot)
    lx, ly, lz = Pp[:, 0] * sx, Pp[:, 1] * sy, Pp[:, 2] * sz
    zc = float(G.at(Hm, x, y)) + sz * (1 - 1.75 * sink)
    V = np.stack([x + lx * cr - ly * sr, y + lx * sr + ly * cr, zc + lz], -1).astype(np.float32)
    base = np.array(lin(hexs(col_hex)), np.float32) * np.float32(rng.uniform(0.82, 1.02))
    C = base[None, :] * (0.62 + 0.38 * (U[:, 2:3] + 1) / 2) * (1 + 0.12 * np.clip(U[:, 2:3], 0, 1))
    C = C + (vg.col("earth_dark")[None, :] * 0.8 - C) * (0.5 * sstep(-0.1, -0.6, U[:, 2:3]))
    return V, Fc, C.astype(np.float32)


def root_mesh(G, Hm, p, rng, sides=8, segs=16):
    """Корень поперёк тропы: изогнутая жила 1,3–1,8 м, к одному концу толще, наполовину в земле, концы уходят
    вглубь; сверху посередине натёрт ногами до светлого."""
    L = rng.uniform(1.3, 1.8)
    ang = p["hd"] + math.pi / 2 + rng.uniform(-0.45, 0.45)
    ca, sa = math.cos(ang), math.sin(ang)
    bend, ph = rng.uniform(-0.15, 0.15), rng.uniform(0, TAU)
    t = np.linspace(-0.5, 0.5, segs + 1)
    off = bend * (1 - (2 * t) ** 2) + 0.03 * np.sin(9 * t + ph)
    cx, cy = p["x"] + t * L * ca - off * sa, p["y"] + t * L * sa + off * ca
    r = rng.uniform(0.040, 0.060) * (1.25 - 0.6 * (t + 0.5))
    cz = G.at(Hm, cx, cy) - 0.35 * r - 0.05 * np.abs(2 * t) ** 3
    tx, ty = np.gradient(cx), np.gradient(cy)
    tn = np.hypot(tx, ty)
    nx, ny = -ty / tn, tx / tn
    th = np.arange(sides) * (TAU / sides)
    cth, sth = np.cos(th), np.sin(th)
    V = np.empty((segs + 1, sides, 3), np.float32)
    V[..., 0] = cx[:, None] + r[:, None] * cth[None, :] * nx[:, None]
    V[..., 1] = cy[:, None] + r[:, None] * cth[None, :] * ny[:, None]
    V[..., 2] = cz[:, None] + r[:, None] * sth[None, :]
    idx = np.arange((segs + 1) * sides).reshape(segs + 1, sides)
    a, b = idx[:-1], np.roll(idx[:-1], -1, axis=1)
    c, d = np.roll(idx[1:], -1, axis=1), idx[1:]
    Fc = np.concatenate([np.stack([a, b, c], -1).reshape(-1, 3), np.stack([a, c, d], -1).reshape(-1, 3)]).astype(np.int32)
    bark, worn = np.array(lin(hexs("#6B5644")), np.float32), np.array(lin(hexs("#9A8468")), np.float32)
    top = np.clip(sth, 0, 1)[None, :] * sstep(0.45, 0.1, np.abs(t))[:, None]
    C = bark[None, None, :] * (0.7 + 0.3 * (sth[None, :, None] + 1) / 2) + (worn - bark)[None, None, :] * top[..., None]
    return V.reshape(-1, 3), Fc, C.reshape(-1, 3).astype(np.float32)


def path_props(F, M, Hm, seed):
    """Камень или корень на тропах (real): одна сетка с цветом в вершинах."""
    if not M.props:
        return None
    G = F.G
    rng = np.random.default_rng([seed, 35])
    Vs, Fs, Cs, off = [], [], [], 0
    for p in M.props:
        if p["kind"] == "stone":
            V, Fc, C = stone_mesh(G, Hm, p["x"], p["y"], rng.uniform(0.11, 0.16), rng.uniform(0.08, 0.12),
                                  rng.uniform(0.06, 0.08), p["hd"] + rng.uniform(-0.6, 0.6), rng, sink=0.62)
        else:
            V, Fc, C = root_mesh(G, Hm, p, rng)
        Vs.append(V)
        Fs.append(Fc + off)
        Cs.append(C)
        off += len(V)
    return np.concatenate(Vs), np.concatenate(Fs), np.concatenate(Cs), len(M.props)


def path_pebbles(F, M, B, tr, Hm, seed):
    """Камешки по тропам, дорогам и городу (real) — vground.pebbles: гуще у края троп и колей (натоптанность
    0,1–0,4), реже везде; не в лесу и не у воды."""
    bp, tp = vg.Base(), Masks()
    bp.field, bp.wet, tp.wear = (1 - F.inside * (1 - M.fin)).astype(np.float32), B.wet, tr.wear
    n = int(min(800, PATH["pebbles_m2"] * float(F.inside.sum()) * F.pa))
    res = vg.pebbles(F.G, bp, tp, dict(Hm=Hm), n, seed + 1000)
    if res is None:
        return None
    V, Fc, C, k = res
    return V, Fc, (C * 0.8).astype(np.float32), k                 # в пыли и тени — темнее береговых


def edge_tufts(F, M, B, tr, Hm, P, seed, out_xy=None):
    """Трава наползает на тропы и дорогу с краёв (real): пучки гуще по краю троп и пятачков у дверей, у дороги —
    примятые (vground.summer_tufts; цвет — трава с пылью)."""
    G = F.G
    m = M.path_edge if M.path_edge is not None else np.zeros((G.T, G.T), np.float32)
    if M.roads:
        m = np.maximum(m, 0.6 * M.road_edge)
    m = m * sstep(-0.4, 0.6, vg.noise(G, 0.5, np.random.default_rng([seed, 55]), 1)) * F.inside * (1 - M.pm)
    m = (m * (1 - M.street) * ((1 - M.fld) if M.fields else 1.0)).astype(np.float32)
    n = int(PATH["edge_tufts_m2"] * float(m.sum()) * F.pa)
    if n <= 0:
        return None
    xy, u, prm = vg.tuft_cands(G, seed + 7, 60000)
    k = G.at(m, xy[:, 0], xy[:, 1]) > 0.15
    ko = keep_out(M)                         # наползает с краёв, но не на ходовую полосу (физика)
    if ko is not None:
        k &= G.at(ko, xy[:, 0], xy[:, 1]) < KO_MAX
    if out_xy is not None:
        out_xy.append(xy[k])
    bs, ts = vg.Base(), Masks()
    bs.meza, bs.wet, ts.wear, ts.press = B.meza, B.wet, (0.4 * tr.wear).astype(np.float32), tr.press
    alb = np.broadcast_to(mix(vg.col("grass"), vg.col("grass_dry"), 0.3), (G.T, G.T, 3))
    return vg.summer_tufts(G, bs, ts, dict(b=[m], Hm=Hm, alb=alb), (xy[k], u[k], prm[k]), dict(P, tufts=n), seed + 7)


# ---------------------------------------------------------------- мелкий слой земли (для всех раскладок)
# Земля — 24–32 точки на метр, а точка кадра с 14 м — 0,7 см: без мелкого слоя фактура растянута в 5–9 раз
# (art/README.md, «чёткость»). Мелкий слой — бесшовный лист 2 м по 192 точки на метр, двумя наложениями (2 м и
# 2,7 м под 37°: повтор не виден); смешивается в материале, массивы земли (и их хэши) не трогает.
FINE = dict(tile=2.0, px=192, tile2=2.7, rot2=37.0, hscale=0.008,
            summer=dict(alb=0.30, h=1.0, chip=1.0, peb=0.9, grass=0.35),
            winter=dict(alb=0.05, h=0.45, chip=0.0, peb=0.0, grass=1.0))
FINE_COL = dict(chip="#CDB58E", pebble="#A8A196")
# Щепа земли города: насколько крапина уходит в цвет щепы (0,8 — как в пробе города 29.11). Старая щепа серая, как
# выветренное дерево; в общем виде деревни (village.py) — мягче, иначе двор с 14 м читается гравием.
TOWN_CHIP = dict(alpha=0.8)

# Фотофактуры CC0 с Poly Haven (docs/лицензии.md; слово владельца 30.11: «текстуры земли нужны еще выше разрешением,
# еще выше качество»). Поверх цвета земли — множитель из фото со средним 1 по каждому каналу (палитра та же) и
# нормали фото. Доли фактур — по месту: дорога, пашня, трава (и лес), остальное — двор (утоптанный грунт).
# Наборов четыре: у EEVEE на Metal не больше 16 текстур на материал (12 своих и служебные); хвойная подстилка
# (forrest_ground_03 скачана) — в Godot, там наборы лягут массивом текстур. Повтор плитки не виден: у каждой фактуры две выборки (своя плитка и в 1,37 раза крупнее под 37°),
# смешанные крупным шумом. Плитка 1,3–3 м на 2048 точек — 0,6–1,5 мм на точку; с 14 м точка экрана 4,5–7 мм.
# По умолчанию выключено (k = 0): узлов нет, превью и хэши прежние; общий вид (village.py) ставит k = 1.
PHOTO_DIR = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "textures", "ground"))
PHOTO = dict(k=0.0, col=0.75, nrm=0.7, noise_m=7.0, sets=dict(
    yard=("park_dirt", 3.0), road=("dry_mud_field_001", 3.0), field=("brown_mud_dry", 1.3),
    grass=("sparse_grass", 2.0)))
_PHOTO_IMG = {}


def photo_image(pid, kind):
    """Карта фото (diff — цвет sRGB, nor — нормали) и для цвета — среднее линейное по каналам."""
    key = (pid, kind)
    if key not in _PHOTO_IMG:
        name = "%s_%s" % (pid, "diff_2k" if kind == "diff" else "nor_gl_2k")
        im = bpy.data.images.load(os.path.join(PHOTO_DIR, pid, name + ".jpg"), check_existing=True)
        mean = None
        if kind == "diff":
            buf = np.empty(im.size[0] * im.size[1] * 4, np.float32)
            im.pixels.foreach_get(buf)
            c = buf.reshape(-1, 4)[:, :3]
            c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
            mean = tuple(float(x) for x in c.mean(0))
            del buf, c
        else:
            im.colorspace_settings.name = "Non-Color"
        _PHOTO_IMG[key] = (im, mean)
    return _PHOTO_IMG[key]


def photo_weights(M, soil):
    """Доли фактур (0…1) в каналах: R — дорога, G — пашня, B — лес (пока трава: см. PHOTO), A — трава;
    двор — что осталось (считает материал)."""
    z = np.zeros_like(soil)
    fin = np.clip(M.fin, 0, 1)
    road = (M.road if M.road is not None else z) * soil * (1 - fin)
    field = (M.fld if M.fld is not None else z) * soil * (1 - fin)
    grass = (1 - soil) * (1 - fin) + fin
    return np.clip(np.stack([road, field, z, grass], -1), 0, 1).astype(np.float32)


def _photo_nodes(nt, tc, wsock, k):
    """Слой фото: множитель цвета (среднее 1) и цвет карты нормалей, смешанные долями wsock (road, field, forest,
    grass; двор — 1 − сумма). Возвращает (множитель, цвет нормалей)."""
    N, Lk = nt.nodes, nt.links
    nz = N.new("ShaderNodeTexNoise")
    Lk.new(tc.outputs["Object"], nz.inputs["Vector"])
    nz.inputs["Scale"].default_value = 1.0 / PHOTO["noise_m"]
    blend = _mnode(nt, "MULTIPLY_ADD", _mnode(nt, "SUBTRACT", nz.outputs["Fac"], 0.5), 4.0, 0.5, clamp=True)
    yard = _mnode(nt, "SUBTRACT", 1.0, _mnode(nt, "ADD", _mnode(nt, "ADD", wsock["road"], wsock["field"]),
                                              wsock["grass"]), clamp=True)
    weights = dict(wsock, yard=yard)
    col_sum = nrm_sum = None
    for j, (key, (pid, size)) in enumerate(sorted(PHOTO["sets"].items())):
        imc, mean = photo_image(pid, "diff")
        imn, _ = photo_image(pid, "nor")
        maps = []
        for sc, rot, loc in ((size, 0.0, (0.0, 0.0)), (size * 1.37, 37.0, (0.29 + 0.11 * j, 0.53 + 0.07 * j))):
            mp = N.new("ShaderNodeMapping")
            Lk.new(tc.outputs["Object"], mp.inputs["Vector"])
            mp.inputs["Scale"].default_value = (1.0 / sc, 1.0 / sc, 1.0 / sc)
            mp.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(rot))
            mp.inputs["Location"].default_value = (loc[0], loc[1], 0.0)
            maps.append(mp.outputs["Vector"])

        def img(im, vec):
            t = N.new("ShaderNodeTexImage")
            t.image, t.interpolation, t.extension = im, "Linear", "REPEAT"
            Lk.new(vec, t.inputs["Vector"])
            return t.outputs["Color"]
        ca, cb = img(imc, maps[0]), img(imc, maps[1])
        cm = _vmix(nt, ca, cb, blend)
        mult = _vnode(nt, "DIVIDE", cm, tuple(max(m, 1e-4) for m in mean))
        mult = _vmix(nt, (1.0, 1.0, 1.0), mult, _mnode(nt, "MULTIPLY", PHOTO["col"], k))
        part = _vnode(nt, "SCALE", mult, scale=weights[key])
        col_sum = part if col_sum is None else _vnode(nt, "ADD", col_sum, part)
        npart = _vnode(nt, "SCALE", img(imn, maps[0]), scale=weights[key])   # нормали — с выборки без поворота
        nrm_sum = npart if nrm_sum is None else _vnode(nt, "ADD", nrm_sum, npart)
    return col_sum, nrm_sum
_FINE = {}


def fine_tile(seed):
    """Лист мелкого слоя (FINE["tile"] м, FINE["px"] точек на метр, бесшовный: шум — через БПФ, пятна — с переносом
    через край). R — тон почвы (0,5 — как есть), G — крошка щепы, B — высота (0,5 — ноль, ±FINE["hscale"] м),
    A — камешки. Зерно ~1 см, крошка ~3 см, комья 1,5–4 см (макушка суше и светлее, у основания тень)."""
    if seed in _FINE:
        return _FINE[seed]
    px, S = FINE["px"], FINE["tile"]
    N = int(round(S * px))
    rng = np.random.default_rng([seed, 501])
    k = np.fft.fftfreq(N, d=1.0 / px)
    K = np.hypot(k[None, :], k[:, None])

    def band(lam, w=0.55):
        f = np.exp(-(np.log(np.maximum(K, 1e-3) * lam) / w) ** 2)
        a = np.fft.ifft2(np.fft.fft2(rng.standard_normal((N, N))) * f).real
        return (a / a.std()).astype(np.float32)

    grain, crumb = band(0.010), band(0.032)
    tone = 0.45 * grain + 0.35 * crumb
    hgt = 0.0005 * grain + 0.0012 * crumb
    chip, peb = np.zeros((N, N), np.float32), np.zeros((N, N), np.float32)

    def blob(cx, cy, R):
        r = int(math.ceil(R * px)) + 1
        i0, j0 = int(cx * px) - r, int(cy * px) - r
        ii, jj = np.arange(i0, i0 + 2 * r + 1), np.arange(j0, j0 + 2 * r + 1)
        dx = ((ii + 0.5) / px - cx).astype(np.float32)[None, :]
        dy = ((jj + 0.5) / px - cy).astype(np.float32)[:, None]
        return np.ix_(jj % N, ii % N), dx, dy

    for _ in range(int(70 * S * S)):                       # комья
        cx, cy, R = rng.uniform(0, S), rng.uniform(0, S), rng.uniform(0.008, 0.02)
        ix, dx, dy = blob(cx, cy, 1.4 * R)
        e = 1 + 0.25 * rng.uniform(-1, 1)
        d = np.hypot(dx * e, dy / e) / R
        top = np.sqrt(np.clip(1 - d * d, 0, 1))
        hgt[ix] = np.maximum(hgt[ix], 0.55 * R * top)
        tone[ix] += 0.8 * top - 0.7 * np.exp(-((d - 1.05) / 0.18) ** 2)
    for _ in range(int(400 * S * S)):                      # крошка щепы: светлые щепочки 1–3,5 см
        cx, cy = rng.uniform(0, S), rng.uniform(0, S)
        Lc, Wc, th = rng.uniform(0.010, 0.035), rng.uniform(0.003, 0.007), rng.uniform(0, math.pi)
        ix, dx, dy = blob(cx, cy, Lc / 2 + 0.004)
        u = dx * math.cos(th) + dy * math.sin(th)
        v = -dx * math.sin(th) + dy * math.cos(th)
        m = sstep(Lc / 2 + 0.002, Lc / 2 - 0.002, np.abs(u)) * sstep(Wc / 2 + 0.0015, Wc / 2 - 0.0015, np.abs(v))
        chip[ix] = np.maximum(chip[ix], m * rng.uniform(0.6, 1.0))
        hgt[ix] += 0.0015 * m
    for _ in range(int(40 * S * S)):                       # камешки 0,4–1,2 см
        cx, cy, R = rng.uniform(0, S), rng.uniform(0, S), rng.uniform(0.004, 0.012)
        ix, dx, dy = blob(cx, cy, 1.5 * R)
        e = 1 + 0.3 * rng.uniform(-1, 1)
        d = np.hypot(dx * e, dy / e) / R
        peb[ix] = np.maximum(peb[ix], sstep(1.0, 0.7, d))
        hgt[ix] = np.maximum(hgt[ix], 0.5 * R * np.sqrt(np.clip(1 - d * d, 0, 1)))
    tone = (tone - tone.mean()) / max(float(tone.std()), 1e-6) * 0.35
    out = np.empty((N, N, 4), np.float32)
    out[..., 0] = 0.5 + 0.5 * np.clip(tone, -1, 1)
    out[..., 1] = chip
    out[..., 2] = 0.5 + 0.5 * np.clip((hgt - hgt.mean()) / FINE["hscale"], -1, 1)
    out[..., 3] = peb
    _FINE[seed] = out
    return out


def _mnode(nt, op, *args, clamp=False):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation, n.use_clamp = op, clamp
    for k, a in enumerate(args):
        if isinstance(a, (int, float)):
            n.inputs[k].default_value = float(a)
        else:
            nt.links.new(a, n.inputs[k])
    return n.outputs[0]


def _vnode(nt, op, a, b=None, scale=None):
    n = nt.nodes.new("ShaderNodeVectorMath")
    n.operation = op
    for k, x in ((0, a), (1, b)):
        if x is None:
            continue
        if isinstance(x, (tuple, list, np.ndarray)):
            n.inputs[k].default_value = tuple(float(v) for v in x[:3])
        else:
            nt.links.new(x, n.inputs[k])
    if scale is not None:
        nt.links.new(scale, n.inputs[3])
    return n.outputs[0]


def _vmix(nt, a, colv, f):
    return _vnode(nt, "ADD", a, _vnode(nt, "SCALE", _vnode(nt, "SUBTRACT", colv, a), scale=f))


def ground_material(G, comp, soil, chips, season="summer", seed=1, name="mat_ground_town", photo_w=None):
    """Как vground.ground_material (цвет + шероховатость одной картинкой, мелкий рельеф — картинкой высот через
    Bump), и поверх — мелкий слой (fine_tile): тон почвы, мелкие комья, крошка щепы (по густоте щепы chips) и
    камешки; на траве слабее (soil — доля голой земли), на снегу — только зерно наста. В картинке высот: R — высота,
    G — soil, B — chips. Сила слоя — узел «fine_k» (0 — земля как без слоя: так снимается замер «до»).
    photo_w — доли фотофактур (photo_weights): тогда поверх — слой фото (PHOTO), сила — узел «photo_k»."""
    T = G.T
    rgba = np.empty((T, T, 4), np.float32)
    rgba[..., :3] = comp["alb"]
    rgba[..., 3] = comp["rough"]
    im_a = vg.np_image(name + "_alb", rgba, "Linear Rec.709")
    rgba[..., 0], rgba[..., 1], rgba[..., 2], rgba[..., 3] = comp["Hb"], soil, chips, 1.0
    im_h = vg.np_image(name + "_h", rgba, "Non-Color")
    del rgba
    im_f = vg.np_image(name + "_fine", fine_tile(seed), "Non-Color")
    m, nt, bs = vg._nodes(name)
    N, Lk, Pp = nt.nodes, nt.links, FINE[season]

    def tex(im, interp, ext, vec=None):
        t = N.new("ShaderNodeTexImage")
        t.image, t.interpolation, t.extension = im, interp, ext
        if vec is not None:
            Lk.new(vec, t.inputs["Vector"])
        return t

    def sep(sock):
        s = N.new("ShaderNodeSeparateColor")
        Lk.new(sock, s.inputs[0])
        return s.outputs[0], s.outputs[1], s.outputs[2]

    ta, th = tex(im_a, "Linear", "EXTEND"), tex(im_h, "Cubic", "EXTEND")
    hb, so, ch = sep(th.outputs["Color"])
    tc = N.new("ShaderNodeTexCoord")
    tiles = []
    for size, rot, loc in ((FINE["tile"], 0.0, (0.0, 0.0)), (FINE["tile2"], FINE["rot2"], (0.37, 0.61))):
        mp = N.new("ShaderNodeMapping")
        Lk.new(tc.outputs["Object"], mp.inputs["Vector"])
        mp.inputs["Scale"].default_value = (1.0 / size, 1.0 / size, 1.0 / size)
        mp.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(rot))
        mp.inputs["Location"].default_value = (loc[0], loc[1], 0.0)
        tiles.append(tex(im_f, "Linear", "REPEAT", mp.outputs["Vector"]))
    kv = N.new("ShaderNodeValue")
    kv.name = kv.label = "fine_k"
    kv.outputs[0].default_value = 1.0
    fk = kv.outputs[0]
    (r1, g1, b1), (r2, g2, b2) = sep(tiles[0].outputs["Color"]), sep(tiles[1].outputs["Color"])
    amt = _mnode(nt, "MULTIPLY", _mnode(nt, "MULTIPLY_ADD", so, 1.0 - Pp["grass"], Pp["grass"]), fk)
    dev = _mnode(nt, "SUBTRACT", _mnode(nt, "ADD", r1, r2), 1.0)
    fac = _mnode(nt, "MULTIPLY_ADD", _mnode(nt, "MULTIPLY", dev, amt), 2.0 * Pp["alb"], 1.0)
    c = _vnode(nt, "SCALE", ta.outputs["Color"], scale=fac)
    chm = _mnode(nt, "MULTIPLY", _mnode(nt, "MULTIPLY", _mnode(nt, "MAXIMUM", g1, g2), ch),
                 _mnode(nt, "MULTIPLY", fk, Pp["chip"]), clamp=True)
    c = _vmix(nt, c, lin(hexs(FINE_COL["chip"])), chm)
    pbm = _mnode(nt, "MULTIPLY", _mnode(nt, "MULTIPLY", _mnode(nt, "MAXIMUM", tiles[0].outputs["Alpha"],
                                                                tiles[1].outputs["Alpha"]), so),
                 _mnode(nt, "MULTIPLY", fk, Pp["peb"]), clamp=True)
    c = _vmix(nt, c, lin(hexs(FINE_COL["pebble"])), pbm)
    hdev = _mnode(nt, "SUBTRACT", _mnode(nt, "ADD", b1, b2), 1.0)
    hh = _mnode(nt, "ADD", hb, _mnode(nt, "MULTIPLY", _mnode(nt, "MULTIPLY", hdev, amt), FINE["hscale"] * Pp["h"]))
    bp = N.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = 1.0
    if "Distance" in bp.inputs:
        bp.inputs["Distance"].default_value = 1.0
    if photo_w is not None and PHOTO["k"] > 0:
        im_w = vg.np_image(name + "_photo_w", photo_w, "Non-Color")
        tw = tex(im_w, "Linear", "EXTEND")
        wr, wf, _ = sep(tw.outputs["Color"])
        pk = N.new("ShaderNodeValue")
        pk.name = pk.label = "photo_k"
        pk.outputs[0].default_value = float(PHOTO["k"])
        mult, ncol = _photo_nodes(nt, tc, dict(road=wr, field=wf, grass=tw.outputs["Alpha"]), pk.outputs[0])
        c = _vnode(nt, "MULTIPLY", c, mult)
        nm = N.new("ShaderNodeNormalMap")
        nm.space = "TANGENT"
        Lk.new(ncol, nm.inputs["Color"])
        Lk.new(_mnode(nt, "MULTIPLY", pk.outputs[0], PHOTO["nrm"]), nm.inputs["Strength"])
        Lk.new(nm.outputs["Normal"], bp.inputs["Normal"])
    Lk.new(c, bs.inputs["Base Color"])
    Lk.new(ta.outputs["Alpha"], bs.inputs["Roughness"])
    Lk.new(hh, bp.inputs["Height"])
    Lk.new(bp.outputs["Normal"], bs.inputs["Normal"])
    return m


# ---------------------------------------------------------------- следы
DOOR_STEPS = 36


def door_steps(line, n, rng, age_max):
    """У двери топчутся на пятачке ~1 м: носки в разные стороны."""
    x0, y0, h0 = line.at(0.0)
    out = []
    for _ in range(n):
        r, a = 0.55 * math.sqrt(rng.random()), rng.uniform(0, TAU)
        hd = h0 + (math.pi if rng.random() < 0.5 else 0.0) + rng.normal(0, 0.7)
        out.append((rng.uniform(0.5, age_max), "porshen" if rng.random() < 0.5 else "sapog",
                    x0 + 0.3 * math.cos(h0) + r * math.cos(a), y0 + 0.3 * math.sin(h0) + r * math.sin(a), hd))
    return out


def walk_events(M, lay, rng, winter):
    """Шаги: прохожие по тропам (vground.path_walkers), топтание у дверей, свежие цепочки (vground.walk_line)."""
    ev, chains = [], []
    for line in M.paths:
        n, every = (80, 3.0) if winter else (140, 2.6)
        ev += vg.path_walkers(line, n, every, rng, spread=0.10 if winter else 0.12)
        ev += door_steps(line, DOOR_STEPS, rng, 40.0)
    for shoe, p0, p1, bend, age in lay.get("walks", []):
        st = vg.walk_line(p0, p1, bend, 0.68, rng)
        chains.append(("%s, %g ч" % (shoe, age), [(x, y) for x, y, _ in st]))
        ev += [(float(age), shoe, x, y, hd) for x, y, hd in st]
    return ev, chains


def summer_trails(F, M, B, lay, seed):
    """Лето: трава пружинит (10 ч), гумус города и тропы держат след 60 ч, подстилка 30 ч."""
    G = F.G
    tr = vg.Trails(G)
    ev, chains = walk_events(M, lay, np.random.default_rng([seed, 101]), False)
    for _, _, x, y, _ in ev:
        tr.wear_blob(x, y, 0.10, 0.03)
    np.maximum(tr.wear, 0.9 * M.street, out=tr.wear)          # улица и её продолжение за городом — дорога
    if M.roads or M.fields or M.path_w is not None:
        extra_wear(F, M, tr, seed, False)
    gr = (1 - M.tin) * (1 - M.fin) * (1 - B.wet) * (1 - np.clip(1.35 * tr.wear - 0.12, 0, 1))
    tr.soft = ((0.6 * gr + (1 - gr)) * (1 - 0.55 * tr.wear) + 0.8 * B.wet).astype(np.float32)
    tr.tau = (10 * gr + 60 * (1 - gr) * (1 - M.fin) + 30 * M.fin + 60 * B.wet).astype(np.float32)
    tr.rimk = np.clip(1 - gr - 0.5 * M.fin, 0, 1).astype(np.float32)
    del gr
    if M.mud is not None:                                      # в грязи след глубже и держится дольше (как в vground)
        tr.soft += M.mud
        np.maximum(tr.tau, 120.0 * M.mud, out=tr.tau)
    for age, shoe, x, y, hd in ev:
        if age < 240:
            tr.stamp(shoe, x, y, hd, vg.DEPTH_SUMMER[shoe], age, rim=0.08)
    if M.roads:
        road_dents(F, M, tr, False)
    tr.soft = tr.tau = tr.rimk = None
    tr.trough = (0.035 * vg.blur(G, tr.wear, 0.035) ** 1.5).astype(np.float32)
    if M.roads:
        road_groove(F, M, tr, "summer")
    tr.chains, tr.events = chains, dict(steps=len(ev), paths=len(M.paths), chains=len(chains))
    if M.roads:
        tr.events["roads"] = [dict(cart_passes=R["n_passes"], hooves=R["n_hooves"]) for R in M.roads]
    return tr


def winter_trails(F, M, B, lay, seed, snow_age=30.0):
    """Зима: следы не затягиваются, их заметает снегопад snow_age часов назад (старые — в old)."""
    G = F.G
    new, old = vg.Trails(G), vg.Trails(G)
    ev, chains = walk_events(M, lay, np.random.default_rng([seed, 301]), True)
    for _, _, x, y, _ in ev:
        new.wear_blob(x, y, 0.10, 0.04)
    np.maximum(new.wear, 0.7 * M.street, out=new.wear)       # улица — утоптанный снег
    if M.roads or M.fields or M.path_w is not None:
        extra_wear(F, M, new, seed, True)
    soft = (1 - 0.7 * new.wear).astype(np.float32)
    tau = np.full((G.T, G.T), 1e6, np.float32)
    old.wear, old.press, old.rimk = new.wear, new.press, new.rimk
    for t in (new, old):
        t.soft, t.tau, t.press_tau = soft, tau, 1e6
    for age, shoe, x, y, hd in ev:
        if age < 400:
            (new if age < snow_age else old).stamp(shoe, x, y, hd, vg.DEPTH_WINTER[shoe], age, press=0.0, rim=0.3)
    if M.roads:
        road_dents(F, M, new, True, old, snow_age)
        road_groove(F, M, new, "winter")
    for t in (new, old):
        t.soft = t.tau = None
    new.chains, new.events = chains, dict(steps=len(ev), paths=len(M.paths), chains=len(chains), snowfall_h_ago=snow_age)
    return new, old


# ---------------------------------------------------------------- город, лес, берег
def compose_town(F, M, B, tr, P, n_chip):
    """Бурый гумус: светлее на бугорках, сырее в ложбинках; тропы и улица утоптаны и темнее;
    щепа светлыми крапинами — гуще у изб, реже на тропах; вмятины следов с валиком."""
    G = F.G
    dk, cv = P["dentk"], P["cv"]
    tw = np.maximum(sstep(0.12, 0.6, tr.wear), M.street)
    ts = np.clip(0.62 + cv * (0.16 * B.n_patch + 0.10 * B.n_clod) - 0.45 * B.conc_n, 0, 1)
    cd = np.clip(0.04 + 0.75 * M.near * (0.6 + 0.4 * sstep(-0.5, 0.8, B.n_big)) + 0.3 * sstep(0.4, 1.4, B.n_big) - tw,
                 0, 1)                                                      # густота щепы: у изб и пятнами
    if "chips" in M.real or M.site is not None:
        cd = more_chips(M, cd, tw)
    chip = sstep(2.4 - 1.7 * cd, 2.9 - 1.7 * cd, n_chip) * TOWN_CHIP["alpha"]   # щепки — светлые крапины
    fresh = np.clip(0.3 + 0.7 * M.near, 0, 1) * sstep(-0.6, 0.6, B.n_dry)   # у изб щепа свежее
    if M.site is not None:
        fresh = np.maximum(fresh, M.site)
    dd = np.clip(tr.dent / 0.02, 0, 1) * dk
    Hg = B.H - tr.trough + dk * (tr.rim - tr.dent) + (0.006 * B.n_clod + 0.005 * chip) * P["bump"]
    cav = np.clip((vg.blur(G, Hg, 0.07) - Hg) / 0.010, 0, 1) * P["cav"]
    alb = np.empty((G.T, G.T, 3), np.float32)
    hu, hdk, trd, cf, co = (col(k) for k in ("humus", "humus_dark", "trod", "chip_fresh", "chip_old"))
    for ch in range(3):
        c = hdk[ch] + (hu[ch] - hdk[ch]) * ts
        c = c + (trd[ch] - c) * tw
        c = c + (co[ch] - c) * (0.12 * cd)                                  # мелкая щепа — общий тон
        c = c + (co[ch] + (cf[ch] - co[ch]) * fresh - c) * chip
        alb[..., ch] = c * (1 - 0.25 * dd) * (1 - 0.30 * cav)
    rough = np.clip(0.94 - 0.14 * tw - 0.06 * chip, 0.3, 1).astype(np.float32)
    return dict(alb=alb, Hg=Hg.astype(np.float32), rough=rough, tw=tw, chip=float(chip.mean()), cd=cd)


def lay_scraps(F, M, B, tr, ct, n, rng):
    """Вымостки: сырые места двора замощены обрезками досок (разведка 4 — 01). Пятно 1–1,4 м у избы,
    в ложбинке, не на тропе, улице и площадке; доски вразнобой, но примерно вдоль одного направления."""
    G = F.G
    ct["scr"] = np.zeros((G.T, G.T), np.float32)
    if n <= 0 or not M.plots:
        return dict(patches=0, boards=0)
    xy = F.uniform(rng, 4000, pad=2.0)
    x, y = xy[:, 0], xy[:, 1]
    ok = (G.at(M.tin, x, y) > 0.97) & (G.at(M.near, x, y) > 0.25) & (G.at(M.pm, x, y) < 0.01)
    for a in np.arange(9) * (TAU / 8):
        xr, yr = (x, y) if a > TAU - 0.1 else (x + 1.6 * math.cos(a), y + 1.6 * math.sin(a))
        ok &= (G.at(tr.wear, xr, yr) < 0.12) & (G.at(M.street, xr, yr) < 0.02) & (G.at(M.pm, xr, yr) < 0.2)
        ok &= G.at(M.tin, xr, yr) > 0.9
    score = G.at(B.conc_n, x, y) + 0.3 * rng.random(len(x))
    chosen = []
    for k in np.nonzero(ok)[0][np.argsort(-score[ok], kind="stable")]:
        if all(math.hypot(x[k] - a, y[k] - b) > 5.0 for a, b in chosen):
            chosen.append((float(x[k]), float(y[k])))
        if len(chosen) >= n:
            break
    alb, Hg, rough, scr = ct["alb"], ct["Hg"], ct["rough"], ct["scr"]
    H0 = Hg.copy()
    sc, sg, hdk = col("scrap"), col("scrap_grey"), col("humus_dark")
    e = 0.6 / G.px
    boards = 0
    for cx, cy in chosen:
        R = rng.uniform(1.0, 1.4)
        sl, xs, ys = _window(G, cx, cy, R + 0.6)
        wet = sstep(R + 0.5, R - 0.3, np.hypot(xs - cx, ys - cy))          # сырое пятно под досками
        alb[sl] += (hdk * 0.8 - alb[sl]) * (0.7 * wet)[..., None]
        np.maximum(scr[sl], wet, out=scr[sl])
        a0 = rng.uniform(0, math.pi)
        for _ in range(int(R * R * 22)):
            rr, aa = R * math.sqrt(rng.random()), rng.uniform(0, TAU)
            bx, by = cx + rr * math.cos(aa), cy + rr * math.sin(aa)
            th = a0 + (math.pi / 2 if rng.random() < 0.2 else 0.0) + rng.normal(0, 0.15)   # вдоль, изредка поперёк
            L, W = rng.uniform(0.35, 0.9), rng.uniform(0.10, 0.22)
            hb, c = rng.uniform(0.010, 0.022), mix(sc, sg, rng.random()) * rng.uniform(0.78, 0.98)
            bs, bxs, bys = _window(G, bx, by, L / 2 + 0.08)
            u = (bxs - bx) * math.cos(th) + (bys - by) * math.sin(th)
            v = -(bxs - bx) * math.sin(th) + (bys - by) * math.cos(th)
            m = sstep(L / 2 + e, L / 2 - e, np.abs(u)) * sstep(W / 2 + e, W / 2 - e, np.abs(v))
            alb[bs] += (c - alb[bs]) * m[..., None]
            np.maximum(Hg[bs], H0[bs] + hb * m, out=Hg[bs])
            rough[bs] += (0.8 - rough[bs]) * m
            boards += 1
    return dict(patches=len(chosen), boards=boards, centers=[[round(a, 2), round(b, 2)] for a, b in chosen])


def compose_forest(F, B, tr, P, n_needle):
    """Подстилка: тёмно-бурая, пятнами рыжая хвоя и мох; кочки в рельефе (relief)."""
    G = F.G
    dk, cv = P["dentk"], P["cv"]
    lt = np.clip(0.55 + cv * (0.22 * B.n_patch + 0.15 * B.n_clod) - 0.3 * B.conc_n, 0, 1)
    nd = sstep(0.9, 1.7, n_needle) * 0.85
    ms = sstep(0.5, 1.2, B.n_dry) * 0.85
    tw = sstep(0.12, 0.6, tr.wear)
    dd = np.clip(tr.dent / 0.02, 0, 1) * dk
    Hg = B.H - tr.trough + dk * (tr.rim - tr.dent) + (0.008 * B.n_clod + 0.006 * ms) * P["bump"]
    cav = np.clip((vg.blur(G, Hg, 0.07) - Hg) / 0.010, 0, 1) * P["cav"]
    alb = np.empty((G.T, G.T, 3), np.float32)
    li, ldk, ne, mo = (col(k) for k in ("litter", "litter_dark", "needles", "moss"))
    for ch in range(3):
        c = ldk[ch] + (li[ch] - ldk[ch]) * lt
        c = c + (ne[ch] - c) * nd
        c = c + (mo[ch] - c) * ms * (1 - tw)
        c = c + (ldk[ch] * 0.92 - c) * (0.7 * tw)
        alb[..., ch] = c * (1 - 0.25 * dd) * (1 - 0.30 * cav)
    return dict(alb=alb, Hg=Hg.astype(np.float32), rough=np.clip(0.95 - 0.08 * tw, 0.3, 1).astype(np.float32))


def zone_weights(F, M, B):
    """Луг, город, лес — смешивание по высоте (vground.height_blend): у края города трава
    заходит пучками, край леса рваный; крошка убрана (vground.clean_weights)."""
    G = F.G
    a = [np.clip(1 - M.tin - M.fin, 0, 1), M.tin, M.fin]
    h = [np.clip(0.56 + 0.20 * B.n_clump, 0, 1), np.clip(0.5 + 0.10 * B.n_clod, 0, 1),
         np.clip(0.5 + 0.12 * B.n_patch, 0, 1)]
    if "tongues" in M.real:                       # real: переход к лугу шире и рваней, без ровной кромки
        return vg.clean_weights(G, vg.height_blend(h, a, 0.35), 0.12)
    return vg.clean_weights(G, vg.height_blend(h, a, 0.2), 0.08)


def shore_summer(F, M, B, comp, w_m):
    """Песок пятнами у самой воды (только на лугу), дно под водой темнее."""
    if M.lv is None:
        return 0.0
    lv, alb, rough = M.lv, comp["alb"], comp["rough"]
    sand = (sstep(lv + 0.16, lv + 0.05, B.H) * sstep(lv - 0.25, lv - 0.05, B.H)
            * sstep(0.2, 0.9, B.n_big) * w_m)
    under = sstep(lv, lv - 0.3, B.H)
    sc = col("sand")
    for ch in range(3):
        alb[..., ch] += (sc[ch] * (0.92 + 0.08 * B.n_clod) - alb[..., ch]) * sand
        alb[..., ch] *= 1 - 0.3 * under
    rough += (0.9 - rough) * sand
    comp["Hg"] += 0.006 * sand * B.n_clod
    return float((sand > 0.5).sum()) * F.pa


def compose_summer_town(F, M, B, tr, P, seed, lay):
    """Лето: луг vground.compose_summer (сила «средне»), город, лес — по очереди и сразу в общий лист
    по весам зон (в памяти одна зона за раз); потом берег."""
    G = F.G
    cm = vg.compose_summer(G, B, tr, P)
    alb_meadow = cm["alb"].astype(np.float16)                         # цвет пучков — от луга, и в городе
    b0 = cm["b"][0]
    alb, Hg, rough = cm.pop("alb"), cm.pop("Hg"), cm.pop("rough")
    del cm
    give_back()
    w = zone_weights(F, M, B)
    b0w = (w[0] * b0 * F.inside).astype(np.float32)
    del b0
    for ch in range(3):
        alb[..., ch] *= w[0]
    Hg *= w[0]
    rough *= w[0]
    n_chip = vg.noise(G, 0.05, np.random.default_rng([seed, 81]), 1)   # щепа в городе, хвоя в лесу
    ct = compose_town(F, M, B, tr, P, n_chip)
    scr = lay_scraps(F, M, B, tr, ct, int(lay.get("scraps", 3)), np.random.default_rng([seed, 91]))
    for ch in range(3):
        alb[..., ch] += w[1] * ct["alb"][..., ch]
    Hg += w[1] * ct["Hg"]
    rough += w[1] * ct["rough"]
    town_q, chip = (w[1] > 0.85) & (ct["tw"] < 0.1) & (ct["scr"] < 0.01), ct["chip"]
    chip_w = (w[1] * ct["cd"]).astype(np.float32)                    # густота щепы — мелкому слою (крошка)
    del ct
    cf = compose_forest(F, B, tr, P, n_chip)
    del n_chip
    for ch in range(3):
        alb[..., ch] += w[2] * cf["alb"][..., ch]
    Hg += w[2] * cf["Hg"]
    rough += w[2] * cf["rough"]
    del cf
    comp = dict(alb=alb, Hg=Hg, rough=rough)
    sand_m2 = shore_summer(F, M, B, comp, w[0])
    forest_q = w[2] > 0.85
    del w
    info = dict(scraps=scr, chip_cover=round(chip, 3), sand_m2=round(sand_m2, 1))
    return comp, dict(b_grass_w=b0w, alb_meadow=alb_meadow, town_q=town_q, forest_q=forest_q, info=info,
                      chip_w=chip_w)

# ---------------------------------------------------------------- объекты Blender
DEEP_SKY = 0.18   # доля неба в цвете глубокой воды («отражает небо»): середина на картинке ≈ код §4


def secs(t):
    return round(time.perf_counter() - t, 2)


def ground_mesh(F, comp, mat, step=MESH_STEP, name="ground"):
    """Сетка земли по окну участка: вершина — среднее высоты по блоку step×step, UV — в квадратный лист."""
    G = F.G
    ny, nx = F.TH // step, F.TW // step
    hb = comp["Hm"][F.win][:ny * step, :nx * step].reshape(ny, step, nx, step).mean(axis=(1, 3))
    pi, pj = (np.arange(nx) + 0.5) * step + F.oi, (np.arange(ny) + 0.5) * step + F.oj
    V = np.empty((ny, nx, 3), np.float32)
    V[..., 0], V[..., 1], V[..., 2] = (pi / G.px - G.S / 2)[None, :], (pj / G.px - G.S / 2)[:, None], hb
    UV = np.empty((ny, nx, 2), np.float32)
    UV[..., 0], UV[..., 1] = (pi / G.T)[None, :], (pj / G.T)[:, None]
    idx = np.arange(ny * nx, dtype=np.int32).reshape(ny, nx)
    Fq = np.stack([idx[:-1, :-1], idx[:-1, 1:], idx[1:, 1:], idx[1:, :-1]], -1).reshape(-1, 4)
    vg.np_object(name, V.reshape(-1, 3), Fq, uv=UV.reshape(-1, 2), mat=mat)
    return dict(vertices=nx * ny, tris=2 * (nx - 1) * (ny - 1), spacing_cm=round(100 * step / G.px, 2)), V


def _vcol_nodes(name, rough=None, rough_attr=None):
    m, nt, bs = vg._nodes(name)
    vc = nt.nodes.new("ShaderNodeVertexColor")
    vc.layer_name = "Col"
    nt.links.new(vc.outputs["Color"], bs.inputs["Base Color"])
    if rough_attr:
        vr = nt.nodes.new("ShaderNodeVertexColor")
        vr.layer_name = rough_attr
        nt.links.new(vr.outputs["Color"], bs.inputs["Roughness"])
    else:
        bs.inputs["Roughness"].default_value = rough
    return m, bs


def river_mesh(F, M, B, Hm, winter, step_m=0.25):
    """Вода (лёд) плоской сеткой там, где дно ниже уровня: берег рисует сама земля. Лето — у берега
    видно дно, дальше мелководье, к середине темнее и с небом. Зима — у берегов снег на льду,
    посередине тёмный лёд с надувами снега."""
    G, lv = F.G, M.lv
    k = max(1, int(round(step_m * G.px)))
    jj, ii = np.arange(F.oj + k // 2, F.oj + F.TH, k), np.arange(F.oi + k // 2, F.oi + F.TW, k)
    Hs = Hm[np.ix_(jj, ii)]
    below = Hs < lv + 0.03
    if not below.any():
        return None
    rows, cls = np.nonzero(below.any(1))[0], np.nonzero(below.any(0))[0]
    r0, r1, c0, c1 = max(rows[0] - 1, 0), min(rows[-1] + 2, len(jj)), max(cls[0] - 1, 0), min(cls[-1] + 2, len(ii))
    jj, ii, Hs, below = jj[r0:r1], ii[c0:c1], Hs[r0:r1, c0:c1], below[r0:r1, c0:c1]
    ny, nx = Hs.shape
    idx = np.arange(ny * nx, dtype=np.int32).reshape(ny, nx)
    Q = np.stack([idx[:-1, :-1], idx[:-1, 1:], idx[1:, 1:], idx[1:, :-1]], -1).reshape(-1, 4)
    Q = Q[(below[:-1, :-1] | below[:-1, 1:] | below[1:, 1:] | below[1:, :-1]).reshape(-1)]
    used = np.unique(Q)
    remap = np.full(ny * nx, -1, np.int32)
    remap[used] = np.arange(len(used), dtype=np.int32)
    Q = remap[Q]
    xs = np.broadcast_to(G.c[ii][None, :], (ny, nx)).reshape(-1)[used]
    ys = np.broadcast_to(G.c[jj][:, None], (ny, nx)).reshape(-1)[used]
    d = np.clip(lv - Hs.reshape(-1)[used], 0, None)[:, None]
    V = np.stack([xs, ys, np.full_like(xs, lv + (0.012 if winter else 0.0))], -1)
    if winter:
        sn, ss, ic, idk = vg.col("snow"), vg.col("snow_shade"), vg.col("ice"), col("ice_dark")
        sw = np.clip(sstep(0.6, 0.1, d) + 0.6 * sstep(0.4, 1.6, G.at(B.n_drift, xs, ys)[:, None]), 0, 1)
        C = mix(mix(ic, idk, sstep(0.3, 0.95, d)), mix(sn, ss, 0.25), sw)
        rough = (0.12 + 0.68 * sw)[:, 0]
        m, _ = _vcol_nodes("mat_ice", rough_attr="Rough")
    else:
        bed, sh, wa, sky = col("bed"), col("shallow"), vg.col("water"), col("sky")
        C = mix(mix(bed * 0.6 + sh * 0.4, sh * 0.55 + wa * 0.45, sstep(0.0, 0.3, d)),
                wa * (1 - DEEP_SKY) + sky * DEEP_SKY, sstep(0.25, 0.9, d))
        m, bs = _vcol_nodes("mat_river", rough=0.04)
        if "IOR" in bs.inputs:
            bs.inputs["IOR"].default_value = 1.33
        for key in ("Specular IOR Level", "Specular"):
            if key in bs.inputs:
                bs.inputs[key].default_value = 0.5
                break
    ob = vg.np_object("ice" if winter else "water", V, Q, C=C, mat=m, smooth=False)
    if winter:
        a = ob.data.color_attributes.new(name="Rough", type="FLOAT_COLOR", domain="POINT")
        rgba = np.ones((len(V), 4), np.float32)
        rgba[:, :3] = rough[:, None]
        a.data.foreach_set("color", rgba.ravel())
    info = dict(vertices=len(V), tris=2 * len(Q), depth_m_max=round(float(d.max()), 2),
                area_m2=round(float(below.sum()) * (k / G.px) ** 2, 1))
    return info, V, C


def reeds(F, M, B, Hm, wear, winter, seed, clumps=240):
    """Осока и тростник пучками вдоль берега (vground.blades_mesh, кончик закруглён): от мелководья до
    мокрой полосы, там, где нет песка; у водопоя вытоптано. Зимой сухие, ниже и реже."""
    G, lv = F.G, M.lv
    rng = np.random.default_rng([seed, 71])
    xy = F.uniform(rng, 40000)
    x, y = xy[:, 0], xy[:, 1]
    h = G.at(Hm, x, y)
    p = (sstep(lv - 0.35, lv - 0.12, h) * sstep(lv + 0.12, lv + 0.02, h)
         * sstep(0.0, 0.8, -G.at(B.n_big, x, y)) * (1 - G.at(wear, x, y)) ** 4 * G.at(F.inside, x, y))
    sel = np.nonzero(rng.random(len(x)) < p)[0][:clumps]
    nc = len(sel)
    if nc == 0:
        return None
    x, y, q = x[sel], y[sel], rng.random((nc, 3))
    tall = q[:, 0] < 0.3                                                    # тростник; остальное — осока
    K = np.where(tall, 8, 12) + (q[:, 1] * 8).astype(np.int64)
    if winter:
        K = np.maximum(3, (K * 0.6).astype(np.int64))
    tid = np.repeat(np.arange(nc), K)
    r = rng.random((len(tid), 6))
    ang = r[:, 0] * TAU
    rad = (0.03 + 0.22 * r[:, 1]) * (0.6 + 0.6 * q[tid, 2])
    hh = np.where(tall[tid], 0.9 + 0.6 * r[:, 2], 0.40 + 0.35 * r[:, 2]) * ((0.55 + 0.4 * r[:, 3]) if winter else 1.0)
    bx, by = x[tid] + np.cos(ang) * rad, y[tid] + np.sin(ang) * rad
    base = np.stack([bx, by, G.at(Hm, bx, by) - 0.02], -1)
    da = ang + 0.8 * (r[:, 4] - 0.5)
    if winter:
        st, ed = vg.col("straw"), vg.col("earth_dark")
        c_root = np.broadcast_to(st * 0.45 + ed * 0.55, (len(tid), 3))
        c_tip = st[None, :] * (0.8 + 0.2 * r[:, 5:6])
    else:
        sg, gl, st = col("sedge"), vg.col("grass_light"), vg.col("straw")
        c_root = np.broadcast_to(col("sedge_root"), (len(tid), 3))
        c_tip = np.where(tall[tid][:, None], mix(sg, st, 0.35), mix(sg, gl, 0.3 * r[:, 5:6]))
    V, Fc, C = vg.blades_mesh(base, np.stack([np.cos(da), np.sin(da)], -1), hh, np.radians(4 + 22 * r[:, 3]),
                              0.007 + 0.006 * r[:, 5], c_root, c_tip, S=5, rings=(0.0, 0.3, 0.6, 0.85), round_tip=True)
    return V, Fc, C, nc


def shore_pebbles(F, M, B, Hm, seed):
    """Камешки у воды — vground.pebbles: «натоптанность» подменена полосой у уреза, остальное отсечено."""
    lv = M.lv
    band = (sstep(lv + 0.22, lv + 0.06, B.H) * sstep(lv - 0.2, lv - 0.04, B.H) * F.inside * (1 - M.tin))
    bp, tp = vg.Base(), Masks()
    bp.field, bp.wet, tp.wear = (1 - band).astype(np.float32), sstep(lv - 0.1, lv - 0.25, B.H), (0.5 * band).astype(np.float32)
    return vg.pebbles(F.G, bp, tp, dict(Hm=Hm), PEBBLES, seed)


KO_MAX = 0.2    # пучок ставится, только где запрет рассева слабее этого (у края ходовой полосы трава наползает)


def keep_out(M):
    """Где рассев запрещён (физика: по тропе и дороге ходят): ходовая полоса троп (M.path_walk) и полотно дороги
    (M.road). Маска 0…1 или None."""
    m = M.path_walk if getattr(M, "path_walk", None) is not None else None
    if getattr(M, "roads", None) and M.road is not None:
        m = M.road if m is None else np.maximum(m, M.road)
    return m


def keep_out_report(F, M, cands_xy):
    """Проверка с подсадкой: сколько мест рассева (пучки, камень и корень у тропы) легло на ходовую полосу или
    дорогу (запрет > 0,5) — должно быть 0; подсадка — точка на оси первой тропы обязана попасться."""
    ko = keep_out(M)
    if ko is None:
        return dict(checked=False)
    G = F.G
    bad = int(np.count_nonzero(G.at(ko, cands_xy[:, 0], cands_xy[:, 1]) > 0.5)) if len(cands_xy) else 0
    props = [p for p in (M.props or []) if float(G.at(ko, np.array([p["x"]]), np.array([p["y"]]))[0]) > 0.5]
    plant = None
    if M.paths:
        x, y, _ = M.paths[0].at(0.5 * M.paths[0].length)
        plant = bool(float(G.at(ko, np.array([x]), np.array([y]))[0]) > 0.5)
    return dict(checked=True, tufts_on_walk=bad, props_on_walk=len(props), plant_caught=plant)


def _cands(F, seed, keep_fn):
    xy, u, prm = vg.tuft_cands(F.G, seed, 60000)
    k = keep_fn(xy[:, 0], xy[:, 1])
    return xy[k], u[k], prm[k]


def _obj(rep, key, res, mat, hkey=None):
    if not res:
        rep["tris"][key] = 0
        return
    V, Fc, C, n = res
    vg.np_object(key, V, Fc, C, mat=mat)
    rep["tris"][key], rep["counts"][key] = int(len(Fc)), int(n)
    rep["hashes"][hkey or key] = vg.qhash(V, C)


# ---------------------------------------------------------------- сборка
def build_ground(layout, season="summer", seed=1, px_per_m=32, keep=False):
    """Земля участка в сцену Blender: «ground» (лист цвета и шероховатости + Bump), «water» или «ice»,
    «tufts» или «stalks», «reeds», «pebbles». Возвращает числа; keep=True — ещё поля для проверок (_keep)."""
    T0 = time.perf_counter()
    winter = season == "winter"
    tm = {}
    F = Frame(layout.get("size", (64.0, 48.0)), px_per_m)
    G = F.G
    rep = dict(season=season, seed=seed, hashes={}, tris={}, counts={}, time_s=tm,
               grid=dict(size_m=[round(F.x1 - F.x0, 3), round(F.y1 - F.y0, 3)], px_per_m=round(G.px, 2),
                         tex_px=[F.TW, F.TH], sheet_px=G.T, cm_per_px=round(100 / G.px, 3)))
    rss = rep["rss_mb"] = dict(start=rss_mb())                     # пик RSS процесса после каждого шага
    fp = rep["footprint_mb"] = dict(start=footprint_mb())         # пик «следа памяти» (с памятью видеокарты)
    t = time.perf_counter()
    M = layout_masks(F, layout, seed)
    H = relief(F, M, seed)
    M.tin_h, M.dr = None, None
    B = base_shim(F, M, H, seed, season)
    tm["base"] = secs(t)
    give_back()
    rss["base"], fp["base"] = rss_mb(), footprint_mb()
    rep["hashes"]["base"] = vg.qhash(H[F.win], B.wet[F.win])
    rep["relief_cm"] = [round(float(np.percentile(H[F.win][::4, ::4], q)) * 100, 1) for q in (1, 50, 99)]
    ins = F.inside
    rep["areas_m2"] = dict(town=round(float((M.tin * ins).sum()) * F.pa, 1), forest=round(float((M.fin * ins).sum()) * F.pa, 1))
    if M.roads:
        rep["areas_m2"]["road"] = round(float((M.road * ins).sum()) * F.pa, 1)
    if M.fields:
        rep["areas_m2"]["fields"] = round(float((M.fld * ins).sum()) * F.pa, 1)
    if M.real or M.sites or M.obstacles:
        rep["real"] = dict(parts=sorted(M.real), muds=M.muds, sites=len(M.sites), obstacles=len(M.obstacles),
                           props=[dict(kind=p["kind"], path=p["path"], s_m=p["s_m"]) for p in M.props])
    if M.lv is not None:
        rep["areas_m2"]["water"] = round(float(((H < M.lv) * ins).sum()) * F.pa, 1)
        rep["river"] = dict(level_m=M.lv, width_m=2 * M.rw, depth_m=M.rdepth)
    P = dict(vg.LEVELS["medium"])
    t = time.perf_counter()
    if winter:
        new, old = winter_trails(F, M, B, layout, seed)
        tr = new
        rep["trails"], rep["trails_old"] = new.stats(), old.stats()
        rep["hashes"]["trails"] = vg.qhash(new.dent[F.win], new.rim[F.win], new.wear[F.win], old.dent[F.win],
                                           old.rim[F.win], q=1e-5)
    else:
        tr = summer_trails(F, M, B, layout, seed)
        rep["trails"] = tr.stats()
        rep["hashes"]["trails"] = vg.qhash(tr.dent[F.win], tr.rim[F.win], tr.press[F.win], tr.wear[F.win], q=1e-5)
    rep["events"] = tr.events
    B.meza = tuft_band(F, M, tr.wear, seed)
    if M.fields or M.path_edge is not None or "tongues" in M.real:
        more_meza(F, M, B, tr, seed)
    M.tz = None
    tm["trails"] = secs(t)
    give_back()
    rss["trails"], fp["trails"] = rss_mb(), footprint_mb()
    t = time.perf_counter()
    extra = None
    if winter:
        comp = vg.compose_winter(G, B, new, old, P)
        if M.roads or M.fields:
            overlay_winter(F, M, comp, new)
        rep["snow_depth_cm"] = [round(float(np.percentile(comp["depth"][F.win][::4, ::4], q)) * 100, 1) for q in (5, 50, 95)]
    else:
        comp, extra = compose_summer_town(F, M, B, tr, P, seed, layout)
        if M.roads or M.fields or M.path_core is not None or M.mud is not None:
            overlay_summer(F, M, B, tr, P, comp, extra, seed)
        rep["town"] = extra.pop("info")
    comp["Hm"] = vg.blur(G, comp["Hg"], 0.6 * MESH_STEP / G.px)          # сетке — крупное, остальное — в Bump
    comp["Hb"] = comp["Hg"] - comp["Hm"]
    if M.roads:
        rep["roads"] = road_numbers(F, M, comp, tr, winter)
        rep["hashes"]["roads"] = vg.qhash(M.road[F.win], tr.rut[F.win])
    if M.fields:
        rep["fields"] = field_numbers(F, M, comp)
        rep["hashes"]["fields"] = vg.qhash(M.fld[F.win], M.f_rel[F.win])
    if M.real or M.sites or M.obstacles:
        rep["hashes"]["real"] = vg.qhash(comp["Hg"][F.win], tr.wear[F.win], q=1e-5)
    for k in ("n_clump", "n_fine", "n_clod", "n_patch", "n_dry", "n_snow", "conc_n", "convex"):
        setattr(B, k, None)
    M.near = None
    tm["compose"] = secs(t)
    give_back()
    rss["compose"], fp["compose"] = rss_mb(), footprint_mb()
    a = comp["alb"]
    rep["hashes"]["ground"] = vg.qhash(a[..., 0][F.win], a[..., 1][F.win], a[..., 2][F.win],
                                       comp["Hg"][F.win], comp["rough"][F.win])
    t = time.perf_counter()
    if winter:                                   # мелкому слою: доля голой земли и густота щепы
        soil, chipm = np.ones((G.T, G.T), np.float32), np.zeros((G.T, G.T), np.float32)
    else:
        soil, chipm = np.clip(1 - extra["b_grass_w"], 0, 1), extra.pop("chip_w")
    pw = photo_weights(M, soil) if PHOTO["k"] > 0 and not winter else None
    rep["ground"], Vg = ground_mesh(F, comp, ground_material(G, comp, soil, chipm, season, seed, photo_w=pw))
    if pw is not None:
        rep["photo"] = dict(k=PHOTO["k"], sets={k_: v[0] for k_, v in PHOTO["sets"].items()},
                            share={k_: round(float(pw[..., i][F.win].mean()), 3)
                                   for i, k_ in ((0, "road"), (1, "field"), (3, "grass"))})
    del pw
    rep["fine"] = dict(tile_m=FINE["tile"], px_per_m=FINE["px"], tile2_m=FINE["tile2"], rot2_deg=FINE["rot2"],
                       **FINE[season])
    del soil, chipm
    rep["tris"]["ground"] = rep["ground"]["tris"]
    rep["hashes"]["ground_mesh"] = vg.qhash(Vg)
    del Vg
    for k in ("alb", "rough", "Hb", "Hg"):
        comp.pop(k)
    Hm = comp["Hm"]
    if M.lv is not None:
        rv = river_mesh(F, M, B, Hm, winter)
        if rv:
            rep["water"], V, C = rv
            rep["tris"]["ice" if winter else "water"] = rep["water"]["tris"]
            rep["hashes"]["water"] = vg.qhash(V, C)
        _obj(rep, "reeds", reeds(F, M, B, Hm, tr.wear, winter, seed), vg.vcol_material("mat_vcol_reed", 0.8))
    if winter:
        meadow = np.clip(1 - M.tin - M.fin, 0, 1)
        ko = keep_out(M)                     # по ходовой полосе тропы и по дороге стеблей нет (физика)
        cands = _cands(F, seed, lambda x, y: ((G.at(meadow, x, y) > 0.5) | (G.at(B.meza, x, y) > 0.15))
                       & (G.at(ins, x, y) > 0.5) & ((G.at(ko, x, y) < KO_MAX) if ko is not None else True))
        rep["keep_out"] = keep_out_report(F, M, cands[0])
        del meadow
        _obj(rep, "stalks", vg.winter_stalks(G, B, new.wear, dict(depth=comp["depth"], ice=comp["ice"], Hm=Hm),
                                             cands, seed, STALKS), vg.vcol_material("mat_vcol_straw", 0.8))
    else:
        b0 = extra["b_grass_w"]
        s4 = (slice(None, None, 4), slice(None, None, 4))
        pf = np.clip(b0[s4] ** 1.5 * (1 - tr.wear[s4]) ** 2 + 0.7 * B.meza[s4], 0, 1) * (1 - B.wet[s4])
        Pt = dict(P, tufts=int(round(TUFTS_PER_M2 * float(pf.sum()) * 16 * F.pa)))
        ko = keep_out(M)                     # по ходовой полосе тропы и по дороге трава не растёт (физика)
        cands = _cands(F, seed, lambda x, y: (G.at(ins, x, y) > 0.5)
                       & ((G.at(ko, x, y) < KO_MAX) if ko is not None else True))
        ko_xy = [cands[0]]
        _obj(rep, "tufts", vg.summer_tufts(G, B, tr, dict(b=[b0], Hm=Hm, alb=extra["alb_meadow"]), cands, Pt, seed),
             vg.vcol_material("mat_vcol_grass", 0.8))
        del b0, pf
        extra["alb_meadow"] = None
        if M.lv is not None:
            _obj(rep, "pebbles", shore_pebbles(F, M, B, Hm, seed), vg.vcol_material("mat_vcol_stone", 0.7))
        if "props" in M.real and M.props:
            _obj(rep, "path_props", path_props(F, M, Hm, seed), vg.vcol_material("mat_vcol_props", 0.55))
        if "pebbles" in M.real:
            _obj(rep, "pebbles_path", path_pebbles(F, M, B, tr, Hm, seed), vg.vcol_material("mat_vcol_pebble", 0.7))
        if "paths" in M.real:
            _obj(rep, "tufts_edge", edge_tufts(F, M, B, tr, Hm, Pt, seed, ko_xy), vg.vcol_material("mat_vcol_grass_edge", 0.8))
        rep["keep_out"] = keep_out_report(F, M, np.concatenate(ko_xy) if ko_xy else np.zeros((0, 2)))
    tm["objects"] = secs(t)
    give_back()
    rss["objects"], fp["objects"] = rss_mb(), footprint_mb()
    rep["tris"]["total"] = int(sum(v for k, v in rep["tris"].items() if k != "total"))
    if keep:
        if winter:
            quiet = (new.dent < 0.002) & (old.dent < 0.002) & (new.wear < 0.1) & (ins > 0)
            masks = {"снег": ((comp["ice"] < 0.05) & quiet, vg.GPAL["snow"], None, False)}
            if M.lv is not None:
                masks["лёд, середина"] = ((M.lv - Hm > 0.6) & (ins > 0), TPAL["ice_dark"], M.lv + 0.012, True)
        else:
            quiet = (tr.dent < 0.002) & (tr.press < 0.05) & (ins > 0)
            masks = {"земля города": (extra["town_q"] & (M.pm < 0.05) & quiet, TPAL["humus"], None, False),
                     "трава": ((extra["b_grass_w"] > 0.85) & quiet & (tr.wear < 0.1) & (B.wet < 0.05),
                               vg.GPAL["grass"], None, False),
                     "подстилка": (extra["forest_q"] & quiet & (tr.wear < 0.1), TPAL["litter"], None, True)}
            if M.lv is not None:
                masks["вода"] = ((M.lv - Hm > 0.6) & (ins > 0), vg.GPAL["water"], M.lv, False)
        if M.roads or M.fields:
            masks.update(new_masks(F, M, tr, winter))
        rep["_keep"] = dict(F=F, Hm=Hm, masks=masks, chains=getattr(tr, "chains", []))
        if M.roads:
            rep["_keep"]["road"] = dict(w=M.road, rut=tr.rut)
    tm["total"] = secs(T0)
    rep["rss_peak_mb"] = rss_mb()
    return rep
