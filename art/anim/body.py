"""Тело человека «Вотчины» кодом: летняя одежда, гладкие формы, веса костей по формуле.

Всё строится в системе glTF (Y вверх, лицом к +Z, левая сторона +X) в исходной Т-позе скелета skel.py.
Части замкнутые, нормали наружу. Суставы рук и ног — шары вокруг центра сустава (как у куклы): кость
поворачивает часть целиком, сгиб на любой угол не мнёт и не рвёт сетку. Мягко гнутся только подол рубахи
(вслед за бёдрами), туловище по позвоночнику, шея и обувь на сгибе пальцев.

Одежда — лето, мужчина (справка §3; разведка 4 — 02): рубаха до колен с поясом, порты, онучи, мягкие кожаные
туфли без каблука; волосы и борода — отдельные сетки на кости Head.
"""
import math

from mathutils import Matrix, Vector

import skel as S

TAU = 2.0 * math.pi

# Цвета sRGB. Холст, тени, акцент — из визуального стиля §4; кожа, волосы, обувь — открыто, согласует техарт.
COL = {
    "shirt": "#E8DFCB",     # холст рубахи
    "trim": "#A8493A",      # вышивка ворота и подола (приглушённый красный)
    "belt": "#B23A2E",      # пояс — красный акцент
    "pants": "#857561",     # порты: некрашеная шерсть
    "wrap": "#C4B89F",      # онучи: тень холста, чуть темнее рубахи
    "strap": "#6E5A45",     # оборы на онучах
    "shoe": "#5A4030",      # мягкая кожа
    "skin": "#E2B496",
    "nose": "#D9A386",
    "eye": "#2B1E14",
    "hair": "#9C7650",      # русые
    "beard": "#8C6845",
}


def lin(hexstr):
    h = hexstr.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)


def smooth(e0, e1, x):
    t = min(1.0, max(0.0, (x - e0) / (e1 - e0)))
    return t * t * (3 - 2 * t)


class MeshW:
    """Сетка с весами костей и цветом вершин (линейный)."""

    def __init__(self, name):
        self.name = name
        self.V, self.C, self.W, self.F = [], [], [], []

    def v(self, p, col, w):
        tot = sum(w.values())
        top = sorted(((b, x / tot) for b, x in w.items() if x > 1e-4), key=lambda t: (-t[1], t[0]))[:4]
        s = sum(x for _, x in top)
        self.V.append(Vector(p))
        self.C.append(lin(col) if isinstance(col, str) else col)
        self.W.append([(b, x / s) for b, x in top])
        return len(self.V) - 1

    def f(self, *idx):
        self.F.append(tuple(idx))

    def tris(self):
        return sum(len(f) - 2 for f in self.F)

    def extend(self, other):
        o = len(self.V)
        self.V += other.V
        self.C += other.C
        self.W += other.W
        self.F += [tuple(i + o for i in f) for f in other.F]


def loft(mb, rings, start_pole=None, end_pole=None):
    """rings — списки индексов одной длины, каждое кольцо против часовой вокруг направления хода колец.
    Полюса — индексы вершин до первого и после последнего кольца."""
    n = len(rings[0])
    for a, b in zip(rings[:-1], rings[1:]):
        for j in range(n):
            k = (j + 1) % n
            mb.f(a[j], a[k], b[k], b[j])
    if start_pole is not None:
        r = rings[0]
        for j in range(n):
            mb.f(start_pole, r[(j + 1) % n], r[j])
    if end_pole is not None:
        r = rings[-1]
        for j in range(n):
            mb.f(r[j], r[(j + 1) % n], end_pole)


def perp_frame(d):
    d = Vector(d).normalized()
    a = Vector((0, 1, 0)) if abs(d.y) < 0.9 else Vector((1, 0, 0))
    u = (a - d * a.dot(d)).normalized()
    w = d.cross(u)
    return d, u, w


