"""Предметы на клетках (визуальный стиль §13 «Предметы на клетках»; техарт, 06.12.2026, задание ведущего 06.12):
модели, самопроверки с подсадками, лист фактуры камня.

Клетка 3×3 м. Начало координат модели — середина клетки на земле (Blender: z вверх, +y — север; в Godot −z — север).
Окно ставит модель в середину клетки и поворачивает только на 90°, 180° или 270°: обвод тогда остаётся в клетке.

Камень для ломки (Item.StoneDeposit; механика 3.11, 13.5, 14.9) — выход плитняка уступами с валунами во всю клетку.
Клетка закрыта: по ней не ходят и на неё не строят; на клетку скалы не заходит ничто от постройки — участок, обвод и
кучи стройки; свесы от 1,8 м над скалой можно, потому что скала не выше 1,6 м (геймдизайнер 06.12). Камень не кончается:
скала от ломки не уменьшается (3.11).
- Пласты известняка по 0,07–0,35 м лежат уступами к вершине: с одной стороны обрыв, с другой — пологие ступени. Пласт
  разбит трещинами двух направлений на глыбы с зазором 1,2–2,2 см; верхний край глыбы скруглён двумя гранями. Углы
  острее 45° срезаны (иглы камень не держит). Глыба, плохо лежащая на плоском верху пласта ниже, срастается с соседкой.
- Нижний пласт уходит в землю на SKIRT = 0,6 м: на склоне и у площадки соседа (срезает до 0,5 м) низ не оголится.
- 1–2 гранитных валуна (ледниковых) лежат плоским низом на пласте: первый — повыше, второй — ниже верхнего пласта и
  подальше от первого (рядом на вершине два валуна — пара яиц); второму не нашлось места — его нет.
- Цвет — палитра «Камень» #ADA8A0, пласты разного тона; верх светлее, у земли бурые подтёки, мох у земли и с севера,
  лишайник сверху; затенение запечено (vgeo.bake_ao). Лист фактуры — мелкое зерно, раковины и лишайник (множитель со
  средним 0,80, как у дерева); развёртка — по граням кубом, лист на 2,4 м: 427 точек на метр, как у брёвен (§5).
Самопроверки (rock_check) читают вершины сеток, а не числа сборки: подсадка двигает вершины, и проверка видит то же,
что окно. Подсадки (rock_plants) — каждая обязана дать «мимо» своей проверки:
- cell: все вершины в |x|, |y| ≤ 1,5 − EDGE_GAP — за клетку не выходит; подсадка — глыба вылезла за край на 0,1 м;
- height: верх 0,6–1,6 м (§13; на 1,6 м держится правило высоких свесов); подсадка — скала вытянута до 1,8 м;
- span: поперечник у земли по обеим осям 2,4–3,0 м; подсадка — скала ужата до 2,2 м;
- skirt: низ в земле — каждая глыба нижнего пласта уходит не меньше чем на 0,5 м; подсадка — низ поднят до −0,1 м;
- support: глыба пласта k лежит на глыбах пласта k−1 — низ равен их верху (±1 мм), опёрто не меньше 60 % низа,
  середина тяжести — над выпуклой оболочкой опёртых точек; подсадки — глыба поднята на 5 см, глыба сдвинута за край;
- boulder: валун лежит плоским низом на верху пласта (±1 мм), опёрто не меньше 75 % низа, середина — над опорой;
  подсадка — валун поднят на 5 см;
- overlap: глыбы одного пласта не входят друг в друга глубже 5 мм — по точкам контура через 5 мм, не только по
  вершинам; подсадка — глыба надвинута на соседку;
- pen: валун и глыбы не входят друг в друга глубже 5 мм — вершины валуна в глыбе и контур глыбы в сечении валуна;
  подсадка — валун опущен в пласт на 0,1 м;
- mesh: каждое ребро — у двух граней, объём больше 0, кольца глыбы не пересекают сами себя; подсадка — у глыбы снята
  грань.
"""
import copy
import math
import os

import numpy as np
from mathutils import Vector
from mathutils import geometry as mg

import vgeo as g
import woodtex as wt

TAU = 2.0 * math.pi
CELL = 3.0
HALF = CELL / 2.0
EDGE_GAP = 0.03                 # м: до края клетки — запас на сжатие вершин в Godot и шов земли
LIM = HALF - EDGE_GAP
SKIRT = 0.6                     # м: нижний пласт в земле
SKIRT_MIN = 0.5                 # площадка соседа срезает до 0,5 м (14.9)
TOP_RANGE = (0.6, 1.6)          # §13; на 1,6 м держится «свесы от 1,8 м над скалой» (14.9, геймдизайнер 06.12)
SPAN_RANGE = (2.4, 3.0)         # §13: поперечник
TOL = 0.001                     # м: низ на верху — допуск
PEN = 0.005                     # м: глубже — «входит»
OVERLAP_GRID = 0.05             # м: шаг точек внутри глыбы для проверки «входят друг в друга»
SUPPORT_MIN = 0.60              # доля низа глыбы на опоре
BOULDER_SUPPORT_MIN = 0.75      # доля низа валуна на опоре
TILE_M = 2.4                    # м на лист фактуры камня
MEAN = wt.MEAN                  # 0,80 — среднее множителя листа, как у дерева
SHEET_N = 1024
SHEET_SEED = 6060
SHARP_DEG = 50.0                # грани круче — острое ребро (нормали делятся), положе — гладко (скругление края глыбы)

LIME = ("#ADA8A0", "#B3AB99", "#A5A29C", "#9F988D")   # пласты: «Камень» §4, желтоватый, серый, темнее
TOP_HEX = "#BAB4A8"             # верх глыбы — выветренный, светлее
GRANITE = ("#A39590", "#B2A79F")  # валун: бок, верх
MOSS = "#67784B"
LICHEN = "#BFC1AC"
SOIL = "#7A6955"

# (зерно, верх пластов, м); валун добавляет 0,2–0,45 м, верх с валуном — не выше 1,6 м
ROCKS = ((1, 0.75), (2, 1.0), (3, 1.2), (4, 1.4))


