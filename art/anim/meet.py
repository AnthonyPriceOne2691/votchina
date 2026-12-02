"""Встречные на тропе: планировщик шагов, клип уступки, проход плечом (заявка «встречные», механика 13.5).

Система — как в skel и gait: glTF, Y вверх, лицом к +Z, левая сторона +X, метры; «вправо» — это −X.

Уступка на узкой тропе (уже 1,2 м) — клип не петля и на месте, как ходьба: человека двигает игра по кривой
«носителя» — сдвиг вперёд z и вбок x от места начала клипа, по кадрам (JSON). Мир = клип + носитель; стопа в опоре
стоит в мире неподвижно. Начало — удар пятки, ходьба по полю в своей фазе (вправо — 0, влево — 0,5), конец — удар
другой пятки, ходьба в фазе на полцикла дальше.

Шагов четыре: дальняя от тропы нога — на обочину, ближняя — к ней (поворот плечом к встречному, взгляд, кивок),
ближняя назад на тропу, дальняя назад — и дальше ходьба. Длину клипа берём такой, чтобы уступка стоила ровно столько,
сколько ядро держит уступающего: налегке 1,5 с (15 тиков), с мешком перед ношей 2,2 с (22 тика): игра ставит клип на
место этих тиков, и после клипа человек там, где его держит ядро. «На месте» (обе стороны закрыты) налегке — свой клип
боком, спиной к стене (SPEC_SPOT); с мешком — тот же, что в обочину.

Перекат стопы в опоре — тот же расчёт, что у gait.Foot (качалка: пятка, плоско, плюсна, носок), только у каждой
опоры свой след, поворот носка и свои времена. Перенос — кривая Эрмита от отрыва носка до удара пятки с теми же
скоростями на концах; в середине переноса стопа висит за голенью, как в gait. Таз — по кривой носителя, высота —
из желаемого сгиба колена опорной ноги, нога не длиннее себя. В начале и в конце к движению плавно подмешана
ходьба той же фазы (качание таза, руки, плечи, высота таза), поэтому шов с ходьбой — ноль.
"""
import math

from mathutils import Matrix, Quaternion, Vector

import gait as G
import skel as S

D2R = math.pi / 180.0
FPS = 30
UP = Vector((0, 1, 0))
FWD = Vector((0, 0, 1))
LEGS = {s + b for s in ("Left", "Right") for b in ("UpperLeg", "LowerLeg", "Foot", "Toes")}


def sstep(e0, e1, x):
    return G.smoothstep(e0, e1, x)


def gsmooth(vals, sig):
    """Гаусс без замыкания (края держим); sig — в отсчётах."""
    n = len(vals)
    r = max(1, int(3 * sig))
    w = [math.exp(-0.5 * (i / sig) ** 2) for i in range(-r, r + 1)]
    out = []
    for i in range(n):
        acc = ws = 0.0
        for j in range(-r, r + 1):
            acc += w[j + r] * vals[min(n - 1, max(0, i + j))]
            ws += w[j + r]
        out.append(acc / ws)
    return out


def walk_osc(P, k, phi):
    """Качания таза ходьбы в фазе phi (как gait.Walk.pelvis_xz_rot, без хода вперёд): x, z, рысканье, крен, наклон."""
    T, v = P["T"], P["v"]
    x = P["sway"] * k * math.sin(2 * math.pi * (phi - P["sway_lag"]))
    z = P["surge"] * v * T / (4 * math.pi) * math.sin(4 * math.pi * phi)
    yaw = -P["yaw"] * math.cos(2 * math.pi * (phi - 0.02))
    lst = P["list_"] * (0.8 * math.sin(2 * math.pi * (phi + 0.10)) + 0.2 * math.sin(4 * math.pi * (phi + 0.02)))
    tilt = P["tilt"] * math.cos(4 * math.pi * (phi - 0.45))
    return x, z, yaw, lst, tilt


def walk_times(P, t_hs):
    """Опора в темпе ходьбы: удар пятки, вся стопа, отрыв пятки, отрыв носка."""
    T = P["T"]
    return (t_hs, t_hs + P["ff"] * T, t_hs + P["ho"] * T, t_hs + P["beta"] * T)


def quintic(p0, v0, a0, p1, v1, a1, s):
    """Эрмит 5-й степени на [0, 1]: место, скорость и ускорение на обоих концах (в долях s)."""
    s2, s3 = s * s, s * s * s
    s4, s5 = s3 * s, s3 * s2
    return ((1 - 10 * s3 + 15 * s4 - 6 * s5) * p0 + (s - 6 * s3 + 8 * s4 - 3 * s5) * v0
            + (0.5 * s2 - 1.5 * s3 + 1.5 * s4 - 0.5 * s5) * a0 + (0.5 * s3 - s4 + 0.5 * s5) * a1
            + (-4 * s3 + 7 * s4 - 3 * s5) * v1 + (10 * s3 - 15 * s4 + 6 * s5) * p1)


def sole_points(f, A, yaw, th, tt):
    """Точки подошвы (как gait.Foot.sole_points), поворот носка — свой."""
    k = f.k
    Y = G.Ry(yaw)
    Rf, Rt = Y @ G.pitch(th), Y @ G.pitch(tt)
    M = A + Rf @ f.m
    return [A + Rf @ Vector((0, -0.045 * k, -0.055 * k)), A + Rf @ Vector((0, -0.075 * k, -0.025 * k)),
            A + Rf @ Vector((0, -0.075 * k, 0.05 * k)), A + Rf @ Vector((0, -0.075 * k, 0.12 * k)),
            M + Rt @ (Vector((0, -0.075 * k, 0.17 * k)) - f.m), M + Rt @ (Vector((0, -0.060 * k, 0.215 * k)) - f.m)]