def capsule(mb, p0, p1, radii, n, col, wfun, cap0=4, cap1=4, offs=None):
    """Труба от p0 к p1 с полусферами на концах. radii — [(доля 0..1, радиус)], offs(t) — сдвиг центра кольца.
    col — цвет или функция (t, угол) -> цвет; wfun(p, t) -> веса."""
    p0, p1 = Vector(p0), Vector(p1)
    L = (p1 - p0).length
    d, u, w = perp_frame(p1 - p0)

    def rad(t):
        for (t0, r0), (t1, r1) in zip(radii[:-1], radii[1:]):
            if t <= t1:
                return r0 + (r1 - r0) * smooth(t0, t1, t) if t1 > t0 else r1
        return radii[-1][1]

    def colat(t, a):
        return col(t, a) if callable(col) else col

    rings = []

    def ring(c, r, t):
        ids = []
        for j in range(n):
            a = TAU * j / n
            p = c + (u * math.cos(a) + w * math.sin(a)) * r
            ids.append(mb.v(p, colat(t, a), wfun(p, t)))
        return ids

    r0, r1 = radii[0][1], radii[-1][1]
    for k in range(1, cap0):
        g = (math.pi / 2) * k / cap0
        c = p0 - d * (r0 * math.cos(g))
        rings.append(ring(c + (offs(0.0) if offs else Vector()), r0 * math.sin(g), 0.0))
    ts = [t for t, _ in radii]
    for t0, t1 in zip(list(ts[:-1]), list(ts[1:])):
        if t1 - t0 > 0.35:
            ts.append((t0 + t1) / 2)
    ts = sorted(set(ts))
    for t in ts:
        c = p0 + d * (L * t) + (offs(t) if offs else Vector())
        rings.append(ring(c, rad(t), t))
    for k in range(cap1 - 1, 0, -1):
        g = (math.pi / 2) * k / cap1
        c = p1 + d * (r1 * math.cos(g)) + (offs(1.0) if offs else Vector())
        rings.append(ring(c, r1 * math.sin(g), 1.0))
    sp = p0 - d * r0 + (offs(0.0) if offs else Vector())
    ep = p1 + d * r1 + (offs(1.0) if offs else Vector())
    s = mb.v(sp, colat(0.0, 0.0), wfun(sp, 0.0))
    e = mb.v(ep, colat(1.0, 0.0), wfun(ep, 1.0))
    loft(mb, rings, s, e)


def ellipsoid(mb, c, r, n_u, n_v, col, w, warp=None):
    """Эллипсоид вдоль +Y (полюса низ и верх). warp(p, s, a) -> новая точка (s — доля от низа 0..1)."""
    c = Vector(c)
    rings = []
    for k in range(1, n_v):
        th = math.pi * k / n_v                     # от низа
        y = -math.cos(th)
        rr = math.sin(th)
        ids = []
        for j in range(n_u):
            a = TAU * j / n_u
            p = c + Vector((math.sin(a) * rr * r[0], y * r[1], math.cos(a) * rr * r[2]))
            if warp:
                p = warp(p, k / n_v, a)
            ids.append(mb.v(p, col(p) if callable(col) else col, w))
        rings.append(ids)
    pb = c + Vector((0, -r[1], 0))
    pt = c + Vector((0, r[1], 0))
    if warp:
        pb, pt = warp(pb, 0.0, 0.0), warp(pt, 1.0, 0.0)
    b = mb.v(pb, col(pb) if callable(col) else col, w)
    t = mb.v(pt, col(pt) if callable(col) else col, w)
    loft(mb, rings, b, t)


def superellipse(a, A, B, p):
    s, c = math.sin(a), math.cos(a)
    return (math.copysign(abs(s) ** (2.0 / p), s) * A, math.copysign(abs(c) ** (2.0 / p), c) * B)


# ---------------------------------------------------------------- части тела
# Рубаха: (y, полуширина, полуглубина, сдвиг центра по z, степень сечения) — для роста 1,70 м
TORSO = [(0.560, 0.214, 0.174, 0.008, 2.0), (0.582, 0.213, 0.172, 0.007, 2.0), (0.585, 0.212, 0.172, 0.007, 2.0),
         (0.640, 0.204, 0.163, 0.005, 2.0), (0.740, 0.194, 0.150, 0.000, 2.1), (0.840, 0.187, 0.143, -0.005, 2.2),
         (0.915, 0.176, 0.133, -0.002, 2.3), (0.942, 0.161, 0.121, 0.000, 2.4), (0.975, 0.163, 0.122, 0.002, 2.4),
         (1.010, 0.171, 0.128, 0.006, 2.4), (1.080, 0.170, 0.127, 0.006, 2.4), (1.160, 0.172, 0.128, 0.004, 2.5),
         (1.240, 0.177, 0.128, 0.002, 2.6), (1.295, 0.178, 0.123, -0.004, 2.7), (1.333, 0.176, 0.116, -0.009, 2.8),
         (1.362, 0.166, 0.105, -0.013, 2.7), (1.385, 0.138, 0.089, -0.016, 2.4), (1.398, 0.104, 0.077, -0.017, 2.2),
         (1.404, 0.082, 0.070, -0.017, 2.1), (1.406, 0.080, 0.069, -0.017, 2.1), (1.428, 0.060, 0.058, -0.016, 2.0)]
