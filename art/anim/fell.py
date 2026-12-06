"""Рубка дерева вдвоём (механика ядра 12.1, «Лесорубы работают парой», выбор 30.11) — клипы anm_fell_*.

Час у дерева на пару — 25 с на экране при ×1 (balance/time.json: тик 0,1 с, 250 тиков в часе): валка, падение, обрубка
сучьев, раскряжёвка на два бревна по 6 м. Движения — по разведке 4 — 02, §5: стоит боком к стволу, ноги шире плеч, замах
из-за плеча двумя руками, удары наискось сверху и снизу, клин с двух сторон; вдвоём — два топора по очереди.

  anm_fell_chop-loop  валка: петля из двух ударов — сверху наискось в клин на 0,80 м и снизу на 0,62 м. Второй играет
                      тот же клип со сдвигом 17 кадров и стоит с поворотом на 180° вокруг оси ствола: удары по очереди.
                      Клин первого (a) — сторона падения, у второго (b) — подруб с другой стороны.
  anm_fell_fall_a/_b  топор из клина в правую руку, четыре приставных шага назад под 45° от линии падения, стоит и
                      смотрит, как падает дерево. Дерево трогается, когда отошли оба (fall_start — один миг на двоих).
  anm_fell_limb-loop  обрубка сучьев шагом: удар одной рукой по сучку у ствола, два шага, удар через ствол по дальней
                      стороне, два шага. Ствол слева, клип на месте: 3 м за петлю.
  anm_fell_buck       раскряжёвка: левая рука на топорище, два удара клином сверху в рез, топор снова в правой.
Топор prop_axe — сетка на кости RightHand с весом 1; левая рука — точным решением к топорищу. Система glTF: Y вверх,
лицом к +Z, левая сторона +X. Проверки — fell_build.py по готовому GLB.
"""
import math

import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

import body as B
import gait as G
import lift as L
import logpair as LP
import skel as S

D2R = math.pi / 180.0
FPS = 30
GRAV = 9.81

# ---------------------------------------------------------------- деревья (art/blender/vtrees.py, техарт 30.11)
# ствол Stem: h = hk·H, r0 = a·H + b, сбег taper, комель flare, выступы коры lobe; крона: эллипсоид (низ zc0/H, полуось
# ax/H, центр zc0 + kc·az) или конус лап ели (низ zb/H, радиус Rb/H, лапа до ×1,12, +0,3 м) — наибольшие из разброса
TREES = dict(
    pine=dict(H=28.0, hk=0.95, a=0.0055, b=0.011, r_top=0.16, taper=1.3, flare=0.35, lobe=0.08,
              crown=("ell", 0.60, 0.17 * 1.1, 1.05)),
    spruce=dict(H=26.0, hk=0.96, a=0.0055, b=0.012, r_top=0.10, taper=1.1, flare=0.42, lobe=0.12,
                crown=("cone", 0.07, 0.17 * 1.08, 1.12)),
    birch=dict(H=24.0, hk=0.93, a=0.005, b=0.02, r_top=0.12, taper=1.0, flare=0.40, lobe=0.10,
               crown=("ell", 0.34, 0.24 * 1.08, 1.0)),
)
KINDS = ("pine", "spruce", "birch")
H_HI, H_LO = 0.80, 0.62      # точки клина: удар сверху наискось и снизу
H_HINGE = 0.66               # недоруб (петля) — ось падения
THETA0 = 5.5                 # естественный наклон дерева в сторону падения, градусы (прикидка: валят по наклону)
LOG_S = (6.0, 12.0)          # резы от комля
STUMP_GAP = 0.05             # комель лёг за краем пня


def stem_r(kind, z, lobe=False):
    """Радиус ствола на высоте z (м) — Stem.radius из vtrees.py; lobe — с наибольшим выступом коры; выше ствола — 0."""
    t = TREES[kind]
    H = t["H"]
    h, r0 = t["hk"] * H, t["a"] * H + t["b"]
    fz = 0.35 + 2.5 * r0
    zz = np.maximum(0.0, np.asarray(z, dtype=float))
    r = r0 * (1.0 - (1.0 - t["r_top"]) * np.minimum(1.0, zz / h) ** t["taper"])
    r = r * (1.0 + t["flare"] * np.exp(-zz / fz))
    if lobe:
        r = r * (1.0 + t["lobe"] * np.exp(-zz / (0.6 * fz)))
    r = np.where(zz <= h, r, 0.0)
    return float(r) if r.ndim == 0 else r


def crown_r(kind, z):
    """Наибольший радиус кроны на высоте z (м); 0 — кроны нет."""
    t = TREES[kind]
    H, c = t["H"], t["crown"]
    z = np.asarray(z, dtype=float)
    if c[0] == "cone":
        zb, Rb = c[1] * H, c[2] * H
        tt = np.clip((z - zb) / (H - zb), 0.0, 1.0)
        r = (Rb * (1.0 - tt) ** 0.95 + 0.3) * c[3]
        return np.where((z >= zb) & (z <= H), r, 0.0)
    zc0, ax = c[1] * H, c[2] * H
    az = 0.5 * (H - zc0)
    q = (z - (zc0 + c[3] * az)) / az
    return np.where(np.abs(q) < 1.0, ax * np.sqrt(np.clip(1.0 - q * q, 0.0, 1.0)), 0.0)


def r_cut(kind, lobe=True):
    return float(stem_r(kind, np.linspace(H_LO, H_HI, 19), lobe).max())


def r_mid(kind):
    """Радиус для места: середина между точками клина, без выступов — лезвие в обеих точках в пределах ±5 мм."""
    return 0.5 * (stem_r(kind, H_HI) + stem_r(kind, H_LO))


def fall_curve(kind, theta0=THETA0):
    """Падение — твёрдый стержень вокруг петли: θ'' = (3g / 2L)·sin θ, L — от петли до макушки; от покоя на θ0 до 90°.
    -> (T, [θ по кадрам, градусы, последний — 90], L)."""
    Lr = TREES[kind]["H"] - H_HINGE
    k = 3.0 * GRAV / (2.0 * Lr)
    dt = 1.0 / 2400.0
    th, w, t = theta0 * D2R, 0.0, 0.0
    out, nxt = [theta0], 1

    def f(x, v):
        return v, k * math.sin(x)

    while True:
        a1 = f(th, w)
        a2 = f(th + 0.5 * dt * a1[0], w + 0.5 * dt * a1[1])
        a3 = f(th + 0.5 * dt * a2[0], w + 0.5 * dt * a2[1])
        a4 = f(th + dt * a3[0], w + dt * a3[1])
        th1 = th + dt / 6.0 * (a1[0] + 2 * a2[0] + 2 * a3[0] + a4[0])
        w1 = w + dt / 6.0 * (a1[1] + 2 * a2[1] + 2 * a3[1] + a4[1])
        if th1 >= math.pi / 2:
            T = t + dt * (math.pi / 2 - th) / (th1 - th)
            break
        th, w, t = th1, w1, t + dt
        while nxt / FPS <= t:
            out.append(math.degrees(th))
            nxt += 1
    out.append(90.0)
    return T, out, Lr


def lying_pose(kind):
    """Ствол лёг: низ ствола на земле по нижней огибающей, комель — за пнём. Опора — две точки касания по обе стороны от
    центра масс ствола. -> s (м от комля), низ ствола над землёй (м), касания, центр масс, наклон оси (градусы)."""
    t = TREES[kind]
    h = t["hk"] * t["H"]
    s = np.linspace(0.0, h - H_HINGE, 600)
    r = stem_r(kind, H_HINGE + s)
    pts = np.stack([s, -r], 1)
    com = float((s * r * r).sum() / (r * r).sum())
    lo = []                                          # нижняя огибающая (выпуклая оболочка снизу)
    for p in pts:
        while len(lo) >= 2:
            (x0, y0), (x1, y1) = lo[-2], lo[-1]
            if (x1 - x0) * (p[1] - y0) - (y1 - y0) * (p[0] - x0) <= 0:
                lo.pop()
            else:
                break
        lo.append(tuple(p))
    edge = None
    for a, b in zip(lo[:-1], lo[1:]):
        if a[0] <= com <= b[0]:
            edge = (a, b)
    (s1, y1), (s2, y2) = edge
    slope = (y2 - y1) / (s2 - s1)                    # земля — линия через два касания
    ground = y1 + slope * (s - s1)
    gap = (-r) - ground
    return dict(s=s, gap=gap, contacts=(s1, s2), com=com, tilt_deg=math.degrees(math.atan(-slope)), r=r)


# ---------------------------------------------------------------- топор (прикидка аниматора: разведка вес и тип не нашла)
AXE = dict(L=0.70, r=0.0145, r_knob=0.0175, s_r=0.20, s_l=0.045, alpha=20.0, g_f=0.072, g_p=0.042,
           m_head=1.2, m_handle=0.5)
EYE = ((0.600, -0.028), (0.690, -0.028), (0.690, 0.026), (0.600, 0.026))     # обух с проушиной: s вдоль, β к лезвию
BLADE = ((0.605, 0.026), (0.688, 0.026), (0.700, 0.155), (0.545, 0.150))   # щека и борода; лезвие — 3-я и 4-я точки
T_EYE, T_NECK, T_EDGE = 0.017, 0.008, 0.0015
EDGE_MID = Vector(((0.700 + 0.545) / 2, (0.155 + 0.150) / 2, 0.0))
AXE_COL = dict(wood="#A97C4A", iron="#4E4C49", edge="#B9B9B2")
SM = 0.5 * (AXE["s_r"] + AXE["s_l"])        # середина хвата


class AxeMass:
    name = "axe"
    mass = AXE["m_head"] + AXE["m_handle"]
    com = Vector(((AXE["m_head"] * 0.645 + AXE["m_handle"] * 0.35) / (AXE["m_head"] + AXE["m_handle"]),
                  AXE["m_head"] * 0.035 / (AXE["m_head"] + AXE["m_handle"]), 0.0))


