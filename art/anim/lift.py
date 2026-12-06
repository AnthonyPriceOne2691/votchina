"""Поднимает и кладёт ношу: мешок 4 пуда (64 кг) с земли на спину и обратно — anm_pickup_sack, anm_putdown_sack.

Как берут тяжёлый мешок одни, без помощника: встают к нему спиной, приседают, через плечи берут за ушки, клонятся
вперёд — мешок ложится на спину и отрывается от земли — и встают с ним, корпус вперёд. Кладут наоборот: приседают,
мешок встаёт дном на землю, корпус выпрямляется, руки отпускают ушки, человек встаёт.

Мешок жёсткий, на кости Prop (ответ клиента 29.11). До захвата он стоит на месте: игра показывает свой мешок на земле
и подменяет его на событии grab. После захвата мешок едет с грудью (UpperChest), его посадка плавно переходит из
«как стоял на земле» в «как сидит на спине в ходьбе». В «кладёт» — наоборот, до события release.
Стопы стоят на месте весь клип. Где стоит мешок у земли — вплотную к спине в приседе, а как сидит на спине —
вплотную к спине в стойке с мешком; то и другое считаем по сетке тела. Равновесие — центр масс тела и мешка
над стопами (доли масс сегментов — Winter 2009, табл. 4.1, по Dempster).
"""
import math

from mathutils import Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree

import gait as G
import skel as S

D2R = math.pi / 180.0
BODY_MASS = 68.0            # кг: мужчина 1,70 м, ИМТ около 23,5
FPS = 30
LEAN_W = (("Spine", 0.45), ("Chest", 0.35), ("UpperChest", 0.20))    # как в ходьбе: наклон корпуса по позвонкам


# ---------------------------------------------------------------- центр масс и опора
SEG = [  # кость, до какого сустава (или смещение центра в исходной позе), доля массы, доля длины от сустава
    ("Hips", "Spine", 0.142, 0.50), ("Spine", "Chest", 0.139, 0.50), ("Chest", "Neck", 0.216, 0.55),
    ("Head", (0.0, 0.075, 0.025), 0.081, None),
]
for _s in (1, -1):
    _f = "Left" if _s > 0 else "Right"
    SEG += [(_f + "UpperArm", _f + "LowerArm", 0.028, 0.436), (_f + "LowerArm", _f + "Hand", 0.016, 0.430),
            (_f + "Hand", (_s * 0.06, 0.0, 0.0), 0.006, None),
            (_f + "UpperLeg", _f + "LowerLeg", 0.100, 0.433), (_f + "LowerLeg", _f + "Foot", 0.0465, 0.433),
            (_f + "Foot", (0.0, -0.035, 0.06), 0.0145, None)]


def body_com(ps, k=1.0):
    """Центр масс тела (мир) по сегментам: суставы позы и смещения центров, повёрнутые вместе с костью."""
    tot, acc = 0.0, Vector((0, 0, 0))
    for b, to, m, fr in SEG:
        p0 = ps.pos(b)
        if isinstance(to, str):
            c = p0 + (ps.pos(to) - p0) * fr
        else:
            D = ps.G[b] @ S.REST_AXES[b].transposed()
            c = p0 + D @ (Vector(to) * k)
        acc += c * m
        tot += m
    return acc / tot


def total_com(ps, prop=None, M=None, k=None):
    """Центр масс тела и ноши (кг-взвешенный); M — мировая матрица ноши. k — масштаб тела, по умолчанию — роста позы
    (ps.h / 1,70): масса и места частей тела у Третьяка и Завида — их, а не носильщика 1,70."""
    if k is None:
        k = ps.h / S.REF_H
    mb = BODY_MASS * k ** 3
    c = body_com(ps, k) * mb
    m = mb
    if prop is not None and M is not None:
        c += (M @ prop.com) * prop.mass
        m += prop.mass
    return c / m


def sole_corners(A, Y, k=1.0):
    """Углы подошвы на земле: пятка и носок, по краям (мир, x и z)."""
    out = []
    for dz in (-0.065 * k, 0.200 * k):
        for dx in (-0.045 * k, 0.045 * k):
            p = A + Y @ Vector((dx, 0, dz))
            out.append((p.x, p.z))
    return out


def hull(pts):
    pts = sorted(set(pts))
    if len(pts) < 3:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lo, up = [], []
    for p in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(up) >= 2 and cross(up[-2], up[-1], p) <= 0:
            up.pop()
        up.append(p)
    return lo[:-1] + up[:-1]          # против часовой