TRIM_HEM = 0.583      # ниже — вышивка подола
TRIM_NECK = 1.405     # выше — вышивка ворота


def torso_section(y):
    """Сечение рубахи на высоте y (рост 1,70): (полуширина, полуглубина, сдвиг z, степень)."""
    T = TORSO
    if y <= T[0][0]:
        return T[0][1:]
    for r0, r1 in zip(T[:-1], T[1:]):
        if r0[0] <= y <= r1[0]:
            t = (y - r0[0]) / (r1[0] - r0[0])
            return tuple(a + (b - a) * t for a, b in zip(r0[1:], r1[1:]))
    return T[-1][1:]


def torso_weights(p, J, k):
    hips_y, spine_y, chest_y, up_y = (J[b].y for b in ("Hips", "Spine", "Chest", "UpperChest"))
    y = p.y
    w = {}
    if y < hips_y + 0.03 * k:
        # подол идёт за бёдрами: тем сильнее, чем ниже; левая и правая половины — за своей ногой
        t = smooth(hips_y + 0.03 * k, 0.56 * k, y)
        front = (smooth(0.02 * k, 0.12 * k, p.z) * smooth(hips_y + 0.03 * k, hips_y - 0.06 * k, y)
                 * smooth(0.02 * k, 0.07 * k, abs(p.x)))     # середина полы между ног висит с тазом
        leg = 0.90 * t + 0.55 * (1 - t) * front       # передняя пола ложится на бедро и в глубоком приседе
        side = smooth(-0.5, 0.5, p.x / (0.19 * k))
        w = {"LeftUpperLeg": leg * side, "RightUpperLeg": leg * (1 - side), "Hips": 1.0 - leg}
        return w
    stops = [(hips_y + 0.03 * k, "Hips"), (spine_y + 0.06 * k, "Spine"), (chest_y + 0.06 * k, "Chest"),
             (up_y + 0.05 * k, "UpperChest")]
    if y >= stops[-1][0]:
        w["UpperChest"] = 1.0
    else:
        for (y0, b0), (y1, b1) in zip(stops[:-1], stops[1:]):
            if y0 <= y < y1:
                t = smooth(y0, y1, y)
                w[b0] = 1 - t
                w[b1] = t
    if y > 1.25 * k and abs(p.x) > 0.11 * k:        # верх плеча идёт за ключицей
        s = smooth(0.11 * k, 0.16 * k, abs(p.x)) * smooth(1.25 * k, 1.34 * k, y) * 0.45
        b = "LeftShoulder" if p.x > 0 else "RightShoulder"
        w = {kk: vv * (1 - s) for kk, vv in w.items()}
        w[b] = w.get(b, 0) + s
    if y > 1.395 * k:                                 # ворот чуть следует за шеей
        s = smooth(1.395 * k, 1.428 * k, y) * 0.35
        w = {kk: vv * (1 - s) for kk, vv in w.items()}
        w["Neck"] = w.get("Neck", 0) + s
    return w


def torso(mb, J, k):
    """Рубаха до колен одним лофтом по меридиану: купол под подолом -> кромка -> вверх -> ворот внутрь к шее."""
    n = 20

    def ring(y, A, B, zc, p, col=None):
        ids = []
        for j in range(n):
            x, z = superellipse(TAU * j / n, A, B, p)
            q = Vector((x * k, y * k, (z + zc) * k))
            c = col or (COL["trim"] if (q.y < TRIM_HEM * k or q.y > TRIM_NECK * k) else COL["shirt"])
            ids.append(mb.v(q, c, torso_weights(q, J, k)))
        return ids

    y0, A0, B0, zc0, p0 = TORSO[0]
    rings = [ring(y0 + dy, A0 + dr, B0 + dr, zc0, p0, COL["shirt"])
             for dy, dr in ((0.10, -0.045), (0.035, -0.026), (0.008, -0.010))]
    rings += [ring(*row) for row in TORSO]
    y1, A1, B1, zc1, p1 = TORSO[-1]
    rings.append(ring(y1 - 0.010, A1 - 0.012, B1 - 0.012, zc1, p1, COL["trim"]))
    apex = mb.v(Vector((0, 0.80 * k, 0)), COL["shirt"], {"Hips": 1.0})
    top = mb.v(Vector((0, 1.35 * k, -0.02 * k)), COL["shirt"], {"UpperChest": 1.0})
    loft(mb, rings, apex, top)


