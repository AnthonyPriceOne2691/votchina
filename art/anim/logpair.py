"""Бревно сруба вдвоём (механика 13.6): ожидание второго, подъём по счёту, ходьба в ногу, опускание — anm_logpair_*.

Как держит окно (ответ клиента 30.11, заявка «бревно вдвоём — Prop»): у каждого из двоих кость Prop — его точка на оси
бревна. Окно рисует бревно 6 м серединой между Prop первого и Prop второго. Клипы у двоих одни и те же, в одной фазе,
второй позади первого ровно на PAIR_D. Поэтому обе точки движутся одинаково, и бревно всегда параллельно ходу и
горизонтально. Поворот Prop — как у Root: ось бревна — +Z клипа, верх — +Y.

Вес: бревно 6 м — 115–195 кг, на плечо каждому 60–100. В равновесии — половина, 78 кг, в точке Prop.
Стопы в ожидании, подъёме и опускании стоят на месте (STANCE), бревно лежит справа вдоль хода, ось — на высоте радиуса.
Числа — прикидка аниматора; проверки — logpair_build.py по готовому GLB.
"""
import math

import numpy as np
from mathutils import Matrix, Quaternion, Vector

import gait as G
import lift as L
import skel as S

D2R = math.pi / 180.0
FPS = 30
R_LOG = 0.12            # радиус бревна: модель окна bld_log_carry.glb, ~0,12 м
L_LOG = 6.0
PAIR_D = 3.6            # между точками Prop: держат в 1,2 м от концов (0,2 длины — бревно меньше всего гнётся и не «играет»)
END_OFF = (L_LOG - PAIR_D) / 2
HALF_MASS = 78.0        # половина бревна на плечо каждому (заявка: взять 78 кг)
GAP_SH = -0.005         # бревно на плече: самая глубокая точка плеча в бревне за цикл — 5 мм (плечо мнётся под весом)

# стойка у бревна: голеностоп x, z (м), носок наружу (градусы). Правая туфля — у самого бревна: так центр масс с бревном
# остаётся над опорой; левая отставлена шире — тело уходит от бревна влево
STANCE = {+1: (0.200, 0.0, 14.0), -1: (-0.120, 0.0, -2.0)}
HX0 = 0.040             # таз над серединой стойки
H0 = 0.895              # таз стоя (ограничен длиной ноги: колено не прямее 2,5°)
HZ0 = 0.045             # таз стоя — на 4,5 см впереди голеностопов: центр масс в 4 см перед голеностопом, как в тихой
                        # стойке (4–6 см); над самим голеностопом при поднятой пятке он был в 2,4 мм от края опоры
X_GROUND = -0.310       # ось лежащего бревна от Root: 1,5 см от края правой туфли
CARRY_XZ = (-0.190, -0.040)     # ось бревна над правым плечом (исходная поза): x, z; высота — по касанию сетки
CARRY_GRIP = (-140.0, 0.30)     # правая кисть в ходьбе: снизу снаружи, 30 см впереди точки Prop
TORSO = ("Hips", "Spine", "Chest", "UpperChest", "LeftShoulder", "RightShoulder")
ARM_BONES = tuple(s + b for s in ("Left", "Right") for b in ("UpperArm", "LowerArm", "Hand"))
LEAN = (("Spine", 0.45, 0.40, 0.30), ("Chest", 0.35, 0.35, 0.35), ("UpperChest", 0.20, 0.25, 0.35))


# ---------------------------------------------------------------- бревно
GRIP_TILT = 12.0        # кисть обхватывает бревно пальцами, запястье отведено от коры: 37 мм от поверхности, а не 22 —
                        # иначе шар запястья (предплечье) входит в бревно на 16–20 мм


def grip(th, z, tilt=GRIP_TILT):
    """Хват в осях Prop (ось бревна — +Z): th — угол вокруг оси (0 — сторона к человеку, +X; 90 — верх; −90 — низ),
    z — вдоль оси. Кисть лежит вдоль бревна (пальцы вперёд по оси), ладонью к оси, запястье отведено на tilt
    -> (точка, ладонь, пальцы)."""
    n = Vector((math.cos(th * D2R), math.sin(th * D2R), 0.0))
    c, s = math.cos(tilt * D2R), math.sin(tilt * D2R)
    zz = Vector((0.0, 0.0, 1.0))
    return n * R_LOG + zz * z, -(n * c + zz * s), zz * c - n * s


def wrist_of(gp, palm, fing, k=1.0):
    """Запястье для хвата (как gait.Walk.grip_arm): середина ладони на бревне, запястье позади; k — рост/1,70 (кисть
    в масштабе человека)."""
    return gp - fing * (0.075 * k) - palm * (0.022 * k)


def carry_grip(k=1.0):
    """Хват правой в ходьбе для роста k·1,70: угол тот же, место вдоль оси — в масштабе (рука длиннее или короче)."""
    return CARRY_GRIP[0], CARRY_GRIP[1] * k


def scaled(spec, k, keep_first=False):
    """Ключи (t, v[, наклон]) в масштабе роста: значение ×k, время и наклон 0 — те же. keep_first — первый ключ не
    трогать (бревно лежит на земле: ось на высоте радиуса при любом росте)."""
    return [tuple(e) if keep_first and i == 0 else (e[0], e[1] * k) + tuple(e[2:]) for i, e in enumerate(spec)]