def hand_frame(side):
    """Хват в осях кисти (side +1 левая, −1 правая): столбцы u (топорище к обуху), b (к лезвию), w = u × b; g — точка оси
    топорища от запястья; palm — нормаль ладони. Топорище идёт через ладонь наискось: к большому пальцу и на 20° к пальцам,
    на 4,2 см от середины ладони — варежка его не касается. Ладони двух рук смотрят в разные стороны (хват как у колуна)."""
    hand = ("Left" if side > 0 else "Right") + "Hand"
    Ri = S.REST_AXES[hand].transposed()
    fing, palm, thumb = Ri @ Vector((side, 0, 0)), Ri @ Vector((0, -1, 0)), Ri @ Vector((0, 0, 1))
    a = AXE["alpha"] * D2R
    u = thumb * math.cos(a) + fing * math.sin(a)
    b = fing * math.cos(a) - thumb * math.sin(a)
    M = Matrix((u, b, u.cross(b))).transposed()
    return M, fing * AXE["g_f"] + palm * AXE["g_p"], palm


def _prism(mb, pts, thick, cols, P):
    w = {"RightHand": 1.0}
    top = [mb.v(P(s, be, +thick[i]), cols[i], w) for i, (s, be) in enumerate(pts)]
    bot = [mb.v(P(s, be, -thick[i]), cols[i], w) for i, (s, be) in enumerate(pts)]
    mb.f(*top)
    mb.f(*reversed(bot))
    n = len(pts)
    for i in range(n):
        j = (i + 1) % n
        mb.f(bot[i], bot[j], top[j], top[i])


def axe_mesh(probe=False, height=S.REF_H):
    """Топор на кости RightHand: топорище 0,70 м (Ø 29 мм, у конца шире), бородовидная голова 1,2 кг, лезвие 15,5 см
    (своим цветом — по нему проверка находит лезвие в GLB). probe — подсадка: топорище на 3 см в ладонь."""
    M, g, palm = hand_frame(-1)
    RW = S.rest_world(height)["RightHand"]
    off = -palm * 0.030 if probe else Vector((0.0, 0.0, 0.0))
    sr = AXE["s_r"]

    def P(s, be, om):
        return RW @ (g + off + M @ Vector((s - sr, be, om)))

    mb = B.MeshW("prop_axe")
    B.capsule(mb, P(0.0, 0.0, 0.0), P(AXE["L"], 0.0, 0.0), [(0.0, AXE["r_knob"]), (0.05, AXE["r"]), (1.0, AXE["r"])],
              8, AXE_COL["wood"], lambda p, t: {"RightHand": 1.0}, cap0=2, cap1=2)
    _prism(mb, EYE, [T_EYE] * 4, [AXE_COL["iron"]] * 4, P)
    _prism(mb, BLADE, [T_NECK, T_NECK, T_EDGE, T_EDGE],
           [AXE_COL["iron"], AXE_COL["iron"], AXE_COL["edge"], AXE_COL["edge"]], P)
    return mb


# ---------------------------------------------------------------- стойка с шагами
CARRY_OUT = 7.0          # градусы: правая рука с топором отведена от бедра сильнее висящей


class StepRig(LP.Rig):
    """Rig из logpair; стопы задаются на каждый кадр: (x, z, поворот носка, подъём, наклон у плюсны). Стопа в воздухе
    сначала поворачивается у плюсны (как пятка встаёт), потом поднимается — без рывка на отрыве."""

    def __init__(self, stance, height=S.REF_H):
        super().__init__(stance, height)
        self.air = {+1: (0.0, 0.0), -1: (0.0, 0.0)}

    def set_feet(self, feet):
        k = self.k
        for side, (x, z, psi, lift, pit) in feet.items():
            Y = G.Ry(psi)
            self.feet[side] = (Vector((x * k, 0.075 * k, z * k)), Y, Y @ Vector((0, 0, 1)))
            self.air[side] = (lift, pit)

    def ankle(self, side, heel):
        lift, pit = self.air[side]
        A, Rf = super().ankle(side, min(heel, pit))
        return (A + Vector((0.0, lift, 0.0)) if lift > 0.0 else A), Rf

    def planted(self, side):
        return self.air[side][0] <= 1e-5

    def hang(self, ps, c):
        """Руки висят, как в logpair.Rig; правая (в ней топор) отведена от бедра на CARRY_OUT сильнее: топорище в
        опущенной руке не трёт бедро и полу."""
        super().hang(ps, c)
        Qa = G.Rx(-2.0 - c["arm_r"]) @ G.Rz(81.0 - CARRY_OUT) @ S.rot((-1, 0, 0), 12.0).to_matrix()
        ps.set_delta("RightUpperArm", Qa.to_quaternion())
        ps.set_delta("RightLowerArm", G.Ry(14.0).to_quaternion())
        ps.set_delta("RightHand", (G.Ry(3.0) @ G.Rz(8.0)).to_quaternion())

    def support_poly(self, heel_l=0.0, heel_r=0.0):
        pts = []
        for side, hl in ((+1, min(heel_l, self.air[+1][1])), (-1, min(heel_r, self.air[-1][1]))):
            if not self.planted(side):
                continue
            A0, Y, _ = self.feet[side]
            cs = L.sole_corners(A0, Y, self.k)
            pts += cs[2:] if hl < -1.0 else cs
        return L.hull(pts)


# ---------------------------------------------------------------- удар
def vrot(axis, deg):
    return Matrix.Rotation(deg * D2R, 3, axis)


class Strike:
    """Удар: в миг удара середина лезвия — в точке N, лезвие идёт по b (в дерево), топорище u ⟂ b. Замах — поворот топора
    назад вокруг w = u × b на back градусов; кисти идут по дуге вокруг pivot на долю kappa (запястья «взведены»)."""

    def __init__(self, N, b, h_pref, back, pivot, kappa=0.55, dyn=None):
        b = Vector(b).normalized()
        h = Vector(h_pref)
        u = (h - b * h.dot(b)).normalized()
        self.N, self.b, self.u, self.w = Vector(N), b, u, u.cross(b)
        self.A = Matrix((u, b, self.w)).transposed()
        self.O = self.N - self.A @ EDGE_MID
        self.H = self.O + u * SM
        self.back, self.pivot, self.kappa, self.dyn = back, Vector(pivot), kappa, dyn

    def pv(self, ps):
        """Подвижная ось замаха (dyn): правое плечо ("r") или середина плеч ("c") в этом кадре; иначе — неподвижная."""
        if self.dyn is None or ps is None:
            return self.pivot
        r = ps.pos("RightUpperArm")
        return r if self.dyn == "r" else 0.5 * (r + ps.pos("LeftUpperArm"))

    def at(self, phi, ps=None):
        """Кисти — по дуге вокруг оси на долю kappa поворота топора. Ось подвижная — кисти идут за плечом, и если в миг
        удара рука доставала, достаёт и на замахе."""
        H = self.pv(ps) + vrot(self.w, self.kappa * phi) @ (self.H - self.pivot)
        A = vrot(self.w, phi) @ self.A
        return H - A @ Vector((SM, 0.0, 0.0)), A

    def cock(self, ps=None):
        return self.at(self.back, ps)

    def hit(self):
        return self.O.copy(), self.A.copy()

    def swing(self, tau, ps=None):
        """Разгон к удару: φ = back·(1 − τ²) — быстрее всего в миг удара."""
        return self.at(self.back * (1.0 - tau * tau), ps)

    def pulled(self, deg=-14.0, back=0.05, ps=None):
        O, A = self.at(deg, ps)
        if isinstance(back, tuple):                  # сдвиг в мире (x, y, z)
            return O + Vector(back), A
        return O - self.b * back, A


def blend(P0, P1, s, bump=None):
    """Между двумя положениями топора: середина хвата — по прямой (и по дуге bump), поворот — по кратчайшей дуге."""
    (O0, A0), (O1, A1) = P0, P1
    v = Vector((SM, 0.0, 0.0))
    H0, H1 = O0 + A0 @ v, O1 + A1 @ v
    q0, q1 = A0.to_quaternion(), A1.to_quaternion()
    if q0.dot(q1) < 0.0:
        q1 = -q1
    A = q0.slerp(q1, s).to_matrix()
    H = H0.lerp(H1, s)
    if bump is not None:
        H = H + Vector(bump) * math.sin(math.pi * s)
    return H - A @ v, A


class Track:
    """Путь топора: отрезки (t0, t1, вид, данные): hold — положение; blend — (из, в, дуга); swing — Strike. Положение —
    (O, A) или "carry" (топор в опущенной правой руке — из позы тела)."""

    def __init__(self, segs):
        self.segs = segs

    def at(self, t, ctx):
        seg = self.segs[-1]
        for sg in self.segs:
            if t <= sg[1] + 1e-9:
                seg = sg
                break
        t0, t1, kind, d = seg
        s = 1.0 if t1 <= t0 else min(1.0, max(0.0, (t - t0) / (t1 - t0)))
        def pick(P):
            if isinstance(P, str):
                return ctx["carry"]
            if P[0] == "rel":                                       # вместе с тазом
                return P[1] + ctx["anchor"], P[2]
            if P[0] == "dyn":                                       # доля замаха удара — за плечом
                return P[1].pulled(P[2], P[3], ctx.get("ps"))
            if P[0] == "src":                                       # топор кадра 0 клипа, из которого начинаем
                return P[1].frame(0)[1]["axe"]
            return P
        if kind == "hold":
            return pick(d)
        if kind == "swing":
            return d.swing(s, ctx.get("ps"))
        P0, P1, bump = d
        if kind == "out":                                           # из реза — сразу, к цели — плавно: тело не догоняет
            return blend(pick(P0), pick(P1), 1.0 - (1.0 - s) ** 2, bump)   # топор, что ещё внизу у ног
        return blend(pick(P0), pick(P1), G.smoothstep(0.0, 1.0, s), bump)


def keys(spec):
    return L.keys(spec)


def head_angles(eye, target):
    d = Vector(target) - Vector(eye)
    return math.degrees(math.atan2(d.x, d.z)), math.degrees(math.atan2(-d.y, math.hypot(d.x, d.z)))


# ---------------------------------------------------------------- дотяг рук
REACH_M = 0.015          # держащее запястье ближе к плечу, чем длина руки, на 1,5 см: локоть не встаёт в струну
FIT_M, FIT_BAL = 0.035, 0.03   # поза удара: запас дотяга и центра масс над опорой


