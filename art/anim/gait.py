"""Ходьба кодом: стопы катятся по земле без проскальзывания, таз, корпус и руки — по биомеханике.

Фаза цикла φ ∈ [0, 1): 0 — удар левой пятки, 0,5 — удар правой. Клип на месте: человека двигает игра со
скоростью v, поэтому в клипе земля уходит назад со скоростью v, и стопа в опоре едет назад ровно так же.

Стопа в опоре — не доска, а качалка: пятка катится дугой (R 3 см), потом вся подошва стоит, потом стопа
поворачивается вокруг плюсны (пальцы лежат), потом носок катится по дуге (R 1,5 см) до отрыва. Каждый миг
опоры стопа стоит на земле точкой, которая не движется, — проскальзыванию неоткуда взяться. Перенос ноги —
гладкая кривая от отрыва носка до удара пятки с теми же скоростями на концах. Колено и бедро даёт точное
решение на два сустава (бедро и голень заданной длины); высота таза — из желаемого сгиба колена опорной ноги.

Углы и числа — по клинической норме ходьбы (Perry, Winter): удар пятки при почти прямом колене, колено
подгибается до ~15° при приёме веса, до ~60° в переносе; таз опускается в двойной опоре и поднимается над
опорной ногой, качается в стороны к опорной ноге, поворачивается вслед за шагом; плечи — навстречу тазу,
руки — навстречу ногам; голова держит взгляд ровно.
"""
import math

from mathutils import Matrix, Vector

import skel as S

D2R = math.pi / 180.0


# ---------------------------------------------------------------- кривые
def herm(p0, p1, m0, m1, t):
    t2, t3 = t * t, t * t * t
    return (2 * t3 - 3 * t2 + 1) * p0 + (t3 - 2 * t2 + t) * m0 + (-2 * t3 + 3 * t2) * p1 + (t3 - t2) * m1


def seg(u, u0, u1, p0, p1, d0, d1):
    """Эрмит на [u0, u1]: значения p0, p1 и производные по u — d0, d1."""
    L = u1 - u0
    return herm(p0, p1, d0 * L, d1 * L, (u - u0) / L)


class Keys:
    """Кусочный Эрмит по ключам (u, значение, наклон или None): None — наклон Катмулла–Рома."""

    def __init__(self, keys):
        self.k = sorted(keys)
        n = len(self.k)
        self.m = []
        for i, (u, v, d) in enumerate(self.k):
            if d is not None:
                self.m.append(d)
            else:
                u0, v0, _ = self.k[max(0, i - 1)]
                u1, v1, _ = self.k[min(n - 1, i + 1)]
                self.m.append((v1 - v0) / (u1 - u0))

    def __call__(self, u):
        k = self.k
        if u <= k[0][0]:
            return k[0][1]
        for i in range(len(k) - 1):
            if u <= k[i + 1][0]:
                return seg(u, k[i][0], k[i + 1][0], k[i][1], k[i + 1][1], self.m[i], self.m[i + 1])
        return k[-1][1]


def bump(s, a, b):
    """Горб на [0, 1] с нулём и нулевым наклоном на концах, высота 1 в точке a / (a + b)."""
    if s <= 0.0 or s >= 1.0:
        return 0.0
    sp = a / (a + b)
    return (s ** a * (1 - s) ** b) / (sp ** a * (1 - sp) ** b)


def smoothstep(e0, e1, x):
    t = min(1.0, max(0.0, (x - e0) / (e1 - e0)))
    return t * t * (3 - 2 * t)


def Rx(deg):
    return Matrix.Rotation(deg * D2R, 3, "X")


def Ry(deg):
    return Matrix.Rotation(deg * D2R, 3, "Y")


def Rz(deg):
    return Matrix.Rotation(deg * D2R, 3, "Z")


def pitch(deg):
    """Наклон стопы: плюс — носок вверх (поворот вокруг +X на минус угол)."""
    return Rx(-deg)


def per_smooth(vals, sigma):
    """Сглаживание по кругу (цикл замкнут) гауссом; sigma — доля цикла."""
    n = len(vals)
    r = max(1, int(3 * sigma * n))
    w = [math.exp(-0.5 * (i / (sigma * n)) ** 2) for i in range(-r, r + 1)]
    sw = sum(w)
    return [sum(w[j + r] * vals[(i + j) % n] for j in range(-r, r + 1)) / sw for i in range(n)]