# ---------------------------------------------------------------- опора и перенос
class Contact:
    """Опора одной стопы: след (центр дуги пятки, когда стопа плоско), поворот носка и времена удара пятки, «вся
    стопа», отрыва пятки и отрыва носка. Перекат — расчёт gait.Foot; время → доля опоры u кусочно-линейно по узлам
    (удар, 0), (вся стопа, ff), (отрыв пятки, ho), (отрыв носка, beta). Между ff и ho стопа стоит плоско."""

    def __init__(self, P, side, x, z, yaw, times, roll=None, kdes=None, walk_u=False, name=""):
        Pr = dict(P)
        if roll:
            Pr.update(roll)
        f = G.Foot(Pr, side)
        f.psi, f.Y = yaw, G.Ry(yaw)
        f.h = f.Y @ FWD
        f.x_fp = x
        self.f, self.P, self.side, self.name = f, Pr, side, name
        self.x, self.z, self.yaw = x, z, yaw
        self.t_hs, self.t_ff, self.t_ho, self.t_to = times
        self.knots = [(times[0], 0.0), (times[1], Pr["ff"]), (times[2], Pr["ho"]), (times[3], Pr["beta"])]
        self.walk_u, self.kdes = walk_u, kdes

    def u(self, t):
        k = self.knots
        if t <= k[0][0]:
            return 0.0
        for (t0, u0), (t1, u1) in zip(k[:-1], k[1:]):
            if t <= t1:
                return u0 + (u1 - u0) * (t - t0) / (t1 - t0)
        return k[-1][1]

    def state(self, t):
        return self.f.stance_ankle(self.u(t), self.z)

    def knee_des(self, t, kd_walk):
        if self.walk_u:
            u = self.u(t)
            return kd_walk(u) if u <= 0.5 else None
        return self.kdes(t - self.t_hs) if t <= self.t_ho else None


class Swing:
    """Перенос от отрыва носка опоры a до удара пятки опоры b: Эрмит по месту голеностопа со скоростями опор на концах,
    подъём стопы горбом, наклон стопы и пальцев по ключам, поворот носка — гладко от a к b."""

    def __init__(self, a, b, lift, P):
        self.a, self.b = a, b
        self.t0, self.t1 = a.t_to, b.t_hs
        L = self.t1 - self.t0
        self.L = L
        e = 1e-4
        A0, th0, tt0 = a.state(self.t0)
        A0e, th0e, tt0e = a.state(self.t0 - e)
        A1, th1, tt1 = b.state(self.t1)
        A1e, th1e, tt1e = b.state(self.t1 + e)
        self.A0, self.A1 = A0, A1
        self.dA0, self.dA1 = (A0 - A0e) / e, (A1e - A1) / e
        dth0, dtt0, dth1, dtt1 = (th0 - th0e) / e, (tt0 - tt0e) / e, (th1e - th1) / e, (tt1e - tt1) / e
        self.th = G.Keys([(0.0, th0, dth0 * L), (0.22, 0.62 * th0, None), (0.5, 0.15 * th0, None),
                          (0.82, th1 + 4.0, 0.0), (1.0, th1, dth1 * L)])
        self.bt = G.Keys([(0.0, tt0 - th0, (dtt0 - dth0) * L), (0.3, 12.0, None), (0.8, 6.0, None),
                          (1.0, tt1 - th1, (dtt1 - dth1) * L)])
        self.lift = lift * P["height"] / S.REF_H
        self.dorsi = G.Keys([(u, v, None) for u, v in P["sw_dorsi"]])
        self.a_end = None

    def end_like_walk(self, wf, P):
        """Конец переноса — как у ходьбы: у удара пятки то же ускорение голеностопа, что у переноса ходьбы (место и
        скорость и так те же). Иначе на шве с ходьбой стопа в последнем кадре прыгает на 11–16 мм."""
        b, e = P["beta"], 1e-3
        Lw = (1.0 - b) * P["T"]
        f = lambda s: wf.swing(b + s * (1.0 - b))[0]       # noqa: E731
        self.a_end = (f(1.0) - 2.0 * f(1.0 - e) + f(1.0 - 2.0 * e)) / (e * e) * (self.L / Lw) ** 2

    def state(self, t):
        L = self.L
        s = min(1.0, max(0.0, (t - self.t0) / L))
        if self.a_end is None:
            A = Vector([G.herm(self.A0[i], self.A1[i], self.dA0[i] * L, self.dA1[i] * L, s) for i in range(3)])
        else:                       # начало — как у кубики (то же ускорение при отрыве), конец — как у ходьбы
            m0, m1 = self.dA0 * L, self.dA1 * L
            a0 = -6.0 * self.A0 - 4.0 * m0 + 6.0 * self.A1 - 2.0 * m1
            A = quintic(self.A0, m0, a0, self.A1, m1, self.a_end, s)
        A.y += self.lift * G.bump(s, 1.8, 4.5)
        th = self.th(s)
        yaw = self.a.yaw + (self.b.yaw - self.a.yaw) * sstep(0.08, 0.85, s)
        return A, th, th + self.bt(s), yaw, s


class Track:
    def __init__(self, contacts, lifts, P):
        self.c = contacts
        self.sw = [Swing(a, b, lf, P) for a, b, lf in zip(contacts[:-1], contacts[1:], lifts)]

    def at(self, t):
        for i, c in enumerate(self.c):
            if c.t_hs - 1e-9 <= t <= c.t_to + 1e-9:
                return "stance", c
            if i + 1 < len(self.c) and c.t_to < t < self.c[i + 1].t_hs:
                return "swing", self.sw[i]
        raise ValueError("нет опоры и переноса в t = %.4f" % t)