def support_margin(poly, x, z):
    """Расстояние (м) от точки до края опоры: плюс — внутри."""
    best = 9.0
    n = len(poly)
    for i in range(n):
        (x0, z0), (x1, z1) = poly[i], poly[(i + 1) % n]
        ex, ez = x1 - x0, z1 - z0
        L = math.hypot(ex, ez)
        best = min(best, (ex * (z - z0) - ez * (x - x0)) / L)     # левая сторона ребра — внутрь
    return best


# ---------------------------------------------------------------- кожа и касание
def skin_points(mb, Wm, RWi, mask=None):
    """Положения вершин сетки при позе (линейное смешивание, как в Godot)."""
    Sm = {b: Wm[b] @ RWi[b] for b in S.NAMES}
    out = []
    for i, (p, w) in enumerate(zip(mb.V, mb.W)):
        if mask is not None and not mask[i]:
            continue
        acc = Vector((0, 0, 0))
        for b, x in w:
            acc += (Sm[b] @ p) * x
        out.append(acc)
    return out


def no_arms_mask(mb):
    arm = ("UpperArm", "LowerArm", "Hand")
    return [not any(b.endswith(a) for a in arm) for b in (max(w, key=lambda t: t[1])[0] for w in mb.W)]


def prop_bvh(prop):
    return BVHTree.FromPolygons([tuple(p) for p in prop.mb.V], [tuple(f) for f in prop.mb.F])


def clearance(bvh, M, pts, reach=0.3):
    """Наименьший зазор (м) от точек тела до поверхности ноши с мировой матрицей M: минус — точка внутри ноши."""
    Mi = M.inverted()
    best = reach
    for p in pts:
        q = Mi @ p
        loc, nor, _, dist = bvh.find_nearest(q, reach)
        if loc is None:
            continue
        d = dist if (q - loc).dot(nor) >= 0 else -dist
        best = min(best, d)
    return best


def bisect(f, lo, hi, want, it=40):
    """f монотонно растёт от hi к lo (ноша уходит от тела): найти x, где f(x) = want."""
    for _ in range(it):
        mid = 0.5 * (lo + hi)
        if f(mid) > want:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def smoothstep(e0, e1, x):
    t = min(1.0, max(0.0, (x - e0) / (e1 - e0)))
    return t * t * (3 - 2 * t)


def blend_m(A, B, s):
    """Матрица между A и B: место — по прямой, поворот — по дуге."""
    qa, qb = A.to_quaternion(), B.to_quaternion()
    q = qa.slerp(qb, s)
    m = q.to_matrix().to_4x4()
    m.translation = A.translation.lerp(B.translation, s)
    return m


def keys(spec):
    """Ключи (t, v) или (t, v, наклон): наклон 0 — остановка; без наклона — Катмулл–Ром, края — с остановкой."""
    out = []
    for i, k in enumerate(spec):
        if len(k) == 3:
            out.append(tuple(k))
        else:
            out.append((k[0], k[1], 0.0 if i in (0, len(spec) - 1) else None))
    return G.Keys(out)


def vkeys(spec):
    """Те же ключи для векторов (по осям)."""
    ks = [keys([(t, v[i]) + tuple(r) for t, v, *r in spec]) for i in range(3)]
    return lambda t: Vector((ks[0](t), ks[1](t), ks[2](t)))


# ---------------------------------------------------------------- параметры
STANCE = {+1: (0.12, 0.0, 15.0), -1: (-0.12, 0.0, -15.0)}      # голеностоп x, z и носок наружу, градусы

CARRY = dict(hy=0.876, hz=0.020, pp=17.0, lean=38.0, clav=4.0, look=14.0, ear_dh=0.090)   # стоит с мешком на спине
GRAB = dict(hy=0.520, hz=-0.170, pp=0.0, lean=2.0, clav=8.0, look=10.0)                   # присел спиной к мешку
WOMAN_SLOW = 1.10


def stretch_params(P, s):
    """Клип подъёма медленнее в s раз: все времена ключей, событий, рук и окон равновесия; наклоны ключей — / s."""
    def kk(spec):
        return [(r[0] * s, r[1]) + ((r[2] / s,) if len(r) > 2 and r[2] else tuple(r[2:])) for r in spec]
    out = dict(P)
    for n in ("hy", "hz", "pp", "lean", "look", "clav"):
        out[n] = kk(P[n])
    out.update(T=P["T"] * s, t_event=P["t_event"] * s, t_set=P["t_set"] * s, arm_t=tuple(t * s for t in P["arm_t"]),
               balance={w: (a * s, b * s) for w, (a, b) in P["balance"].items()})
    return out