# ---------------------------------------------------------------- параметры
def walk_params(kind="field", height=S.REF_H):
    """Ходьба по полю 1,26 м/с и по дороге 1,83 м/с (сутки 10 минут, журнал решений 29.11).
    Длина шага — по «отношению ходьбы» шаг/каденция ≈ 0,0064 м·мин (взрослые 1,6–1,8 м): поле 0,69 м,
    дорога 0,85 м. Каденция 109 и 129 шагов в минуту. Цикл — целое число кадров при 30 к/с."""
    base = dict(
        fps=30, height=height,
        # опора: доли цикла
        beta=0.60, ff=0.10, ho=0.28, tr=0.49,
        # наклон стопы, градусы (плюс — носок вверх); наклоны кривых — градусы на долю цикла
        thHS=12.0, dthHS=-170.0, btHS=8.0, dbtHS=-90.0,
        thTR=-27.0, dthTR=-260.0, thTO=-62.0, dthTO=-280.0, ttTO=-24.0, dttTO=-380.0,
        # перенос: наклон стопы по ключам (доля переноса, градусы)
        sw_th=[(0.20, -40.0), (0.50, -9.0)], sw_peak=(0.82, 16.0),
        sw_bt=[(0.30, 12.0), (0.80, 6.0)],
        lift=0.044, lift_ab=(1.8, 4.5), medial=0.010,
        # в переносе стопа висит за голенью: тыльное сгибание голеностопа по доле переноса (Perry)
        sw_dorsi=[(0.0, -15.0), (0.35, -2.0), (0.6, 1.0), (0.8, 3.0), (1.0, 0.0)], sw_follow=(0.04, 0.28, 0.72, 0.94),
        step_width=0.105, toe_out=7.0,
        # таз
        under_hip=0.21,            # доля цикла, когда голеностоп опорной ноги под тазобедренным суставом
        knee_des=[(0.0, 3.5), (0.13, 17.0), (0.30, 7.0), (0.44, 4.5), (0.50, 5.0)],
        knee_min=1.5, sway=0.019, sway_lag=0.03, yaw=4.0, list_=4.0, tilt=1.0, surge=0.04,
        # корпус, руки, голова
        lean=3.0, thorax_yaw=3.0, arm_mean=-4.0, arm_amp=16.0, arm_lag=0.04, arm_abd=9.0, arm_twist=12.0,
        elbow_mean=18.0, elbow_amp=9.0, elbow_lag=0.07, hand_amp=6.0, hand_lag=0.11, look_down=4.0,
        clav_drop=3.0, clav_swing=2.0,
    )
    if kind == "field":
        base.update(name="anm_walk_field", v=1.26, frames=33)
    elif kind == "road":
        # быстрый шаг: опора короче (57 %), таз в двойной опоре ниже, колено при приёме веса сильнее
        base.update(name="anm_walk_road", v=1.83, frames=28, beta=0.56, ff=0.09, ho=0.26, tr=0.46,
                    thHS=15.0, dthHS=-230.0, thTR=-29.0, dthTR=-320.0, thTO=-70.0, dthTO=-340.0, ttTO=-28.0,
                    dttTO=-440.0, sw_th=[(0.20, -44.0), (0.50, -10.0)], sw_peak=(0.82, 19.0), lift=0.048,
                    step_width=0.095, sway=0.014, yaw=5.5, list_=4.5, tilt=1.4, surge=0.05,
                    knee_des=[(0.0, 5.0), (0.13, 22.0), (0.28, 13.0), (0.40, 8.0), (0.50, 8.0)],
                    lean=5.0, thorax_yaw=4.0, arm_mean=-5.0, arm_amp=23.0, elbow_mean=24.0, elbow_amp=14.0,
                    hand_amp=8.0, under_hip=0.205)
    elif kind in ("log", "sack"):
        # с ношей по полю: скорость та же (как в «ВиМ»), шаг короче и чаще, колени мягче, опора длиннее,
        # таз меньше вертится, корпус вперёд; руки держат ношу, свободная рука качается слабо
        base.update(name="anm_walk_" + kind, v=1.26, frames=30, beta=0.62, ff=0.10, ho=0.29, tr=0.50, under_hip=0.205,
                    knee_des=[(0.0, 5.0), (0.13, 21.0), (0.30, 11.0), (0.44, 8.0), (0.50, 8.0)],
                    lift=0.034, sw_peak=(0.82, 12.0), thHS=9.0, dthHS=-140.0, sway=0.021, yaw=2.5, list_=3.0,
                    surge=0.03, thorax_yaw=1.5, arm_amp=11.0, arm_mean=-3.0, elbow_mean=22.0, elbow_amp=6.0,
                    load=kind)
        # полюс локтя — в осях UpperChest
        if kind == "log":       # бревно на правом плече: корпус и голова от бревна влево, правая ключица чуть вверх
            base.update(lean=5.0, lean_side=4.0, head_roll=8.0, clav_lift_r=5.0, clav_bounce=1.4,
                        elbow_pole={"RightHand": (-0.90, -0.85, 0.20)})     # локоть вниз и наружу: предплечье под бревном
        else:                   # мешок 4 пуда на спине: таз и корпус вперёд на 55° (центр масс с мешком над стопами),
            # кисти через плечи держат ушки, локти вперёд; голова смотрит вперёд; колени мягче (lift.CARRY — та же поза)
            base.update(lean=38.0, pelvis_pitch=17.0, lean_side=0.0, head_roll=0.0, clav_lift_r=0.0, clav_lift=4.0,
                        clav_bounce=0.8, look_down=14.0,
                        knee_des=[(0.0, 6.0), (0.13, 23.0), (0.30, 13.0), (0.44, 9.0), (0.50, 9.0)],
                        elbow_pole={"LeftHand": (0.35, 0.55, 1.0), "RightHand": (-0.35, 0.55, 1.0)})
    else:
        raise ValueError(kind)
    # женщина — своя фигура (skel.FIGURES, add_figure); мужчина другого роста — мужчина в масштабе: отвод рук и шаг мужские
    woman = is_woman(height)
    base["arm_abd"] = base["arm_abd"] + (ARM_ABD_WIDE if woman else ARM_ABD_MAN)   # понёва: руки чуть в стороны
    if height != S.REF_H:
        # другой рост при той же скорости: «отношение ходьбы» шаг/каденция растёт с ростом, тогда каденция ∝ 1/√рост —
        # цикл длиннее в √(рост/1,70) раз (женщина 1,58: поле 32 кадра, дорога 27, с ношей 29); ширина шага — в масштабе
        base["frames"] = int(round(base["frames"] * math.sqrt(height / S.REF_H)))
        if woman and kind == "road" and height < S.REF_H:   # дорога: шаг — та же доля роста, что у мужчины (подол цел)
            base["frames"] = int(round(base["frames"] * height / S.REF_H / math.sqrt(height / S.REF_H)))
        base["step_width"] = base["step_width"] * height / S.REF_H
        if woman and kind == "sack":    # лёгкое тело (54,6 кг) с тем же мешком 64 кг: корпус вперёд ещё на 8° — центр масс над опорой
            base["lean"] = base["lean"] + 9.0 + max(0.0, 1.58 - height) * 150.0     # ниже ростом — легче: ещё вперёд
            base["pelvis_pitch"] = base["pelvis_pitch"] + 2.0
    base["T"] = base["frames"] / base["fps"]
    base["stride"] = base["v"] * base["T"]
    base["step"] = base["stride"] / 2
    return base