def belt(mb, J, k):
    """Пояс: замкнутая лента по сечению рубахи в перехвате."""
    n = 20
    prof = [(0.926, -0.004), (0.929, 0.007), (0.961, 0.007), (0.964, -0.004)]
    rings = []
    for y, d in prof:
        A, B, zc, p = torso_section(y)
        ids = []
        for j in range(n):
            x, z = superellipse(TAU * j / n, A + d, B + d, p)
            q = Vector((x * k, y * k, (z + zc) * k))
            ids.append(mb.v(q, COL["belt"], torso_weights(q, J, k)))
        rings.append(ids)
    for a, b in zip(rings, rings[1:] + rings[:1]):
        for j in range(n):
            jj = (j + 1) % n
            mb.f(a[j], a[jj], b[jj], b[j])


def head_center(k):
    return Vector((0.0, 1.592 * k, 0.008 * k)), Vector((0.083 * k, 0.108 * k, 0.096 * k))


def head(mb, J, k):
    def wneck(p, t):
        s = smooth(1.46 * k, 1.50 * k, p.y)
        return {"Neck": 1 - s, "Head": s}
    capsule(mb, (0, 1.385 * k, -0.022 * k), (0, 1.53 * k, -0.010 * k), [(0, 0.050 * k), (1, 0.046 * k)], 10,
            COL["skin"], wneck, cap0=2, cap1=2)
    c, r = head_center(k)
    ellipsoid(mb, c, r, 16, 12, COL["skin"], {"Head": 1.0})
    for sx in (1, -1):
        ellipsoid(mb, (sx * 0.031 * k, 1.603 * k, 0.0945 * k), (0.0095 * k, 0.0115 * k, 0.006 * k), 6, 4,
                  COL["eye"], {"Head": 1.0})
    ellipsoid(mb, (0, 1.577 * k, 0.1005 * k), (0.0115 * k, 0.017 * k, 0.012 * k), 6, 5, COL["nose"], {"Head": 1.0})


def hair_cap(mb, J, k):
    """Волосы шапочкой: край по кругу — лоб, над ушами, затылок; кромка закруглена внутрь головы."""
    c, rh = head_center(k)
    rc = Vector((rh.x + 0.009 * k, rh.y + 0.008 * k, rh.z + 0.009 * k))
    n, nc = 16, 6

    def yb(al):      # высота края над центром головы: лоб 4,5 см, над ушами −0,5, затылок −6,5
        return (-0.0075 + 0.055 * math.cos(al) - 0.0025 * math.cos(2 * al)) * k

    def pt(R, th, al):
        return c + Vector((R.x * math.sin(th) * math.sin(al), R.y * math.cos(th), R.z * math.sin(th) * math.cos(al)))

    def ring(fn):
        ids = []
        for j in range(n):
            al = TAU * j / n
            th_b = math.acos(max(-1.0, min(1.0, yb(al) / rc.y)))
            ids.append(mb.v(fn(th_b, al), COL["hair"], {"Head": 1.0}))
        return ids

    mid = Vector(((rh.x + rc.x) / 2, (rh.y + rc.y) / 2, (rh.z + rc.z) / 2))
    rings = [ring(lambda tb, al: pt(rh * 0.90, tb, al)),
             ring(lambda tb, al: pt(rh * 0.985, tb + 0.07, al)),
             ring(lambda tb, al: pt(mid, tb + 0.055, al)),
             ring(lambda tb, al: pt(rc, tb, al))]
    for q in range(nc - 1, 0, -1):
        rings.append(ring(lambda tb, al, q=q: pt(rc, tb * q / nc, al)))
    pole_in = mb.v(c, COL["hair"], {"Head": 1.0})
    pole_top = mb.v(c + Vector((0, rc.y, 0)), COL["hair"], {"Head": 1.0})
    loft(mb, rings, pole_in, pole_top)


def beard(mb, J, k):
    c = Vector((0.0, 1.513 * k, 0.060 * k))
    r = (0.072 * k, 0.064 * k, 0.056 * k)

    def warp(p, s, a):       # низ бороды уже и чуть вперёд
        d = max(0.0, (c.y - p.y) / r[1])
        return Vector((p.x * (1 - 0.30 * d), p.y, p.z + 0.012 * k * d))

    ellipsoid(mb, c, r, 12, 8, COL["beard"], {"Head": 1.0}, warp)

    def droop(p, s, a):      # усы: концы чуть вниз
        return Vector((p.x, p.y - 0.010 * k * (p.x / (0.030 * k)) ** 2, p.z))

    ellipsoid(mb, (0, 1.553 * k, 0.097 * k), (0.030 * k, 0.0085 * k, 0.011 * k), 10, 5, COL["beard"], {"Head": 1.0},
              droop)


