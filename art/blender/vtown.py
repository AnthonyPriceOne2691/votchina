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


def poly_sdf(G, pts, R):
    """Знаковое расстояние до сглаженного многоугольника (м): внутри < 0, дальше R — ±R.
    Внутренность — чёт-нечет по строкам (каждое ребро трогает только свои строки)."""
    line = Line(pts, closed=True)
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
    z = lambda: np.zeros((T, T), np.float32)  # noqa: E731
    M.tin, M.tin_h, M.tband = z(), z(), z()
    if lay.get("town"):
        sdf = poly_sdf(G, lay["town"], 6.0)
        M.tin = sstep(0.6, -0.6, sdf + 0.35 * vg.noise(G, 1.5, rng, 1))   # бурая земля; край — смешиванием по высоте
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
    M.lv = None
    if lay.get("river"):
        rv = lay["river"]
        M.lv, M.rw, M.rdepth = float(rv.get("level", -0.5)), float(rv.get("width", 7.0)) / 2, float(rv.get("depth", 1.2))
        M.river_line = Line(rv["pts"])
        M.dr = dist_field(G, M.river_line, M.rw + 14.0)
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
    gr = (1 - M.tin) * (1 - M.fin) * (1 - B.wet) * (1 - np.clip(1.35 * tr.wear - 0.12, 0, 1))
    tr.soft = ((0.6 * gr + (1 - gr)) * (1 - 0.55 * tr.wear) + 0.8 * B.wet).astype(np.float32)
    tr.tau = (10 * gr + 60 * (1 - gr) * (1 - M.fin) + 30 * M.fin + 60 * B.wet).astype(np.float32)
    tr.rimk = np.clip(1 - gr - 0.5 * M.fin, 0, 1).astype(np.float32)
    del gr
    for age, shoe, x, y, hd in ev:
        if age < 240:
            tr.stamp(shoe, x, y, hd, vg.DEPTH_SUMMER[shoe], age, rim=0.08)
    tr.soft = tr.tau = tr.rimk = None
    tr.trough = (0.035 * vg.blur(G, tr.wear, 0.035) ** 1.5).astype(np.float32)
    tr.chains, tr.events = chains, dict(steps=len(ev), paths=len(M.paths), chains=len(chains))
    return tr


def winter_trails(F, M, B, lay, seed, snow_age=30.0):
    """Зима: следы не затягиваются, их заметает снегопад snow_age часов назад (старые — в old)."""
    G = F.G
    new, old = vg.Trails(G), vg.Trails(G)
    ev, chains = walk_events(M, lay, np.random.default_rng([seed, 301]), True)
    for _, _, x, y, _ in ev:
        new.wear_blob(x, y, 0.10, 0.04)
    np.maximum(new.wear, 0.7 * M.street, out=new.wear)       # улица — утоптанный снег
    soft = (1 - 0.7 * new.wear).astype(np.float32)
    tau = np.full((G.T, G.T), 1e6, np.float32)
    old.wear, old.press, old.rimk = new.wear, new.press, new.rimk
    for t in (new, old):
        t.soft, t.tau, t.press_tau = soft, tau, 1e6
    for age, shoe, x, y, hd in ev:
        if age < 400:
            (new if age < snow_age else old).stamp(shoe, x, y, hd, vg.DEPTH_WINTER[shoe], age, press=0.0, rim=0.3)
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
    chip = sstep(2.4 - 1.7 * cd, 2.9 - 1.7 * cd, n_chip) * 0.8             # щепки — светлые крапины
    fresh = np.clip(0.3 + 0.7 * M.near, 0, 1) * sstep(-0.6, 0.6, B.n_dry)   # у изб щепа свежее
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
    return dict(alb=alb, Hg=Hg.astype(np.float32), rough=rough, tw=tw, chip=float(chip.mean()))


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
    return comp, dict(b_grass_w=b0w, alb_meadow=alb_meadow, town_q=town_q, forest_q=forest_q, info=info)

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
    M.tz = None
    tm["trails"] = secs(t)
    give_back()
    rss["trails"], fp["trails"] = rss_mb(), footprint_mb()
    t = time.perf_counter()
    extra = None
    if winter:
        comp = vg.compose_winter(G, B, new, old, P)
        rep["snow_depth_cm"] = [round(float(np.percentile(comp["depth"][F.win][::4, ::4], q)) * 100, 1) for q in (5, 50, 95)]
    else:
        comp, extra = compose_summer_town(F, M, B, tr, P, seed, layout)
        rep["town"] = extra.pop("info")
    comp["Hm"] = vg.blur(G, comp["Hg"], 0.6 * MESH_STEP / G.px)          # сетке — крупное, остальное — в Bump
    comp["Hb"] = comp["Hg"] - comp["Hm"]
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
    rep["ground"], Vg = ground_mesh(F, comp, vg.ground_material(G, comp, "mat_ground_town"))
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
        cands = _cands(F, seed, lambda x, y: ((G.at(meadow, x, y) > 0.5) | (G.at(B.meza, x, y) > 0.15))
                       & (G.at(ins, x, y) > 0.5))
        del meadow
        _obj(rep, "stalks", vg.winter_stalks(G, B, new.wear, dict(depth=comp["depth"], ice=comp["ice"], Hm=Hm),
                                             cands, seed, STALKS), vg.vcol_material("mat_vcol_straw", 0.8))
    else:
        b0 = extra["b_grass_w"]
        s4 = (slice(None, None, 4), slice(None, None, 4))
        pf = np.clip(b0[s4] ** 1.5 * (1 - tr.wear[s4]) ** 2 + 0.7 * B.meza[s4], 0, 1) * (1 - B.wet[s4])
        Pt = dict(P, tufts=int(round(TUFTS_PER_M2 * float(pf.sum()) * 16 * F.pa)))
        cands = _cands(F, seed, lambda x, y: G.at(ins, x, y) > 0.5)
        _obj(rep, "tufts", vg.summer_tufts(G, B, tr, dict(b=[b0], Hm=Hm, alb=extra["alb_meadow"]), cands, Pt, seed),
             vg.vcol_material("mat_vcol_grass", 0.8))
        del b0, pf
        extra["alb_meadow"] = None
        if M.lv is not None:
            _obj(rep, "pebbles", shore_pebbles(F, M, B, Hm, seed), vg.vcol_material("mat_vcol_stone", 0.7))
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
        rep["_keep"] = dict(F=F, Hm=Hm, masks=masks, chains=getattr(tr, "chains", []))
    tm["total"] = secs(T0)
    rep["rss_peak_mb"] = rss_mb()
    return rep