# ---------------------------------------------------------------- стопа
class Foot:
    """Одна стопа: опора — качалка (пятка, плоско, плюсна, носок), перенос — кривая. Всё в мире (glTF)."""

    def __init__(self, P, side):
        self.P = P
        self.side = side                          # +1 левая, −1 правая
        k = P["height"] / S.REF_H
        self.k = k
        self.ch = Vector((0, -0.045 * k, -0.025 * k))   # центр дуги пятки от голеностопа
        self.Rh = 0.030 * k
        self.m = Vector((0, -0.072 * k, 0.135 * k))     # сгиб у плюсны (кость Toes), 3 мм над подошвой
        self.ct = Vector((0, -0.060 * k, 0.200 * k))    # центр дуги носка
        self.Rt = 0.015 * k
        self.psi = side * P["toe_out"]
        self.Y = Ry(self.psi)
        self.h = self.Y @ Vector((0, 0, 1))
        self.x_fp = side * P["step_width"] / 2
        self.offset = 0.0 if side > 0 else 0.5
        self.z0 = None                             # след (центр дуги пятки, когда стопа плоско), мир, цикл 0

    # опора: u ∈ [0, β]
    def stance_angles(self, u):
        P = self.P
        if u <= P["ff"]:
            th = seg(u, 0, P["ff"], P["thHS"], 0.0, P["dthHS"], 0.0)
            bt = seg(u, 0, P["ff"], P["btHS"], 0.0, P["dbtHS"], 0.0)
            return th, th + bt
        if u <= P["ho"]:
            return 0.0, 0.0
        if u <= P["tr"]:
            th = seg(u, P["ho"], P["tr"], 0.0, P["thTR"], 0.0, P["dthTR"])
            return th, 0.0
        th = seg(u, P["tr"], P["beta"], P["thTR"], P["thTO"], P["dthTR"], P["dthTO"])
        tt = seg(u, P["tr"], P["beta"], 0.0, P["ttTO"], 0.0, P["dttTO"])
        return th, tt

    def stance_ankle(self, u, zfp):
        """Голеностоп в опоре при следе zfp (мир): катимся по пятке, стоим, поворот у плюсны, катимся по носку."""
        th, tt = self.stance_angles(u)
        C0 = Vector((self.x_fp, self.Rh, zfp))
        Y = self.Y
        if th > 0.0:                                # пятка
            C = C0 - self.h * (self.Rh * th * D2R)
            return C - (Y @ pitch(th)) @ self.ch, th, tt
        if tt >= 0.0:                               # плоско или поворот у плюсны (пальцы лежат)
            M = C0 - Y @ self.ch + Y @ self.m
            return M - (Y @ pitch(th)) @ self.m, th, tt
        Ct0 = C0 - Y @ self.ch + Y @ self.ct        # носок катится
        Ct = Ct0 + self.h * (self.Rt * (-tt) * D2R)
        M = Ct - (Y @ pitch(tt)) @ (self.ct - self.m)
        return M - (Y @ pitch(th)) @ self.m, th, tt

    def setup_swing(self):
        P = self.P
        b, e = P["beta"], 1e-4
        self.A_TO, self.th_TO, self.tt_TO = self.stance_ankle(b, self.z0)
        Ae = self.stance_ankle(b - e, self.z0)[0]
        self.dA_TO = (self.A_TO - Ae) / e
        self.A_HS, th, tt = self.stance_ankle(0.0, self.z0 + P["stride"])
        Ae = self.stance_ankle(e, self.z0 + P["stride"])[0]
        self.dA_HS = (Ae - self.A_HS) / e
        L = 1.0 - b
        sk = [(0.0, P["thTO"], P["dthTO"] * L)] + [(s, v, None) for s, v in P["sw_th"]]
        sk += [(P["sw_peak"][0], P["sw_peak"][1], 0.0), (1.0, P["thHS"], P["dthHS"] * L)]
        self.sw_th = Keys(sk)
        btTO = P["ttTO"] - P["thTO"]
        dbtTO = P["dttTO"] - P["dthTO"]
        bk = [(0.0, btTO, dbtTO * L)] + [(s, v, None) for s, v in P["sw_bt"]] + [(1.0, P["btHS"], P["dbtHS"] * L)]
        self.sw_bt = Keys(bk)

    def swing(self, u):
        P = self.P
        L = 1.0 - P["beta"]
        s = (u - P["beta"]) / L
        A0, A1, d0, d1 = self.A_TO, self.A_HS, self.dA_TO * L, self.dA_HS * L
        a, bb = P["lift_ab"]
        x = herm(A0.x, A1.x, d0.x, d1.x, s) - self.side * P["medial"] * bump(s, 2.0, 2.0)
        y = herm(A0.y, A1.y, d0.y, d1.y, s) + P["lift"] * self.k * bump(s, a, bb)
        z = herm(A0.z, A1.z, d0.z, d1.z, s)
        th = self.sw_th(s)
        return Vector((x, y, z)), th, th + self.sw_bt(s)

    def state(self, phi):
        """(голеностоп в мире, наклон стопы, наклон пальцев, в опоре ли, своя фаза u)."""
        P = self.P
        w = phi - self.offset
        n = math.floor(w)
        u = w - n
        zfp = self.z0 + n * P["stride"]
        if u <= P["beta"]:
            A, th, tt = self.stance_ankle(u, zfp)
            return A, th, tt, True, u
        A, th, tt = self.swing(u)
        return A + Vector((0, 0, n * P["stride"])), th, tt, False, u

    def rot(self, th):
        return self.Y @ pitch(th)

    def sole_points(self, A, th, tt):
        """Точки подошвы в мире: пятка (задняя и нижняя), середина, плюсна снизу, кончик носка."""
        k = self.k
        Rf, Rt = self.rot(th), self.rot(tt)
        M = A + Rf @ self.m
        pts = [A + Rf @ Vector((0, -0.045 * k, -0.055 * k)), A + Rf @ Vector((0, -0.075 * k, -0.025 * k)),
               A + Rf @ Vector((0, -0.075 * k, 0.05 * k)), A + Rf @ Vector((0, -0.075 * k, 0.12 * k)),
               M + Rt @ (Vector((0, -0.075 * k, 0.17 * k)) - self.m), M + Rt @ (Vector((0, -0.060 * k, 0.215 * k)) - self.m)]
        return pts