def arm_left(mb, J, k):
    S_, E, Wr = J["LeftUpperArm"], J["LeftLowerArm"], J["LeftHand"]
    X = (E - S_).normalized()
    capsule(mb, S_, E, [(0, 0.053 * k), (0.25, 0.054 * k), (0.7, 0.051 * k), (1.0, 0.049 * k)], 10, COL["shirt"],
            lambda p, t: {"LeftUpperArm": 1.0}, cap0=3, cap1=3)
    cuff = Wr - X * (0.004 * k)
    capsule(mb, E, cuff, [(0, 0.046 * k), (0.5, 0.044 * k), (0.85, 0.042 * k), (1.0, 0.045 * k)], 10,
            lambda t, a: COL["trim"] if t > 0.93 else COL["shirt"], lambda p, t: {"LeftLowerArm": 1.0}, cap0=2, cap1=2)
    # кисть-варежка: длина вдоль руки, большой палец вперёд (+Z), ладонь вниз (−Y) в Т-позе
    wh = lambda p, t: {"LeftHand": 1.0}   # noqa: E731
    capsule(mb, Wr - X * (0.035 * k), Wr + X * (0.018 * k), [(0, 0.027 * k), (1, 0.027 * k)], 8, COL["skin"], wh,
            cap0=2, cap1=2)
    hc = Wr + X * (0.080 * k)
    ry = 0.082 * k

    def cup(p, s, a):            # пальцы чуть подогнуты к ладони
        along = (p - hc).dot(X)
        bend = max(0.0, along) / ry
        return p + Vector((0, -0.020 * k * bend * bend, 0)) - X * (0.006 * k * bend * bend)

    ellipsoid_axes(mb, hc, (Vector((0, 0, -1)), X, Vector((0, -1, 0))), (0.044 * k, ry, 0.023 * k), 10, 7,
                   COL["skin"], {"LeftHand": 1.0}, cup)
    capsule(mb, Wr + Vector((0.030 * k, -0.004 * k, 0.026 * k)), Wr + Vector((0.068 * k, -0.018 * k, 0.046 * k)),
            [(0, 0.0125 * k), (1, 0.0115 * k)], 6, COL["skin"], wh, cap0=2, cap1=2)


def ellipsoid_axes(mb, c, axes, r, n_u, n_v, col, w, warp=None):
    """Эллипсоид с полюсами вдоль axes[1]; axes — (X, Y, Z) правой тройкой; r — полуоси по ним."""
    ax, ay, az = axes

    def to_world(p, s, a):
        q = Vector(c) + ax * ((p.x - c[0]) / 1.0) + ay * (p.y - c[1]) + az * (p.z - c[2])
        return warp(q, s, a) if warp else q

    ellipsoid(mb, c, (r[0], r[1], r[2]), n_u, n_v, col, w, to_world)


def leg_left(mb, J, k, thigh=1.0):
    Hp, Kn, An = J["LeftUpperLeg"], J["LeftLowerLeg"], J["LeftFoot"]
    # под подолом бедро тоньше: его не видно, а толстое протыкает рубаху, когда нога выносится вперёд
    capsule(mb, Hp, Kn, [(0, 0.046 * k * thigh), (0.45, 0.050 * k * thigh), (0.72, 0.058 * k), (0.88, 0.058 * k),
                         (1.0, 0.055 * k)],
            10, COL["pants"], lambda p, t: {"LeftUpperLeg": 1.0}, cap0=2, cap1=3)

    def calf(t):
        return Vector((0, 0, -0.009 * k * math.sin(math.pi * min(1.0, t / 0.55)) if t < 0.55 else 0.0))

    capsule(mb, Kn, An + Vector((0, 0.012 * k, 0)),
            [(0, 0.052 * k), (0.2, 0.057 * k), (0.38, 0.053 * k), (0.62, 0.044 * k), (0.86, 0.036 * k),
             (1.0, 0.034 * k)], 10, COL["wrap"], lambda p, t: {"LeftLowerLeg": 1.0}, cap0=2, cap1=2, offs=calf)
    shoe_left(mb, J, k)


# Туфля (рост 1,70): (z от голеностопа, полуширина, верх, низ). Пятка и носок — дуги R 3 и 1,5 см, как в модели шага.
SHOE = [(-0.052, 0.026, 0.080, 0.0169), (-0.045, 0.034, 0.090, 0.0076), (-0.035, 0.039, 0.096, 0.0017),
        (-0.020, 0.042, 0.100, 0.0), (0.000, 0.043, 0.102, 0.0), (0.030, 0.045, 0.090, 0.0), (0.060, 0.048, 0.074, 0.0),
        (0.095, 0.051, 0.058, 0.0), (0.125, 0.052, 0.048, 0.0), (0.150, 0.050, 0.043, 0.0), (0.175, 0.046, 0.038, 0.0),
        (0.195, 0.039, 0.033, 0.0), (0.207, 0.030, 0.028, 0.0017), (0.213, 0.020, 0.024, 0.0075)]