class LogHalf:
    """Половина бревна на одном носильщике: масса в точке Prop (равновесие), посадка на плече и хват (ходьба)."""
    name = "log_pair"

    def __init__(self, carry_local=None, grip_r=None):
        self.mass = HALF_MASS
        self.com = Vector((0.0, 0.0, 0.0))
        self.carry = ("RightShoulder", Matrix.Translation(carry_local)) if carry_local is not None else None
        self.grips = {"RightHand": grip_r} if grip_r is not None else {}


def log_gap(pts, p):
    """Зазор точек до поверхности бревна (м, минус — внутри). Ось — через p вдоль +Z. У первого бревно уходит назад
    на PAIR_D + END_OFF и вперёд на END_OFF, у второго — наоборот; тело у обоих одно, берём худшее."""
    d = np.hypot(pts[:, 0] - p[0], pts[:, 1] - p[1]) - R_LOG
    dz = pts[:, 2] - p[2]
    first = (dz >= -(PAIR_D + END_OFF)) & (dz <= END_OFF)
    second = (dz >= -END_OFF) & (dz <= PAIR_D + END_OFF)
    return np.where(first | second, d, 9.0)


class Skin:
    """Кожа тела на numpy (линейное смешивание, как в Godot): быстро для подбора посадки и обхода тела."""

    def __init__(self, mbs, height=S.REF_H):
        idx = {b: i for i, b in enumerate(S.NAMES)}
        V, I, Wt, dom = [], [], [], []
        for mb in mbs:
            for p, w in zip(mb.V, mb.W):
                V.append(tuple(p))
                I.append([idx[b] for b, _ in w] + [0] * (4 - len(w)))
                Wt.append([x for _, x in w] + [0.0] * (4 - len(w)))
                dom.append(max(w, key=lambda t: t[1])[0])
        self.Vh = np.concatenate([np.array(V), np.ones((len(V), 1))], 1)
        self.I, self.Wt, self.dom = np.array(I), np.array(Wt), np.array(dom)
        RW = S.rest_world(height)
        self.RWi = [np.array(RW[b].inverted()) for b in S.NAMES]

    def mask_not(self, bones):
        return ~np.isin(self.dom, list(bones))

    def points(self, ps):
        Wm = ps.world()
        Sm = np.stack([np.array(Wm[b]) @ self.RWi[i] for i, b in enumerate(S.NAMES)])
        out = np.zeros((len(self.Vh), 3))
        for c in range(4):
            out += self.Wt[:, c:c + 1] * np.einsum("nij,nj->ni", Sm[self.I[:, c]], self.Vh)[:, :3]
        return out


def bone_world(ps, b):
    m = ps.G[b].to_4x4()
    m.translation = ps.pos(b)
    return m


# ---------------------------------------------------------------- ходьба в ногу
def pair_walk_params(x_bias=0.0, carry_local=None, head_roll=18.0, height=S.REF_H):
    """По полю 1,26 м/с, как все (журнал: одна скорость с ношей и без). Под 78 кг на плече: шаг 0,61 м (с бревном 2 м —
    0,63, без ноши — 0,69) и чаще, опора длиннее (64 %), колено при приёме веса мягче (24°), таз ходит ровнее, корпус
    вперёд на 5° и от бревна влево на 7°, голова к левому плечу (бревно Ø 24 см у самой шеи; крен — подбором, зазор 3 мм). Шаг шире (12 см).
    Правая кисть держит бревно снизу снаружи, левая качается слабо и чуть отведена — противовес."""
    k = height / S.REF_H        # другой рост — как gait.walk_params: цикл длиннее в √k раз, ширина шага ×k
    P = G.walk_params("log", height)
    P.update(name="anm_logpair_walk", frames=int(round(29 * math.sqrt(k))), beta=0.64, ff=0.10, ho=0.30, tr=0.51,
             under_hip=0.205,
             knee_des=[(0.0, 6.0), (0.13, 24.0), (0.30, 14.0), (0.44, 10.0), (0.50, 10.0)],
             lift=0.030, sw_peak=(0.82, 11.0), thHS=8.0, dthHS=-130.0, step_width=0.12 * k, sway=0.022, yaw=2.0,
             list_=2.5, surge=0.025, thorax_yaw=1.0, lean=5.0, lean_side=7.0, head_roll=head_roll, look_down=6.0,
             clav_lift_r=6.0, clav_bounce=1.0, arm_amp=6.0, arm_mean=-2.0, arm_abd=14.0, elbow_mean=20.0,
             elbow_amp=4.0, elbow_pole={"RightHand": (-0.90, -0.85, 0.20)}, load="log_pair", x_bias=x_bias)
    P["T"] = P["frames"] / P["fps"]
    P["stride"] = P["v"] * P["T"]
    P["step"] = P["stride"] / 2
    P["prop"] = LogHalf(carry_local, grip(*carry_grip(k))) if carry_local is not None else None
    return P


class PairWalk(G.Walk):
    """Ходьба gait.Walk; таз сдвинут влево от стоп (x_bias), бревно — на кости RightShoulder, оси — как у Root."""

    def pelvis_xz_rot(self, phi):
        x, z, R, a = super().pelvis_xz_rot(phi)
        return x + self.P.get("x_bias", 0.0), z, R, a

    def _upper(self, ps, phi, Rp, yaw, lst):
        super()._upper(ps, phi, Rp, yaw, lst)
        prop = self.P.get("prop")
        if prop is None:
            return
        M = Matrix.Translation(ps.prop_pos)          # точка Prop едет с плечом, ось бревна — по ходу
        ps.set_prop(M)
        gp, palm, fing = prop.grips["RightHand"]
        self.grip_arm(ps, "RightHand", M @ gp, palm, fing)