# ---------------------------------------------------------------- ходьба целиком
def leg_ik(Hp, At, L1, L2, pole):
    """Колено по двум длинам: (колено, базис бедра, базис голени, запас длины ноги в метрах)."""
    v = At - Hp
    d = v.length
    margin = L1 + L2 - d
    d = min(d, L1 + L2 - 1e-6)
    u = v.normalized()
    w = (pole - u * pole.dot(u)).normalized()
    ca = max(-1.0, min(1.0, (L1 * L1 + d * d - L2 * L2) / (2 * L1 * d)))
    sa = math.sqrt(max(0.0, 1 - ca * ca))
    K = Hp + (u * ca + w * sa) * L1
    yt = (K - Hp).normalized()
    ys = (At - K).normalized()
    Bt = S.frame_from(yt, w - yt * w.dot(yt))
    Bs = S.frame_from(ys, -(w - ys * w.dot(ys)))
    return K, Bt, Bs, margin


class Walk:
    def __init__(self, P):
        self.P = P
        k = P["height"] / S.REF_H
        self.k = k
        J = S.joints(P["height"])
        self.J = J
        self.L1 = (J["LeftLowerLeg"] - J["LeftUpperLeg"]).length
        self.L2 = (J["LeftFoot"] - J["LeftLowerLeg"]).length
        self.hip_off = {+1: J["LeftUpperLeg"] - J["Hips"], -1: J["RightUpperLeg"] - J["Hips"]}
        self.feet = {+1: Foot(P, +1), -1: Foot(P, -1)}
        self.kdes = Keys([(u, v, None) for u, v in P["knee_des"]])
        self.dorsi = Keys([(u, v, None) for u, v in P["sw_dorsi"]])
        # след левой: голеностоп (плоская стопа) под тазобедренным суставом в фазе under_hip
        fl = self.feet[+1]
        a_flat = -(fl.Y @ fl.ch).z                   # голеностоп впереди центра дуги пятки
        z_hip = P["v"] * P["under_hip"] * P["T"]
        fl.z0 = z_hip - a_flat
        self.feet[-1].z0 = fl.z0 + P["stride"] / 2      # правая: удар в фазе 0,5 на полшага впереди
        for f in self.feet.values():
            f.setup_swing()
        self._pelvis()

    # таз: место и повороты без высоты
    def pelvis_xz_rot(self, phi):
        P = self.P
        T, v = P["T"], P["v"]
        x = P["sway"] * self.k * math.sin(2 * math.pi * (phi - P["sway_lag"]))
        surge = P["surge"] * v * T / (4 * math.pi) * math.sin(4 * math.pi * phi)
        z = v * phi * T + surge
        yaw = -P["yaw"] * math.cos(2 * math.pi * (phi - 0.02))
        lst = P["list_"] * (0.8 * math.sin(2 * math.pi * (phi + 0.10)) + 0.2 * math.sin(4 * math.pi * (phi + 0.02)))
        tilt = P["tilt"] * math.cos(4 * math.pi * (phi - 0.45)) + P.get("pelvis_pitch", 0.0)
        R = Ry(yaw) @ Rz(lst) @ Rx(tilt)
        return x, z, R, (yaw, lst, tilt)

    def _hip_y_for(self, side, phi, kappa_deg, x, z, R):
        """Высота таза, при которой колено этой ноги согнуто на kappa (или None, если не достать)."""
        f = self.feet[side]
        A = f.state(phi)[0]
        o = R @ self.hip_off[side]
        L1, L2 = self.L1, self.L2
        kap = kappa_deg * D2R
        d2 = L1 * L1 + L2 * L2 + 2 * L1 * L2 * math.cos(kap)
        hx, hz = x + o.x - A.x, z + o.z - A.z
        r2 = d2 - hx * hx - hz * hz
        if r2 <= 0:
            return None
        return A.y - o.y + math.sqrt(r2)

    def _pelvis(self):
        P = self.P
        n = 720
        des, lim = [], []
        for i in range(n):
            phi = i / n
            x, z, R, _ = self.pelvis_xz_rot(phi)
            ys, yl = [], []
            for side, f in self.feet.items():
                u = (phi - f.offset) % 1.0
                stance = u <= P["beta"]
                ylim = self._hip_y_for(side, phi, P["knee_min"], x, z, R)
                if ylim is not None:
                    yl.append(ylim)
                if stance and u <= 0.5:
                    yd = self._hip_y_for(side, phi, self.kdes(u), x, z, R)
                    if yd is not None:
                        ys.append(yd)
            lim.append(min(yl) if yl else 9.0)
            des.append(min(ys + yl) if (ys or yl) else 0.9)
        y = per_smooth(des, 0.012)
        for _ in range(30):                     # жёсткая граница: нога не длиннее себя
            over = [max(0.0, a - b + 0.0015) for a, b in zip(y, lim)]
            if max(over) <= 0.0:
                break
            corr = per_smooth(over, 0.006)
            y = [a - 1.6 * c for a, c in zip(y, corr)]
        self.ygrid = y
        self.ylim = lim

    def hip_y(self, phi):
        n = len(self.ygrid)
        t = (phi % 1.0) * n
        i = int(math.floor(t))
        a = t - i
        y0, y1 = self.ygrid[i % n], self.ygrid[(i + 1) % n]
        return y0 + (y1 - y0) * a

    # ------------------------------------------------ поза кадра
    def pose(self, phi):
        P = self.P
        ps = S.Pose(P["height"])
        x, z, R, (yaw, lst, tilt) = self.pelvis_xz_rot(phi)
        y = self.hip_y(phi)
        shift = P["v"] * phi * P["T"]                     # клип на месте: мир уезжает назад
        ps.hips_pos = Vector((x, y, z - shift))
        ps.set_delta("Root", S.rot((0, 1, 0), 0))
        ps.set_global("Hips", R)
        info = {"phi": phi, "yaw": yaw, "list": lst, "tilt": tilt, "hips": ps.hips_pos.copy(), "feet": {}}
        for side, f in self.feet.items():
            A, th, tt, stance, u = f.state(phi)
            Hp = Vector((x, y, z)) + R @ self.hip_off[side]
            K, Bt, Bs, margin = leg_ik(Hp, A, self.L1, self.L2, f.h)
            if not stance:
                th, tt = self.swing_foot(f, u, th, tt, Bs)
            sfx = "Left" if side > 0 else "Right"
            ps.set_global(sfx + "UpperLeg", Bt)
            ps.set_global(sfx + "LowerLeg", Bs)
            ps.set_global(sfx + "Foot", f.rot(th) @ S.REST_AXES[sfx + "Foot"])
            ps.set_global(sfx + "Toes", f.rot(tt) @ S.REST_AXES[sfx + "Toes"])
            sole = [p - Vector((0, 0, shift)) for p in f.sole_points(A, th, tt)]
            info["feet"][side] = dict(A=A - Vector((0, 0, shift)), th=th, tt=tt, stance=stance, u=u, margin=margin,
                                      hip=Hp - Vector((0, 0, shift)), knee=K - Vector((0, 0, shift)), sole=sole)
        self._upper(ps, phi, R, yaw, lst)
        return ps, info

    def swing_foot(self, f, u, th_w, tt_w, Bs):
        """Стопа в переносе: от кривой в мире к «висит за голенью» и обратно (вес — гладкий горб)."""
        P = self.P
        s = (u - P["beta"]) / (1.0 - P["beta"])
        up = -(Bs @ Vector((0, 1, 0)))                      # голень снизу вверх
        alpha = math.degrees(math.atan2(up.dot(f.h), up.y))  # наклон голени вперёд: стопа под 90° к ней
        a0, a1, a2, a3 = P["sw_follow"]
        w = smoothstep(a0, a1, s) * (1.0 - smoothstep(a2, a3, s))
        th = (1 - w) * th_w + w * (-alpha + self.dorsi(s))     # стопа под 90° к голени: носок вниз на её наклон
        return th, th + (tt_w - th_w)

    def grip_arm(self, ps, hand, gp, palm, fing):
        """Рука держит ношу: хват (точка на ноше, нормаль ладони, пальцы) — в мире, от кости Prop; локоть и плечо —
        точным решением на два сустава (полюс локтя — в осях UpperChest), кисть — ладонью к ноше."""
        P = self.P
        side = 1 if hand.startswith("Left") else -1
        sfx = "Left" if side > 0 else "Right"
        palm = palm.normalized()
        fing = (fing - palm * fing.dot(palm)).normalized()
        k = self.k
        wrist = gp - fing * (0.075 * k) - palm * (0.022 * k)        # середина ладони на ноше, запястье позади
        Sj = ps.pos(sfx + "UpperArm")
        L1 = (self.J[sfx + "LowerArm"] - self.J[sfx + "UpperArm"]).length
        L2 = (self.J[sfx + "Hand"] - self.J[sfx + "LowerArm"]).length
        pole = ps.G["UpperChest"] @ Vector(P["elbow_pole"][hand])
        v = wrist - Sj
        d = min(v.length, L1 + L2 - 1e-4)
        self.reach = min(getattr(self, "reach", 9.0), L1 + L2 - v.length)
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
        ps.set_global(sfx + "Hand", S.frame_from(fing, palm))

    def _upper(self, ps, phi, Rp, yaw, lst):
        P = self.P
        c = lambda ph: math.cos(2 * math.pi * ph)        # noqa: E731
        lean = P["lean"]
        thor_yaw_w = P["thorax_yaw"] * c(phi - 0.03)      # плечи навстречу тазу (в мире)
        rel_yaw = thor_yaw_w - yaw
        rel_roll = -0.85 * lst
        bob = 0.8 * math.cos(4 * math.pi * (phi - 0.06))   # корпус чуть кивает на приёме веса
        parts = (("Spine", 0.30, 0.45), ("Chest", 0.35, 0.35), ("UpperChest", 0.35, 0.20))
        side_lean = P.get("lean_side", 0.0)                # плюс — верх корпуса к левой стороне (+X)
        for b, wy, wl in parts:
            Q = (Ry(rel_yaw * wy) @ Rz(rel_roll * wy - side_lean * wl) @ Rx(lean * wl + bob * wl)).to_quaternion()
            ps.set_delta(b, Q)
        # ключицы: чуть опущены, вперёд-назад с рукой; под ношей правая приподнята и чуть пружинит на шаге
        prop = P.get("prop")
        grips = prop.grips if prop is not None else {}
        bounce = P.get("clav_bounce", 0.0) * math.cos(4 * math.pi * (phi - 0.08))
        for side in (+1, -1):
            sfx = "Left" if side > 0 else "Right"
            ph_arm = phi - (0.5 if side > 0 else 0.0) - P["arm_lag"]
            sw = c(ph_arm)
            lift = -P["clav_drop"]
            if P.get("load"):
                lift = (P.get("clav_lift_r", 0.0) if side < 0 else 0.0) + P.get("clav_lift", 0.0) - bounce
            swing_c = 0.0 if (sfx + "Hand") in grips else P["clav_swing"] * sw
            Q = (Ry(-side * swing_c) @ Rz(side * lift)).to_quaternion()
            ps.set_delta(sfx + "Shoulder", Q)
            if (sfx + "Hand") in grips:
                continue
            flex = P["arm_mean"] + P["arm_amp"] * sw
            Qa = (Rx(-flex) @ Rz(-side * (90.0 - P["arm_abd"])) @ S.rot((side, 0, 0), P["arm_twist"]).to_matrix())
            ps.set_delta(sfx + "UpperArm", Qa.to_quaternion())
            el = P["elbow_mean"] + P["elbow_amp"] * c(ph_arm - P["elbow_lag"])
            ps.set_delta(sfx + "LowerArm", Ry(-side * el).to_quaternion())
            hd = P["hand_amp"] * c(ph_arm - P["hand_lag"])
            ps.set_delta(sfx + "Hand", (Ry(-side * hd) @ Rz(-side * 6.0)).to_quaternion())
        if prop is not None:            # ноша на кости Prop едет за костью тела (плечо или грудь), руки — к хватам
            bone, C = prop.carry
            Bw = ps.G[bone].to_4x4()
            Bw.translation = ps.pos(bone)
            M = Bw @ C
            ps.set_prop(M)
            R3 = M.to_3x3()
            for hand, (gp, palm, fing) in grips.items():
                self.grip_arm(ps, hand, M @ gp, R3 @ palm, R3 @ fing)
        # голова держит взгляд: мировой поворот головы — только взгляд чуть вниз (и наклон от бревна)
        Guc = ps.G["UpperChest"]                          # оси UpperChest в исходной позе — единичные
        want = Rz(-P.get("head_roll", 0.0)) @ Rx(P["look_down"])
        tot = Guc.transposed() @ want
        qn = tot.to_quaternion()
        from mathutils import Quaternion
        qh = Quaternion().slerp(qn, 0.45)
        ps.set_delta("Neck", qh)
        ps.set_delta("Head", qh.inverted() @ qn)