def _to_ball(x, c, rho):
    d = x - c
    n = d.length
    return x.copy() if n <= rho else c + d * (rho / n)


def reach_shift(balls, iters=40):
    """Наименьший сдвиг топора δ, при котором каждое держащее запястье дотягивается: δ в каждом шаре (c, ρ), c — плечо
    минус запястье по пути топора, ρ — длина руки без запаса. Проекция нуля на пересечение шаров — чередующиеся
    проекции Дейкстры; без случайности, непрерывно по времени."""
    x = Vector((0.0, 0.0, 0.0))
    if len(balls) == 1:
        return _to_ball(x, *balls[0])
    inc = [Vector((0.0, 0.0, 0.0)) for _ in balls]
    for _ in range(iters):
        for i, (c, rho) in enumerate(balls):
            y = _to_ball(x + inc[i], c, rho)
            inc[i] = x + inc[i] - y
            x = y
    return x


def fit_pose(w, t, c, wrists, steps, axe=None, rounds=18, more=()):
    """Таз и корпус к удару: каналы steps (имя -> начальный шаг) от c так, чтобы запястья wrists {сторона: (точка,
    поворот кисти)} были ближе к плечам, чем длина руки без FIT_M, центр масс тела с топором axe (O, A) — над опорой с
    запасом FIT_BAL, топор и положения more (топор выходит, а тело ещё в позе удара) — не ближе AXE_CLEAR + 4 мм к
    коже по зазору со знаком, а каналы — как можно ближе к заданным. Покоординатный спуск без случайности.
    -> {канал: поправка}."""
    _, feet = w.chan(t)
    w.rig.set_feet(feet)
    rho = w.rig.A1 + w.rig.A2 - FIT_M
    sup = w.rig.support_poly(c["heel_l"], c["heel_r"])

    def cost(cc):
        ps = w.rig.body(cc)
        e = 0.0
        poles = w.poles(cc)
        for side, (wp, Gr) in wrists.items():
            sh = ps.pos(("Left" if side > 0 else "Right") + "UpperArm")
            e += 1e5 * max(0.0, (wp - sh).length - rho) ** 2
            w.rig.arm_to(ps, side, wp, poles[side], Gr)
        if axe is not None:
            M = axe[1].to_4x4()
            M.translation = axe[0]
            com = L.total_com(ps, AxeMass, M)
            e += 1e5 * max(0.0, FIT_BAL - L.support_margin(sup, com.x, com.z)) ** 2
            if CLEAR is not None:                                  # топор в миг удара не у своего тела
                for Ox, Ax in (axe,) + tuple(more):
                    e += 1e5 * max(0.0, AXE_CLEAR + 0.004 - axe_gap(ps, Ox, Ax, *CLEAR, signed=True)[4]) ** 2
        for n, st in steps.items():
            e += ((cc[n] - c[n]) / (2.0 * st)) ** 2
        return e

    cur, best = dict(c), cost(c)
    stp = dict(steps)
    for _ in range(rounds):
        for n in steps:
            for sgn in (1.0, -1.0):
                tr = dict(cur)
                tr[n] = cur[n] + sgn * stp[n]
                e = cost(tr)
                if e < best - 1e-12:
                    cur, best = tr, e
                    break
        stp = {n: v * 0.75 for n, v in stp.items()}
    return {n: cur[n] - c[n] for n in steps}, best


def feet_steps(t, start, steps, lift=0.055):
    """Стопы по шагам [(t0, t1, сторона, из (x, z, ψ), в (x, z, ψ))]: стопа в воздухе встаёт на плюсну, поднимается и
    ставится; вне шагов стоит. -> {сторона: (x, z, ψ, подъём, наклон у плюсны)}."""
    cur = {s: (x, z, psi, 0.0, 0.0) for s, (x, z, psi) in start.items()}
    for t0, t1, sd, a, b in steps:
        if t >= t1:
            cur[sd] = (b[0], b[1], b[2], 0.0, 0.0)
        elif t > t0:
            s = (t - t0) / (t1 - t0)
            m = G.smoothstep(0.10, 0.90, s)
            cur[sd] = (a[0] + (b[0] - a[0]) * m, a[1] + (b[1] - a[1]) * m, a[2] + (b[2] - a[2]) * m,
                       lift * G.bump(s, 1.6, 2.0), -10.0 * G.bump(s, 1.2, 2.5))
    return cur


def step_weights(t, steps):
    """Вес на опорной ноге, пока другая в шаге: {сторона: доля}."""
    w = {+1: 0.5, -1: 0.5}
    for t0, t1, sd, a, b in steps:
        if t0 < t < t1:
            s = (t - t0) / (t1 - t0)
            w[-sd] = 0.5 + 0.38 * math.sin(math.pi * s)
            w[sd] = 1.0 - w[-sd]
    return w


# ---------------------------------------------------------------- топор не трёт своё тело
AXE_CLEAR = 0.030        # топор от кожи (без кистей и предплечий) не ближе, м: проверка — 2 см, 1 см — запас расчёта
CLEAR_WIN = 5            # кадров: отвод топора нарастает и спадает плавно
YIELD = 0.7              # доля отвода по горизонтали, которую берёт тело: таз назад, наклон корпуса — плечи на месте


CLEAR = None             # (logpair.Skin, маска без кистей и предплечий) — даёт сборка: поза удара с зазором до кожи


BONE_TO = dict(Hips="Spine", Spine="Chest", Chest="UpperChest", UpperChest="Neck", Neck="Head",
               LeftUpperLeg="LeftLowerLeg", RightUpperLeg="RightLowerLeg", LeftLowerLeg="LeftFoot",
               RightLowerLeg="RightFoot", LeftUpperArm="LeftLowerArm", RightUpperArm="RightLowerArm",
               LeftShoulder="LeftUpperArm", RightShoulder="RightUpperArm", LeftFoot="LeftToes", RightFoot="RightToes")


# ---------------------------------------------------------------- топор — кожа: мера до поверхности (§16)
# До 06.12 мера брала точки топора и вершины кожи (сборка) или вершины топора и вершины кожи (проверка по GLB): на бедре
# вершины кожи редки, у топорища вершины только на концах — торец топорища за правой кистью касался бедра (0 мм), а мера
# давала 8,6 и 21,3 мм (досмотр 06.12). Теперь и сборка, и проверка меряют поверхность до поверхности одним способом.
def tri_split(T, maxe):
    """Кусочки треугольника T (3, 3) делением длинной стороны пополам, пока стороны не короче maxe -> [барицентры (3, 3)]."""
    out, stack = [], [np.eye(3)]
    while stack:
        b = stack.pop()
        p = b @ T
        e = [float(np.linalg.norm(p[(i + 1) % 3] - p[i])) for i in range(3)]
        i = int(np.argmax(e))
        if e[i] <= maxe:
            out.append(b)
            continue
        m = 0.5 * (b[i] + b[(i + 1) % 3])
        j = (i + 2) % 3
        stack += [np.array([b[i], m, b[j]]), np.array([m, b[(i + 1) % 3], b[j]])]
    return out


def mesh_tris(mbs):
    """Треугольники частей подряд (номера вершин — как в logpair.Skin из тех же частей): веер по каждой грани."""
    out, off = [], 0
    for mb in mbs:
        for f in mb.F:
            out += [(f[0] + off, f[k] + off, f[k + 1] + off) for k in range(1, len(f) - 1)]
        off += len(mb.V)
    return np.array(out, dtype=int)


class AxeSurf:
    """Поверхность топора частыми точками: участки не длиннее coarse (центр, радиус) и точки не дальше fine внутри.
    Точка — барицентр в своей грани: топор жёсткий, в позе точка — b @ Va[грань], те же места, что на сетке GLB."""

    def __init__(self, V, tris, coarse=0.03, fine=0.0025):
        V, self.tris = np.asarray(V, float), np.asarray(tris, int)
        self.V = V
        pt, pb, pr, ft, fb, rng = [], [], [], [], [], []
        for t, f in enumerate(self.tris):
            T = V[f]
            for b in tri_split(T, coarse):
                c = b.mean(0)
                pt.append(t)
                pb.append(c)
                pr.append(max(float(np.linalg.norm((bb - c) @ T)) for bb in b))
                pts = []
                for q in tri_split(b @ T, fine):
                    pts += [row @ b for row in q] + [q.mean(0) @ b]
                pts = np.unique(np.round(np.array(pts), 9), axis=0)
                rng.append((len(fb), len(fb) + len(pts)))
                fb += list(pts)
                ft += [t] * len(pts)
        self.pt, self.pb, self.pr = np.array(pt), np.array(pb), np.array(pr)
        self.ft, self.fb, self.rng = np.array(ft), np.array(fb), rng

    def gap(self, Va, Pb, tri_b, reach=0.12, signed=False):
        """Наименьшее расстояние от поверхности топора (вершины в позе Va) до граней кожи tri_b (вершины Pb) и от вершин
        кожи до граней топора -> (м, точка топора, точка кожи, номер вершины кожи у точки кожи) или (9, None, …).
        signed — ещё (глубина самой глубокой точки внутри со знаком минус, нормаль кожи у неё): центр участка внутри
        тела или под подолом, если ближайшая точка кожи — внутри грани (направление на неё вдоль нормали, SIGN_COS):
        у ребра и вершины нормаль одной из граней знак не решает. Глубже DEEP_M не верим; не вошёл — (9, None)."""
        lo, hi = Va.min(0) - reach, Va.max(0) + reach
        near = np.all((Pb >= lo) & (Pb <= hi), axis=1)
        kt = tri_b[near[tri_b].any(1)] if near.any() else tri_b[:0]
        if not len(kt):
            return (9.0, None, None, None) + (((9.0, None),) if signed else ())
        used = np.unique(kt)
        rm = np.full(len(Pb), -1)
        rm[used] = np.arange(len(used))
        bvh = BVHTree.FromPolygons(Pb[used].tolist(), rm[kt].tolist())
        T = Va[self.tris]                                              # (грани, 3, 3)
        C = np.einsum("pk,pkj->pj", self.pb, T[self.pt])
        cand = []
        deep = (9.0, None)
        for i, c in enumerate(C):
            loc, nor, _, d = bvh.find_nearest(c.tolist(), 1.0)
            if loc is not None:
                cand.append((d - self.pr[i], i))
                if signed and 1e-4 < d < DEEP_M and -d < deep[0] and (Vector(c.tolist()) - loc).dot(nor) < -SIGN_COS * d:
                    deep = (-d, np.array(nor))
        cand.sort()
        best = (9.0, None, None, None)
        for lb, i in cand:
            if lb >= best[0]:
                break
            a, b_ = self.rng[i]
            F = np.einsum("pk,pkj->pj", self.fb[a:b_], T[self.ft[a:b_]])
            for p in F:
                loc, _, fi, d = bvh.find_nearest(p.tolist(), best[0])
                if loc is not None and d < best[0]:
                    f = kt[fi]
                    vi = int(f[int(np.argmin(np.linalg.norm(Pb[f] - np.array(loc), axis=1)))])
                    best = (d, p.copy(), np.array(loc), vi)
        # вершины кожи — до граней топора (острые места кожи у плоской грани топора)
        abvh = BVHTree.FromPolygons(Va.tolist(), self.tris.tolist())
        for vi in used:
            loc, _, _, d = abvh.find_nearest(Pb[vi].tolist(), best[0])
            if loc is not None and d < best[0]:
                best = (d, np.array(loc), Pb[vi].copy(), int(vi))
        return best + ((deep,) if signed else ())