def carry_local(y, height=S.REF_H):
    """Ось бревна на плече в осях кости RightShoulder исходной позы: x, z — в масштабе роста, y — подбором."""
    k = height / S.REF_H
    return S.rest_world(height)["RightShoulder"].inverted() @ Vector((CARRY_XZ[0] * k, y, CARRY_XZ[1] * k))


def walk_cycle(W, step=1):
    N = W.P["frames"]
    out = [W.pose(f / N) for f in range(0, N + 1, step)]
    return [p for p, _ in out], [i for _, i in out]


def walk_com(poses, infos, prop=None):
    """Средний за цикл сдвиг центра масс (тело и половина бревна) от середины опоры: (вбок, вперёд), м."""
    vx, vz = [], []
    for ps, info in zip(poses[:-1], infos[:-1]):
        c = L.total_com(ps, prop, ps.prop_world() if prop is not None else None)
        st = [f for f in info["feet"].values() if f["stance"]]
        vx.append(c.x - sum(sum(p.x for p in f["sole"]) / len(f["sole"]) for f in st) / len(st))
        vz.append(c.z - sum(sum(p.z for p in f["sole"]) / len(f["sole"]) for f in st) / len(st))
    return sum(vx) / len(vx), sum(vz) / len(vz)


def field_reference(height=S.REF_H):
    W = G.Walk(G.walk_params("field", height))
    return walk_com(*walk_cycle(W))


def solve_walk(skin, ref, rounds=2, height=S.REF_H):
    """Подбор двух чисел ходьбы: высота оси бревна на плече (самая глубокая точка плеча в бревне за цикл — GAP_SH,
    только туловище: над головой бревно тоже «не касается», руки держат то же бревно) и сдвиг таза влево (центр масс тела и половины бревна вбок — как без ноши)."""
    mask = np.isin(skin.dom, TORSO + ("RightUpperArm",))     # бревно ложится на плечо: туловище и шар плеча
    mhead = np.isin(skin.dom, ("Neck", "Head"))
    k = height / S.REF_H                    # рост: начальные точки и пределы подбора — в масштабе
    xb, y, hr = 0.05 * k, 1.55 * k, 18.0
    for _ in range(rounds):
        W = PairWalk(pair_walk_params(xb, carry_local(y, height), hr, height))
        frames = range(0, W.P["frames"], 2)

        def gap(yy):
            W.P["prop"] = LogHalf(carry_local(yy, height), grip(*carry_grip(k)))
            worst = 9.0
            for f in frames:
                ps, _ = W.pose(f / W.P["frames"])
                worst = min(worst, float(log_gap(skin.points(ps)[mask], ps.prop_pos).min()))
            return worst

        y = L.bisect(gap, 1.70 * k, 1.38 * k, GAP_SH, it=26)
        W.P["prop"] = LogHalf(carry_local(y, height), grip(*carry_grip(k)))

        def head(r):                       # голова от бревна: наименьший крен влево с зазором 3 мм
            W.P["head_roll"] = r
            worst = 9.0
            for f in frames:
                ps, _ = W.pose(f / W.P["frames"])
                worst = min(worst, float(log_gap(skin.points(ps)[mhead], ps.prop_pos).min()))
            return worst

        if head(18.0) < 0.003:
            hr = L.bisect(head, 36.0, 18.0, 0.003, it=22)

        def side(x):
            Wx = PairWalk(pair_walk_params(x, carry_local(y, height), hr, height))
            return walk_com(*walk_cycle(Wx), prop=Wx.P["prop"])[0] - ref[0]

        x0, x1 = xb, xb + 0.02 * k
        g0, g1 = side(x0), side(x1)
        for _ in range(5):
            if abs(g1 - g0) < 1e-9:
                break
            x0, x1, g0 = x1, x1 - g1 * (x1 - x0) / (g1 - g0), g1
            g1 = side(x1)
            if abs(g1) < 2e-4:
                break
        xb = x1
    return xb, y, hr


def walk_contacts(W, skin):
    """Наименьший зазор до бревна за цикл по частям тела (мм): туловище, шея и голова, правая рука, левая рука."""
    groups = dict(torso=TORSO, head=("Neck", "Head"), right_arm=("RightUpperArm", "RightLowerArm"),
                  left_arm=("LeftUpperArm", "LeftLowerArm", "LeftHand"))
    out = {k: 9.0 for k in groups}
    for f in range(W.P["frames"]):
        ps, _ = W.pose(f / W.P["frames"])
        pts = skin.points(ps)
        gap = log_gap(pts, ps.prop_pos)
        for k, bones in groups.items():
            m = np.isin(skin.dom, bones)
            out[k] = min(out[k], float(gap[m].min()))
    return {k: round(1000 * v, 1) for k, v in out.items()}