WOMAN_HZ_LOAD = 0.040                  # женщина с мешком: таз вперёд на 4 см (центр масс над стопами)
WOMAN_ARM_T = {"pickup": (0.12, 0.45, 0.68), "putdown": (2.65, 2.25, 1.99)}
WOMAN_LOW_EXTRA = -0.030               # рука короче: плечи на 3 см ниже, чем у мужчины над мешком, — ушки достаёт без рывка
POLE_HOLD = (0.35, 0.55, 1.0)          # локти вперёд и вверх: кисти через плечи на ушках (оси UpperChest)


def lift_params(kind):
    """t_event — захват или отпускание; t_set — к этому мигу мешок сел на спину (или встал на землю);
    balance — окна, где центр масс обязан быть над стопами: free — без мешка, loaded — с мешком на спине."""
    c, g = CARRY, GRAB
    if kind == "pickup":
        tg = 1.10
        ts = tg + 0.55
        return dict(
            name="anm_pickup_sack", kind=kind, T=3.2, t_event=tg, t_set=ts,
            hy=[(0, 0.893), (0.30, 0.866), (0.95, g["hy"] + 0.006), (tg, g["hy"], 0), (1.45, 0.51), (ts, 0.53),
                (2.0, 0.66), (2.35, 0.80), (2.65, c["hy"] - 0.002), (2.85, c["hy"], 0), (3.2, c["hy"])],
            hz=[(0, 0.0), (0.95, g["hz"] + 0.006), (tg, g["hz"], 0), (1.45, -0.145), (ts, -0.13), (2.0, -0.08),
                (2.35, -0.02), (2.75, c["hz"], 0), (3.2, c["hz"])],
            pp=[(0, 0.0), (0.50, 12.0), (0.95, 3.0), (tg, g["pp"], 0), (1.45, 22.0), (ts, 24.0), (2.0, 23.0),
                (2.35, 19.0), (2.75, c["pp"], 0), (3.2, c["pp"])],
            lean=[(0, 2.0), (0.50, 20.0), (0.95, 6.0), (tg, g["lean"], 0), (1.45, 40.0), (ts, 44.0), (2.0, 43.0),
                  (2.35, 40.0), (2.75, c["lean"], 0), (3.2, c["lean"])],
            look=[(0, 5.0), (0.50, 20.0), (tg, g["look"], 0), (1.6, 36.0), (2.4, 20.0), (2.85, c["look"], 0),
                  (3.2, c["look"])],
            clav=[(0, -3.0), (0.60, 0.0), (0.95, 9.0), (tg, g["clav"], 0), (2.4, 5.0), (2.8, c["clav"], 0),
                  (3.2, c["clav"])],
            # руки: висят до t0, потом кисти вперёд (W1), над плечами (W2), на ушках (захват); точки — в осях UpperChest
            arm_t=(0.12, 0.45, 0.74), arm_w=((0.20, -0.14, 0.30), (0.27, 0.32, 0.04)),
            arm_pole=((0.70, -0.70, 0.05), (0.50, 0.30, 1.0)),
            balance={"free": (0.0, 0.80), "loaded": (ts + 0.05, 3.2)},
        )
    tr = 1.50
    ts = tr - 0.55
    return dict(
        name="anm_putdown_sack", kind=kind, T=3.0, t_event=tr, t_set=ts,
        hy=[(0, c["hy"]), (0.25, c["hy"], 0), (0.6, 0.76), (ts, 0.54), (1.2, 0.51), (tr, g["hy"], 0), (1.95, 0.56),
            (2.4, 0.80), (2.75, 0.893, 0), (3.0, 0.893)],
        hz=[(0, c["hz"]), (0.25, c["hz"], 0), (0.6, -0.04), (ts, -0.12), (1.2, -0.16), (tr, g["hz"], 0),
            (1.95, -0.12), (2.4, -0.03), (2.75, 0.0, 0), (3.0, 0.0)],
        pp=[(0, c["pp"]), (0.25, c["pp"], 0), (0.6, 22.0), (ts, 25.0), (1.2, 14.0), (tr, g["pp"], 0), (1.95, 16.0),
            (2.4, 6.0), (2.75, 0.0, 0), (3.0, 0.0)],
        lean=[(0, c["lean"]), (0.25, c["lean"], 0), (0.6, 44.0), (ts, 45.0), (1.2, 22.0), (tr, g["lean"], 0),
              (1.95, 26.0), (2.4, 8.0), (2.75, 2.0, 0), (3.0, 2.0)],
        look=[(0, c["look"]), (0.25, c["look"], 0), (0.9, 30.0), (tr, g["look"], 0), (2.0, 22.0), (2.6, 8.0),
              (3.0, 5.0)],
        clav=[(0, c["clav"]), (tr, g["clav"], 0), (1.85, 9.0), (2.2, 0.0), (2.7, -3.0, 0), (3.0, -3.0)],
        arm_t=(2.65, 2.25, 1.95), arm_w=((0.20, -0.14, 0.30), (0.27, 0.32, 0.04)),
        arm_pole=((0.70, -0.70, 0.05), (0.50, 0.30, 1.0)),
        balance={"loaded": (0.0, ts), "free": (2.2, 3.0)},
    )