_SURF = {}


def axe_surf(height=S.REF_H):
    """Поверхность топора в его осях (s вдоль топорища, β к лезвию, ω поперёк) — из той же сетки, что идёт в GLB."""
    if height not in _SURF:
        mb = axe_mesh(False, height)
        M, gr, _ = hand_frame(-1)
        RWi = S.rest_world(height)["RightHand"].inverted()
        Mi = M.inverted()
        V = np.array([tuple(Mi @ ((RWi @ Vector(p)) - gr)) for p in mb.V]) + np.array([AXE["s_r"], 0.0, 0.0])
        _SURF[height] = AxeSurf(V, mesh_tris([mb]))
    return _SURF[height]


def skin_tris(skin, keep):
    """Грани кожи без кистей и предплечий (все три вершины в keep): skin.tri ставит сборка (mesh_tris тех же частей)."""
    key = id(keep)
    if getattr(skin, "_tri_key", None) != key:
        skin._tri_keep = skin.tri[keep[skin.tri].all(1)]
        skin._tri_key = key
    return skin._tri_keep


DEEP_M = 0.10            # глубже по нормали ближайшей грани «внутри» не бывает: тело и подол тоньше — там знак врёт
SIGN_COS = 0.9           # «внутри» — только если до кожи почти по нормали грани: ближайшая точка не на ребре


def axe_gap(ps, O, A, skin, keep, signed=False):
    """Наименьшее расстояние от поверхности топора до поверхности кожи (без кистей и предплечий) -> (м, точка топора,
    точка кожи, кость ближайшей вершины кожи). signed — ещё зазор со знаком и нормаль кожи: вошедший в тело или под
    подол топор — минус глубина самой глубокой точки, иначе то же расстояние. Беззнаковая мера у самой поверхности
    глубины не знает — подбору позы и отводу без знака некуда идти (досмотр 06.12: торец под подолом, хвост в паху)."""
    surf = axe_surf()
    Va = np.array(O) + surf.V @ np.array(A).T
    r = surf.gap(Va, skin.points(ps), skin_tris(skin, keep), signed=signed)
    d, Pi, Qj, vi = r[:4]
    bone = None if vi is None else str(skin.dom[vi])
    if not signed:
        return d, Pi, Qj, bone
    sg, nrm = r[4]
    return d, Pi, Qj, bone, (sg if nrm is not None else d), nrm


def out_of_body(ps, Pi, Qj, bone, need):
    """Сдвиг точки топора Pi наружу от тела на зазор need, направление — от оси кости (отрезок кость — следующая). Точка
    снаружи (от оси не ближе точки кожи Qj) — на недостачу need − |Pi − Qj|: так верно и у подола, что висит в стороне
    от оси бедра. Вошедшая в тело — на глубину по радиусу Qj от той же оси."""
    a = ps.pos(bone)
    b = ps.pos(BONE_TO[bone]) if bone in BONE_TO else a + Vector((0.0, 0.1, 0.0))
    ab = b - a
    def foot(p):
        t = max(0.0, min(1.0, (p - a).dot(ab) / max(1e-9, ab.dot(ab))))
        return a + ab * t
    P, Q = Vector(Pi), Vector(Qj)
    rp = P - foot(P)
    if rp.length < 1e-6:
        return Vector((0.0, 0.0, 0.0))
    rq = (Q - foot(Q)).length
    if rp.length >= rq - 0.005 and rp.length > 1e-6:               # снаружи: от оси, на недостачу настоящего зазора
        return rp.normalized() * max(0.0, need - (P - Q).length)
    gap = rp.length - rq                          # минус — точка топора глубже кожи
    return rp.normalized() * max(0.0, need - gap)


# ---------------------------------------------------------------- общее для клипов
class Worker:
    """Тело — logpair.Rig (таз, корпус, голова по каналам, ноги точным решением), топор — по Track, правая рука держит топор
    (кисть по топорищу), левая — точным решением к своему месту на топорище, когда lw = 1."""
    T, loop, v, name = 1.0, False, 0.0, ""
    yield_ = YIELD               # в отходе и раскряжёвке тело не уступает: там шаги, таз нужен над опорой
    hold = 3                     # кадров лезвие в дереве после удара: отвод в них молчит

    def __init__(self, stance, height=S.REF_H):
        self.rig = StepRig(stance, height)
        self.N = int(round(self.T * FPS))
        self.MR, self.gR, _ = hand_frame(-1)
        self.ML, self.gL, _ = hand_frame(+1)
        self.events = []
        self.targets = []            # [(кадр, точка, нормаль наружу или None)] — где лезвие в миг удара
        self.push = {}               # кадр -> отвод топора от тела (clear_body)
        self.give = {}               # кадр -> сдвиг таза от топора (clear_body)

    def carry(self, ps):
        Wr, Gh, _ = self.rig.hang_state(ps, -1)
        A = Gh @ self.MR
        return Wr + Gh @ self.gR - A @ Vector((AXE["s_r"], 0.0, 0.0)), A

    def grips(self, O, A):
        GR = A @ self.MR.transposed()
        GL = A @ self.ML.transposed()
        return ((O + A @ Vector((AXE["s_r"], 0, 0)) - GR @ self.gR, GR),
                (O + A @ Vector((AXE["s_l"], 0, 0)) - GL @ self.gL, GL))

    def axe_actual(self, ps):
        Gh = ps.G["RightHand"]
        A = Gh @ self.MR
        return ps.pos("RightHand") + Gh @ self.gR - A @ Vector((AXE["s_r"], 0, 0)), A

    def poles(self, c):
        Rt = G.Ry(c["turn"] + c["yaw"])
        return {-1: Rt @ Vector((-0.75, -0.55, -0.15)), +1: Rt @ Vector((0.55, -0.80, 0.25))}

    def arms(self, ps, O, A, lw, poles):
        (wr, GR), (wl, GL) = self.grips(O, A)
        self.rig.arm_to(ps, -1, wr, poles[-1], GR)
        if lw <= 0.0:
            return None
        if lw < 1.0:
            w0, h0, p0 = self.rig.hang_state(ps, +1)
            wl = w0.lerp(wl, lw) - GL.col[2] * (0.06 * G.bump(lw, 2.0, 0.5))
            GL = S.frame_from(LP.vslerp(h0.col[1], GL.col[1], lw), LP.vslerp(h0.col[2], GL.col[2], lw))
            self.rig.arm_to(ps, +1, wl, p0.lerp(poles[+1].normalized(), lw), GL)
            return None
        self.rig.arm_to(ps, +1, wl, poles[+1], GL)
        return GR.transposed() @ (wl - wr)                # левое запястье в осях правой кисти — для проверки хвата

    def shift(self, t):
        return 0.0

    def reach(self, ps, O, A, lw):
        """Топор туда, куда достают руки: если держащее запястье по пути топора дальше длины руки, топор сдвигается к
        плечам на наименьшее δ (левая — по мере того, как берёт топорище). В миг удара δ = 0 — это ловит blade."""
        (wr, _), (wl, _) = self.grips(O, A)
        rho = self.rig.A1 + self.rig.A2 - REACH_M
        cr = (ps.pos("RightUpperArm") - wr, rho)
        d = reach_shift([cr])
        if lw > 0.0:
            d = d.lerp(reach_shift([cr, (ps.pos("LeftUpperArm") - wl, rho)]), G.smoothstep(0.0, 1.0, lw))
        return d

    def frame(self, f):
        t = f / FPS
        c, feet = self.chan(t)
        y = self.give.get(f) if self.yield_ > 0.0 else None
        if y is not None:                           # тело уступает топору: таз назад, корпус наклоняется
            c = dict(c, hx=c["hx"] - y.x, hz=c["hz"] - y.z,
                     flex=c["flex"] + math.degrees(math.hypot(y.x, y.z) / (0.45 * self.rig.k)))
        self.rig.set_feet(feet)
        ps = self.rig.body(c)
        O, A = self.track.at(t, dict(carry=self.carry(ps), anchor=Vector((c["hx"], 0.0, c["hz"])), ps=ps))
        lw = self.lw(t)
        O = O + self.push.get(f, Vector((0.0, 0.0, 0.0)))
        dO = self.reach(ps, O, A, lw)
        O = O + dO
        hold = self.arms(ps, O, A, lw, self.poles(c))
        Oa, Aa = self.axe_actual(ps)
        sup = self.rig.support_poly(c["heel_l"], c["heel_r"])
        both = self.rig.planted(+1) and self.rig.planted(-1)
        dz = self.shift(t)                                # клип на месте: мир уезжает назад
        if dz:
            ps.hips_pos = ps.hips_pos - Vector((0.0, 0.0, dz))
        info = dict(hold=hold, axe=(Oa - Vector((0, 0, dz)), Aa), both=both, sup=sup, com_shift=dz, reach=dO.length)
        return ps, info

    def clear_body(self, skin, keep, rounds=4):
        """Движущееся не входит в стоящее (§16): топор не ближе AXE_CLEAR к своей коже (skin — logpair.Skin, keep — без
        кистей и предплечий). По кадрам — наименьшее расстояние от поверхности топора до кожи (axe_gap); недостача — сдвиг
        топора от тела, по времени — плавно (окно CLEAR_WIN), руки берут топор там же. В миг удара и пока лезвие в дереве
        топор стоит: там поза удара (fit_pose). Несколько кругов: сдвиг меняет руки."""
        n = self.N + 1
        hits = [f for f, _, _ in self.targets]

        def calm(f):                             # в миг удара и пока лезвие в дереве отвода нет: там поза удара
            dmin = min([abs(f - h) if f < h else max(0, f - h - self.hold) for h in hits] + [99])
            return G.smoothstep(0.0, 3.0, dmin)
        for _ in range(rounds):
            raw = []
            for f in range(n):
                ps, inf = self.frame(f)
                d, Pi, Qj, bone, sg, nrm = axe_gap(ps, *inf["axe"], skin, keep, signed=True)
                v = Vector((0.0, 0.0, 0.0))
                if nrm is not None:                 # вошёл в тело или под подол: наружу по нормали кожи
                    v = Vector(nrm.tolist()) * (AXE_CLEAR - sg)
                elif d < AXE_CLEAR:
                    v = out_of_body(ps, Pi, Qj, bone, AXE_CLEAR)
                raw.append(v)
            if self.loop:
                raw[-1] = raw[0]
            for f in range(n):
                best = Vector((0.0, 0.0, 0.0))
                for j in range(-CLEAR_WIN, CLEAR_WIN + 1):
                    g_ = f + j
                    if self.loop:
                        g_ %= n - 1
                    elif g_ < 0 or g_ >= n:
                        continue
                    c = raw[g_] * math.cos(0.5 * math.pi * j / (CLEAR_WIN + 1)) ** 2
                    if c.length > best.length:
                        best = c
                best = best * calm(f)
                if best.length > 0.0:
                    hb = Vector((best.x, 0.0, best.z)) * self.yield_
                    self.give[f] = self.give.get(f, Vector((0.0, 0.0, 0.0))) + hb
                    self.push[f] = self.push.get(f, Vector((0.0, 0.0, 0.0))) + best - hb
            if self.loop and 0 in self.push:
                self.push[n - 1] = self.push[0].copy()
            if self.loop and 0 in self.give:
                self.give[n - 1] = self.give[0].copy()

    def poses(self):
        out = [self.frame(f) for f in range(self.N + 1)]
        if self.loop:
            out[-1] = out[0]
        return out