# ---------------------------------------------------------------- тело на месте (ожидание, подъём, опускание)
NEUTRAL = dict(hx=HX0, hy=H0, hz=HZ0, yaw=0.0, roll=0.0, pitch=0.0, flex=0.0, side=0.0, turn=0.0, clav_l=-3.0,
               clav_r=-3.0, head_yaw=0.0, look=5.0, head_roll=0.0, heel_l=0.0, heel_r=0.0, arm_l=0.0, arm_r=0.0)


class Rig:
    """Стопы стоят (STANCE; пятка может встать — стопа поворачивается у плюсны, пальцы лежат), таз, корпус и голова — по
    каналам; ноги и руки — точным решением на два сустава. Углы со знаком плюс — к левой стороне (+X): поворот таза
    yaw и корпуса turn, крен таза roll, наклон корпуса side, поворот и крен головы."""

    def __init__(self, stance=STANCE, height=S.REF_H):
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
        for side, (x, z, psi) in stance.items():
            Y = G.Ry(psi)
            self.feet[side] = (Vector((x * k, 0.075 * k, z * k)), Y, Y @ Vector((0, 0, 1)))
        self.m = Vector((0, -0.072 * k, 0.135 * k))     # сгиб у плюсны от голеностопа (как gait.Foot)
        self.stats = dict(reach_min=9.0, elbow_max=0.0, knee_max=0.0, dorsi_max=0.0, leg_margin_min=9.0)
        # руки висят шире, как в «стоит» (gait.stand_params): мужчина — на 4,5° (кисть мимо полы рубахи), женщина —
        # на 9° (широкая понёва). Без этого в покое ожидания кисть входила в полу (02.12, проверка hands_body)
        self.abd = G.ARM_ABD_WIDE if S.figure_of(height) not in (None, "man") else G.ARM_ABD_MAN

    def ankle(self, side, heel):
        A0, Y, _ = self.feet[side]
        if heel >= 0.0:
            return A0.copy(), Y.copy()
        Rf = Y @ G.pitch(heel)
        M = A0 + Y @ self.m
        return M - Rf @ self.m, Rf

    def support(self, heel_l=0.0, heel_r=0.0):
        pts = []
        for side, hl in ((+1, heel_l), (-1, heel_r)):
            A0, Y, _ = self.feet[side]
            cs = L.sole_corners(A0, Y, self.k)
            pts += cs[2:] if hl < -1.0 else cs          # пятка на весу — опора только носок
        return L.hull(pts)

    def body(self, c):
        ps = S.Pose(self.h)
        k = self.k
        R = G.Ry(c["yaw"]) @ G.Rz(-c["roll"]) @ G.Rx(c["pitch"])
        x, y, z = c["hx"] * k, c["hy"] * k, c["hz"] * k
        anks = {s: self.ankle(s, c["heel_l"] if s > 0 else c["heel_r"]) for s in (+1, -1)}
        d2 = self.L1 ** 2 + self.L2 ** 2 + 2 * self.L1 * self.L2 * math.cos(2.5 * D2R)
        ys = [y]
        for side, (A, _) in anks.items():
            o = R @ self.hip_off[side]
            hx, hz = x + o.x - A.x, z + o.z - A.z
            ys.append(A.y - o.y + math.sqrt(max(0.0, d2 - hx * hx - hz * hz)))
        kk, m0 = 0.0015 * k, min(ys)
        y = -kk * math.log(sum(math.exp(-(v - m0) / kk) for v in ys)) + m0
        ps.hips_pos = Vector((x, y, z))
        ps.set_delta("Root", Quaternion())
        ps.set_global("Hips", R)
        st = self.stats
        for side, (A, Rf) in anks.items():
            _, Y, h = self.feet[side]
            K, Bt, Bs, margin = G.leg_ik(ps.hips_pos + R @ self.hip_off[side], A, self.L1, self.L2, h)
            sfx = "Left" if side > 0 else "Right"
            ps.set_global(sfx + "UpperLeg", Bt)
            ps.set_global(sfx + "LowerLeg", Bs)
            ps.set_global(sfx + "Foot", Rf @ S.REST_AXES[sfx + "Foot"])
            ps.set_global(sfx + "Toes", Y @ S.REST_AXES[sfx + "Toes"])
            yt, ysh = Bt @ Vector((0, 1, 0)), Bs @ Vector((0, 1, 0))
            st["knee_max"] = max(st["knee_max"], math.degrees(math.acos(max(-1.0, min(1.0, yt.dot(ysh))))))
            if Rf == Y:
                st["dorsi_max"] = max(st["dorsi_max"], math.degrees(math.atan2((-ysh).dot(h), -ysh.y)))
            st["leg_margin_min"] = min(st["leg_margin_min"], margin)
        for b, wf, ws, wt in LEAN:
            ps.set_delta(b, (G.Ry(c["turn"] * wt) @ G.Rz(-c["side"] * ws) @ G.Rx(c["flex"] * wf)).to_quaternion())
        ps.set_delta("LeftShoulder", G.Rz(c["clav_l"]).to_quaternion())
        ps.set_delta("RightShoulder", G.Rz(-c["clav_r"]).to_quaternion())
        want = G.Ry(c["head_yaw"]) @ G.Rz(-c["head_roll"]) @ G.Rx(c["look"])
        qn = (ps.G["UpperChest"].transposed() @ want).to_quaternion()
        qh = Quaternion().slerp(qn, 0.45)
        ps.set_delta("Neck", qh)
        ps.set_delta("Head", qh.inverted() @ qn)
        self.hang(ps, c)
        return ps

    def hang(self, ps, c):
        """Руки висят (как в «стоит»), чуть качаются (arm_l, arm_r — градусы вперёд)."""
        for side in (+1, -1):
            sfx = "Left" if side > 0 else "Right"
            sw = c["arm_l"] if side > 0 else c["arm_r"]
            Qa = G.Rx(-2.0 - sw) @ G.Rz(-side * (81.0 - self.abd)) @ S.rot((side, 0, 0), 12.0).to_matrix()
            ps.set_delta(sfx + "UpperArm", Qa.to_quaternion())
            ps.set_delta(sfx + "LowerArm", G.Ry(-side * 14.0).to_quaternion())
            ps.set_delta(sfx + "Hand", (G.Ry(-side * 3.0) @ G.Rz(-side * 8.0)).to_quaternion())

    def hang_state(self, ps, side):
        """Висящая рука (уже стоит в позе): запястье, поворот кисти, направление локтя — мир."""
        sfx = "Left" if side > 0 else "Right"
        Sj, E, Wr = ps.pos(sfx + "UpperArm"), ps.pos(sfx + "LowerArm"), ps.pos(sfx + "Hand")
        ax = (Wr - Sj).normalized()
        pole = (E - Sj) - ax * (E - Sj).dot(ax)
        return Wr, ps.G[sfx + "Hand"].copy(), pole.normalized()

    def arm_to(self, ps, side, wrist, pole, hand_rot):
        """Запястье в точку wrist (мир), локоть — к pole, кисть — поворот hand_rot (как lift.Lift.arm_to)."""
        sfx = "Left" if side > 0 else "Right"
        Sj = ps.pos(sfx + "UpperArm")
        L1, L2 = self.A1, self.A2
        v = wrist - Sj
        self.stats["reach_min"] = min(self.stats["reach_min"], L1 + L2 - v.length)
        d = min(v.length, L1 + L2 - 1e-4)
        u = v.normalized()
        w = (pole - u * pole.dot(u)).normalized()
        ca = max(-1.0, min(1.0, (L1 * L1 + d * d - L2 * L2) / (2 * L1 * d)))
        E = Sj + (u * ca + w * math.sqrt(max(0.0, 1 - ca * ca))) * L1
        ya = (E - Sj).normalized()
        yf = (wrist - E).normalized()
        self.stats["elbow_max"] = max(self.stats["elbow_max"], math.degrees(math.acos(max(-1.0, min(1.0, ya.dot(yf))))))
        n = ya.cross(yf)
        n = n.normalized() if n.length > 1e-5 else ya.cross(w).normalized()
        za = n if side > 0 else -n
        ps.set_global(sfx + "UpperArm", Matrix((ya.cross(za), ya, za)).transposed())
        ps.set_global(sfx + "LowerArm", Matrix((n, yf, n.cross(yf))).transposed())
        ps.set_global(sfx + "Hand", hand_rot)