# ---------------------------------------------------------------- стоит
ARM_ABD_WIDE = 9.0      # женщина: руки отведены на 9° больше — кисть проходит мимо понёвы, а не сквозь неё
ARM_ABD_MAN = 4.5       # мужчина: на 4,5° больше — кисть мимо полы рубахи (проверка hands_body мужчин, 30.11)


def is_woman(height):
    """Тело этого роста — своя фигура женщины (skel.FIGURES: 1,58 и заведённые add_figure)? Мужчина любого роста — нет:
    он мужчина в масштабе. Рост сам по себе пола не говорит (Третьяк 1,75, Завид 1,65 — мужчины)."""
    return S.figure_of(height) not in (None, "man")


def stand_params(height=S.REF_H):
    """Стоит: петля 6 с — два вдоха, перенос веса с ноги на ногу, взгляд влево и вправо; стопы на месте.
    Тело со своими суставами (женщина 1,58): таз — на столько же ниже своего сустава, как у мужчины (hips_dy)."""
    P = _stand_params(height)
    woman = is_woman(height)            # мужчина другого роста — мужчина в масштабе: таз на своём месте (hips_dy = 0)
    P["arm_abd"] = P["arm_abd"] + (ARM_ABD_WIDE if woman else ARM_ABD_MAN)
    if woman:
        k = height / S.REF_H
        P["hips_dy"] = S.joints(height)["Hips"].y - S.JOINTS_170["Hips"][1] * k
    return P