def chan_from(spec_keys, t, base=None):
    c = dict(LP.NEUTRAL if base is None else base)
    for n, k in spec_keys.items():
        c[n] = k(t)
    return c


# ---------------------------------------------------------------- валка
STANCE_FELL = {+1: (0.15, 0.13, 28.0), -1: (-0.17, -0.17, -12.0)}
D_IN = Vector((1.0, 0.0, 0.25)).normalized()           # внутрь ствола в точке клина (по горизонтали)
T_TAN = Vector((-D_IN.z, 0.0, D_IN.x))                  # вдоль поверхности, вперёд
N_XZ = (0.11, 0.80)                                    # точка клина от Root (x, z)
BLOW = 32                                              # кадров на удар; петля — два удара


def fell_strikes():
    hi = Strike((N_XZ[0], H_HI, N_XZ[1]), D_IN * math.cos(40 * D2R) - Vector((0, 1, 0)) * math.sin(40 * D2R),
                T_TAN - Vector((0, 0.30, 0)), -150.0, (-0.10, 1.28, 0.06), dyn="c")
    lo = Strike((N_XZ[0], H_LO, N_XZ[1]), D_IN * math.cos(12 * D2R) + Vector((0, 1, 0)) * math.sin(12 * D2R),
                T_TAN - Vector((0, 0.45, 0)), -125.0, (-0.12, 1.18, 0.06), dyn="c")
    return hi, lo


def blow_segs(f0, prev, st, bump, out="blend", pull=(-14.0, 0.05)):
    """Отрезки одного удара от кадра f0: замах (12), вершина (2), удар (9), топор в дереве (3), вынуть (4), ждать (2)."""
    s = lambda f: (f0 + f) / FPS                    # noqa: E731
    ck = ("dyn", st, st.back, 0.0) if st.dyn else st.cock()
    pl = ("dyn", st) + tuple(pull) if st.dyn else st.pulled(*pull)
    return [(s(0), s(12), "blend", (prev, ck, bump)), (s(12), s(14), "hold", ck),
            (s(14), s(23), "swing", st), (s(23), s(26), "hold", st.hit()),
            (s(26), s(30), out, (st.hit(), pl, None)), (s(30), s(32), "hold", pl)]


class Chop(Worker):
    """anm_fell_chop-loop: стоит боком к стволу (ствол впереди слева), левая нога к стволу, правая отставлена. Удар сверху
    наискось (лезвие идёт на 40° вниз) в верх клина и удар снизу (на 12° вверх) в низ клина. Замах из-за правого плеча:
    корпус уходит вправо на 40°, вес на правую ногу; в удар — корпус влево и вперёд, вес на левую."""
    T, loop, name = 2 * BLOW / FPS, True, "anm_fell_chop"

    def __init__(self, height=S.REF_H):
        super().__init__(STANCE_FELL, height)
        self.hi, self.lo = fell_strikes()
        bump = (-0.10, 0.08, 0.04)
        self.track = Track(blow_segs(0, ("dyn", self.lo, -14.0, 0.05), self.hi, bump)
                           + blow_segs(BLOW, ("dyn", self.hi, -14.0, 0.05), self.lo, bump))
        b = BLOW / FPS
        p = lambda f: f / FPS                       # noqa: E731
        spec = dict(
            turn=[(0, 0.0), (p(12), -40.0), (p(14), -40.0), (p(23), 12.0), (p(30), 6.0), (b, 4.0), (b + p(12), -42.0),
                  (b + p(14), -42.0), (b + p(23), 10.0), (b + p(30), 0.0), (2 * b, 0.0)],
            yaw=[(0, 0.0), (p(13), -10.0), (p(23), 5.0), (p(30), 2.0), (b + p(13), -10.0), (b + p(23), 5.0), (2 * b, 0.0)],
            flex=[(0, 30.0), (p(12), 8.0), (p(14), 8.0), (p(23), 26.0), (p(30), 22.0), (b + p(12), 14.0),
                  (b + p(14), 14.0), (b + p(23), 36.0), (b + p(30), 30.0), (2 * b, 30.0)],
            side=[(0, 2.0), (p(13), -6.0), (p(23), 4.0), (b + p(13), -4.0), (b + p(23), 3.0), (2 * b, 2.0)],
            hx=[(0, 0.020), (p(13), -0.030), (p(23), 0.030), (p(30), 0.020), (b + p(13), -0.030), (b + p(23), 0.035),
                (2 * b, 0.020)],
            hz=[(0, 0.030), (p(13), -0.050), (p(23), 0.050), (p(30), 0.030), (b + p(13), -0.040), (b + p(23), 0.060),
                (2 * b, 0.030)],
            hy=[(0, 0.83), (p(13), 0.89), (p(23), 0.84), (p(30), 0.86), (b + p(13), 0.86), (b + p(23), 0.79),
                (2 * b, 0.83)],
            clav_r=[(0, 0.0), (p(13), 10.0), (p(23), 2.0), (b + p(13), 8.0), (b + p(23), 2.0), (2 * b, 0.0)],
            heel_r=[(0, 0.0, 0), (p(19), 0.0, 0), (p(23), -6.0), (p(28), 0.0, 0), (b + p(19), 0.0, 0), (b + p(23), -6.0),
                    (b + p(28), 0.0, 0), (2 * b, 0.0, 0)],
        )
        self.ch = {n: keys(v) for n, v in spec.items()}
        mid = Vector((N_XZ[0], 0.5 * (H_HI + H_LO), N_XZ[1]))
        self.look = head_angles((0.0, 1.58, 0.06), mid)
        self.fit = []
        for st, f in ((self.hi, 23), (self.lo, BLOW + 23)):       # таз и корпус к удару; ось замаха — середина плеч
            t = f / FPS
            c, _ = self.chan(t)
            (wr, GR), (wl, GL) = self.grips(*st.hit())
            d, e = fit_pose(self, t, c, {-1: (wr, GR), +1: (wl, GL)}, FIT_STEPS, axe=st.hit())
            self.fit.append((f, {n: round(v, 3) for n, v in d.items()}, round(e, 3)))
            for n, dv in d.items():
                spec[n] = [(k[0], k[1] + dv) + tuple(k[2:]) if abs(k[0] - t) < 1e-9 else k for k in spec[n]]
            self.ch = {n: keys(v) for n, v in spec.items()}
            c, feet = self.chan(t)
            self.rig.set_feet(feet)
            st.pivot = st.pv(self.rig.body(c))
        for st, f, nm in ((self.hi, 23, "hi"), (self.lo, BLOW + 23, "lo")):
            self.events.append(dict(type="chop", t=round(f / FPS, 4), frame=f, notch=nm,
                                    blade_point=[round(x, 4) for x in st.N], blade_dir=[round(x, 4) for x in st.b]))
            self.targets.append((f, st.N.copy(), -D_IN))

    def chan(self, t):
        c = chan_from(self.ch, t)
        c.update(head_yaw=self.look[0], look=min(50.0, self.look[1]), clav_l=-3.0, heel_l=0.0)
        return c, {s: (x, z, psi, 0.0, 0.0) for s, (x, z, psi) in STANCE_FELL.items()}

    def lw(self, t):
        return 1.0


# ---------------------------------------------------------------- место у дерева и падение
def tree_place(kind):
    """Ось ствола и падение в осях Root первого (a): C — ось у земли, F — куда падает (наружу из его клина).
    В осях дерева (+Z — падение, +X — левее, начало — ось ствола у земли): Root первого и второго, их поворот."""
    R = r_mid(kind)
    C = Vector((N_XZ[0], 0.0, N_XZ[1])) + D_IN * R
    F = -D_IN
    psi = -math.degrees(math.atan2(F.x, F.z))
    a = G.Ry(psi) @ (-C)
    return dict(R=R, C=C, F=F, psi=psi, a_root=Vector((a.x, 0.0, a.z)), b_root=Vector((-a.x, 0.0, -a.z)))