# ---------------------------------------------------------------- уступка
# Числа — для правой уступки (в −X) и тела 1,70 м; левая — те же числа зеркалом. x и z следов — от следа ведущей
# стопы в начале (центр дуги пятки), z таза-носителя — тоже от него. Времена — секунды от начала клипа; «l1to», «l2»,
# «r1to» — отрыв ближней ноги на обочине, её удар на тропе, отрыв дальней ноги на обочине (считаются от конца).
SPEC_FIELD = dict(
    frames=70, lost=1.5,
    r1=(-0.55, 0.255, 8.0), l1=(-0.35, 0.005, 36.0),
    t_r1=0.50, r1_land=0.13, l0_ho=0.30, l0_to=0.64, t_l1=0.98, l1_land=0.12, l1_ho=1.21, sw_l2=0.36, r1_push=0.33,
    roll_r1=dict(thHS=8.0, dthHS=-110.0, btHS=6.0, dbtHS=-70.0),
    roll_l1=dict(thHS=6.0, dthHS=-90.0, btHS=5.0, dbtHS=-60.0),
    kdes=[(0.0, 5.0), (0.15, 15.0), (0.40, 8.0), (0.80, 6.0)],
    lift=dict(R1=0.050, L1=0.036, L2=0.046, R2=0.050),
    cx=[(0.50, -0.16), (0.64, -0.26), (0.98, -0.425), (1.22, -0.43, 0.0), ("l1to", -0.41), ("l2", -0.13),
        ("r1to", -0.065)],
    cz=[(0.50, 0.134), (0.98, 0.202), (1.22, 0.209, 0.012), ("l1to", 0.224), ("l2", 0.314)],
    turn_h=[(0.50, 6.0), (0.98, 22.0), (1.25, 24.0, 0.0), ("l1to", 22.0), ("l2", 6.0)],
    turn_c=[(0.50, 12.0), (0.98, 44.0), (1.25, 48.0, 0.0), ("l1to", 42.0), ("l2", 12.0)],
    passer_x=0.20, t_meet=1.22, look_max=95.0, nod=(1.22, 0.24, 12.0), bow=0.25,   # встречный — в 0,20 м от оси (договор)
    passer_load_x=0.35,  # встречный под мешком (02.12): на 0,20 его мешок задевал уступающего на шаге обратно (−26…−44 мм),
                         # на 0,30 в уступке влево — 17,9 мм (с волосами и бородой); на 0,35 — от 60 мм
    heart=True,         # на кивке правая рука — к сердцу (поклон); уступка влево: так она не идёт навстречу встречному
)
# с мешком 4 пуда на спине: лицом к тропе не разворачивается (корпус наклонён на 55°, голова и плечи вышли бы на
# тропу — встречный задел бы), а сходит лицом вдоль тропы и так стоит, не доворачиваясь; мешок остаётся над обочиной.
# Стопы на обочине бок о бок, таз над ними; кивок меньше, взгляд — не дальше 50°. Без доворота (30.11, разбор кадров
# ведущего): доворот ближнего плеча на 18° заносил задний конец мешка на тропу.
# Уступает он только ноше (механика 13.5), поэтому встречный — тоже под мешком: голова на 0,6 м впереди таза, мешок на
# 0,35 позади, вдоль тропы двое перекрываются на 1,9 м — 1,5 с хода встречного. Уступка с мешком перед ношей стоит
# 2,2 с, 22 тика (выбор геймдизайнера 02.12, вариант «а»): уступающий стоит в стороне, пока встречный не пройдёт весь.
# При 1,5 с встречный с мешком входил в него на 21–88 мм при любом отступе до 0,40 м; при 2,0 с запас 47–70 мм — сдвиг
# встречного на 0,05 с его съедал. Встречный — в 0,40 м от оси, середина своей полосы 0,8 м («на месте» — тот же клип)
SPEC_SACK = dict(SPEC_FIELD, frames=88, lost=2.2, r1=(-0.55, 0.255, -3.0), l1=(-0.36, 0.25, 2.0), l1_ho=1.86,
                 nod=(1.70, 0.24, 6.0), bow=0.0, t_meet=1.70,
                 heart=False,    # руки держат ушки мешка
                 look_max=50.0, passer_x=0.40, passer_load_x=0.40,
                 cz=[(0.50, 0.15), (0.98, 0.25), (1.70, 0.265, 0.0), ("l1to", 0.28), ("l2", 0.32)],
                 # таз на тропу — поздно (02.12): в миг, когда ближняя нога встаёт на тропу, он ещё в 0,19 м от оси, при
                 # отрыве дальней — в 0,12; в стороне — 0,42 м: тело и мешок не дальше 0,766 м от оси (стена «на месте» — 0,8)
                 cx=[(0.50, -0.16), (0.64, -0.26), (0.98, -0.415), (1.70, -0.42, 0.0), ("l1to", -0.40), ("l2", -0.19),
                     ("r1to", -0.12)],
                 turn_h=[(0.50, 0.0), (0.98, 0.0), (1.25, 0.0, 0.0), ("l1to", 0.0), ("l2", 0.0)],
                 turn_c=[(0.50, 0.0), (0.98, 0.0), (1.25, 0.0, 0.0), ("l1to", 0.0), ("l2", 0.0)])