def uc(ps):
    return bone_world(ps, "UpperChest")


def vslerp(a, b, w):
    a, b = Vector(a).normalized(), Vector(b).normalized()
    ang = math.acos(max(-1.0, min(1.0, a.dot(b))))
    if ang < 1e-7:
        return b
    ax = a.cross(b)
    ax = ax.normalized() if ax.length > 1e-7 else a.orthogonal().normalized()
    return Matrix.Rotation(ang * w, 3, ax) @ a


# ---------------------------------------------------------------- ожидание
def _k(spec):
    return L.keys(spec)


WAIT = dict(
    # вес: на левую — оглянуться через левое плечо, на правую — через правое; между ними переминается
    # (пятка встаёт, только когда вес целиком на другой ноге: центр масс над стопой и носком свободной)
    hx=[(0.0, 0.0, 0), (0.08, 0.007), (0.20, 0.050), (0.33, 0.048), (0.44, 0.0), (0.50, -0.030), (0.56, -0.018),
        (0.68, -0.050), (0.80, -0.048), (0.88, 0.007), (0.94, 0.025), (1.0, 0.0, 0)],
    # пятка встаёт, когда вес уже на другой ноге, и ложится раньше, чем вес пойдёт обратно
    heel_r=[(0.0, 0.0, 0), (0.17, 0.0, 0), (0.23, -8.0, 0), (0.28, -8.0, 0), (0.33, 0.0, 0), (1.0, 0.0, 0)],
    heel_l=[(0.0, 0.0, 0), (0.65, 0.0, 0), (0.71, -8.0, 0), (0.76, -8.0, 0), (0.81, 0.0, 0), (1.0, 0.0, 0)],
    # куда смотрит голова (мир): назад через левое плечо и через правое — откуда идёт второй, на бревно
    head_yaw=[(0.0, 0.0, 0), (0.12, 0.0, 0), (0.22, 100.0), (0.32, 92.0), (0.40, 0.0, 0), (0.60, 0.0, 0),
              (0.70, -95.0), (0.79, -88.0), (0.86, 0.0, 0), (1.0, 0.0, 0)],
)