def escape(C, F):
    """Путь отхода: 45° назад от линии падения, в свою сторону. -> единичный вектор (оси Root)."""
    P = -C
    lat = P - F * P.dot(F)
    lat.y = 0.0
    r = lat.normalized() - F
    r.y = 0.0
    return r.normalized()


FALL_N = 6                        # приставных шагов: короткие — бедро не выходит из-под подола
FALL_STEP = (0.10, 0.21)          # начало шагов, длительность шага
FALL_D = 1.30                     # отход, м
FALL_LIFT = 0.032                 # стопа в приставном шаге поднята невысоко: бедро не выходит из-под подола
FALL_BACK = 0.45                  # доля поворота таза спиной к пути отхода на шагах
FALL_ARC = (-0.04, 0.04, 0.14)    # топор в опущенную руку — дугой вперёд, мимо бедра
FALL_GO = 0.10 + 6 * 0.21 + 0.05  # своё «отошёл»: дерево трогается, когда отошёл второй


class Fall(Worker):
    yield_ = 0.0

    """anm_fell_fall_a / _b: из позы кадра 0 валки. Топор из клина — в опущенную правую руку, левая отпускает; четыре
    приставных шага по пути отхода (стопы не перекрещиваются), поворот к дереву; смотрит на дерево: до падения — на ствол,
    потом — на середину падающего ствола. who: a — клин (дерево падает от него вправо назад), b — подруб."""

    def __init__(self, who, chop, kind="pine", height=S.REF_H):
        pl = tree_place(kind)
        self.who = who
        self.C = pl["C"]
        self.F = pl["F"] if who == "a" else -pl["F"]
        self.go = FALL_GO + (BLOW / 2 / FPS if who == "a" else 0.0)    # первый начинает раньше на 17 кадров
        self.Tf, self.th, self.Lr = fall_curve(kind)
        self.T = math.ceil((self.go + self.Tf + 0.40) * FPS) / FPS
        self.name = "anm_fell_fall_" + who
        super().__init__(STANCE_FELL, height)
        self.chop = chop
        c0, _ = chop.chan(0.0)
        self.c0 = c0
        self.r = escape(self.C, self.F)
        ye = math.degrees(math.atan2(self.r.x, self.r.z)) - 180.0
        self.yaw_esc = ye + 360.0 if ye < -180.0 else ye
        P0 = Vector(((STANCE_FELL[1][0] + STANCE_FELL[-1][0]) / 2, 0.0, (STANCE_FELL[1][1] + STANCE_FELL[-1][1]) / 2))
        self.P_end = P0 + self.r * FALL_D
        land = self.C + self.F * 10.0
        yaw_t = math.degrees(math.atan2(land.x - self.P_end.x, land.z - self.P_end.z))
        self.psi = max(-80.0, min(80.0, 0.7 * yaw_t))
        Ry = G.Ry(self.psi)
        ends = {+1: self.P_end + Ry @ Vector((0.11, 0.0, -0.01)), -1: self.P_end + Ry @ Vector((-0.11, 0.0, -0.01))}
        self.ends = {s: (e.x, e.z, self.psi + (8.0 if s > 0 else -8.0)) for s, e in ends.items()}
        lead = +1 if self.r.x > 0 else -1
        st0, st1 = STANCE_FELL, self.ends
        n = FALL_N // 2                     # каждая нога — n шагов, приставные, стопы не перекрещиваются
        at = lambda s_, k: tuple(a + (b - a) * k / n for a, b in zip(st0[s_], st1[s_]))   # noqa: E731
        t0, d = FALL_STEP
        seq = [(sd, at(sd, k), at(sd, k + 1)) for k in range(n) for sd in (lead, -lead)]
        self.steps = [(t0 + i * d, t0 + (i + 1) * d, sd, a, b) for i, (sd, a, b) in enumerate(seq)]
        self.track = Track([(0.0, 0.40, "blend", (("src", chop), "carry", FALL_ARC)), (0.40, self.T, "hold", "carry")])
        self.events = [dict(type="fall_start", t=round(self.go, 4), frame=round(self.go * FPS, 3)),
                       dict(type="tree_down", t=round(self.go + self.Tf, 4), frame=round((self.go + self.Tf) * FPS, 3),
                            kind=kind)]

    def feet_at(self, t):
        return feet_steps(t, STANCE_FELL, self.steps, FALL_LIFT)

    def tree_mid(self, t):
        """Середина ствола над петлёй в осях Root (для взгляда)."""
        tt = t - self.go
        if tt <= 0.0:
            th = THETA0
        else:
            i = min(len(self.th) - 1, int(tt * FPS))
            th = self.th[i]
        hinge = self.C + self.F * 0.3 * r_mid("pine") + Vector((0, H_HINGE, 0))
        a = th * D2R
        return hinge + (Vector((0, 1, 0)) * math.cos(a) + self.F * math.sin(a)) * (0.5 * self.Lr)

    def chan(self, t):
        feet = self.feet_at(t)
        w = step_weights(t, self.steps)
        fx = sum(w[s] * feet[s][0] for s in (1, -1))
        fz = sum(w[s] * feet[s][1] for s in (1, -1))
        m = G.smoothstep(0.0, 0.30, t)
        # на шагах таз — спиной к пути отхода (шаги назад, а не вбок: бедро не выходит из-под подола), потом — к дереву
        back = FALL_BACK * self.yaw_esc * G.smoothstep(0.0, 0.25, t) * (1.0 - G.smoothstep(FALL_GO - 0.25, FALL_GO + 0.2, t))
        yaw_b = self.psi * 0.85 * G.smoothstep(FALL_GO - 0.25, 1.30 + 0.3, t) + back
        fwd = G.Ry(yaw_b) @ Vector((0.0, 0.0, 0.03))
        c = dict(LP.NEUTRAL)
        c0 = self.c0
        c.update(hx=c0["hx"] + (fx + fwd.x - c0["hx"]) * m, hz=c0["hz"] + (fz + fwd.z - c0["hz"]) * m,
                 hy=c0["hy"] + (0.885 - c0["hy"]) * G.smoothstep(0.0, 0.45, t), yaw=c0["yaw"] + (yaw_b - c0["yaw"]) * m,
                 flex=c0["flex"] + (5.0 - c0["flex"]) * G.smoothstep(0.0, 0.55, t),
                 side=c0["side"] * (1.0 - m), clav_r=c0["clav_r"] * (1.0 - m), heel_l=0.0, heel_r=0.0)
        eye = Vector((c["hx"], 1.58, c["hz"]))
        trunk = self.C + Vector((0.0, 1.4, 0.0))
        y1, l1 = head_angles(eye, trunk)
        y2, l2 = head_angles(eye, self.tree_mid(t))
        k = G.smoothstep(self.go - 0.1, self.go + 0.6, t)
        if abs(y2 - y1) > 180.0:
            y2 += 360.0 if y2 < y1 else -360.0
        hy_, lk = y1 + (y2 - y1) * k, l1 + (l2 - l1) * k
        rel = max(-70.0, min(70.0, hy_ - yaw_b))
        k0 = G.smoothstep(0.0, 0.30, t)                  # голова из позы валки — без рывка
        c.update(turn=c0["turn"] * (1.0 - m) + 0.35 * rel * m, head_yaw=c0["head_yaw"] + (yaw_b + rel - c0["head_yaw"]) * k0,
                 look=c0["look"] + (max(-25.0, min(40.0, lk)) - c0["look"]) * k0)
        return c, feet

    def lw(self, t):
        return 1.0 - G.smoothstep(0.05, 0.35, t)


# ---------------------------------------------------------------- обрубка сучьев и раскряжёвка (ствол лежит слева)
X_TR = 0.46            # ось лежачего ствола от Root, влево
R_LIMB = 0.19          # толще всего у комля (сосна 0,187): на тонком стволе лезвие бьёт по сучку чуть выше коры
R_BUCK = 0.13          # рез на 6 и 12 м (сосна 0,142 и 0,112, ель 0,122): бревно окна Ø 0,24
STANCE_LIE = {+1: (0.17, 0.20, 14.0), -1: (-0.12, -0.20, -6.0)}   # левая (к стволу) шире и носком наружу: колено
#   уходит от топорища, когда правая рука с топором внизу у левого колена
HALF = 44              # кадров на полпетли обрубки: удар до 12, три шага по 10 с 14-го
ADV = 1.5              # м за полпетли
# шаги полпетли (сторона, z из, z в): первая половина — правой, левой, правой; вторая — левой, правой, левой
LIMB_STEPS = (((-1, -0.20, 0.70), (+1, 0.20, 1.30), (-1, 0.70, 1.70)),
              ((+1, 1.30, 2.20), (-1, 1.70, 2.80), (+1, 2.20, 3.20)))
STEP_F = ((14, 24), (24, 34), (34, 44))   # первый шаг — когда топор уже вышел из реза
L_CK, L_HIT, L_UP = 3, 10, 24    # кадры полпетли: замах до 3, удар в 10, к 24 топор снова поднят
LIMB_AHEAD = 0.70      # сучок впереди середины стоп в миг удара, м: кисть с топором впереди левого колена
L_HIT_HOLD = 2         # кадров лезвие в сучке
BAL_STEPS = dict(hx=0.03, hz=0.04)   # подгонка таза на стыках шагов: только сдвиг
BAL_WIN = 6            # кадров: сдвиг таза к стыку шагов нарастает и спадает плавно
LIMB_ARC = (0.0, 0.08, 0.18)   # из реза к замаху топор идёт дугой вперёд-вверх: идущее тело его не догоняет
LIMB_READY = 0.8       # между ударами топор поднят: доля замаха следующего удара
LIMB_KAPPA = 0.75      # кисть на замахе идёт по дуге за плечом на эту долю поворота топора
FIT_STEPS = dict(hy=0.04, hx=0.04, hz=0.05, flex=8.0, turn=10.0, side=4.0, yaw=6.0)