SOLE_Y = 0.003        # вершины подошвы в исходной позе ниже этой высоты (м, рост 1,70) — по ним меряем касание


def shoe_left(mb, J, k):
    An = J["LeftFoot"]
    n = 10
    ground = An.y - 0.075 * k          # подошва на земле

    def wfoot(z):
        t = smooth(0.105, 0.165, z)
        return {"LeftFoot": 1 - t, "LeftToes": t}

    rings = []
    for z, w, top, bot in SHOE:
        cx = -0.006 * smooth(0.05, 0.20, z)        # носок чуть к середине (к большому пальцу)
        mid, hh = (top + bot) / 2, (top - bot) / 2
        ids = []
        for j in range(n):
            a = TAU * j / n
            ca, sa = math.cos(a), math.sin(a)
            x = cx + w * math.copysign(abs(ca) ** (2 / 2.6), ca)
            ex = 2 / 2.2 if sa > 0 else 2 / 6.0
            y = mid + hh * math.copysign(abs(sa) ** ex, sa)
            q = Vector((An.x + x * k, ground + y * k, An.z + z * k))
            ids.append(mb.v(q, COL["shoe"], wfoot(z)))
        rings.append(ids)
    sp = mb.v(Vector((An.x, ground + 0.050 * k, An.z - 0.0565 * k)), COL["shoe"], wfoot(-0.06))
    ep = mb.v(Vector((An.x - 0.006 * k, ground + 0.016 * k, An.z + 0.2165 * k)), COL["shoe"], wfoot(0.22))
    loft(mb, rings, sp, ep)


def mirrored(src, name=None):
    out = MeshW(name or src.name)
    out.V = [Vector((-p.x, p.y, p.z)) for p in src.V]
    out.C = list(src.C)
    out.W = [[(S.mirror_name(b), x) for b, x in w] for w in src.W]
    out.F = [tuple(reversed(f)) for f in src.F]
    return out


def build(height=S.REF_H, thigh=1.0):
    """thigh — толщина бедра под подолом (1 — как надо; подсадка проверки берёт толще)."""
    k = height / S.REF_H
    J = S.joints(height)
    body = MeshW("chr_body")
    torso(body, J, k)
    belt(body, J, k)
    head(body, J, k)
    left = MeshW("left")
    arm_left(left, J, k)
    leg_left(left, J, k, thigh)
    body.extend(left)
    body.extend(mirrored(left))
    hair = MeshW("chr_hair")
    hair_cap(hair, J, k)
    bd = MeshW("chr_beard")
    beard(bd, J, k)
    return {"chr_body": body, "chr_hair": hair, "chr_beard": bd}


# ---------------------------------------------------------------- проверки сетки
def edge_errors(mb):
    """Рёбер не по правилу «ровно две грани, обход навстречу»: 0 — все части замкнуты и согласованы."""
    from collections import Counter
    de = Counter()
    for f in mb.F:
        for i in range(len(f)):
            de[(f[i], f[(i + 1) % len(f)])] += 1
    bad = 0
    for (a, b), c in de.items():
        if c != 1 or de.get((b, a), 0) != 1:
            bad += 1
    return bad


def component_volumes(mb):
    """Объём каждой связной части (м³): все должны быть > 0 — нормали наружу."""
    par = list(range(len(mb.V)))

    def find(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i

    for f in mb.F:
        for i in f[1:]:
            a, b = find(f[0]), find(i)
            if a != b:
                par[a] = b
    vol = {}
    for f in mb.F:
        p0 = mb.V[f[0]]
        for i in range(1, len(f) - 1):
            v = p0.dot(mb.V[f[i]].cross(mb.V[f[i + 1]])) / 6.0
            r = find(f[0])
            vol[r] = vol.get(r, 0.0) + v
    return sorted(vol.values())


def make_object(mb, arm_ob, mat):
    """Сетка в Blender (перевод осей glTF -> Blender), группы вершин по костям, модификатор арматуры."""
    import bpy
    me = bpy.data.meshes.new(mb.name)
    me.from_pydata([tuple(S.to_b(p)) for p in mb.V], [], [tuple(f) for f in mb.F])
    me.polygons.foreach_set("use_smooth", [True] * len(mb.F))
    attr = me.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="POINT")
    flat = []
    for c in mb.C:
        flat += [c[0], c[1], c[2], 1.0]
    attr.data.foreach_set("color", flat)
    me.color_attributes.active_color = attr
    me.update()
    me.materials.append(mat)
    ob = bpy.data.objects.new(mb.name, me)
    bpy.context.scene.collection.objects.link(ob)
    ob.parent = arm_ob
    groups = {}
    for b in S.NAMES:          # постоянный порядок групп — постоянный файл
        if any(bb == b for w in mb.W for bb, _ in w):
            groups[b] = ob.vertex_groups.new(name=b)
    for i, w in enumerate(mb.W):
        for b, x in w:
            groups[b].add([i], x, "REPLACE")
    md = ob.modifiers.new("arm", "ARMATURE")
    md.object = arm_ob
    return ob