class Wait:
    """anm_logpair_wait-loop, 6 с: стоит у своей точки бревна, бревно лежит справа; переносит вес, свободная пятка
    чуть встаёт; оглядывается назад через левое плечо и через правое (корпус 25 %, таз 8 % поворота). Prop стоит на
    оси лежащего бревна — та же точка, что в начале подъёма."""
    T = 6.0

    def __init__(self, rig):
        self.rig = rig
        self.N = int(round(self.T * FPS))
        self.ch = {n: _k(v) for n, v in WAIT.items()}          # таз — в долях 1,70: Rig.body умножает на k
        self.ground = Vector((X_GROUND * rig.k, R_LOG, 0.0))  # бревно у правой туфли: стойка в масштабе роста

    def chan(self, u):
        c = dict(NEUTRAL)
        hx = self.ch["hx"](u)
        yaw = self.ch["head_yaw"](u)
        b = math.sin(2 * math.pi * 3 * u)                   # три вдоха за петлю
        c.update(hx=HX0 + hx, roll=-50.0 * hx, heel_l=self.ch["heel_l"](u), heel_r=self.ch["heel_r"](u),
                 head_yaw=yaw, turn=0.25 * yaw, yaw=0.08 * yaw, look=5.0 + 6.0 * abs(yaw) / 100.0,
                 flex=-0.5 * b, hy=H0 + 0.0015 * b, clav_l=-3.0 + 0.8 * b, clav_r=-3.0 + 0.8 * b,
                 arm_l=2.0 * math.sin(2 * math.pi * 2 * u), arm_r=-2.0 * math.sin(2 * math.pi * 2 * u))
        return c

    def pose(self, f):
        ps = self.rig.body(self.chan(f / self.N))
        ps.set_prop(Matrix.Translation(self.ground))
        return ps, {"LeftHand": None, "RightHand": None}

    def heels(self, f):
        c = self.chan(f / self.N)
        return c["heel_l"], c["heel_r"]


# ---------------------------------------------------------------- подъём и опускание
def lift_keys(hx_end, head_roll, h_end=0.885, dx=0.0):
    """Каналы тела по времени (с): присед и хват (1,0), «взяли» (1,2), до пояса (2,0–2,25), рывок на плечо (2,25–2,85),
    встал (3,55). Таз влево и назад (hx, hz), корпус вперёд на 75° и к бревну (turn, side), голова на бревно, потом от
    бревна. Плечи в приседе — на 0,5 м над хватом: руки достают бревно у земли почти прямыми. dx — таз ещё левее, дальше
    от бревна (доли 1,70; подбором равновесия: телом легче — бревно перевешивает)."""
    a = HX0
    return dict(
        hx=[(0, a), (0.5, a + 0.03 + 0.6 * dx), (1.0, a + 0.05 + dx), (1.2, a + 0.05 + dx, 0), (1.6, a + 0.05 + dx),
            (2.0, a + 0.05 + dx), (2.25, a + 0.05 + dx, 0), (2.6, hx_end + dx), (4.0, hx_end + dx)],
        hy=[(0, H0), (0.45, 0.80), (1.0, 0.48), (1.2, 0.47, 0), (1.6, 0.58), (2.0, 0.74), (2.25, 0.71, 0), (2.50, 0.86),
            (2.75, 0.79), (2.95, 0.80), (3.55, h_end, 0), (4.0, h_end)],
        hz=[(0, HZ0), (1.0, -0.17), (1.2, -0.17, 0), (1.6, -0.12), (2.0, -0.05), (2.25, -0.05, 0), (2.55, 0.0), (4.0, 0.0)],
        pitch=[(0, 0.0), (0.5, 8.0), (1.0, 28.0), (1.2, 28.0, 0), (1.6, 18.0), (2.0, 8.0), (2.25, 8.0, 0), (2.55, 3.0),
               (3.55, 2.0), (4.0, 2.0)],
        yaw=[(0, 0.0), (1.0, -15.0), (1.2, -15.0, 0), (2.0, -8.0), (2.25, -8.0, 0), (2.6, 0.0), (4.0, 0.0)],
        roll=[(0, 0.0), (4.0, 0.0)],
        flex=[(0, 0.0), (0.5, 18.0), (1.0, 52.0), (1.2, 52.0, 0), (1.6, 35.0), (2.0, 15.0), (2.25, 15.0, 0),
              (2.55, 5.0), (2.85, 8.0), (3.55, 6.0), (4.0, 6.0)],
        side=[(0, 0.0), (1.0, -6.0), (1.2, -6.0, 0), (1.6, 0.0), (2.0, 4.0), (2.25, 4.0, 0), (2.55, 14.0),
              (2.75, 12.0), (3.2, 7.0), (3.55, 6.0), (4.0, 6.0)],
        turn=[(0, 0.0), (1.0, -30.0), (1.2, -30.0, 0), (2.0, -25.0), (2.25, -25.0, 0), (2.55, -8.0), (2.85, 0.0),
              (4.0, 0.0)],
        head_yaw=[(0, 0.0), (0.6, -25.0), (1.0, -30.0), (1.2, -30.0, 0), (2.0, -20.0), (2.25, -20.0, 0), (2.6, -5.0),
                  (3.0, 0.0), (4.0, 0.0)],
        look=[(0, 5.0), (0.6, 35.0), (1.0, 55.0), (1.2, 55.0, 0), (2.0, 20.0), (2.25, 20.0, 0), (2.6, 10.0),
              (3.2, 6.0), (4.0, 6.0)],
        head_roll=[(0, 0.0), (2.25, 0.0), (2.55, 0.75 * head_roll), (2.85, head_roll), (4.0, head_roll)],
        clav_r=[(0, -3.0), (1.0, 4.0), (2.25, 2.0), (2.6, 8.0), (3.0, 6.0), (4.0, 6.0)],
        clav_l=[(0, -3.0), (1.0, 6.0), (2.25, 2.0), (2.8, 0.0), (3.5, -3.0), (4.0, -3.0)],
    )