def lie_point(R, phi, z):
    """Точка на лежачем стволе: phi — угол от верха к человеку (+) или от него (−); -> точка и нормаль наружу."""
    n = Vector((-math.sin(phi * D2R), math.cos(phi * D2R), 0.0))
    return Vector((X_TR, R, z)) + n * R, n


class Limb(Worker):
    """anm_fell_limb-loop: обрубка сучьев шагом, 3,2 с на 3 м (0,94 м/с, клип на месте). Полпетли: удар одной правой по
    сучку у ствола впереди слева (лезвие наискось вниз к вершине) и три коротких шага по 0,5 м; вторая половина — удар
    через ствол по дальней стороне. Между ударами топор поднят (доля замаха следующего удара, вместе с тазом); таз и
    корпус к удару — подгонкой позы (fit_pose). Левая рука свободна, на ударе отведена назад — топор идёт мимо неё.
    Пока бьёт, стоит на месте в мире (в клипе стопы уезжают назад со скоростью клипа)."""
    T, loop, name = 2 * HALF / FPS, True, "anm_fell_limb"
    hold = L_HIT_HOLD

    def __init__(self, height=S.REF_H):
        super().__init__(STANCE_LIE, height)
        self.v = 2 * ADV / self.T
        p = lambda f: f / FPS                       # noqa: E731
        zc = [k * ADV + 0.03 for k in range(2)]
        near, nn = lie_point(R_LIMB, 30.0, zc[0] + LIMB_AHEAD)
        far, nf = lie_point(R_LIMB, -25.0, zc[1] + LIMB_AHEAD)
        # ближний: топорище от руки вперёд-влево-вниз, лезвие ⟂ топорищу — вниз, влево в ствол и к себе (рубит, как
        # колют сверху); дальний: рука над стволом, лезвие к себе и вниз
        u_n = Vector((0.22, -0.36, 0.91)).normalized()     # почти вдоль ствола: носок лезвия входит не глубже 4 см
        b_n = Vector((0.55, -0.66, 0.47))
        b_n = b_n - u_n * u_n.dot(b_n)
        self.st = [Strike(near, b_n, u_n, -100.0, (0, 0, 0), LIMB_KAPPA, "r"),
                   Strike(far, -nf + Vector((0, 0, 0.55)), (0.45, -0.55, 0.70), -100.0, (0, 0, 0), LIMB_KAPPA, "r")]
        self.fit = []
        # по 4 ключа на полпетли: начало, замах, удар, после удара
        self.vals = [dict(turn=[0.0, -25.0, 24.0, 8.0], yaw=[0.0, -6.0, 12.0, 4.0], flex=[16.0, 18.0, 40.0, 26.0],
                          side=[0.0, -3.0, 8.0, 4.0], hy=[0.87, 0.86, 0.80, 0.84], hx=[0.0, -0.02, 0.04, 0.01],
                          hz=[zc[k], zc[k] - 0.02, zc[k] + 0.10, zc[k] + 0.14]) for k in range(2)]
        self._keys()
        for k, st in enumerate(self.st):            # таз и корпус к удару
            t = p(k * HALF + L_HIT)
            c, _ = self.chan(t)
            (wr, GR), _ = self.grips(*st.hit())
            d, e = fit_pose(self, t, c, {-1: (wr, GR)}, FIT_STEPS, axe=st.hit())
            self.fit.append((k * HALF + L_HIT, {n: round(v, 3) for n, v in d.items()}, round(e, 3)))
            for n, dv in d.items():
                v = self.vals[k][n]
                v[2] += dv
                v[3] = v[2]                              # после удара корпус не встаёт, пока топор в стволе
            self._keys()
            c, feet = self.chan(t)
            self.rig.set_feet(feet)
            st.pivot = self.rig.body(c).pos("RightUpperArm")
        # топор поднят к следующему удару: доля его замаха, за плечом
        ready = [("dyn", self.st[(k + 1) % 2], self.st[(k + 1) % 2].back * LIMB_READY, 0.0) for k in range(2)]
        segs = []
        for k, st in enumerate(self.st):
            o = k * HALF
            segs += [(p(o), p(o + L_CK), "blend", (ready[k - 1], ("dyn", st, st.back, 0.0), (-0.04, 0.03, 0.0))),
                     (p(o + L_CK), p(o + L_HIT), "swing", st),
                     (p(o + L_HIT), p(o + L_HIT + L_HIT_HOLD), "hold", st.hit()),
                     (p(o + L_HIT + L_HIT_HOLD), p(o + L_UP), "out", (st.hit(), ready[k], LIMB_ARC)),
                     (p(o + L_UP), p(o + HALF), "hold", ready[k])]
            fi = o + L_HIT
            Nc = st.N - Vector((0.0, 0.0, self.v * fi / FPS))
            self.targets.append((fi, Nc, None))
            self.events.append(dict(type="chop", t=round(fi / FPS, 4), frame=fi, branch=("near" if k == 0 else "far"),
                                    blade_point=[round(x, 4) for x in Nc], blade_dir=[round(x, 4) for x in st.b]))
        self.track = Track(segs)
        self.bal_fix = {}                            # стык шагов (обе стопы стоят): таз над опорой — подгонкой позы
        for k in range(2):
            for a, _ in STEP_F[1:]:
                fb = k * HALF + a
                t = p(fb)
                c, feet = self.chan(t)
                self.rig.set_feet(feet)
                ps = self.rig.body(c)
                axe = self.track.at(t, dict(carry=self.carry(ps), anchor=Vector((c["hx"], 0.0, c["hz"])), ps=ps))
                d, e = fit_pose(self, t, c, {}, BAL_STEPS, axe=axe)
                self.bal_fix[fb] = (d["hx"], d["hz"])
                self.fit.append((fb, {n: round(v, 3) for n, v in d.items()}, round(e, 3)))

    def _keys(self):
        p = lambda f: f / FPS                       # noqa: E731
        spec = {}
        for nm in ("turn", "yaw", "flex", "side", "hy", "hx"):
            ks = []
            for k in range(2):
                o, v = k * HALF, self.vals[k][nm]
                ks += [(p(o), v[0]), (p(o + L_CK), v[1]), (p(o + L_HIT), v[2], 0.0),    # в ударе и в удержании
                       (p(o + STEP_F[0][0]), v[3], 0.0)]                                # корпус стоит
            ks.append((p(2 * HALF), self.vals[0][nm][0]))
            spec[nm] = ks
        self.ch = {n: keys(v) for n, v in spec.items()}
        zs = []
        for k in range(2):
            o, z = k * HALF, self.vals[k]["hz"]
            zs += [(p(o), z[0], 0), (p(o + L_CK), z[1]), (p(o + L_HIT), z[2], 0), (p(o + STEP_F[0][0]), z[3]),
                   (p(o + STEP_F[1][0]), z[0] + 0.52), (p(o + STEP_F[2][0]), z[0] + 1.02)]
        zs.append((p(2 * HALF), 2 * ADV + 0.03, 0))
        self.hz = keys(zs)

    def shift(self, t):
        return self.v * t

    def feet_world(self, t):
        f = t * FPS
        k = min(1, int(f // HALF))
        fl = f - k * HALF
        z = {+1: 0.20, -1: -0.20} if k == 0 else {+1: 1.30, -1: 1.70}
        cur = {s: (STANCE_LIE[s][0], z[s], STANCE_LIE[s][2], 0.0, 0.0) for s in (1, -1)}
        for (a, b), (sd, z0, z1) in zip(STEP_F, LIMB_STEPS[k]):
            x, psi = STANCE_LIE[sd][0], STANCE_LIE[sd][2]
            if fl >= b:
                cur[sd] = (x, z1, psi, 0.0, 0.0)
            elif fl > a:
                s = (fl - a) / (b - a)
                m = G.smoothstep(0.05, 0.95, s)
                cur[sd] = (x, z0 + (z1 - z0) * m, psi, 0.06 * G.bump(s, 1.5, 2.0),
                           -18.0 * G.bump(s, 0.5, 2.5))      # пятка встаёт уже в шаге: на стыке шагов обе стопы целиком
        return cur

    def chan(self, t):
        feet = self.feet_world(t)
        c = chan_from(self.ch, t)
        f = t * FPS
        k = min(1, int(f // HALF))
        fl = f - k * HALF
        sway = 0.0
        for (a, b), (sd, _, _) in zip(STEP_F, LIMB_STEPS[k]):
            if a < fl < b:
                sway = -sd * 0.035 * math.sin(math.pi * (fl - a) / (b - a))
        st = self.st[k]
        yl, ll = head_angles(Vector((0.0, 1.55, k * ADV + 0.05)), st.N)
        w = G.smoothstep(0, 4, fl) * (1.0 - G.smoothstep(11, 17, fl))
        ws = G.smoothstep(0, 4, fl) * (1.0 - G.smoothstep(13, 22, fl))       # левая рука отведена, пока бьёт
        swing = 8.0 * math.sin(2 * math.pi * t / (HALF / FPS))
        bx = bz = 0.0
        for fb, (dx, dz) in getattr(self, "bal_fix", {}).items():
            u = abs(f - fb) / BAL_WIN
            if u < 1.0:
                bx, bz = bx + dx * math.cos(0.5 * math.pi * u) ** 2, bz + dz * math.cos(0.5 * math.pi * u) ** 2
        c.update(hx=c["hx"] + sway + bx, hz=self.hz(t) + bz, head_yaw=yl * w + 8.0 * (1 - w),
                 look=min(55.0, ll) * w + 14.0 * (1 - w),
                 heel_l=0.0, heel_r=0.0, arm_l=swing * (1.0 - ws) - 25.0 * ws, clav_r=4.0 * w)
        return c, feet

    def lw(self, t):
        return 0.0


BUCK_PSI = 65.0        # лицом к стволу: поворот стоп, градусы
BUCK_D = 0.80          # от середины стоп до реза по взгляду, м: кисти в ударе впереди колен, топорище не между ног
BUCK_PULL = (0.0, (0.08 * math.sin(BUCK_PSI * D2R), 0.10, 0.08 * math.cos(BUCK_PSI * D2R)))
# из реза топор выходит вверх на 10 см и к резу на 8 см. До 06.12 — прямо вверх: торец за левой кистью в миг удара ниже
# края подола между колен, а при выходе шёл под переднюю полу и сквозь неё (досмотр 06.12, мера до поверхности)
BUCK_OUT_FIT = (0.5, 1.0)             # подбор позы удара смотрит и эти доли выхода из реза: корпус ещё в позе удара, таз
                                      # отходит, передняя пола — за торцом
BUCK_BACK2 = -142.0    # замах второго удара — от реза, а не из поднятого топора: короче на 8°, руки не быстрее предела
BUCK_HOLD = 7          # кадров после удара корпус держит позу удара: лезвие в резе, топор выходит
BUCK_DOWN = 16.0       # в миг удара топорище от рук вперёд-вниз, градусы: носок лезвия входит в бревно не глубже 4 см


class Buck(Worker):
    yield_ = 0.0

    """anm_fell_buck: из позы кадра 0 обрубки (ствол слева, топор поднят). Два шага — лицом к стволу (стопы на 65°),
    левая рука берёт топорище; два удара двумя руками сверху клином в рез: в миг удара топорище от рук вперёд-вниз,
    лезвие идёт вниз и наклонено к резу с двух сторон. Два шага назад, левая отпускает, топор — в опущенной правой.
    Таз и корпус к удару — подгонкой позы (fit_pose)."""
    T, loop, name = 81 / FPS, False, "anm_fell_buck"
    ZC = 0.34              # рез по стволу: шаги к резу и от него — короткие
    HITS = (31, 61)

    def __init__(self, limb, height=S.REF_H):
        super().__init__(STANCE_LIE, height)
        p = lambda f: f / FPS                       # noqa: E731
        Ry = G.Ry(BUCK_PSI)
        fwd = Ry @ Vector((0.0, 0.0, 1.0))
        cut = Vector((X_TR - 0.035, 0.0, self.ZC))
        Pc = cut - fwd * BUCK_D
        inn = {+1: Pc + Ry @ Vector((0.17, 0.0, 0.05)), -1: Pc + Ry @ Vector((-0.17, 0.0, -0.05))}   # шире: колени врозь
        S0 = STANCE_LIE
        S1 = {+1: (inn[1].x, inn[1].z, BUCK_PSI + 14.0), -1: (inn[-1].x, inn[-1].z, BUCK_PSI - 14.0)}
        # шаги не внахлёст (одна нога всегда стоит); к резу первой — правая, от реза первой — левая: стопа не ставится
        # вплотную к другой, ноги не перекрещиваются
        self.steps = [(p(1), p(11), -1, S0[-1], S1[-1]), (p(11), p(21), +1, S0[1], S1[1]),
                      (p(65), p(73), +1, S1[1], S0[1]), (p(73), p(81), -1, S1[-1], S0[-1])]
        dn = BUCK_DOWN * D2R
        u = fwd * math.cos(dn) - Vector((0, 1, 0)) * math.sin(dn)
        b0 = -fwd * math.sin(dn) - Vector((0, 1, 0)) * math.cos(dn)
        tops = []
        for dz, tilt in ((-0.03, 0.45), (0.03, -0.45)):            # клин: два удара навстречу друг другу
            dx = -0.035
            y = R_BUCK + math.sqrt(R_BUCK * R_BUCK - dx * dx)
            tops.append((Vector((X_TR + dx, y, self.ZC + dz)), b0 + Vector((0.0, 0.0, tilt))))
        self.st = [Strike(N, b, u, back, (0, 0, 0), 0.55, "c")
                   for (N, b), back in zip(tops, (-150.0, BUCK_BACK2))]
        self.fit = []
        c0, _ = limb.chan(0.0)
        Y1 = BUCK_PSI * 0.9
        h1, h2 = self.HITS
        self.kv = dict(
            yaw={0: c0["yaw"], 3: 0.0, 11: 0.55 * Y1, 19: Y1, 65: Y1, 79: 0.0, 81: 0.0},
            turn={0: c0["turn"], 12: 0.0, h1 - 9: -24.0, h1: 8.0, h1 + BUCK_HOLD: 4.0, h2 - 9: -24.0, h2: 8.0,
                  h2 + BUCK_HOLD: 5.0, 78: 0.0, 81: 0.0},
            flex={0: c0["flex"], 12: 16.0, h1 - 9: 35.0, h1: 70.0, h1 + BUCK_HOLD: 66.0, h2 - 9: 35.0, h2: 70.0,
                  h2 + BUCK_HOLD: 66.0, 78: 12.0, 81: 10.0},                # удар — наклоном от таза, не приседом
            hy={0: c0["hy"], 12: 0.87, h1 - 9: 0.88, h1: 0.84, h1 + BUCK_HOLD: 0.84, h2 - 9: 0.87, h2: 0.84,
                h2 + BUCK_HOLD: 0.84, 78: 0.88, 81: 0.88},
            side={0: c0["side"], h1 - 9: -3.0, h1: 4.0, h2 - 9: -3.0, h2: 4.0, 78: 0.0, 81: 0.0},
            clav_r={0: c0["clav_r"], h1 - 9: 8.0, h1: 2.0, h2 - 9: 8.0, h2: 2.0, 78: 0.0, 81: 0.0},
            hx_d={0: 0.0, 12: 0.0, h1: 0.0, h1 + BUCK_HOLD: 0.0, h2: 0.0, h2 + BUCK_HOLD: 0.0, 78: 0.0, 81: 0.0},
            hz_d={0: 0.0, 12: 0.0, h1: 0.0, h1 + BUCK_HOLD: 0.0, h2: 0.0, h2 + BUCK_HOLD: 0.0, 78: 0.0, 81: 0.0})
        self._keys()
        self.look = head_angles((Pc.x, 1.50, Pc.z), cut + Vector((0.0, 2 * R_BUCK, 0.0)))
        fmap = dict(hx="hx_d", hz="hz_d")
        for st, f in zip(self.st, self.HITS):        # таз и корпус к удару
            t = p(f)
            c, _ = self.chan(t)
            (wr, GR), (wl, GL) = self.grips(*st.hit())
            Oh, Ah = st.hit()
            out = tuple((Oh + Vector(BUCK_PULL[1]) * k, Ah) for k in BUCK_OUT_FIT)   # выходит, корпус в позе удара
            d, e = fit_pose(self, t, c, {-1: (wr, GR), +1: (wl, GL)}, FIT_STEPS, axe=(Oh, Ah), more=out)
            self.fit.append((f, {n: round(v, 3) for n, v in d.items()}, round(e, 3)))
            base, after = chan_from(self.ch, t), chan_from(self.ch, p(f + BUCK_HOLD))
            for n, dv in d.items():                  # и после удара: корпус не встаёт, пока лезвие в резе и топор выходит
                kd = self.kv[fmap.get(n, n)]
                kd[f] = kd.get(f, base[fmap.get(n, n)]) + dv
                kd[f + BUCK_HOLD] = kd.get(f + BUCK_HOLD, after[fmap.get(n, n)]) + dv
            self._keys()
            c, feet = self.chan(t)
            self.rig.set_feet(feet)
            ps = self.rig.body(c)
            st.pivot = (ps.pos("RightUpperArm") + ps.pos("LeftUpperArm")) * 0.5
        start = ("src", limb)                        # топор кадра 0 обрубки
        s0, s1 = self.st
        ready = ("dyn", s0, -60.0, 0.10)
        bump = (-0.10, 0.08, 0.0)
        self.track = Track([(0.0, p(h1 - 23), "blend", (start, ready, None))]
                           + blow_segs(h1 - 23, ready, s0, bump, "out", BUCK_PULL)[:-1]
                           + blow_segs(h2 - 23, ("dyn", s0) + BUCK_PULL, s1, bump, "out", BUCK_PULL)[:-1]
                           + [(p(h2 + 7), p(h2 + 18), "out", (("dyn", s1) + BUCK_PULL, "carry", None)),
                              (p(h2 + 18), self.T, "hold", "carry")])
        self.events = [dict(type="limbs_done", t=0.0, frame=0)]
        for st, f in zip(self.st, self.HITS):
            self.events.append(dict(type="chop", t=round(f / FPS, 4), frame=f, blade_point=[round(x, 4) for x in st.N],
                                    blade_dir=[round(x, 4) for x in st.b]))
            self.targets.append((f, st.N.copy(), None))
        self.events.append(dict(type="logs_ready", t=round((h2 + 3) / FPS, 4), frame=h2 + 3,
                                cut_from_root=[X_TR, 0.0, self.ZC]))

    def _keys(self):
        still = {h + d for h in self.HITS for d in (0, BUCK_HOLD)}        # в ударе и пока топор выходит — корпус стоит
        self.ch = {n: keys([(f / FPS, v, 0.0) if f in still else (f / FPS, v) for f, v in sorted(d.items())])
                   for n, d in self.kv.items()}

    def chan(self, t):
        feet = feet_steps(t, STANCE_LIE, self.steps, 0.035)
        w = step_weights(t, self.steps)
        c = chan_from(self.ch, t)
        fx = sum(w[s] * feet[s][0] for s in (1, -1))
        fz = sum(w[s] * feet[s][1] for s in (1, -1))
        fwd = G.Ry(c["yaw"]) @ Vector((0.0, 0.0, 0.03))
        k = G.smoothstep(0.0, 0.40, t) * (1.0 - G.smoothstep(66 / FPS, 80 / FPS, t))
        c.update(hx=fx + fwd.x + c["hx_d"], hz=fz + fwd.z + c["hz_d"], heel_l=0.0, heel_r=0.0,
                 head_yaw=8.0 + (self.look[0] - 8.0) * k, look=14.0 + (min(55.0, self.look[1]) - 14.0) * k)
        return c, feet

    def lw(self, t):
        return G.smoothstep(2 / FPS, 12 / FPS, t) * (1.0 - G.smoothstep(62 / FPS, 78 / FPS, t))


def all_clips(height=S.REF_H):
    chop = Chop(height)
    limb = Limb(height)
    return dict(chop=chop, fall_a=Fall("a", chop, height=height), fall_b=Fall("b", chop, height=height), limb=limb,
                buck=Buck(limb, height))