# «на месте» налегке (механика 13.5 «Куда шагнуть», 02.12): обе стороны закрыты — стена, вода, ствол; уступающий
# остаётся в своей клетке и встаёт у края боком — спиной к стене, лицом к проходу; полоса 0,8 м от оси, встречному —
# другие 0,8 м. Те же четыре шага, что у уступки в обочину: дальняя нога к стене носком внутрь (поворот начат), ближняя
# ставится рядом за ней носком к проходу — стопы бок о бок вдоль тропы, таз над ними, грудь поперёк тропы.
SPEC_SPOT = dict(
    SPEC_FIELD,
    r1=(-0.50, 0.255, 50.0), l1=(-0.47, 0.0, 100.0),
    roll_l1=dict(thHS=3.0, dthHS=-50.0, btHS=3.0, dbtHS=-30.0),   # ставится почти плоско: шаг боком-назад
    cz=[(0.50, 0.12), (0.98, 0.14), (1.22, 0.145, 0.010), ("l1to", 0.16), ("l2", 0.31)],
    turn_h=[(0.50, 20.0), (0.98, 70.0), (1.25, 75.0, 0.0), ("l1to", 70.0), ("l2", 12.0)],
    turn_c=[(0.50, 30.0), (0.98, 86.0), (1.25, 90.0, 0.0), ("l1to", 85.0), ("l2", 18.0)],
    look_max=120.0,
    passer_x=0.40, passer_load_x=0.40,      # встречный — середина своей полосы 0,8 м, налегке и с мешком
)


# правая рука к сердцу на кивке: середина ладони — на груди чуть левее середины, ладонью к груди, пальцы к левому плечу,
# локоть вниз и наружу. В осях груди исходной позы (UpperChest), от её сустава, м — для роста 1,70 (дальше в масштабе).
# Перед рубахи там — z 0,130 от пола в исходной позе (сустав груди — z −0,016): ладонь в 8 мм снаружи. К груди кисть
# идёт дугой спереди (arc): по прямой от бедра к груди она шла сквозь живот
HEART = dict(palm=(0.035, -0.045, 0.154), fing=(0.80, 0.55, 0.0), pole=(-0.55, -0.80, -0.25), arc=0.09)


def vslerp(a, b, w):
    a, b = Vector(a).normalized(), Vector(b).normalized()
    ang = math.acos(max(-1.0, min(1.0, a.dot(b))))
    if ang < 1e-7:
        return b
    ax = a.cross(b)
    ax = ax.normalized() if ax.length > 1e-7 else a.orthogonal().normalized()
    return Matrix.Rotation(ang * w, 3, ax) @ a


def arm_ik(ps, side, wrist, pole, hand_rot, L1, L2):
    """Запястье в точку wrist (мир), локоть — к pole, кисть — поворот hand_rot (как logpair.Rig.arm_to)."""
    sfx = "Left" if side > 0 else "Right"
    Sj = ps.pos(sfx + "UpperArm")
    v = wrist - Sj
    d = min(v.length, L1 + L2 - 1e-4)
    u = v.normalized()
    w = (pole - u * pole.dot(u)).normalized()
    ca = max(-1.0, min(1.0, (L1 * L1 + d * d - L2 * L2) / (2 * L1 * d)))
    E = Sj + (u * ca + w * math.sqrt(max(0.0, 1 - ca * ca))) * L1
    ya = (E - Sj).normalized()
    yf = (wrist - E).normalized()
    n = ya.cross(yf)
    n = n.normalized() if n.length > 1e-5 else ya.cross(w).normalized()
    za = n if side > 0 else -n
    ps.set_global(sfx + "UpperArm", Matrix((ya.cross(za), ya, za)).transposed())
    ps.set_global(sfx + "LowerArm", Matrix((n, yf, n.cross(yf))).transposed())
    ps.set_global(sfx + "Hand", hand_rot)
    return L1 + L2 - v.length