# ---------------------------------------------------------------- клип
class Lift:
    def __init__(self, kind, prop, body_mb, height=S.REF_H):
        self.kind, self.prop = kind, prop
        self.P = P = lift_params(kind)
        if S.figure_of(height) not in (None, "man"):    # женщина с тем же мешком — на 7 % медленнее (кость не рвётся)
            self.P = P = stretch_params(P, WOMAN_SLOW)
        self.h = height
        self.k = k = height / S.REF_H
        J = S.joints(height)
        self.J = J
        self.L1 = (J["LeftLowerLeg"] - J["LeftUpperLeg"]).length
        self.L2 = (J["LeftFoot"] - J["LeftLowerLeg"]).length
        self.A1 = (J["LeftLowerArm"] - J["LeftUpperArm"]).length
        self.A2 = (J["LeftHand"] - J["LeftLowerArm"]).length
        self.hip_off = {+1: J["LeftUpperLeg"] - J["Hips"], -1: J["RightUpperLeg"] - J["Hips"]}
        self.feet = {}
        for side, (x, z, psi) in STANCE.items():
            Y = G.Ry(psi)
            self.feet[side] = (Vector((x * k, 0.075 * k, z * k)), Y, Y @ Vector((0, 0, 1)))
        self.poly = hull([c for A, Y, _ in self.feet.values() for c in sole_corners(A, Y, k)])
        self.ch = {n: keys(P[n]) for n in ("hy", "hz", "pp", "lean", "look", "clav")}
        self.N = round(P["T"] * FPS)
        self.body_mb = body_mb
        self.RWi = {b: m.inverted() for b, m in S.rest_world(height).items()}
        # своя таблица суставов (женщина): высоты таза в ключах — от её сустава, как у мужчины от его (у мужчины 0)
        own = S.figure_of(height) not in (None, "man")
        self.dy = J["Hips"].y - S.JOINTS_170["Hips"][1] * k if own else 0.0
        # мешок того же размера: в низкой части клипа плечи — на той же высоте над мешком, что у мужчины (присед мельче
        # у тела ниже ростом); с мешком на спине таз вперёд (hz_load): лёгкое тело с тем же мешком иначе валится назад
        jm = S.JOINTS_170
        self.lowfix = ((GRAB["hy"] + jm["LeftUpperArm"][1] - jm["Hips"][1])
                       - (GRAB["hy"] * k + self.dy + J["LeftUpperArm"].y - J["Hips"].y) + WOMAN_LOW_EXTRA) if own else 0.0
        self.hz_load = (WOMAN_HZ_LOAD + max(0.0, 1.58 - height) * 0.4) if own else 0.0
        self.abd = 81.0 - (17.0 if own else 7.0)          # мужчине — на 7°: кисть мимо полы рубахи          # руки висят: женщине — шире, мимо понёвы
        self.mask = no_arms_mask(body_mb)
        self.bvh = prop_bvh(prop)
        self.reach_min = 9.0
        self.elbow_max = 0.0

    # ------------------------------------------------ тело без рук
    def body(self, t):
        c = {n: f(t) for n, f in self.ch.items()}
        ps = S.Pose(self.h)
        R = G.Rx(c["pp"])
        # таз не выше, чем позволяет нога с коленом 2,5° (гладкий минимум, 1,5 мм — как в «стоит»)
        x, y, z = 0.0, c["hy"] * self.k + self.dy, c["hz"] * self.k
        if self.lowfix:
            y += self.lowfix * smoothstep(0.80, 0.60, c["hy"])
        if self.hz_load:
            P = self.P
            te, ts = P["t_event"], P["t_set"]
            z += self.hz_load * (smoothstep(te, ts, t) if self.kind == "pickup" else 1.0 - smoothstep(ts - 0.3, te, t))
        d2 = self.L1 ** 2 + self.L2 ** 2 + 2 * self.L1 * self.L2 * math.cos(2.5 * D2R)
        ys = [y]
        for side, (A, _, _) in self.feet.items():
            o = R @ self.hip_off[side]
            hx, hz = x + o.x - A.x, z + o.z - A.z
            ys.append(A.y - o.y + math.sqrt(max(0.0, d2 - hx * hx - hz * hz)))
        kk = 0.0015 * self.k
        y = -kk * math.log(sum(math.exp(-(v - min(ys)) / kk) for v in ys)) + min(ys)
        ps.hips_pos = Vector((x, y, z))
        ps.set_delta("Root", Quaternion())
        ps.set_global("Hips", R)
        info = {"knee": [], "dorsi": [], "margin": []}
        for side, (A, Y, h) in self.feet.items():
            Hp = ps.hips_pos + R @ self.hip_off[side]
            K, Bt, Bs, margin = G.leg_ik(Hp, A, self.L1, self.L2, h)
            sfx = "Left" if side > 0 else "Right"
            ps.set_global(sfx + "UpperLeg", Bt)
            ps.set_global(sfx + "LowerLeg", Bs)
            ps.set_global(sfx + "Foot", Y @ S.REST_AXES[sfx + "Foot"])
            ps.set_global(sfx + "Toes", Y @ S.REST_AXES[sfx + "Toes"])
            yt, ys = Bt @ Vector((0, 1, 0)), Bs @ Vector((0, 1, 0))
            info["knee"].append(math.degrees(math.acos(max(-1.0, min(1.0, yt.dot(ys))))))
            up = -ys                                                    # голень снизу вверх
            info["dorsi"].append(math.degrees(math.atan2(up.dot(h), up.y)))
            info["margin"].append(margin)
        for b, wl in LEAN_W:
            ps.set_delta(b, G.Rx(c["lean"] * wl).to_quaternion())
        for side in (+1, -1):
            sfx = "Left" if side > 0 else "Right"
            ps.set_delta(sfx + "Shoulder", G.Rz(side * c["clav"]).to_quaternion())
        want = G.Rx(c["look"])
        qn = (ps.G["UpperChest"].transposed() @ want).to_quaternion()
        qh = Quaternion().slerp(qn, 0.45)
        ps.set_delta("Neck", qh)
        ps.set_delta("Head", qh.inverted() @ qn)
        self.hang(ps)                       # руки по умолчанию висят; pose() ставит их к ноше или по пути
        return ps, info

    def uc(self, ps):
        m = ps.G["UpperChest"].to_4x4()
        m.translation = ps.pos("UpperChest")
        return m

    # ------------------------------------------------ руки
    def hang(self, ps, sides=(+1, -1)):
        """Руки висят (как в «стоит»)."""
        for side in sides:
            sfx = "Left" if side > 0 else "Right"
            Qa = G.Rx(-2.0) @ G.Rz(-side * self.abd) @ S.rot((side, 0, 0), 12.0).to_matrix()
            ps.set_delta(sfx + "UpperArm", Qa.to_quaternion())
            ps.set_delta(sfx + "LowerArm", G.Ry(-side * 14.0).to_quaternion())
            ps.set_delta(sfx + "Hand", (G.Ry(-side * 3.0) @ G.Rz(-side * 8.0)).to_quaternion())

    def arm_to(self, ps, side, wrist, pole, hand_rot):
        """Запястье в точку wrist (мир), локоть — к pole, кисть — поворот hand_rot (мир, 3×3)."""
        sfx = "Left" if side > 0 else "Right"
        Sj = ps.pos(sfx + "UpperArm")
        L1, L2 = self.A1, self.A2
        v = wrist - Sj
        self.reach_min = min(self.reach_min, L1 + L2 - v.length)
        d = min(v.length, L1 + L2 - 1e-4)
        u = v.normalized()
        w = (pole - u * pole.dot(u)).normalized()
        ca = max(-1.0, min(1.0, (L1 * L1 + d * d - L2 * L2) / (2 * L1 * d)))
        E = Sj + (u * ca + w * math.sqrt(max(0.0, 1 - ca * ca))) * L1
        ya = (E - Sj).normalized()
        yf = (wrist - E).normalized()
        self.elbow_max = max(self.elbow_max, math.degrees(math.acos(max(-1.0, min(1.0, ya.dot(yf))))))
        n = ya.cross(yf)
        n = n.normalized() if n.length > 1e-5 else ya.cross(w).normalized()
        za = n if side > 0 else -n
        ps.set_global(sfx + "UpperArm", Matrix((ya.cross(za), ya, za)).transposed())
        ps.set_global(sfx + "LowerArm", Matrix((n, yf, n.cross(yf))).transposed())
        ps.set_global(sfx + "Hand", hand_rot)

    def grip_target(self, M, hand):
        """Запястье и поворот кисти для хвата ноши с мировой матрицей M."""
        gp, palm, fing = self.prop.grips[hand]
        R3 = M.to_3x3()
        palm, fing = (R3 @ palm).normalized(), R3 @ fing
        fing = (fing - palm * fing.dot(palm)).normalized()
        gw = M @ gp
        wrist = gw - fing * (0.075 * self.k) - palm * (0.022 * self.k)
        return wrist, S.frame_from(fing, palm)

    # ------------------------------------------------ подготовка: место мешка, посадка, пути рук
    def setup(self, carry_C):
        P = self.P
        self.C = carry_C
        te = P["t_event"]
        ps, _ = self.body(te)
        Wm = ps.world()
        pts = skin_points(self.body_mb, Wm, self.RWi, self.mask)
        f = lambda z: clearance(self.bvh, Matrix.Translation((0.0, 0.0, z)), pts)       # noqa: E731
        self.z_ground = bisect(f, -1.2, 0.0, 0.002)
        self.ground = Matrix.Translation((0.0, 0.0, self.z_ground))
        self.C_ground = self.uc(ps).inverted() @ self.ground
        # руки: висящая поза в начале (подъём) или в конце (кладёт) — в осях UpperChest
        t_hang = P["arm_t"][0]
        ps_h, _ = self.body(t_hang)
        self.hang(ps_h)
        Ui = self.uc(ps_h).inverted()
        self.hang_uc = {}
        for side in (+1, -1):
            sfx = "Left" if side > 0 else "Right"
            Sj, E, Wr = ps_h.pos(sfx + "UpperArm"), ps_h.pos(sfx + "LowerArm"), ps_h.pos(sfx + "Hand")
            ax = (Wr - Sj).normalized()
            pole = (E - Sj) - ax * (E - Sj).dot(ax)
            self.hang_uc[side] = (Ui @ Wr, Ui.to_3x3() @ pole.normalized(), (Ui.to_3x3() @ ps_h.G[sfx + "Hand"]))
        # хват в миг события — в осях UpperChest
        Ui_e = self.uc(ps).inverted()
        self.grip_uc = {}
        for side in (+1, -1):
            hand = ("Left" if side > 0 else "Right") + "Hand"
            wr, hr = self.grip_target(self.ground, hand)
            self.grip_uc[side] = (Ui_e @ wr, Ui_e.to_3x3() @ hr)
        self.paths = {}
        ta = P["arm_t"]
        sh_uc = {}
        for tk in (ta[0], ta[1], ta[2], te):
            pk, _ = self.body(tk)
            Uk = self.uc(pk).inverted()
            sh_uc[tk] = {sd: Uk @ pk.pos(("Left" if sd > 0 else "Right") + "UpperArm") for sd in (+1, -1)}
        for side in (+1, -1):
            w0, p0, _ = self.hang_uc[side]
            wg, _ = self.grip_uc[side]
            (x1, y1, z1), (x2, y2, z2) = P["arm_w"]
            (a1, b1, c1), (a2, b2, c2) = P["arm_pole"]
            ph = Vector((side * POLE_HOLD[0], POLE_HOLD[1], POLE_HOLD[2]))
            wk = [(ta[0], w0, 0), (ta[1], Vector((side * x1, y1, z1)) * self.k), (ta[2], Vector((side * x2, y2, z2)) * self.k),
                  (te, wg, 0)]                        # промежуточные точки рук — в долях роста
            pts_p = [(ta[0], p0, 0), (ta[1], Vector((side * a1, b1, c1))), (ta[2], Vector((side * a2, b2, c2))),
                     (te, ph, 0)]
            rk, dk = [], []
            for row in wk:
                v = row[1] - sh_uc[row[0]][side]
                rk.append((row[0], v.length) + tuple(row[2:]))
                dk.append((row[0], v.normalized()) + tuple(row[2:]))
            rk.sort(key=lambda r: r[0])
            dk.sort(key=lambda r: r[0])
            pts_p.sort(key=lambda r: r[0])
            r_min = min(r[1] for r in rk)
            self.paths[side] = (keys(rk), vkeys(dk), vkeys(pts_p), r_min)

    def sack_M(self, t, ps):
        """До захвата мешок стоит на земле; после — едет с грудью, посадка плавно переходит из «как стоял»
        в «как сидит на спине» за 0,55 с (рывок: мешок на руках и спине, человек клонится вперёд)."""
        P = self.P
        te, ts = P["t_event"], P["t_set"]
        U = self.uc(ps)
        if self.kind == "pickup":
            if t < te:
                return self.ground.copy()
            return U @ blend_m(self.C_ground, self.C, G.smoothstep(te, ts, t))
        if t >= te:
            return self.ground.copy()
        return U @ blend_m(self.C, self.C_ground, G.smoothstep(ts, te, t))

    def holding(self, t):
        te = self.P["t_event"]
        return t >= te if self.kind == "pickup" else t <= te

    def pose(self, t):
        P = self.P
        ps, info = self.body(t)
        M = self.sack_M(t, ps)
        ps.set_prop(M)
        U = self.uc(ps)
        R3 = U.to_3x3()
        ta = P["arm_t"]
        t_free = ta[0]
        for side in (+1, -1):
            hand = ("Left" if side > 0 else "Right") + "Hand"
            if self.holding(t):
                wr, hr = self.grip_target(M, hand)
                ph = R3 @ Vector((side * POLE_HOLD[0], POLE_HOLD[1], POLE_HOLD[2]))
                self.arm_to(ps, side, wr, ph, hr)
                continue
            far = t <= t_free if self.kind == "pickup" else t >= t_free
            if far:
                self.hang(ps, (side,))
                continue
            rk, dk, pk, r_min = self.paths[side]
            sh = U.inverted() @ ps.pos(("Left" if side > 0 else "Right") + "UpperArm")
            w_uc = sh + dk(t).normalized() * max(r_min, rk(t))
            _, _, hr0 = self.hang_uc[side]
            _, hrg = self.grip_uc[side]
            s = G.smoothstep(min(t_free, P["t_event"]), max(t_free, P["t_event"]), t)
            if self.kind == "putdown":
                s = 1.0 - s
            q = hr0.to_quaternion().slerp(hrg.to_quaternion(), s)
            self.arm_to(ps, side, U @ w_uc, R3 @ pk(t), R3 @ q.to_matrix())
        info["sack"] = M
        info["holding"] = self.holding(t)
        return ps, info

    def poses(self):
        out = [self.pose(f / FPS) for f in range(self.N + 1)]
        return [p for p, _ in out], [i for _, i in out]


# ---------------------------------------------------------------- посадка мешка на спине
def carry_relation(prop, body_mb, height=S.REF_H):
    """Как мешок сидит на спине (в осях UpperChest): оси мешка — по осям груди, ушки на 1,5 см выше плечевых суставов,
    сторона +Z — вплотную к спине (зазор 2 мм по сетке тела в стойке с мешком)."""
    lf = Lift("pickup", prop, body_mb, height)
    t_end = lf.P["T"]
    ps, _ = lf.body(t_end)
    U = lf.uc(ps)
    Ui = U.inverted()
    sh = Ui @ ps.pos("LeftUpperArm")
    gp = prop.grips["LeftHand"][0]
    y0 = sh.y + CARRY["ear_dh"] * lf.k - gp.y
    pts = skin_points(body_mb, ps.world(), lf.RWi, lf.mask)

    def f(z):
        return clearance(lf.bvh, U @ Matrix.Translation((0.0, y0, z)), pts)

    z0 = bisect(f, -1.0, 0.2, 0.002)
    return Matrix.Translation((0.0, y0, z0))