# путь бревна от земли до пояса (мир клипа; дальше — от груди): x, y оси; z = 0
PX = [(1.2, X_GROUND, 0), (1.6, X_GROUND - 0.01), (2.0, -0.30), (2.25, -0.30, 0)]
PY = [(1.2, R_LOG, 0), (1.6, 0.48), (2.0, 0.80), (2.25, 0.80, 0)]
# рывок на плечо: ось бревна идёт дугой вокруг правого плечевого сустава (оси UpperChest): угол от +X против часовой
# и расстояние — сбоку от плеча снаружи (200°), над плечом (125°), ложится в точку ходьбы
ARC = ((2.50, 215.0, 0.30), (2.70, 140.0, 0.25))
# хваты (угол вокруг оси, z вдоль оси): до пояса обе сверху (правая — сверху у стороны к себе, левая — по верху): руки
# приходят сверху и не обходят бревно; на рывке правая уходит под бревно (плечо уже рядом, локоть снизу)
TH_R = [(1.0, 65.0, 0), (1.2, 65.0, 0), (2.25, 65.0, 0), (2.55, -40.0), (2.85, -95.0), (3.2, CARRY_GRIP[0], 0),
        (4.0, CARRY_GRIP[0])]
Z_R = [(1.0, 0.02, 0), (1.2, 0.02, 0), (2.25, 0.15, 0), (2.85, 0.25), (3.2, CARRY_GRIP[1], 0), (4.0, CARRY_GRIP[1])]
# левая сверху до пояса; у пояса отпускает (2,0–2,45): на рывке бревно уходит за правое плечо, левой не достать
TH_L = [(1.0, 60.0, 0), (4.0, 60.0)]
Z_L = [(1.0, 0.40, 0), (1.2, 0.40, 0), (2.25, 0.30, 0), (4.0, 0.30)]
# куда смотрит локоть (оси мира клипа): у земли — назад и наружу (рука почти отвесно вниз — локоть вбок, а не вверх)
# на рывке правый локоть вниз и к телу: рука обходит бревно слева и держит его снизу
POLE_R = [(1.0, Vector((-0.6, 0.3, -0.75)), 0), (1.2, Vector((-0.6, 0.3, -0.75)), 0), (2.0, Vector((0.2, 0.4, -0.9))),
          (2.25, Vector((0.2, 0.4, -0.9)), 0), (2.55, Vector((0.3, -0.9, 0.3))), (2.85, Vector((0.2, -0.9, 0.3))),
          (3.2, Vector((-0.90, -0.85, 0.20)), 0), (4.0, Vector((-0.90, -0.85, 0.20)))]
POLE_L = [(1.0, Vector((0.6, 0.3, -0.75)), 0), (1.2, Vector((0.6, 0.3, -0.75)), 0), (2.0, Vector((0.7, 0.0, -0.7))),
          (2.25, Vector((0.7, 0.0, -0.7)), 0), (4.0, Vector((0.7, 0.0, -0.7)))]