class Yield:
    """Уступка на узкой тропе: side = +1 — вправо (в −X, начало в фазе ходьбы 0), −1 — влево (начало в фазе 0,5)."""

    def __init__(self, P, spec, side=+1):
        self.P, self.spec, self.s = P, spec, side
        k = P["height"] / S.REF_H
        self.k = k
        J = S.joints(P["height"])
        self.J = J
        self.L1 = (J["LeftLowerLeg"] - J["LeftUpperLeg"]).length
        self.L2 = (J["LeftFoot"] - J["LeftLowerLeg"]).length
        self.hip_off = {+1: J["LeftUpperLeg"] - J["Hips"], -1: J["RightUpperLeg"] - J["Hips"]}
        W = G.Walk(P)
        self.walk = W
        T, v, b = P["T"], P["v"], P["beta"]
        self.T, self.v = T, v
        self.N = spec["frames"]
        Tc = self.N / FPS
        self.Tc = Tc
        self.ph0 = 0.0 if side > 0 else 0.5           # фаза ходьбы в начале клипа; в конце — на полцикла дальше
        self.ph1 = self.ph0 + 0.5
        self.D = v * (Tc - spec["lost"])               # вперёд за клип: уступка стоит spec["lost"] секунд
        st = P["stride"]
        fl = W.feet[+1]
        z0 = fl.z0                                     # след ведущей стопы в начале (мир клипа: таз в z = 0 при t = 0)
        self.z0 = z0
        xw = fl.x_fp
        s = side
        lead, trail = +s, -s                           # ведущая — только что ударила пяткой; дальняя от тропы — trail
        self.t_l2 = Tc - 0.5 * T
        self.t_r1to = Tc - (1.0 - b) * T
        self.t_l1to = self.t_l2 - spec["sw_l2"]
        names = dict(l1to=self.t_l1to, l2=self.t_l2, r1to=self.t_r1to)
        self.tok = lambda t: names[t] if isinstance(t, str) else t      # noqa: E731
        kd = G.Keys([(u, val, None) for u, val in spec["kdes"]])
        toe = P["toe_out"]
        nm = lambda f, i: ("L" if f > 0 else "R") + str(i)              # noqa: E731
        c0t = Contact(P, trail, s * -xw, z0 - st / 2, s * -toe, walk_times(P, -0.5 * T), walk_u=True, name=nm(trail, 0))
        c0l = Contact(P, lead, s * xw, z0, s * toe, (0.0, P["ff"] * T, spec["l0_ho"], spec["l0_to"]), walk_u=True,
                      name=nm(lead, 0))
        x, dz, yw = spec["r1"]
        c1t = Contact(P, trail, s * x, z0 + dz, s * yw,
                      (spec["t_r1"], spec["t_r1"] + spec["r1_land"], self.t_r1to - spec["r1_push"], self.t_r1to),
                      roll=spec["roll_r1"], kdes=kd, name=nm(trail, 1))
        x, dz, yw = spec["l1"]
        c1l = Contact(P, lead, s * x, z0 + dz, s * yw,
                      (spec["t_l1"], spec["t_l1"] + spec["l1_land"], spec["l1_ho"], self.t_l1to),
                      roll=spec["roll_l1"], kdes=kd, name=nm(lead, 1))
        c2l = Contact(P, lead, s * xw, z0 + self.D - st / 2, s * toe, walk_times(P, self.t_l2), walk_u=True,
                      name=nm(lead, 2))
        c2t = Contact(P, trail, s * -xw, z0 + self.D, s * -toe, walk_times(P, Tc), walk_u=True, name=nm(trail, 2))
        lf = spec["lift"]
        self.tracks = {trail: Track([c0t, c1t, c2t], [lf["R1"], lf["R2"]], P),
                       lead: Track([c0l, c1l, c2l], [lf["L1"], lf["L2"]], P)}
        self.contacts = [c0t, c0l, c1t, c1l, c2l, c2t]
        self.tracks[trail].sw[-1].end_like_walk(W.feet[trail], P)      # последний перенос входит в ходьбу без скачка
        # носитель: таз без качаний ходьбы; в начале и в конце — скорость ходьбы вперёд
        ck = lambda keys, a, b_: [a] + [(self.tok(q[0]), q[1], q[2] if len(q) > 2 else None) for q in keys] + [b_]   # noqa: E731
        self.cx = G.Keys(ck([(q[0], s * q[1]) + tuple(q[2:]) for q in spec["cx"]], (0.0, 0.0, 0.0), (Tc, 0.0, 0.0)))
        self.cz = G.Keys(ck([(q[0], z0 + q[1]) + tuple(q[2:]) for q in spec["cz"]], (0.0, 0.0, v), (Tc, self.D, v)))
        self.turn_h = G.Keys(ck([(q[0], s * q[1]) + tuple(q[2:]) for q in spec["turn_h"]], (0.0, 0.0, 0.0),
                                (Tc, 0.0, 0.0)))
        self.turn_c = G.Keys(ck([(q[0], s * q[1]) + tuple(q[2:]) for q in spec["turn_c"]], (0.0, 0.0, 0.0),
                                (Tc, 0.0, 0.0)))
        self.z_meet = self.cz(spec["t_meet"])
        self._plan_hips_y()

    # ------------------------------------------------ носитель, встречный
    def carrier(self, t):
        return self.cx(t), self.cz(t)

    def carrier_table(self):
        return [(f / FPS, self.cx(f / FPS), self.cz(f / FPS)) for f in range(self.N + 1)]

    def passer(self, t):
        """Где встречный (середина таза): идёт навстречу по тропе с той же скоростью, рядом — в t_meet."""
        return self.s * self.spec["passer_x"], self.z_meet + self.v * (self.spec["t_meet"] - t)

    # ------------------------------------------------ таз
    def mix_w(self, t, a0, a1, b0):
        return 1.0 - sstep(a0, a1, t), sstep(b0, self.Tc, t)

    def osc(self, t):
        T = self.T
        fa, fb = self.mix_w(t, 0.0, 0.45, self.t_l2 - 0.1)
        A = walk_osc(self.P, self.k, self.ph0 + t / T)
        B = walk_osc(self.P, self.k, self.ph1 + (t - self.Tc) / T)
        return [fa * a + fb * b for a, b in zip(A, B)]

    def pelvis(self, t):
        cx, cz = self.carrier(t)
        ox, oz, oyaw, olst, otilt = self.osc(t)
        yaw = oyaw + self.turn_h(t)
        R = G.Ry(yaw) @ G.Rz(olst) @ G.Rx(otilt + self.P.get("pelvis_pitch", 0.0))
        return cx + ox, cz + oz, R, (yaw, olst, otilt)

    def raw_foot(self, side, t):
        kind, obj = self.tracks[side].at(t)
        if kind == "stance":
            A, th, tt = obj.state(t)
            return dict(A=A, th=th, tt=tt, yaw=obj.yaw, stance=True, f=obj.f, c=obj)
        A, th, tt, yaw, s = obj.state(t)
        return dict(A=A, th=th, tt=tt, yaw=yaw, stance=False, s=s, f=obj.b.f, sw=obj)

    def _hip_y_for(self, side, A, kappa_deg, x, z, R):
        o = R @ self.hip_off[side]
        L1, L2 = self.L1, self.L2
        d2 = L1 * L1 + L2 * L2 + 2 * L1 * L2 * math.cos(kappa_deg * D2R)
        hx, hz = x + o.x - A.x, z + o.z - A.z
        r2 = d2 - hx * hx - hz * hz
        return None if r2 <= 0 else A.y - o.y + math.sqrt(r2)

    def _plan_hips_y(self):
        """Высота таза: желаемый сгиб колена опорных ног, нога не длиннее себя (колено не прямее knee_min), гладко;
        у концов — высота таза ходьбы той же фазы."""
        P = self.P
        dt = 1.0 / 120
        n = int(round(self.Tc / dt))
        ts = [i * dt for i in range(n + 1)]
        des, lim = [], []
        for t in ts:
            x, z, R, _ = self.pelvis(t)
            ys, yl = [], []
            for side in (+1, -1):
                st = self.raw_foot(side, t)
                a = self._hip_y_for(side, st["A"], P["knee_min"], x, z, R)
                if a is not None:
                    yl.append(a)
                if st["stance"]:
                    kdv = st["c"].knee_des(t, self.walk.kdes)
                    if kdv is not None:
                        d = self._hip_y_for(side, st["A"], kdv, x, z, R)
                        if d is not None:
                            ys.append(d)
            lim.append(min(yl) if yl else 9.0)
            des.append(min(ys + yl) if (ys or yl) else 0.9)
        y = gsmooth(des, 0.03 / dt)
        T = self.T
        fa = [1.0 - sstep(0.0, 0.25, t) for t in ts]
        fb = [sstep(self.Tc - 0.30, self.Tc, t) for t in ts]
        y = [a * self.walk.hip_y(self.ph0 + t / T) + b * self.walk.hip_y(self.ph1 + (t - self.Tc) / T) + (1 - a - b) * yy
             for t, a, b, yy in zip(ts, fa, fb, y)]
        for _ in range(40):                     # жёсткая граница: нога не длиннее себя
            over = [max(0.0, a - b + 0.0015) for a, b in zip(y, lim)]
            if max(over) <= 0.0:
                break
            corr = gsmooth(over, 0.012 / dt)
            y = [a - 1.6 * c for a, c in zip(y, corr)]
        self.ygrid, self.ylim, self.dt = y, lim, dt

    def hip_y(self, t):
        f = min(len(self.ygrid) - 1.000001, max(0.0, t / self.dt))
        i = int(f)
        a = f - i
        return self.ygrid[i] * (1 - a) + self.ygrid[i + 1] * a

    # ------------------------------------------------ поза
    def swing_pitch(self, sw, s, th_w, tt_w, Bs, yaw):
        """Стопа в переносе висит за голенью (как gait.Walk.swing_foot)."""
        P = self.P
        up = -(Bs @ UP)
        h = G.Ry(yaw) @ FWD
        alpha = math.degrees(math.atan2(up.dot(h), up.y))
        a0, a1, a2, a3 = P["sw_follow"]
        w = sstep(a0, a1, s) * (1.0 - sstep(a2, a3, s))
        # в боковом шаге таз далеко от стопы и голень наклонена сильно: за голенью стопа висит не дальше ±12° от ключей,
        # иначе носок уходит в землю
        follow = max(th_w - 12.0, min(th_w + 12.0, -alpha + sw.dorsi(s)))
        th = (1 - w) * th_w + w * follow
        return th, th + (tt_w - th_w)

    def pose(self, t):
        P = self.P
        ps = S.Pose(P["height"])
        x, z, R, (yaw, lst, tilt) = self.pelvis(t)
        y = self.hip_y(t)
        cx, cz = self.carrier(t)
        ps.hips_pos = Vector((x - cx, y, z - cz))       # клип на месте: минус носитель
        ps.set_delta("Root", S.rot((0, 1, 0), 0))
        ps.set_global("Hips", R)
        info = dict(t=t, feet={}, hips_w=Vector((x, y, z)), carrier=(cx, cz))
        for side in (+1, -1):
            st = self.raw_foot(side, t)
            A = st["A"]
            Hp = Vector((x, y, z)) + R @ self.hip_off[side]
            h = G.Ry(st["yaw"]) @ FWD
            K, Bt, Bs, margin = G.leg_ik(Hp, A, self.L1, self.L2, h)
            th, tt = st["th"], st["tt"]
            if not st["stance"]:
                th, tt = self.swing_pitch(st["sw"], st["s"], st["th"], st["tt"], Bs, st["yaw"])
                need = 0.004 * self.k * G.bump(st["s"], 1.0, 1.0)      # просвет подошвы в переносе
                for _ in range(4):
                    low = min(p.y for p in sole_points(st["f"], A, st["yaw"], th, tt))
                    if low >= need - 1e-5:
                        break
                    A = A + Vector((0, need - low, 0))
                    K, Bt, Bs, margin = G.leg_ik(Hp, A, self.L1, self.L2, h)
                    th, tt = self.swing_pitch(st["sw"], st["s"], st["th"], st["tt"], Bs, st["yaw"])
            sfx = "Left" if side > 0 else "Right"
            Y = G.Ry(st["yaw"])
            ps.set_global(sfx + "UpperLeg", Bt)
            ps.set_global(sfx + "LowerLeg", Bs)
            ps.set_global(sfx + "Foot", Y @ G.pitch(th) @ S.REST_AXES[sfx + "Foot"])
            ps.set_global(sfx + "Toes", Y @ G.pitch(tt) @ S.REST_AXES[sfx + "Toes"])
            info["feet"][side] = dict(stance=st["stance"], margin=margin, A=A.copy())
        self.upper(ps, t, yaw, lst)
        return ps, info

    def look(self, t):
        """Взгляд на встречного (рысканье головы в мире): от взгляда вперёд к встречному и обратно."""
        w = sstep(0.15, 0.6, t) * (1.0 - sstep(self.t_l1to + 0.03, self.t_l2 + 0.12, t))
        if w <= 0.0:
            return 0.0
        hx, hz = self.carrier(t)
        px, pz = self.passer(t)
        ang = math.degrees(math.atan2(self.s * (px - hx), pz - hz))      # к стороне тропы — плюс
        return self.s * w * max(-10.0, min(self.spec["look_max"], ang))

    def nod(self, t):
        tm, hw, amp = self.spec["nod"]
        a = (t - (tm - hw)) / (2 * hw)
        return amp * math.sin(math.pi * a) ** 2 if 0.0 < a < 1.0 else 0.0

    def upper(self, ps, t, yaw_p, lst):
        """Корпус, руки, голова: формулы gait.Walk._upper, качания ходьбы — смесью фаз начала и конца; поворот плечом
        к встречному, взгляд на него и кивок — поверх."""
        P, T = self.P, self.T
        c = lambda ph: math.cos(2 * math.pi * ph)        # noqa: E731
        pa, pb = self.ph0 + t / T, self.ph1 + (t - self.Tc) / T
        fa, fb = self.mix_w(t, 0.05, 0.75, self.t_l1to - 0.1)
        mix = lambda fn: fa * fn(pa) + fb * fn(pb)        # noqa: E731
        lean = P["lean"]
        nod = self.nod(t)
        thor_yaw_w = P["thorax_yaw"] * mix(lambda ph: c(ph - 0.03)) + self.turn_c(t)
        rel_yaw = thor_yaw_w - yaw_p
        rel_roll = -0.85 * lst
        bob = 0.8 * mix(lambda ph: math.cos(4 * math.pi * (ph - 0.06))) + self.spec["bow"] * nod
        side_lean = P.get("lean_side", 0.0)
        for b, wy, wl in (("Spine", 0.30, 0.45), ("Chest", 0.35, 0.35), ("UpperChest", 0.35, 0.20)):
            Q = (G.Ry(rel_yaw * wy) @ G.Rz(rel_roll * wy - side_lean * wl) @ G.Rx(lean * wl + bob * wl)).to_quaternion()
            ps.set_delta(b, Q)
        prop = P.get("prop")
        grips = prop.grips if prop is not None else {}
        bounce = P.get("clav_bounce", 0.0) * mix(lambda ph: math.cos(4 * math.pi * (ph - 0.08)))
        for side in (+1, -1):
            sfx = "Left" if side > 0 else "Right"
            arm = lambda ph, lag=0.0: c(ph - (0.5 if side > 0 else 0.0) - P["arm_lag"] - lag)   # noqa: E731
            sw = mix(arm)
            lift = -P["clav_drop"]
            if P.get("load"):
                lift = (P.get("clav_lift_r", 0.0) if side < 0 else 0.0) + P.get("clav_lift", 0.0) - bounce
            hold = (sfx + "Hand") in grips
            swing_c = 0.0 if hold else P["clav_swing"] * sw
            ps.set_delta(sfx + "Shoulder", (G.Ry(-side * swing_c) @ G.Rz(side * lift)).to_quaternion())
            if hold:
                continue
            flex = P["arm_mean"] + P["arm_amp"] * sw
            Qa = (G.Rx(-flex) @ G.Rz(-side * (90.0 - P["arm_abd"])) @ S.rot((side, 0, 0), P["arm_twist"]).to_matrix())
            ps.set_delta(sfx + "UpperArm", Qa.to_quaternion())
            el = P["elbow_mean"] + P["elbow_amp"] * mix(lambda ph: arm(ph, P["elbow_lag"]))
            ps.set_delta(sfx + "LowerArm", G.Ry(-side * el).to_quaternion())
            hd = P["hand_amp"] * mix(lambda ph: arm(ph, P["hand_lag"]))
            ps.set_delta(sfx + "Hand", (G.Ry(-side * hd) @ G.Rz(-side * 6.0)).to_quaternion())
        if prop is not None:            # ноша едет за костью тела, руки — к хватам (как в gait)
            bone, C = prop.carry
            Bw = ps.G[bone].to_4x4()
            Bw.translation = ps.pos(bone)
            Mw = Bw @ C
            ps.set_prop(Mw)
            R3 = Mw.to_3x3()
            for hand, (gp, palm, fing) in grips.items():
                G.Walk.grip_arm(self, ps, hand, Mw @ gp, R3 @ palm, R3 @ fing)
        wh = self.heart_w(t) if self.spec.get("heart") and "RightHand" not in grips else 0.0
        if wh > 0.0:
            self.hand_to_heart(ps, wh)
        Guc = ps.G["UpperChest"]
        want = G.Ry(self.look(t)) @ G.Rz(-P.get("head_roll", 0.0)) @ G.Rx(P["look_down"] + nod)
        qn = (Guc.transposed() @ want).to_quaternion()
        qh = Quaternion().slerp(qn, 0.45)
        ps.set_delta("Neck", qh)
        ps.set_delta("Head", qh.inverted() @ qn)

    def heart_w(self, t):
        """Вес руки у сердца: подходит до кивка, держит, пока встречный рядом, и уходит в ходьбу до конца клипа."""
        tm, hw, _ = self.spec["nod"]
        return sstep(tm - hw - 0.45, tm - hw, t) * (1.0 - sstep(tm + hw + 0.10, tm + hw + 0.55, t))

    def hand_to_heart(self, ps, w):
        """Правая кисть от руки ходьбы к груди (HEART): запястье — по прямой, локоть и кисть — кратчайшим поворотом."""
        k, J = self.k, self.J
        Mc = ps.G["UpperChest"] @ S.REST_AXES["UpperChest"].transposed()
        palm = (Mc @ Vector((0.0, 0.0, -1.0))).normalized()
        fing = Mc @ Vector(HEART["fing"])
        fing = (fing - palm * fing.dot(palm)).normalized()
        gp = ps.pos("UpperChest") + Mc @ (Vector(HEART["palm"]) * k)
        wrist = gp - fing * (0.075 * k) - palm * (0.022 * k)
        Sj, E0, W0 = ps.pos("RightUpperArm"), ps.pos("RightLowerArm"), ps.pos("RightHand")
        ax = (W0 - Sj).normalized()
        pole0 = ((E0 - Sj) - ax * (E0 - Sj).dot(ax)).normalized()
        H0 = ps.G["RightHand"]
        Ht = S.frame_from(fing, palm)
        hr = S.frame_from(vslerp(H0.col[1], Ht.col[1], w), vslerp(H0.col[2], Ht.col[2], w))
        pole = pole0.lerp((Mc @ Vector(HEART["pole"])).normalized(), w).normalized()
        L1 = (J["RightLowerArm"] - J["RightUpperArm"]).length
        L2 = (J["RightHand"] - J["RightLowerArm"]).length
        wr = W0.lerp(wrist, w) + (Mc @ Vector((0.0, 0.0, 1.0))) * (HEART["arc"] * k * 4.0 * w * (1.0 - w))
        self.heart_reach = min(getattr(self, "heart_reach", 9.0), arm_ik(ps, -1, wr, pole, hr, L1, L2))

    def poses(self):
        out, infos = [], []
        for f in range(self.N + 1):
            ps, info = self.pose(f / FPS)
            out.append(ps)
            infos.append(info)
        return out, infos

    # ------------------------------------------------ события и числа для игры
    def events(self):
        """События шага, как в chr_man.json: удар пятки, вся стопа, отрыв пятки, отрыв носка; у удара — след
        (середина подошвы на земле): print — в системе клипа (на месте, от носителя), print_world — от места начала."""
        out = []
        kinds = (("heel_strike", "t_hs"), ("foot_flat", "t_ff"), ("heel_off", "t_ho"), ("toe_off", "t_to"))
        for c in self.contacts:
            for kind, attr in kinds:
                t = getattr(c, attr)
                if t < -1e-9 or t > self.Tc + 1e-9:
                    continue
                e = dict(t=round(t, 4), frame=round(t * FPS, 3), foot="L" if c.side > 0 else "R", type=kind, step=c.name)
                if kind == "heel_strike":
                    f = c.f
                    ank = Vector((c.x, f.Rh, c.z)) - f.Y @ f.ch
                    ctr = ank + f.Y @ Vector((0, -0.075 * f.k, 0.080 * f.k))
                    cx, cz = self.carrier(t)
                    e["print"] = dict(x=round(ctr.x - cx, 4), z=round(ctr.z - cz, 4), yaw_deg=round(c.yaw, 2),
                                      length_m=round(0.27 * f.k, 3), width_m=round(0.104 * f.k, 3))
                    e["print_world"] = dict(x=round(ctr.x, 4), z=round(ctr.z, 4))
                out.append(e)
        out.sort(key=lambda e: (e["t"], e["foot"]))
        return out

    def summary(self):
        lead = next(c for c in self.contacts if c.name.endswith("0") and c.t_hs == 0.0)
        back = next(c for c in self.contacts if c.side == lead.side and c.name.endswith("2"))
        return dict(duration_s=round(self.Tc, 4), forward_m=round(self.D, 4), lost_s=round(self.Tc - self.D / self.v, 4),
                    start_phase=self.ph0, end_phase=self.ph1 % 1.0, off_path_plan_s=[round(lead.t_to, 3), round(back.t_hs, 3)],
                    passer=dict(x_m=round(self.s * self.spec["passer_x"], 3),
                                load_x_m=round(self.s * self.spec.get("passer_load_x", self.spec["passer_x"]), 3),
                                alongside_t_s=self.spec["t_meet"], alongside_z_m=round(self.z_meet, 3)),
                    side="вправо" if self.s > 0 else "влево")