# ---------------------------------------------------------------- ноша (реквизит на кости)
PROP_COL = {"bark": "#6E4E33", "end": "#D9B07C", "sack": "#C2B08E", "sack_dark": "#A8956F", "seam": "#A89470"}


class Prop:
    """Ноша: сетка в своих осях (glTF: Y вверх, начало — середина низа, как она лежит на земле; ответ клиента 29.11),
    вся на кости Prop с весом 1. Хваты — в осях ноши: (точка, нормаль ладони, пальцы). Масса и центр масс — для
    проверки равновесия. carry — как ноша сидит на теле в ходьбе: (кость, Matrix 4×4 ноши в осях кости в позе)."""

    def __init__(self, name, mb, grips, mass, com, size, carry=None, symmetric_yaw=False):
        self.name, self.mb, self.grips, self.mass, self.com, self.size = name, mb, grips, mass, com, size
        self.carry = carry
        self.symmetric_yaw = symmetric_yaw


W_PROP = {"Prop": 1.0}


def prop_log(length=2.0, radius=0.072):
    """Короткое бревно (2 м, около 26 кг): ось вдоль Z, лежит на земле; начало — середина бревна снизу.
    В ходьбе — на правом плече, передний конец на 8° выше (как было на кости RightShoulder)."""
    mb = MeshW("prop_log")
    r = radius
    n = 12
    d, u, w = Vector((0, 0, 1)), Vector((0, 1, 0)), Vector((-1, 0, 0))     # кольца против часовой вокруг +Z
    c0 = Vector((0, r, 0))
    p0, p1 = c0 - d * (length / 2), c0 + d * (length / 2)
    rings = []
    for cc, rr, col in ((p0 + d * 0.004, r * 0.86, PROP_COL["end"]), (p0 + d * 0.012, r, PROP_COL["bark"]),
                        (c0 - d * 0.36, r * 1.02, PROP_COL["bark"]), (c0 + d * 0.29, r * 0.99, PROP_COL["bark"]),
                        (p1 - d * 0.012, r * 0.97, PROP_COL["bark"]), (p1 - d * 0.004, r * 0.83, PROP_COL["end"])):
        ids = [mb.v(cc + (u * math.cos(TAU * j / n) + w * math.sin(TAU * j / n)) * rr, col, W_PROP) for j in range(n)]
        rings.append(ids)
    loft(mb, rings, mb.v(p0, PROP_COL["end"], W_PROP), mb.v(p1, PROP_COL["end"], W_PROP))
    # прежняя посадка на плечо (исходная поза, рост 1,70): ось бревна через c, вперёд и на 8° вверх
    a = math.radians(8.0)
    dw = Vector((0.0, math.sin(a), math.cos(a)))
    up = Vector((0.0, math.cos(a), -math.sin(a)))
    c = Vector((-0.168, 1.478, -0.02))
    M = Matrix((up.cross(dw), up, dw)).transposed().to_4x4()                # оси ноши -> мир
    M.translation = c + dw * (0.03 * length) - up * r                       # середина бревна снизу
    carry = ("RightShoulder", S.rest_world()["RightShoulder"].inverted() @ M)
    g_pt = Vector((-0.60 * r, r - 0.80 * r, 0.30))                         # снизу справа, на 36 см впереди плеча
    palm = Vector((0.60, 0.80, 0.0)).normalized()                            # ладонь вверх и к оси бревна
    grips = {"RightHand": (g_pt, palm, Vector((0.0, 0.0, 1.0)))}
    vol = math.pi * r * r * length
    return Prop("log", mb, grips, mass=round(vol * 800.0, 1), com=Vector((0, r, 0)), size=(2 * r, 2 * r, length),
                carry=carry, symmetric_yaw=True)