# ---------------------------------------------------------------- многоугольники (план, против часовой)
def area(P):
    x, y = P[:, 0], P[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def perimeter(P):
    return float(np.linalg.norm(np.roll(P, -1, 0) - P, axis=1).sum())


def centroid(P):
    x, y = P[:, 0], P[:, 1]
    xn, yn = np.roll(x, -1), np.roll(y, -1)
    cr = x * yn - xn * y
    a = cr.sum() / 2.0
    return np.array([((x + xn) * cr).sum(), ((y + yn) * cr).sum()]) / (6.0 * a)


def clip(P, n, d):
    """Сазерленд — Ходжмен: остаётся часть, где n·p ≤ d."""
    if len(P) == 0:
        return P
    s = P @ n - d
    out = []
    m = len(P)
    for i in range(m):
        j = (i + 1) % m
        if s[i] <= 0:
            out.append(P[i])
        if (s[i] <= 0) != (s[j] <= 0):
            t = s[i] / (s[i] - s[j])
            out.append(P[i] + t * (P[j] - P[i]))
    return np.array(out) if out else np.zeros((0, 2))


def dedup(P, eps=1e-3):
    keep = []
    for p in P:
        if not keep or np.linalg.norm(p - keep[-1]) > eps:
            keep.append(p)
    while len(keep) > 1 and np.linalg.norm(keep[0] - keep[-1]) <= eps:
        keep.pop()
    return np.array(keep) if keep else np.zeros((0, 2))


def inside(pts, P):
    """Точки внутри многоугольника (чётность пересечений)."""
    pts = np.asarray(pts, float).reshape(-1, 2)
    x, y = pts[:, 0][:, None], pts[:, 1][:, None]
    x1, y1 = P[:, 0][None, :], P[:, 1][None, :]
    x2, y2 = np.roll(P[:, 0], -1)[None, :], np.roll(P[:, 1], -1)[None, :]
    cond = (y1 > y) != (y2 > y)
    dy = np.where(y2 - y1 == 0, 1e-12, y2 - y1)
    xi = x1 + (y - y1) * (x2 - x1) / dy
    return (np.sum(cond & (x < xi), axis=1) % 2) == 1


def edge_dist(pts, P):
    """Расстояние от точек до контура многоугольника."""
    pts = np.asarray(pts, float).reshape(-1, 2)
    A, B = P, np.roll(P, -1, 0)
    AB = B - A
    AP = pts[:, None, :] - A[None]
    t = np.clip((AP * AB[None]).sum(-1) / np.maximum((AB * AB).sum(-1), 1e-12)[None], 0.0, 1.0)
    Q = A[None] + t[..., None] * AB[None]
    return np.linalg.norm(pts[:, None, :] - Q, axis=-1).min(1)


def inset(P, d):
    """Сдвиг контура внутрь на d (угол — по биссектрисе, не дальше 2,9 d)."""
    E = np.roll(P, -1, 0) - P
    T = E / np.maximum(np.linalg.norm(E, axis=1, keepdims=True), 1e-12)
    N = np.stack([-T[:, 1], T[:, 0]], 1)          # слева от хода — внутрь
    Np = np.roll(N, 1, 0)
    bis = N + Np
    bis = bis / np.maximum(np.linalg.norm(bis, axis=1, keepdims=True), 1e-12)
    cosh = (bis * N).sum(1, keepdims=True)
    return P + bis * (d / np.maximum(cosh, 0.35))


def crossings(P):
    """Сколько пар несмежных рёбер пересекается (0 — простой многоугольник)."""
    m = len(P)
    if m < 4:
        return 0
    A, B = P, np.roll(P, -1, 0)
    I, J = np.triu_indices(m, 2)
    keep = ~((I == 0) & (J == m - 1))
    I, J = I[keep], J[keep]

    def orient(p, q, r):
        return (q[:, 0] - p[:, 0]) * (r[:, 1] - p[:, 1]) - (q[:, 1] - p[:, 1]) * (r[:, 0] - p[:, 0])
    a, b, c, d = A[I], B[I], A[J], B[J]
    return int(np.sum((orient(a, b, c) * orient(a, b, d) < 0) & (orient(c, d, a) * orient(c, d, b) < 0)))


def hull(pts):
    """Выпуклая оболочка (монотонная цепь), против часовой."""
    P = sorted(set(map(tuple, np.round(np.asarray(pts, float), 6))))
    if len(P) < 3:
        return np.array(P)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, hi = [], []
    for p in P:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(P):
        while len(hi) >= 2 and cross(hi[-2], hi[-1], p) <= 0:
            hi.pop()
        hi.append(p)
    return np.array(lo[:-1] + hi[:-1])


def in_hull(p, H):
    if len(H) < 3:
        return False
    E = np.roll(H, -1, 0) - H
    W = np.asarray(p, float)[None, :] - H
    return bool(np.all(E[:, 0] * W[:, 1] - E[:, 1] * W[:, 0] >= -1e-9))


def grid_in(P, step):
    """Точки сетки с шагом step внутри многоугольника (для долей опоры)."""
    lo, hi = P.min(0), P.max(0)
    xs = np.arange(lo[0] + step / 2, hi[0], step)
    ys = np.arange(lo[1] + step / 2, hi[1], step)
    if len(xs) == 0 or len(ys) == 0:
        return centroid(P)[None, :]
    G = np.stack(np.meshgrid(xs, ys), -1).reshape(-1, 2)
    G = G[inside(G, P)]
    return G if len(G) else centroid(P)[None, :]


def resample(P, step):
    """Точки контура через step (вершины и точки на рёбрах): пересечение без вершин внутри видно по ним."""
    E = np.roll(P, -1, 0) - P
    L = np.linalg.norm(E, axis=1)
    out = []
    for i in range(len(P)):
        t = np.arange(max(1, int(math.ceil(L[i] / step)))) / max(1, int(math.ceil(L[i] / step)))
        out.append(P[i] + t[:, None] * E[i])
    return np.vstack(out)


def simplify(P, emin=0.008, hmin=0.0008):
    """Убирает вершины у коротких рёбер (< emin) и почти на прямой (отклонение < hmin), сначала ту, без которой площадь
    меняется меньше. Отрезок между оставшимися вершинами лежит в тех же полуплоскостях трещин — к соседке не заходит."""
    P = [np.asarray(p, float) for p in P]
    while len(P) > 3:
        m = len(P)
        best = None
        for i in range(m):
            a, b, c = P[i - 1], P[i], P[(i + 1) % m]
            tw = abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
            h = tw / max(float(np.linalg.norm(c - a)), 1e-12)
            if min(np.linalg.norm(b - a), np.linalg.norm(c - b)) < emin or h < hmin:
                if best is None or tw < best[0]:
                    best = (tw, i)
        if best is None:
            break
        P.pop(best[1])
    return np.array(P)


def blunt(P, min_deg=45.0, width=0.04):
    """Выпуклый угол острее min_deg срезан хордой шириной width поперёк биссектрисы: игл камень не держит, а фаска на игле
    выворачивается (сдвиг внутрь ограничен 2,9 d — это угол 40°). Срез внутри многоугольника: к соседям и за клетку
    контур не выходит."""
    for _ in range(len(P)):
        m = len(P)
        hit = None
        for i in range(m):
            a, b = P[i - 1] - P[i], P[(i + 1) % m] - P[i]
            la, lb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
            convex = (P[i] - P[i - 1])[0] * b[1] - (P[i] - P[i - 1])[1] * b[0] > 0
            ang = math.degrees(math.acos(float(np.clip(a @ b / max(la * lb, 1e-12), -1.0, 1.0))))
            if convex and ang < min_deg:
                hit = (i, a / la, b / lb, ang)
                break
        if hit is None:
            return P
        i, ua, ub, ang = hit
        u = -(ua + ub)
        u = u / np.linalg.norm(u)
        s = width / (2.0 * math.tan(math.radians(max(ang, 1.0)) / 2.0))
        P = dedup(clip(P, u, float(P[i] @ u) - s))
        if len(P) < 3:
            return P
    return P


def _ss(a, b, x):
    t = np.clip((np.asarray(x, float) - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _harm(rng, ang, ks, amp):
    ks = list(ks)
    out = np.zeros_like(ang)
    for k in ks:
        out = out + amp * rng.uniform(0.35, 1.0) / math.sqrt(k / ks[0]) * np.cos(k * ang + rng.uniform(0.0, TAU))
    return out


def _field(rng, n=7, lam=(0.35, 1.6)):
    """Гладкое поле в плане (сумма волн длиной lam, м), среднее 0, разброс около 1."""
    W = [(rng.uniform(0.0, TAU), TAU / rng.uniform(*lam), rng.uniform(0.0, TAU)) for _ in range(n)]

    def f(x, y):
        x, y = np.asarray(x, float), np.asarray(y, float)
        s = np.zeros(np.broadcast(x, y).shape)
        for a, k, ph in W:
            s = s + np.cos(k * (x * math.cos(a) + y * math.sin(a)) + ph)
        return s / math.sqrt(n / 2.0)
    return f


def _lin(hexcode):
    return np.array(g.lin(g.hexs(hexcode)))


# ---------------------------------------------------------------- глыба и валун
def _slab(Q, z0, z1, bevel, grid, rng, hide=None):
    """Глыба: многоугольник Q (против часовой) от z0 до z1, верхний край скруглён двумя гранями (фаска bevel); верх —
    треугольники с точками внутри (цвет мха и лишайника ложится и на середину плиты; под пластом выше hide точек нет —
    там верх не виден). Возвращает словарь: сетка mb,
    номера вершин колец top (край верха), r1, r2, bot (низ), all_top (весь верх), вид вершин kind (0 — верх, 1 — фаска,
    2 — бок сверху, 3 — бок снизу), z0, z1."""
    # фаска не толще 0,3 пласта и не шире 0,15 «площадь / полупериметр»: у узкой глыбы плоский верх остаётся опорой
    b = min(bevel, 0.3 * (z1 - z0), 0.15 * area(Q) / (0.5 * perimeter(Q)))
    for _ in range(6):
        R0, R1 = inset(Q, b), inset(Q, 0.293 * b)
        if area(R0) > 0.25 * area(Q) and crossings(R0) == 0 and crossings(R1) == 0:
            break
        b *= 0.5
    else:
        raise RuntimeError("фаска глыбы выворачивается: в контуре узкое место")
    lo, hi = R0.min(0), R0.max(0)
    xs = np.arange(lo[0] + grid / 2, hi[0], grid)
    ys = np.arange(lo[1] + grid / 2, hi[1], grid)
    G = np.zeros((0, 2))
    if len(xs) and len(ys):
        G = np.stack(np.meshgrid(xs, ys), -1).reshape(-1, 2)
        G = G + rng.uniform(-0.22, 0.22, G.shape) * grid
        G = G[inside(G, R0) & (edge_dist(G, R0) > 0.4 * grid)]
        if hide is not None and len(G):       # под пластом выше верх не виден: точки сетки — только у его края
            G = G[~inside(G, inset(hide, 0.06))]
    pts = np.vstack([R0, G])
    vs, _es, fs, ov, _oe, _of = mg.delaunay_2d_cdt([Vector((float(x), float(y))) for x, y in pts], [],
                                                   [list(range(len(R0)))], 1, 1e-6)
    mb = g.MB()
    kind = []
    top_map = {}
    used = sorted({k for f in fs for k in f})
    for i in used:
        top_map[i] = mb.v((vs[i].x, vs[i].y, z1), (0.5, 0.5, 0.5))
        kind.append(0)
    ring = [None] * len(R0)
    for i, o in enumerate(ov):
        for j in o:
            if j < len(R0) and i in top_map:
                ring[j] = top_map[i]
    if any(r is None for r in ring):
        raise RuntimeError("край верха глыбы потерян при разбиении")
    for f in fs:
        a, bb, c = (vs[k] for k in f)
        idx = [top_map[k] for k in f]
        if (bb.x - a.x) * (c.y - a.y) - (bb.y - a.y) * (c.x - a.x) < 0:
            idx = idx[::-1]
        mb.f(*idx)
    r1 = [mb.v((x, y, z1 - 0.293 * b), (0.5, 0.5, 0.5)) for x, y in R1]
    r2 = [mb.v((x, y, z1 - b), (0.5, 0.5, 0.5)) for x, y in Q]
    r3 = [mb.v((x, y, z0), (0.5, 0.5, 0.5)) for x, y in Q]
    kind += [1] * len(r1) + [2] * len(r2) + [3] * len(r3)
    m = len(Q)
    for i in range(m):
        j = (i + 1) % m
        mb.f(r1[i], r1[j], ring[j], ring[i])
        mb.f(r2[i], r2[j], r1[j], r1[i])
        mb.f(r3[i], r3[j], r2[j], r2[i])
    # низ — треугольниками, по часовой сверху (нормаль вниз): касательные экспорт считает только у треугольников и
    # четырёхугольников
    for t in mg.tessellate_polygon([[Vector((float(x), float(y), 0.0)) for x, y in Q]]):
        a, bb, c = Q[t[0]], Q[t[1]], Q[t[2]]
        cw = (bb[0] - a[0]) * (c[1] - a[1]) - (bb[1] - a[1]) * (c[0] - a[0]) < 0
        mb.f(*(r3[i] for i in (t if cw else t[::-1])))
    return dict(mb=mb, top=ring, r1=r1, r2=r2, bot=r3, all_top=list(top_map.values()), kind=kind, z0=z0, z1=z1,
                bevel=b)


def _boulder(center, rx, ry, rz, yaw, zbase, rng, nlon=28, nlat=11, cut=0.30):
    """Валун: сплюснутый неровный эллипсоид, срезанный снизу плоскостью z = zbase (лежит плоским низом). Возвращает
    словарь: сетка mb, номера вершин нижнего кольца bot, верх top_z."""
    waves = []
    for _ in range(6):
        d = rng.normal(size=3)
        waves.append((d / np.linalg.norm(d), rng.uniform(2.5, 5.5), rng.uniform(0.0, TAU), rng.uniform(0.025, 0.05)))

    def noise(U):
        s = np.ones(len(U))
        for d, k, ph, a in waves:
            s = s + a * np.cos(k * (U @ d) + ph)
        return s
    lat_cut = -math.asin(cut)
    lats = np.linspace(lat_cut, math.pi / 2, nlat + 1)[:-1]
    lons = np.arange(nlon) * (TAU / nlon)
    LA, LO = np.meshgrid(lats, lons, indexing="ij")
    U = np.stack([np.cos(LA) * np.cos(LO), np.cos(LA) * np.sin(LO), np.sin(LA)], -1).reshape(-1, 3)
    P = U * noise(U)[:, None] * np.array([rx, ry, rz])
    zc = rz * math.sin(lat_cut)
    P[:nlon, 2] = zc
    P[nlon:, 2] = np.maximum(P[nlon:, 2], zc + 0.004)
    pole = np.array([0.0, 0.0, rz * noise(np.array([[0.0, 0.0, 1.0]]))[0]])
    c, s = math.cos(yaw), math.sin(yaw)
    R = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])
    shift = np.array([center[0], center[1], zbase - zc])
    P = P @ R.T + shift
    pole = R @ pole + shift
    mb = g.MB()
    idx = [mb.v(tuple(p), (0.5, 0.5, 0.5)) for p in P]
    ip = mb.v(tuple(pole), (0.5, 0.5, 0.5))
    ib = mb.v((float(center[0]), float(center[1]), float(zbase)), (0.5, 0.5, 0.5))
    for i in range(nlat):
        for j in range(nlon):
            a, b = i * nlon + j, i * nlon + (j + 1) % nlon
            if i + 1 < nlat:
                mb.f(idx[a], idx[b], idx[(i + 1) * nlon + (j + 1) % nlon], idx[(i + 1) * nlon + j])
            else:
                mb.f(idx[a], idx[b], ip)
    for j in range(nlon):
        mb.f(ib, idx[(j + 1) % nlon], idx[j])
    return dict(mb=mb, bot=idx[:nlon] + [ib], top_z=float(max(P[:, 2].max(), pole[2])), zbase=zbase)


# ---------------------------------------------------------------- скала
def _cut(P, lines_a, lines_b, gap, weak=None, amin=0.03, thin=0.075):
    """Пласт P — на глыбы по трещинам: lines_* — [(нормаль, сдвиг)] по возрастанию сдвига, зазор gap. Острые углы
    срезаны (blunt), лишние вершины убраны (simplify). Глыба меньше amin (м²), тоньше thin (площадь / полупериметр) или
    плохо опёртая (weak(Q) — да) не остаётся: ближняя к ней трещина в этом пласте снимается, глыба срастается с соседкой."""
    def crosses(l):
        s = P @ l[0] - l[1]
        return s.min() < -0.05 and s.max() > 0.05
    la = [l for l in lines_a if crosses(l)]
    lb = [l for l in lines_b if crosses(l)]
    for _ in range(60):
        pieces = []
        for i in range(len(la) + 1):
            for j in range(len(lb) + 1):
                Q = P
                if i > 0:
                    Q = clip(Q, -la[i - 1][0], -(la[i - 1][1] + gap / 2))
                if i < len(la):
                    Q = clip(Q, la[i][0], la[i][1] - gap / 2)
                if j > 0:
                    Q = clip(Q, -lb[j - 1][0], -(lb[j - 1][1] + gap / 2))
                if j < len(lb):
                    Q = clip(Q, lb[j][0], lb[j][1] - gap / 2)
                Q = dedup(Q)
                if len(Q) >= 3:
                    Q = simplify(blunt(simplify(Q)))
                if len(Q) >= 3 and area(Q) > 1e-4:
                    pieces.append((i, j, Q))
        bad = [(i, j, Q) for i, j, Q in pieces if area(Q) < amin or area(Q) / (0.5 * perimeter(Q)) < thin
               or (weak is not None and weak(Q))]
        if not bad:
            return [Q for _, _, Q in pieces]
        i, j, Q = bad[0]
        cen = centroid(Q)
        cand = []
        for fam, lines, k in (("a", la, i - 1), ("a", la, i), ("b", lb, j - 1), ("b", lb, j)):
            if 0 <= k < len(lines):
                cand.append((abs(float(cen @ lines[k][0]) - lines[k][1]), fam, k))
        if not cand:
            return [Q for _, _, Q in pieces]
        _, fam, k = min(cand)
        (la if fam == "a" else lb).pop(k)
    raise RuntimeError("пласт не режется на глыбы")


def _ray_radius(phi, K):
    """Расстояние от начала координат до многоугольника K (звезда вокруг начала) по лучам под углами phi."""
    ka = np.mod(np.arctan2(K[:, 1], K[:, 0]), TAU)
    o = np.argsort(ka)
    K, ka = K[o], ka[o]
    pa = np.mod(np.asarray(phi, float), TAU)
    j = np.searchsorted(ka, pa, side="right") - 1
    A, B = K[j % len(K)], K[(j + 1) % len(K)]
    E = B - A
    return (A[:, 0] * E[:, 1] - A[:, 1] * E[:, 0]) / (np.cos(pa) * E[:, 1] - np.sin(pa) * E[:, 0])


def _facets(rng, phi, rad, kmin, kmax):
    """Край, обломанный по прямым: изломы на kmin–kmax случайных лучах (радиус берётся с гладкого края rad по лучам phi),
    между изломами — прямые. Возвращает радиус гранёного края по тем же лучам phi."""
    m = int(rng.integers(kmin, kmax + 1))
    ang = rng.uniform(0.0, TAU) + (np.arange(m) + rng.uniform(-0.35, 0.35, m)) * (TAU / m)
    pa = np.mod(np.asarray(phi, float), TAU)
    o = np.argsort(pa)
    rk = np.interp(np.mod(ang, TAU), pa[o], np.asarray(rad, float)[o], period=TAU)
    return _ray_radius(phi, np.stack([rk * np.cos(ang), rk * np.sin(ang)], 1))


def rock(seed, top):
    """Камень для ломки: выход плитняка уступами, верх пластов top (м), 1–2 валуна. Возвращает модель-словарь:
    глыбы blocks (по пластам), валуны boulders, высоты пластов z, контуры пластов polys, середина горки c.
    Край каждого пласта обломан по прямым (_facets, у каждого пласта свои изломы): плитняк колется по трещинам,
    ровные кольца уступов читались бы тортом."""
    rng = np.random.default_rng([seed, 6006])
    rf = np.random.default_rng([seed, 6116])     # изломы краёв — свой поток: высоты пластов и трещины от них не зависят
    M = 128
    th = np.arange(M) * (TAU / M)
    pe = rng.uniform(2.6, 3.4)
    r = 1.0 / (np.abs(np.cos(th)) ** pe + np.abs(np.sin(th)) ** pe) ** (1.0 / pe)
    r = r * (1.0 + _harm(rng, th, range(2, 8), 0.05) + _harm(rng, th, range(9, 19), 0.012))
    r = _facets(rf, th, r, 12, 17)
    P0 = np.stack([r * np.cos(th), r * np.sin(th)], 1)
    for ax in (0, 1):                     # поперечник по оси — 2,56–2,94 м, середина рамки — в середине клетки
        h = rng.uniform(1.28, LIM)
        lo, hi = P0[:, ax].min(), P0[:, ax].max()
        P0[:, ax] = (P0[:, ax] - (lo + hi) / 2) * (2 * h / (hi - lo))
    t0 = rng.uniform(0.09, 0.16)          # верх нижнего пласта над землёй
    n = max(2, int(round((top - t0) / 0.21)))
    for _ in range(200):
        tk = rng.uniform(0.5, 1.5, n)
        tk = tk * ((top - t0) / tk.sum())
        if tk.min() >= 0.07 and tk.max() <= 0.35:
            break
    else:
        tk = np.full(n, (top - t0) / n)
    edges = np.concatenate([[t0], t0 + np.cumsum(tk)])
    z = [(-SKIRT, float(edges[0]))] + [(float(edges[k]), float(edges[k + 1])) for k in range(n)]
    # уступы: контур пласта k — контур у земли, стянутый к середине горки c; с одной стороны обрыв
    ac, off = rng.uniform(0.0, TAU), rng.uniform(0.08, 0.30)
    c = off * np.array([math.cos(ac), math.sin(ac)])
    rho = P0 - c
    dist = np.linalg.norm(rho, axis=1)
    phi = np.arctan2(rho[:, 1], rho[:, 0])
    ths = rng.uniform(0.0, TAU)
    rel = np.cos(phi - ths)
    w = 1.0 - 0.88 * np.clip(rel, 0.0, 1.0) ** 1.2 + 0.6 * np.clip(-rel, 0.0, 1.0)   # обрыв почти отвесный
    s_top, gam = rng.uniform(0.34, 0.50), rng.uniform(0.55, 0.85)
    polys = [P0]
    s_prev = np.ones(M)
    for k in range(1, n + 1):
        S = 1.0 - (1.0 - s_top) * (k / n) ** gam
        s = S ** w * (1.0 + _harm(rng, phi, range(2, 7), 0.045) + _harm(rng, phi, range(8, 16), 0.01))
        s = _facets(rf, phi, dist * s, 8, 13) / dist
        s = np.maximum(np.minimum(s, s_prev - 0.025 / dist), 0.1)
        s_prev = s
        polys.append(c + rho * s[:, None])
    # трещины: два семейства почти под прямым углом, шаг 0,6–1,1 м; в каждом пласте чуть гуляют
    phia = rng.uniform(0.0, math.pi)
    fams = []
    for ph, sp in ((phia, rng.uniform(0.6, 0.95)), (phia + math.pi / 2 + rng.uniform(-0.2, 0.2), rng.uniform(0.7, 1.1))):
        d = np.arange(-2.4 + rng.uniform(0.0, sp), 2.4, sp)
        fams.append((ph, np.sort(d + rng.uniform(-0.15, 0.15, len(d)) * sp)))
    gap = rng.uniform(0.012, 0.022)
    blocks = []
    for k, P in enumerate(polys):
        lines = []
        for ph, ds in fams:
            ls = []
            for dd in ds:
                a = ph + rng.normal(0.0, 0.025)
                ls.append((np.array([math.cos(a), math.sin(a)]), float(dd + rng.normal(0.0, 0.03))))
            lines.append(sorted(ls, key=lambda l: l[1]))
        weak = None
        if k:                               # глыба лежит на плоском верху пласта ниже (фаска не держит) — с запасом
            rings = [_xyz(bl["mb"], bl["top"])[:, :2] for bl in blocks if bl["layer"] == k - 1]

            def weak(Q, rings=rings):
                frac, centred = _support(Q, rings)
                return frac < SUPPORT_MIN + 0.05 or not centred
        for Q in _cut(P, lines[0], lines[1], gap, weak):
            sl = _slab(Q, z[k][0], z[k][1], rng.uniform(0.022, 0.04), 0.12, rng,
                       polys[k + 1] if k + 1 < len(polys) else None)
            sl.update(layer=k, tint=int(rng.integers(0, len(LIME))), shade=float(rng.normal(0.0, 0.035)))
            blocks.append(sl)
    model = dict(seed=seed, top=top, z=z, polys=polys, c=c, scarp=ths, blocks=blocks, boulders=[], gap=gap)
    want = 1 if top < 0.9 else 2
    for _ in range(want):
        b = _place_boulder(model, rng)
        if b is not None:
            model["boulders"].append(b)
    return model


def _layer_tops(model, k):
    """Края верха глыб пласта k (план)."""
    return [_xyz(bl["mb"], bl["top"])[:, :2] for bl in model["blocks"] if bl["layer"] == k]


def _apart(A, B, gap):
    """Контуры A и B (план) не заходят друг в друга и не ближе gap. A — плотные точки контура (resample)."""
    return not (inside(A, B).any() or inside(B, A).any() or edge_dist(A, B).min() < gap)


def _place_boulder(model, rng):
    """Место валуну: на верху пласта, опёрт, не задевает пласты выше и другие валуны, в клетке, верх ≤ 1,6 м. Валун
    строится заранее, и место проверяется по его настоящим вершинам: низ (кольцо и середина) — на плоском верху глыб,
    план всех вершин — в клетке и в стороне от пластов выше. Крупный не встал — меньше; совсем не встал — None."""
    polys, z, n = model["polys"], model["z"], len(model["polys"]) - 1
    tops = {k: _layer_tops(model, k) for k in range(n + 1)}
    cut = 0.30
    levels = n if model["boulders"] else n + 1       # второй валун — не на верхнем пласте: не встал — его нет
    for scale in (1.0, 0.8, 0.62, 0.48):
        rx = rng.uniform(0.30, 0.45) * scale
        ry = rx * rng.uniform(0.72, 0.95)
        rz = ry * rng.uniform(0.62, 0.85)
        sh = _boulder((0.0, 0.0), rx, ry, rz, rng.uniform(0.0, TAU), 0.0, rng, cut=cut)
        V = _xyz(sh["mb"])
        foot, H, mid = V[sh["bot"]][:, :2], hull(V[:, :2]), V[:, :2].mean(0)
        Hs = resample(H, 0.01)
        best = None
        for _ in range(500):
            k = int(rng.integers(0, levels))
            if z[k][1] + sh["top_z"] > TOP_RANGE[1] - 0.03:
                continue
            P = polys[k]
            p = rng.uniform(P.min(0), P.max(0))
            if not inside(p[None, :], P)[0] or np.abs(Hs + p).max() > LIM - 0.01:
                continue
            if not all(_apart(Hs + p, polys[j], 0.03) for j in range(k + 1, n + 1)):
                continue
            if not all(_apart(Hs + p, ob["hull"], 0.05) for ob in model["boulders"]):
                continue
            F = foot + p
            sup = np.zeros(len(F), bool)
            for T in tops[k]:
                sup |= inside(F, T)
            if sup.mean() < 0.9 or not in_hull(mid + p, hull(F[sup])):
                continue
            # первый валун — повыше, второй — ниже на уступе и подальше от первого (рядом на вершине — пара яиц);
            # оба — со стороны ступеней, не обрыва
            lean = -0.35 * math.cos(math.atan2(p[1] - model["c"][1], p[0] - model["c"][0]) - model["scarp"])
            if model["boulders"]:
                d = min(float(np.linalg.norm(p - ob["at"])) for ob in model["boulders"])
                score = 0.6 * (1.0 - k / max(n, 1)) + 0.8 * min(1.0, d / 1.4) + lean + 0.3 * rng.uniform()
            else:
                score = k / max(n, 1) + lean + 0.3 * rng.uniform()
            if best is None or score > best[0]:
                best = (score, k, p.copy())
        if best is not None:
            _, k, p = best
            _move(sh, (float(p[0]), float(p[1]), z[k][1]))
            sh.update(layer=k, at=p, hull=H + p, top_z=sh["top_z"] + z[k][1], zbase=z[k][1])
            return sh
    return None


# ---------------------------------------------------------------- самопроверки
def _xyz(mb, idx=None):
    V = np.array([tuple(v) for v in mb.V], float)
    return V if idx is None else V[idx]


def _support(B, rings, step=0.05):
    """Опора низа B (план) на кольцах rings: доля точек сетки над ними и стоит ли середина над выпуклой оболочкой
    опёртых точек."""
    G = grid_in(B, step)
    ok = np.zeros(len(G), bool)
    for T in rings:
        ok |= inside(G, T)
    return float(ok.mean()), bool(ok.sum() >= 3 and in_hull(centroid(B), hull(G[ok])))


def _bsupport(V, rings, step=0.02):
    """Опора валуна: пятно низа (вершины не выше низа + TOL) — выпуклая оболочка, сетка через 2 см; доля точек над
    кольцами rings и стоит ли середина валуна над опёртыми точками. Сетка, а не вершины: по вершинам доля шла
    ступенями в 6–8 %, и пара подсадок у порога его не держала."""
    zb = float(V[:, 2].min())
    C = V[V[:, 2] <= zb + TOL][:, :2]
    H = hull(C)
    G = grid_in(H, step) if len(H) >= 3 else C
    if len(G) < 3:
        G = C
    ok = np.zeros(len(G), bool)
    for T in rings:
        ok |= inside(G, T)
    return float(ok.mean()), bool(ok.sum() >= 3 and in_hull(V[:, :2].mean(0), hull(G[ok])))


def rock_check(model):
    """Самопроверки скалы по вершинам сеток. Возвращает (числа, [(код, текст)])."""
    bad = []
    blocks, boulders = model["blocks"], model["boulders"]
    allV = np.vstack([_xyz(p["mb"]) for p in blocks + boulders])
    reach = float(np.abs(allV[:, :2]).max())
    if reach > LIM + 1e-6:
        bad.append(("cell", "выходит за клетку: %.3f м от середины при пределе %.3f" % (reach, LIM)))
    top = float(allV[:, 2].max())
    if not TOP_RANGE[0] <= top <= TOP_RANGE[1]:
        bad.append(("height", "верх %.3f м вне %.1f–%.1f" % (top, *TOP_RANGE)))
    base = [p for p in blocks if p["layer"] == 0]
    gp = np.vstack([_xyz(p["mb"], p["bot"])[:, :2] for p in base])
    span = (float(np.ptp(gp[:, 0])), float(np.ptp(gp[:, 1])))
    if not all(SPAN_RANGE[0] <= s <= SPAN_RANGE[1] for s in span):
        bad.append(("span", "поперечник у земли %.2f × %.2f м вне %.1f–%.1f" % (*span, *SPAN_RANGE)))
    # низ в земле — по самой высокой точке кольца низа каждой глыбы: наклонённый низ (одна вершина глубоко, остальные
    # мелко) не проходит (досмотр ведущего 06.12)
    skirt = max(float(_xyz(p["mb"], p["bot"])[:, 2].max()) for p in base)
    if skirt > -SKIRT_MIN:
        bad.append(("skirt", "нижний пласт в земле только до %.3f м (нужно ≤ −%.1f)" % (skirt, SKIRT_MIN)))
    # опора глыб
    layers = sorted({p["layer"] for p in blocks})
    tops2 = {k: [(_xyz(p["mb"], p["top"])[:, :2], float(_xyz(p["mb"], p["top"])[:, 2].max()))
                 for p in blocks if p["layer"] == k] for k in layers}
    sup_min = 1.0
    for p in blocks:
        k = p["layer"]
        B = _xyz(p["mb"], p["bot"])
        z0 = float(_xyz(p["mb"])[:, 2].min())
        if k == 0:
            continue
        lower = tops2.get(k - 1, [])
        zt = [t for _, t in lower]
        if not zt or min(abs(z0 - t) for t in zt) > TOL:
            bad.append(("support", "глыба пласта %d: низ %.3f м не на верху пласта ниже" % (k, z0)))
            continue
        frac, centred = _support(B[:, :2], [T for T, t in lower if abs(z0 - t) <= TOL])
        sup_min = min(sup_min, frac)
        if frac < SUPPORT_MIN or not centred:
            bad.append(("support", "глыба пласта %d опёрта на %.0f %% или середина за опорой" % (k, 100 * frac)))
    # валуны
    bsup_min = 1.0
    for b in boulders:
        V = _xyz(b["mb"])
        zb = float(V[:, 2].min())
        cands = [k for k in layers if tops2[k] and min(abs(zb - t) for _, t in tops2[k]) <= TOL]
        if not cands:
            bad.append(("boulder", "валун: низ %.3f м не на верху пласта — висит или в камне" % zb))
            continue
        k = cands[0]
        frac, centred = _bsupport(V, [T for T, t in tops2[k] if abs(zb - t) <= TOL])
        bsup_min = min(bsup_min, frac)
        if frac < BOULDER_SUPPORT_MIN or not centred:
            bad.append(("boulder", "валун опёрт на %.0f %% низа или середина за опорой" % (100 * frac)))
    # глыбы одного пласта не входят друг в друга: контур глыбы через 5 мм (не только вершины — у двух выпуклых глыб,
    # надвинутых краем, вершины могут остаться снаружи) и точки внутри неё через 5 см (глыба-дубль на том же месте
    # своим контуром ложится на контур соседки — досмотр ведущего 06.12) не заходят в соседку глубже PEN
    overlap = 0.0
    for k in layers:
        ring = [(_xyz(p["mb"], p["bot"])[:, :2]) for p in blocks if p["layer"] == k]
        for i in range(len(ring)):
            for j in range(len(ring)):
                if i == j:
                    continue
                A, B = ring[i], ring[j]
                if (A.min(0) > B.max(0)).any() or (B.min(0) > A.max(0)).any():
                    continue
                S = np.vstack([resample(A, PEN), grid_in(A, OVERLAP_GRID)])
                hit = inside(S, inset(B, PEN))
                if hit.any():
                    depth = float(edge_dist(S[hit], B).max())
                    overlap = max(overlap, depth)
                    bad.append(("overlap", "глыбы пласта %d входят друг в друга на %.3f м" % (k, depth)))
    # валун и глыбы не входят друг в друга: вершины валуна — в глыбу, контур глыбы (через 1 см) — в сечение валуна
    # на высотах глыбы
    pen = 0.0
    for b in boulders:
        V = _xyz(b["mb"])
        for p in blocks:
            B = _xyz(p["mb"], p["bot"])[:, :2]
            z0, z1 = float(_xyz(p["mb"])[:, 2].min()), float(_xyz(p["mb"])[:, 2].max())
            sel = (V[:, 2] > z0 + PEN) & (V[:, 2] < z1 - PEN)
            if not sel.any():
                continue
            hit = inside(V[sel][:, :2], inset(B, PEN))
            if hit.any():
                depth = max(float(edge_dist(V[sel][hit][:, :2], B).max()),
                            float(np.min(np.minimum(V[sel][hit][:, 2] - z0, z1 - V[sel][hit][:, 2]))))
                pen = max(pen, depth)
                bad.append(("pen", "валун входит в глыбу пласта %d на %.3f м" % (p["layer"], depth)))
            Hs = hull(V[sel][:, :2])
            if len(Hs) >= 3:
                S = resample(B, 0.01)
                hit = inside(S, inset(Hs, PEN))
                if hit.any():
                    depth = float(edge_dist(S[hit], Hs).max())
                    pen = max(pen, depth)
                    bad.append(("pen", "глыба пласта %d входит в валун на %.3f м" % (p["layer"], depth)))
    # сетки: рёбра у двух граней, объём больше 0, кольца глыбы (низ, край верха, середина фаски) не пересекают сами себя
    man = sum(g.manifold_errors(p["mb"]) for p in blocks + boulders)
    vmin = min(g.signed_volume(p["mb"]) for p in blocks + boulders)
    cross = sum(crossings(_xyz(p["mb"], p[r])[:, :2]) for p in blocks for r in ("bot", "top", "r1"))
    if man or vmin <= 0 or cross:
        bad.append(("mesh", "рёбер не у двух граней: %d, наименьший объём %.5f м³, самопересечений контура: %d"
                    % (man, vmin, cross)))
    nums = dict(top_m=round(top, 3), span_m=[round(s, 3) for s in span], reach_m=round(reach, 3),
                skirt_m=round(skirt, 3), layers=len(layers), blocks=len(blocks), boulders=len(boulders),
                boulder_top_m=[round(b["top_z"], 3) for b in boulders],
                support_min=round(sup_min, 3), boulder_support_min=round(bsup_min, 3),
                overlap_m=round(overlap, 4), boulder_pen_m=round(pen, 4), mesh_bad_edges=man,
                min_volume_m3=round(vmin, 5), outline_crossings=cross)
    return nums, bad


def _move(piece, d):
    for i, v in enumerate(piece["mb"].V):
        piece["mb"].V[i] = v + Vector(d)


def rock_plants(model):
    """Подсадки: каждая портит копию скалы. У каждого порога пара числами решения, записанными прямо, а не от
    констант (досмотр ведущего 06.12): чуть внутри — проверка обязана промолчать, чуть снаружи — сказать «мимо»;
    плюс порча формы (наклонённый низ, дубль, снятая грань). Возвращает {подсадка: повела себя как надо}."""
    out = {}

    def run(name, code, spoil, caught=True):
        m = copy.deepcopy(model)
        spoil(m)
        out[name] = any(c == code for c, _ in rock_check(m)[1]) == caught

    def pieces(m):
        return m["blocks"] + m["boulders"]

    def far_block(m):
        return max((p for p in m["blocks"] if p["layer"] == 0), key=lambda p: _xyz(p["mb"])[:, 0].max())

    def top_block(m):
        n = max(p["layer"] for p in m["blocks"])
        return max((p for p in m["blocks"] if p["layer"] == n), key=lambda p: area(_xyz(p["mb"], p["bot"])[:, :2]))

    def scale(m, fx=1.0, fy=1.0, fz=1.0, above=False):
        """Растяжение от середины клетки; above — по высоте только то, что над землёй (низ в земле на месте)."""
        for p in pieces(m):
            for i, v in enumerate(p["mb"].V):
                p["mb"].V[i] = Vector((v.x * fx, v.y * fy, v.z * fz if (v.z > 0 or not above) else v.z))

    def reach_to(r):                                  # дальняя вершина — в r м от середины клетки
        def f(m):
            k = r / float(np.abs(np.vstack([_xyz(p["mb"]) for p in pieces(m)])[:, :2]).max())
            scale(m, k, k)
        return f

    def top_to(h):                                    # верх скалы — на h м
        def f(m):
            scale(m, fz=h / max(float(_xyz(p["mb"])[:, 2].max()) for p in pieces(m)), above=True)
        return f

    def span_to(w, wide):                             # поперечник у земли по узкой (или широкой) оси — w м
        def f(m):
            sp = np.ptp(np.vstack([_xyz(p["mb"], p["bot"])[:, :2] for p in m["blocks"] if p["layer"] == 0]), axis=0)
            ax = int(np.argmax(sp) if wide else np.argmin(sp))
            k = w / float(sp[ax])
            scale(m, *((k, 1.0) if ax == 0 else (1.0, k)))
        return f

    def skirt_to(dz):                                 # низ всех глыб нижнего пласта — на dz м в земле
        def f(m):
            for p in m["blocks"]:
                if p["layer"] == 0:
                    for i in p["bot"]:
                        v = p["mb"].V[i]
                        p["mb"].V[i] = Vector((v.x, v.y, -dz))
        return f

    def lift(pick, dz):
        return lambda m: _move(pick(m), (0.0, 0.0, dz))

    def slide(p, d, measure, target, falls, ok_side, reach=1.5):
        """Сдвиг p в плане по d до перехода measure через target (деление пополам); falls — measure убывает со
        сдвигом; ok_side — встать по ту сторону target, где проверка молчит, иначе — по другую."""
        V0 = _xyz(p["mb"])

        def put(s):
            for i, (x, y, z) in enumerate(V0):
                p["mb"].V[i] = Vector((x + d[0] * s, y + d[1] * s, z))
        lo, hi = 0.0, reach
        for _ in range(40):
            mid = 0.5 * (lo + hi)
            put(mid)
            if (measure() > target) == falls:
                lo = mid
            else:
                hi = mid
        put(lo if ok_side else hi)

    def outward(m, P):
        d = P.mean(0) - m["c"]
        return d / max(np.linalg.norm(d), 1e-9)

    def support_to(frac, ok_side):                    # верхняя глыба наружу, пока опёрта на frac
        def f(m):
            p = top_block(m)
            z0 = float(_xyz(p["mb"])[:, 2].min())
            rings = [_xyz(q["mb"], q["top"])[:, :2] for q in m["blocks"] if q["layer"] == p["layer"] - 1
                     and abs(z0 - float(_xyz(q["mb"], q["top"])[:, 2].max())) <= TOL]
            slide(p, outward(m, _xyz(p["mb"], p["bot"])[:, :2]),
                  lambda: _support(_xyz(p["mb"], p["bot"])[:, :2], rings)[0], frac, True, ok_side)
        return f

    def bsupport_to(frac, ok_side):                   # валун наружу, пока опёрт на frac низа
        def f(m):
            b = m["boulders"][0]
            V = _xyz(b["mb"])
            zb = float(V[:, 2].min())
            rings = [_xyz(q["mb"], q["top"])[:, :2] for q in m["blocks"]
                     if abs(zb - float(_xyz(q["mb"], q["top"])[:, 2].max())) <= TOL]

            slide(b, outward(m, V[:, :2]), lambda: _bsupport(_xyz(b["mb"]), rings)[0], frac, True, ok_side)
        return f

    def press_to(depth, ok_side):                     # глыба к ближней соседке своего пласта, пока не войдёт на depth
        def f(m):
            k = min(k for k in {p["layer"] for p in m["blocks"]}
                    if sum(p["layer"] == k for p in m["blocks"]) >= 2)
            ps = [p for p in m["blocks"] if p["layer"] == k]
            a = ps[0]
            ca = centroid(_xyz(a["mb"], a["bot"])[:, :2])
            near = min(ps[1:], key=lambda q: np.linalg.norm(centroid(_xyz(q["mb"], q["bot"])[:, :2]) - ca))
            d = centroid(_xyz(near["mb"], near["bot"])[:, :2]) - ca
            d = d / max(np.linalg.norm(d), 1e-9)

            def meas():
                A = _xyz(a["mb"], a["bot"])[:, :2]
                best = 0.0
                for q in ps:
                    if q is a:
                        continue
                    Q = _xyz(q["mb"], q["bot"])[:, :2]
                    for X, Y in ((A, Q), (Q, A)):
                        S = np.vstack([resample(X, PEN), grid_in(X, OVERLAP_GRID)])
                        hit = inside(S, Y)
                        if hit.any():
                            best = max(best, float(edge_dist(S[hit], Y).max()))
                return best
            slide(a, d, meas, depth, False, ok_side, reach=0.6)
        return f

    def overhang(m):
        """Верхняя глыба — наружу от середины горки, пока её середина не выйдет за пласт ниже (в клетке, если можно)."""
        p = top_block(m)
        k = p["layer"]
        B = _xyz(p["mb"], p["bot"])[:, :2]
        cen = centroid(B)
        d = cen - m["c"]
        d = d / max(np.linalg.norm(d), 1e-9)
        below = m["polys"][k - 1]
        step = 0.05
        for i in range(1, 80):
            if not inside((cen + d * step * i)[None, :], below)[0]:
                break
        shift = d * step * (i + 2)
        _move(p, (float(shift[0]), float(shift[1]), 0.0))

    def tilted(m):
        """Низ одной глыбы нижнего пласта наклонён: самая глубокая вершина кольца низа на месте, остальные — на −0,3 м."""
        p = far_block(m)
        bot = list(p["bot"])
        deep = min(bot, key=lambda i: p["mb"].V[i].z)
        for i in bot:
            if i != deep:
                v = p["mb"].V[i]
                p["mb"].V[i] = Vector((v.x, v.y, -0.3))

    def hole(m):
        p = top_block(m)
        p["mb"].F.pop()
        p["mb"].S.pop()
        p["mb"].UV.pop()

    # клетка 3 м, до края 3 см (§13, EDGE_GAP): предел 1,47 м от середины
    run("край скалы в 1,465 м от середины клетки — в порядке", "cell", reach_to(1.465), False)
    run("край скалы в 1,475 м от середины клетки — мимо", "cell", reach_to(1.475))
    # верх 0,6–1,6 м (§13; 14.9)
    run("верх 1,58 м — в порядке", "height", top_to(1.58), False)
    run("верх 1,62 м — мимо", "height", top_to(1.62))
    run("верх 0,62 м — в порядке", "height", top_to(0.62), False)
    run("верх 0,58 м — мимо", "height", top_to(0.58))
    # поперечник у земли 2,4–3,0 м (§13)
    run("поперечник 2,42 м — в порядке", "span", span_to(2.42, False), False)
    run("поперечник 2,38 м — мимо", "span", span_to(2.38, False))
    run("поперечник 2,98 м — в порядке", "span", span_to(2.98, True), False)
    run("поперечник 3,02 м — мимо", "span", span_to(3.02, True))
    # низ в земле не меньше 0,5 м (14.9)
    run("низ в земле на 0,52 м — в порядке", "skirt", skirt_to(0.52), False)
    run("низ в земле на 0,48 м — мимо", "skirt", skirt_to(0.48))
    run("низ глыбы наклонён: одна вершина глубоко, остальные на −0,3 м", "skirt", tilted)
    # опора глыбы: низ на верху пласта ±1 мм, опёрто не меньше 60 %, середина над опорой
    run("верхняя глыба выше опоры на 0,8 мм — в порядке", "support", lift(top_block, 0.0008), False)
    run("верхняя глыба выше опоры на 1,2 мм — мимо", "support", lift(top_block, 0.0012))
    run("верхняя глыба опёрта на 63 % — в порядке", "support", support_to(0.63, True), False)
    run("верхняя глыба опёрта на 57 % — мимо", "support", support_to(0.57, False))
    run("верхняя глыба сдвинута за край пласта", "support", overhang)
    # глыбы одного пласта не входят друг в друга глубже 5 мм
    run("глыба вошла в соседку на 4 мм — в порядке", "overlap", press_to(0.004, True), False)
    run("глыба вошла в соседку на 6 мм — мимо", "overlap", press_to(0.006, False))
    run("дубль глыбы на том же месте", "overlap", lambda m: m["blocks"].append(copy.deepcopy(top_block(m))))
    run("у глыбы снята грань", "mesh", hole)
    if model["boulders"]:
        # валун: низ на верху пласта ±1 мм, опёрт не меньше 75 % низа; в камень не глубже 5 мм
        run("валун выше опоры на 0,8 мм — в порядке", "boulder", lift(lambda m: m["boulders"][0], 0.0008), False)
        run("валун выше опоры на 1,2 мм — мимо", "boulder", lift(lambda m: m["boulders"][0], 0.0012))
        run("валун опёрт на 78 % низа — в порядке", "boulder", bsupport_to(0.78, True), False)
        run("валун опёрт на 72 % низа — мимо", "boulder", bsupport_to(0.72, False))
        run("валун в пласте на 4 мм — в порядке", "pen", lift(lambda m: m["boulders"][0], -0.004), False)
        run("валун в пласте на 6 мм — мимо", "pen", lift(lambda m: m["boulders"][0], -0.006))
    return out


# ---------------------------------------------------------------- цвет, затенение, развёртка
def paint(model):
    """Цвет вершин (линейный): тон пласта и глыбы, верх светлее, бурые подтёки у земли, мох у земли и с севера,
    лишайник сверху; затенение; ÷ MEAN под лист фактуры. Пишет в mb.C."""
    rng = np.random.default_rng([model["seed"], 7007])
    fm, fl = _field(rng, 7, (0.35, 1.4)), _field(rng, 9, (0.12, 0.45))
    top = max(float(_xyz(p["mb"])[:, 2].max()) for p in model["blocks"])
    topc, moss, lich, soil = _lin(TOP_HEX), _lin(MOSS), _lin(LICHEN), _lin(SOIL)
    for p in model["blocks"]:
        V = _xyz(p["mb"])
        kind = np.array(p["kind"])
        base = _lin(LIME[p["tint"]]) * (1.0 + p["shade"])
        C = np.repeat(base[None, :], len(V), 0)
        up = np.choose(kind, [0.30, 0.15, 0.0, 0.0])[:, None]
        C = C + (topc - C) * up
        C = C * np.choose(kind, [1.03, 1.02, 0.97, 0.90])[:, None]
        zz = V[:, 2]
        C = C + (soil - C) * (0.55 * _ss(0.15, -0.05, zz))[:, None]
        sc = fm(V[:, 0], V[:, 1]) + 0.55 * V[:, 1] / HALF - 0.7 * zz / top + 0.25
        mo = _ss(0.35, 0.95, sc) * np.choose(kind, [1.0, 0.8, 0.35, 0.1])
        C = C + (moss - C) * (0.85 * mo)[:, None]
        li = _ss(0.55, 1.15, fl(V[:, 0], V[:, 1])) * (0.3 + 0.7 * np.clip(zz / top, 0, 1)) * (kind <= 2)
        C = C + (lich - C) * (0.45 * li)[:, None]
        p["mb"].C = [tuple(float(x) for x in c) for c in C]
    for b in model["boulders"]:
        V = _xyz(b["mb"])
        h = (V[:, 2] - V[:, 2].min()) / max(float(np.ptp(V[:, 2])), 1e-6)
        side, upc = _lin(GRANITE[0]), _lin(GRANITE[1])
        C = side[None, :] + (upc - side)[None, :] * _ss(0.35, 0.95, h)[:, None]
        C = C * (0.9 + 0.1 * _ss(0.0, 0.3, h))[:, None]
        sc = fm(V[:, 0], V[:, 1]) + 0.55 * V[:, 1] / HALF - 0.4
        C = C + (moss - C) * (0.6 * _ss(0.4, 1.0, sc) * _ss(0.6, 0.95, h))[:, None]
        C = C + (lich - C) * (0.4 * _ss(0.55, 1.15, fl(V[:, 0], V[:, 1])) * h)[:, None]
        b["mb"].C = [tuple(float(x) for x in c) for c in C]
    groups = [p["mb"] for p in model["blocks"]] + [b["mb"] for b in model["boulders"]]
    ao = g.bake_ao(groups, samples=32, max_dist=0.7, ground=True)
    for mb, a in zip(groups, ao):
        g.apply_ao(mb, a, floor=0.45, grad=0.06, zref=max(top, 0.5))
        mb.C = [tuple(x / MEAN for x in c) for c in mb.C]


def box_uv(mb, off):
    """Развёртка кубом: грань — на плоскость, к которой ближе её нормаль; лист на TILE_M метров, сдвиг off."""
    for fi, f in enumerate(mb.F):
        P = [mb.V[i] for i in f]
        n = Vector()
        for i in range(len(P)):
            p, q = P[i], P[(i + 1) % len(P)]
            n.x += (p.y - q.y) * (p.z + q.z)
            n.y += (p.z - q.z) * (p.x + q.x)
            n.z += (p.x - q.x) * (p.y + q.y)
        ax = max(range(3), key=lambda a: abs(n[a]))
        if ax == 2:
            uv = [((p.x + off[0]) / TILE_M, (p.y + off[1]) / TILE_M) for p in P]
        elif ax == 0:
            uv = [((p.y + off[0]) / TILE_M, (p.z + off[1]) / TILE_M) for p in P]
        else:
            uv = [((p.x + off[0]) / TILE_M, (p.z + off[1]) / TILE_M) for p in P]
        mb.UV[fi] = tuple(uv)


def merged(model):
    """Одна сетка скалы (глыбы и валуны) с развёрткой; сдвиг листа — по зерну."""
    rng = np.random.default_rng([model["seed"], 8008])
    mb = g.merge_mb([p["mb"] for p in model["blocks"]] + [b["mb"] for b in model["boulders"]])
    box_uv(mb, rng.uniform(0.0, TILE_M, 2))
    return mb


def outline_godot(model, n=40):
    """Контур у земли (нижний пласт), прорежен до n точек, в осях Godot (x, z = −y Blender), м."""
    P = model["polys"][0]
    idx = np.linspace(0, len(P), n, endpoint=False).astype(int)
    return [[round(float(P[i, 0]), 3), round(float(-P[i, 1]), 3)] for i in idx]


# ---------------------------------------------------------------- лист фактуры камня
def stone_sheet(col_path, nrm_path, N=SHEET_N, seed=SHEET_SEED, quality=92):
    """Лист камня N×N на TILE_M м (бесшовный): мелкое зерно, раковины, пятнышки лишайника; множитель цвета со средним
    MEAN по каждому каналу (линейно), нормали — средний наклон 0,24 рад. JPEG 4:4:4 (woodtex.write_jpg). Возвращает числа."""
    rng = np.random.default_rng(seed)
    fine = wt._noise(rng, N, N, N / 5.0, N / 5.0)
    mid = wt._noise(rng, N, N, N / 28.0, N / 28.0)
    low = wt._noise(rng, N, N, 6.0, 6.0)
    pits = _ss(2.4, 3.2, wt._noise(rng, N, N, N / 7.0, N / 7.0))
    lich = _ss(1.7, 2.4, wt._noise(rng, N, N, N / 40.0, N / 40.0))
    tone = 0.55 * fine + 0.45 * mid + 0.35 * low
    tint = np.array([0.98, 1.02, 0.95])
    mult = MEAN * (1.0 + 0.07 * tone[..., None] - 0.22 * pits[..., None] + 0.12 * lich[..., None] * tint[None, None, :])
    for _ in range(3):
        mult = np.clip(mult * (MEAN / mult.reshape(-1, 3).mean(0)), 0.0, 1.0)
    hgt = 0.5 * fine + 0.3 * mid - 1.3 * pits + 0.5 * lich
    nrm = wt._normals(hgt, np.zeros_like(hgt), None, 1.0, 0.24, True)
    os.makedirs(os.path.dirname(col_path), exist_ok=True)
    nb = dict(col=wt.write_jpg(col_path, wt.l2s(mult), quality), nrm=wt.write_jpg(nrm_path, nrm * 0.5 + 0.5, quality))
    return dict(N=N, tile_m=TILE_M, px_per_m=round(N / TILE_M, 1), seed=seed, bytes=nb,
                mean=[round(float(x), 4) for x in mult.reshape(-1, 3).mean(0)],
                contrast=round(float(mult.mean(-1).std() / MEAN), 4),
                slope_deg=round(math.degrees(float(np.arccos(np.clip(nrm[..., 2], -1, 1)).mean())), 2),
                vram_kib=wt.vram_kib(N))