# ---------------------------------------------------------------- проход плечом (петля)
def deltas(ps):
    """Повороты костей «как в set_delta»: Q = Rp · Gpᵀ · G · Rᵀ."""
    out = {}
    for b in S.NAMES:
        if b not in ps.G:
            continue
        p = S.PARENT[b]
        Gp = ps.G[p] if p else Matrix.Identity(3)
        Rp = S.REST_AXES[p] if p else Matrix.Identity(3)
        out[b] = (Rp @ Gp.transposed() @ ps.G[b] @ S.REST_AXES[b].transposed()).to_quaternion()
    return out


def pass_pose(walk, phi, turn, head=10.0):
    """Ходьба с плечами, повёрнутыми к встречному: ноги, таз и ноша — ровно ходьба (смесь с ходьбой не двигает стоп),
    позвоночник доворачивается на turn градусов (плюс — влево), голова ещё на head."""
    ps, info = walk.pose(phi)
    Q = deltas(ps)
    out = S.Pose(ps.h)
    out.hips_pos = ps.hips_pos.copy()
    out.prop_pos = ps.prop_pos.copy()
    add = {"Spine": 0.30 * turn, "Chest": 0.35 * turn, "UpperChest": 0.35 * turn, "Neck": 0.45 * head,
           "Head": 0.55 * head}
    for b in S.NAMES:
        if b in ("Root", "Hips", "Prop") or b in LEGS:
            if b in ps.G:
                out.G[b] = ps.G[b].copy()
            continue
        q = Q[b]
        if b in add:
            q = G.Ry(add[b]).to_quaternion() @ q
        out.set_delta(b, q)
    return out, info