# мешок: сечения снизу вверх — (высота, полуширина X, полутолщина Z, сдвиг центра по Z, показатель суперэллипса)
SACK = [(0.000, 0.150, 0.088, 0.000, 2.2), (0.012, 0.196, 0.118, 0.000, 2.4), (0.045, 0.226, 0.134, 0.000, 2.6),
        (0.140, 0.240, 0.142, 0.000, 2.7), (0.360, 0.244, 0.143, 0.000, 2.7), (0.600, 0.238, 0.138, 0.004, 2.6),
        (0.720, 0.228, 0.124, 0.014, 2.5), (0.790, 0.216, 0.090, 0.040, 2.3), (0.835, 0.207, 0.056, 0.068, 2.2),
        (0.862, 0.200, 0.032, 0.088, 2.1), (0.878, 0.192, 0.016, 0.100, 2.0)]
SACK_TOP = (0.886, 0.106)        # шов наверху: высота, сдвиг по Z
SACK_EARS = ((0.188, 0.868, 0.098), (0.226, 0.902, 0.122))     # ушко: от угла шва — наружу, вверх, к +Z


def sack_section(y):
    for a, b in zip(SACK[:-1], SACK[1:]):
        if y <= b[0]:
            t = (y - a[0]) / (b[0] - a[0])
            return tuple(a[i] + (b[i] - a[i]) * t for i in range(1, 5))
    return SACK[-1][1:]


def prop_sack():
    """Мешок зерна или муки: 4 меры = 4 пуда, около 64 кг (механика ядра §1 и 13.6). Стоит на дне; верх зашит, край
    шва завален к стороне +Z, по углам шва — ушки, за них берут через плечи. Объём ~0,085 м³ при насыпной плотности
    зерна ~750 кг/м³. Носят на спине: сторона +Z прижата к спине, ушки у плеч, корпус вперёд."""
    mb = MeshW("prop_sack")
    n = 20
    rings = []
    for (y, A, B, zc, pw) in SACK:
        ids = []
        for j in range(n):
            t = TAU * j / n                         # против часовой, если смотреть сверху вниз по ходу +Y: x=cos, z=-sin
            cx, sz = math.cos(t), -math.sin(t)
            x = A * math.copysign(abs(cx) ** (2.0 / pw), cx)
            z = zc + B * math.copysign(abs(sz) ** (2.0 / pw), sz)
            col = PROP_COL["sack_dark"] if y < 0.05 else (PROP_COL["seam"] if y > 0.85 else PROP_COL["sack"])
            ids.append(mb.v((x, y, z), col, W_PROP))
        rings.append(ids)
    bottom = mb.v((0, 0, 0), PROP_COL["sack_dark"], W_PROP)
    top = mb.v((0, SACK_TOP[0], SACK_TOP[1]), PROP_COL["seam"], W_PROP)
    loft(mb, rings, bottom, top)
    grips = {}
    for sx, hand in ((1, "LeftHand"), (-1, "RightHand")):
        (x0, y0, z0), (x1, y1, z1) = SACK_EARS
        capsule(mb, (sx * x0, y0, z0), (sx * x1, y1, z1), [(0, 0.024), (1, 0.015)], 8, PROP_COL["seam"],
                lambda p, t: W_PROP, cap0=2, cap1=2)
        gp = Vector((sx * 0.212, 0.886, 0.112))                     # кулак на ушке
        fing = Vector((-sx * 0.10, -0.62, -0.78)).normalized()      # пальцы через плечо назад и вниз
        palm = Vector((0, -1.0, 0.35))
        palm = (palm - fing * palm.dot(fing)).normalized()           # ладонью вниз, на ушко
        grips[hand] = (gp, palm, fing)
    # объём и центр масс по сечениям (площадь суперэллипса 4AB·Γ(1+1/p)²/Γ(1+2/p))
    vol, my, mz = 0.0, 0.0, 0.0
    ys = [i * 0.886 / 400 for i in range(401)]
    for a, b in zip(ys[:-1], ys[1:]):
        y = 0.5 * (a + b)
        A, B, zc, pw = sack_section(y)
        area = 4 * A * B * math.gamma(1 + 1 / pw) ** 2 / math.gamma(1 + 2 / pw)
        vol += area * (b - a)
        my += area * (b - a) * y
        mz += area * (b - a) * zc
    mass = 64.0
    return Prop("sack", mb, grips, mass=mass, com=Vector((0, my / vol, mz / vol)), size=(0.488, 0.886, 0.286),
                symmetric_yaw=False), vol


def props():
    sack, vol = prop_sack()
    sack.volume = vol
    return {"log": prop_log(), "sack": sack}