class PairLift:
    """anm_logpair_lift: бревно лежит справа вдоль хода. Присед, хват двумя руками, по счёту («взяли», 1,2 с) — до
    пояса, рывком на правое плечо, встал. До taken Prop стоит на оси лежащего бревна (высота — радиус). От земли до
    пояса путь бревна обходит тело (зазор 10 мм до сетки без рук), дальше бревно идёт дугой вокруг правого плеча (оси груди)
    и ложится на плечо — в ту же точку, что в ходьбе. Опускание — тот же клип задом наперёд (событие laid)."""
    T, TAKEN, REACH, HOLD, LAND, REL_L = 4.0, 1.2, (0.15, 1.0), 2.25, 2.85, (2.0, 2.45)

    def __init__(self, rig, skin, c_local, x_bias, head_roll, dx=0.0):
        self.rig = rig
        self.N = int(round(self.T * FPS))
        k = self.k = rig.k
        # рост: каналы таза Rig.body сам умножает на k (сдвиг ходьбы x_bias — уже в метрах, делим); путь бревна, дуга у
        # плеча и хваты вдоль оси — в масштабе; ось на земле — на высоте радиуса при любом росте
        self.ch = {n: _k(v) for n, v in lift_keys(HX0 + 0.6 * x_bias / k, head_roll, dx=dx).items()}
        self.gk = {+1: (_k(TH_L), _k(scaled(Z_L, k))), -1: (_k(TH_R), _k(scaled(Z_R, k)))}
        self.pk = {+1: L.vkeys(POLE_L), -1: L.vkeys(POLE_R)}
        self.px, self.py = _k(scaled(PX, k)), _k(scaled(PY, k, keep_first=True))
        self.ground = Vector((X_GROUND * k, R_LOG, 0.0))
        ps = rig.body(self.chan(self.T))                     # точка на плече в осях груди — из посадки ходьбы
        self.c_uc = uc(ps).inverted() @ (bone_world(ps, "RightShoulder") @ c_local)
        self.push = self._push(skin)
        fh = int(round(self.HOLD * FPS))
        ps_h = rig.body(self.chan(self.HOLD))
        Ui = uc(ps_h).inverted()
        self.j = Ui @ ps_h.pos("RightUpperArm")            # плечевой сустав в осях груди
        q0, qc = Ui @ self.world_path(fh) - self.j, self.c_uc - self.j
        a0 = math.degrees(math.atan2(q0.y, q0.x)) % 360.0
        ac = math.degrees(math.atan2(qc.y, qc.x)) % 360.0
        r0, rc = math.hypot(q0.x, q0.y), math.hypot(qc.x, qc.y)
        self.arc = dict(a0=a0, ac=ac, r0=r0, rc=rc)
        self.ak = _k([(self.HOLD, a0, 0)] + [(t, a) for t, a, _ in ARC] + [(self.LAND, ac, 0)])
        self.rk = _k([(self.HOLD, r0, 0)] + [(t, r * k) for t, _, r in ARC] + [(self.LAND, rc, 0)])
        self.zk = _k([(self.HOLD, q0.z, 0), (self.LAND, qc.z, 0)])

    def chan(self, t):
        c = dict(NEUTRAL)
        c.update({n: f(t) for n, f in self.ch.items()})
        return c

    def world_path(self, f):
        t = f / FPS
        return Vector((self.px(t) - self.push[f], self.py(t), 0.0))

    def _push(self, skin):
        """Насколько отодвинуть бревно вправо от ключей, чтобы до тела без рук оставалось 10 мм; потом — сглаживание."""
        mask = skin.mask_not(ARM_BONES)
        dl = np.zeros(self.N + 1)
        for f in range(self.N + 1):
            t = f / FPS
            if not (self.TAKEN < t <= self.HOLD + 1e-9):
                continue
            pts = skin.points(self.rig.body(self.chan(t)))[mask]
            xk, yk = self.px(t), self.py(t)
            g = lambda x: float(log_gap(pts, (x, yk, 0.0)).min())     # noqa: E731
            if g(xk) < 0.010:
                dl[f] = xk - L.bisect(g, xk - 0.40, xk, 0.010, it=30)
        dil = np.array([dl[max(0, f - 3):f + 4].max() for f in range(len(dl))])
        w = np.exp(-0.5 * (np.arange(-6, 7) / 2.0) ** 2)
        sm = np.convolve(np.pad(dil, 6, mode="edge"), w / w.sum(), mode="valid")
        return [float(x) for x in np.maximum(sm, 0.0)]

    def prop_at(self, f, ps):
        t = f / FPS
        if t <= self.TAKEN + 1e-9:
            return self.ground.copy()
        if t <= self.HOLD + 1e-9:
            return self.world_path(f)
        U = uc(ps)
        if t < self.LAND:
            a, r = self.ak(t) * D2R, self.rk(t)
            return U @ (self.j + Vector((r * math.cos(a), r * math.sin(a), self.zk(t))))
        return U @ self.c_uc

    def weight(self, side, t):
        """0 — рука висит, 1 — на бревне."""
        w = G.smoothstep(self.REACH[0], self.REACH[1], t)
        if side > 0:
            w *= 1.0 - G.smoothstep(self.REL_L[0], self.REL_L[1], t)
        return w

    def pose(self, f):
        t = f / FPS
        ps = self.rig.body(self.chan(t))
        p = self.prop_at(f, ps)
        ps.set_prop(Matrix.Translation(p))
        hold = {}
        for side in (+1, -1):
            hand = ("Left" if side > 0 else "Right") + "Hand"
            w = self.weight(side, t)
            hold[hand] = None
            if w <= 0.0:
                continue
            th, zk = self.gk[side][0](t), self.gk[side][1](t)
            gp0, palm, fing = grip(th, 0.0)
            w0 = p + wrist_of(gp0, palm, fing, self.k)      # хват сдвигается вдоль бревна, пока рука достаёт
            Sj = ps.pos(hand.replace("Hand", "UpperArm"))
            dxy, reach = math.hypot(w0.x - Sj.x, w0.y - Sj.y), self.rig.A1 + self.rig.A2 - 0.012 * self.k
            if dxy < reach:
                dz = math.sqrt(reach * reach - dxy * dxy)
                zk = min(max(zk, Sj.z - w0.z - dz), Sj.z - w0.z + dz)
            gp, palm, fing = grip(th, zk)
            wl = wrist_of(gp, palm, fing, self.k)
            wr, hr, pole = p + wl, S.frame_from(fing, palm), self.pk[side](t)
            if w < 1.0:                       # к бревну или от него: от висящей руки, дугой от поверхности
                wr0, hr0, pole0 = self.rig.hang_state(ps, side)
                wr = wr0.lerp(wr, w) - palm * (0.07 * self.k * G.bump(w, 2.0, 0.5))     # от коры сразу, не скользя по ней
                # пальцы и ладонь доворачиваются каждая своим кратчайшим путём (кватернион на 180° рвётся)
                hr = S.frame_from(vslerp(hr0.col[1], hr.col[1], w), vslerp(hr0.col[2], hr.col[2], w))
                pole = pole0.lerp(pole.normalized(), w)
            else:
                hold[hand] = wl
            self.rig.arm_to(ps, side, wr, pole, hr)
        return ps, hold

    def on_shoulder(self, t):
        return t >= self.LAND + 0.10

    def loaded(self, t):
        return t >= self.TAKEN - 1e-9