def _stand_params(height):
    return dict(name="anm_stand", kind="stand", v=0.0, fps=30, frames=180, height=height,
                feet={+1: (0.095, 0.012, 9.0), -1: (-0.095, -0.018, -9.0)},     # x, z голеностопа, носок наружу
                hips_y=0.8995, shift_x=0.014, shift_z=0.004, yaw=1.5, list_=2.0, breath_bob=0.0015,
                breath_chest=0.7, breath_clav=0.9, arm_flex=2.0, arm_sway=1.5, arm_abd=9.0, arm_twist=12.0,
                elbow=14.0, look_down=5.0,
                look=[(0.0, 0.0), (0.18, 0.0), (0.30, 22.0), (0.42, 19.0), (0.53, 0.0), (0.66, 0.0), (0.75, -12.0),
                      (0.85, -10.0), (0.93, 0.0), (1.0, 0.0)], T=6.0)


class Stand:
    def __init__(self, P):
        self.P = P
        self.k = P["height"] / S.REF_H
        J = S.joints(P["height"])
        self.J = J
        self.L1 = (J["LeftLowerLeg"] - J["LeftUpperLeg"]).length
        self.L2 = (J["LeftFoot"] - J["LeftLowerLeg"]).length
        self.hip_off = {+1: J["LeftUpperLeg"] - J["Hips"], -1: J["RightUpperLeg"] - J["Hips"]}
        self.look = Keys([(u, v, 0.0) for u, v in P["look"]])
        self.feet = {}
        for side, (x, z, psi) in P["feet"].items():
            Y = Ry(psi)
            self.feet[side] = (Vector((x * self.k, 0.075 * self.k, z * self.k)), Y, Y @ Vector((0, 0, 1)), psi)

    def pose(self, phi):
        P, k = self.P, self.k
        s1, s2 = math.sin(2 * math.pi * phi), math.sin(4 * math.pi * phi)
        ps = S.Pose(P["height"])
        x = P["shift_x"] * k * s1                       # вес на левую ногу в 0,25, на правую в 0,75
        y = P["hips_y"] * k + P.get("hips_dy", 0.0) + P["breath_bob"] * k * s2
        z = P["shift_z"] * k * math.sin(2 * math.pi * phi + 1.0)
        yaw = P["yaw"] * math.sin(2 * math.pi * phi + 0.5)
        lst = P["list_"] * s1                            # бедро ненагруженной ноги ниже
        R = Ry(yaw) @ Rz(lst)
        # нога не длиннее себя: таз не выше, чем позволяет колено 2,5° у каждой ноги (гладкий минимум, 1,5 мм)
        kap = 2.5 * D2R
        d2 = self.L1 ** 2 + self.L2 ** 2 + 2 * self.L1 * self.L2 * math.cos(kap)
        ys = [y]
        for side, (A, _, _, _) in self.feet.items():
            o = R @ self.hip_off[side]
            hx, hz = x + o.x - A.x, z + o.z - A.z
            ys.append(A.y - o.y + math.sqrt(max(0.0, d2 - hx * hx - hz * hz)))
        kk = 0.0015 * k
        y = -kk * math.log(sum(math.exp(-(v - min(ys)) / kk) for v in ys)) + min(ys)
        ps.hips_pos = Vector((x, y, z))
        ps.set_delta("Root", S.rot((0, 1, 0), 0))
        ps.set_global("Hips", R)
        info = {"phi": phi, "feet": {}}
        for side, (A, Y, h, psi) in self.feet.items():
            Hp = Vector((x, y, z)) + R @ self.hip_off[side]
            K, Bt, Bs, margin = leg_ik(Hp, A, self.L1, self.L2, h)
            sfx = "Left" if side > 0 else "Right"
            ps.set_global(sfx + "UpperLeg", Bt)
            ps.set_global(sfx + "LowerLeg", Bs)
            ps.set_global(sfx + "Foot", Y @ S.REST_AXES[sfx + "Foot"])
            ps.set_global(sfx + "Toes", Y @ S.REST_AXES[sfx + "Toes"])
            info["feet"][side] = dict(margin=margin, knee=math.degrees(math.acos(max(-1.0, min(1.0, (Bt @ Vector((0, 1, 0))).dot(Bs @ Vector((0, 1, 0))))))))
        head_yaw = self.look(phi)
        breath = P["breath_chest"] * s2                  # вдох — грудь чуть назад и вверх
        for b, wl, wy in (("Spine", 0.45, 0.0), ("Chest", 0.35, 0.05), ("UpperChest", 0.20, 0.12)):
            ps.set_delta(b, (Ry(-yaw * 0.5 * (b == "Spine") + head_yaw * wy) @ Rz(-0.8 * lst * wl) @ Rx(-breath * wl)).to_quaternion())
        for side in (+1, -1):
            sfx = "Left" if side > 0 else "Right"
            ps.set_delta(sfx + "Shoulder", Rz(side * (-3.0 + P["breath_clav"] * s2)).to_quaternion())
            flex = P["arm_flex"] + P["arm_sway"] * math.sin(2 * math.pi * phi - 0.6) * side
            Qa = Rx(-flex) @ Rz(-side * (90.0 - P["arm_abd"])) @ S.rot((side, 0, 0), P["arm_twist"]).to_matrix()
            ps.set_delta(sfx + "UpperArm", Qa.to_quaternion())
            ps.set_delta(sfx + "LowerArm", Ry(-side * (P["elbow"] + 1.5 * s2)).to_quaternion())
            ps.set_delta(sfx + "Hand", (Ry(-side * 3.0) @ Rz(-side * 8.0)).to_quaternion())
        from mathutils import Quaternion
        want = Ry(head_yaw) @ Rx(P["look_down"] + 1.0 * math.sin(2 * math.pi * phi * 3))
        tot = ps.G["UpperChest"].transposed() @ want
        qn = tot.to_quaternion()
        qh = Quaternion().slerp(qn, 0.45)
        ps.set_delta("Neck", qh)
        ps.set_delta("Head", qh.inverted() @ qn)
        return ps, info
