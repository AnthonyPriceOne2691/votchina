"""Позы людей дома (фича «лупа»): сидит на лавке, ест за столом, прядёт, спит — петли 30 к/с на скелете skel.py.

Root клипа стоит в именованной точке убранства (anchors.py, договор о местах):
  sit, eat, spin — точка на полу под передним краем сиденья, лицом к +Z, сиденье позади (−Z);
  sleep          — точка на верхе лежанки под тазом, тело вдоль +Z, голова к +Z.
Высоты лавки и стола, место миски и прялки — из anchors.py; размеры тела — из skel.joints(рост). Женщина 1,58 —
те же классы с другим ростом: суставы короче, мебель та же (хваты рук считаются от тела и мебели, не числами мира).
Ноша Prop стоит у Root (так делает S.Pose).

Сидя таз и бёдра неподвижны и одни на три клипа (Seat). Под них посчитан ключ формы подола (skirt_key): без него
задняя пола рубахи при бедре, согнутом на 90°, уходит сквозь лавку на 10–15 см — линейное смешивание костей Hips и
бедра тянет её под таз. Ключ выводит ткань из коробки лавки на её верх или на переднюю грань; вес ключа — 1 в клипах
сидя и 0 лёжа. Это предложение для body.py: тело сидеть пока не умеет.
"""
import math

import numpy as np
from mathutils import Matrix, Quaternion, Vector

import anchors as AN
import body as B
import gait as G
import skel as S

FPS = 30
D2R = math.pi / 180.0

SEAT_Y = AN.BENCH["height"]
SEAT_D = AN.BENCH["depth"]
TABLE_Y, TABLE_GAP, BOWL_Z = AN.TABLE["height"], AN.TABLE["gap"], AN.TABLE["bowl_z"]
# своё (в anchors.py нет): толщина и ширина столешницы, миска, кудель, лопасть ребром к пряхе
TABLE_SLAB, TABLE_DEPTH = 0.05, 0.80
BOWL = dict(r=0.075, h=0.055, soup=0.035)
KUDEL = dict(r=0.055, h=0.17)
BLADE = dict(thick=0.03, width=0.14)
MOUTH = Vector((0.0, 1.541, 0.108))          # рот в исходной позе (рост 1,70): под усами, по поверхности бороды
OCCIPUT = Vector((0.0, 1.585, -0.100))       # затылок по шапочке волос — им голова ложится на кисть


def add_cyl_uv(ob, height=S.REF_H, name="UVMap"):
    """Первая развёртка (TEXCOORD_0) сетки фигуры в Blender: цилиндр вокруг оси тела — вертикали x = 0, z = 0 в осях
    glTF (в Blender — ось Z). u — угол вокруг оси: 0,5 — спереди (+Z glTF), 0 и 1 — сзади, там и шов; v — высота / рост.
    Развёртка по углам граней, новых вершин нет, кроме шва: у грани, что легла через заднюю линию, углы с u < 0,5 берут
    u + 1 — экспорт удваивает только эти вершины. Нужна Godot: для сеток с ключами формы он строит касательные по
    развёртке. Годится для clips.py: вызвать для каждой сетки после body.make_object. → сколько углов граней сдвинуто."""
    me = ob.data
    lay = me.uv_layers.get(name) or me.uv_layers.new(name=name)
    co = [v.co for v in me.vertices]                 # Blender: x, y = −z glTF, z = y glTF
    flat, shifted = [], 0
    for poly in me.polygons:
        cs = []
        for li in poly.loop_indices:
            p = co[me.loops[li].vertex_index]
            cs.append([(math.atan2(p.x, -p.y) + math.pi) / (2.0 * math.pi), p.z / height])
        us = [c[0] for c in cs]
        if max(us) - min(us) > 0.5:
            for c in cs:
                if c[0] < 0.5:
                    c[0] += 1.0
                    shifted += 1
        flat += [x for c in cs for x in c]
    lay.data.foreach_set("uv", flat)
    me.uv_layers.active = lay
    return shifted


def furniture(pose):
    """Мебель простыми коробками в осях точки: [(имя, низ, верх)]. Лёжа верх лежанки — y = 0 (лавка: ширина 0,42)."""
    if pose == "sleep":
        h = SEAT_D / 2
        return [("bed", (-h, -SEAT_Y, -1.0), (h, 0.0, 1.0))]
    out = [("bench", (-1.0, 0.0, -SEAT_D), (1.0, SEAT_Y, 0.0))]
    if pose == "eat":
        out.append(("table", (-0.55, TABLE_Y - TABLE_SLAB, TABLE_GAP), (0.55, TABLE_Y, TABLE_GAP + TABLE_DEPTH)))
    if pose == "spin":
        x, z, top = AN.DISTAFF["x"], AN.DISTAFF["z"], AN.DISTAFF["blade_top"]
        t, w, r = BLADE["thick"] / 2, BLADE["width"] / 2, KUDEL["r"]
        out.append(("distaff", (x - t, SEAT_Y, z - w), (x + t, top, z + w)))
        out.append(("kudel", (x - r, top - KUDEL["h"], z - r), (x + r, top + 0.02, z + r)))
    return out


def box_depth(P, lo, hi):
    """Глубина точек внутри коробки (м): до ближайшей грани; снаружи — 0. P — (n, 3)."""
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    d = np.minimum(P - lo, hi - P).min(1)
    return np.maximum(d, 0.0)


# ---------------------------------------------------------------- кожа numpy (для касаний и ключа подола)
class Skinner:
    def __init__(self, mb, height=S.REF_H):
        self.V = np.array([tuple(p) for p in mb.V], dtype=float)
        self.C = np.array(mb.C, dtype=float)
        self.idx = {b: i for i, b in enumerate(S.NAMES)}
        self.Wt = np.zeros((len(mb.V), len(S.NAMES)))
        for i, w in enumerate(mb.W):
            for b, x in w:
                self.Wt[i, self.idx[b]] = x
        self.used = [b for b in S.NAMES if self.Wt[:, self.idx[b]].any()]
        self.RWi = {b: m.inverted() for b, m in S.rest_world(height).items()}

    def mats(self, ps):
        W = ps.world()
        return {b: np.array(W[b] @ self.RWi[b]) for b in self.used}

    def __call__(self, ps, sel=None, delta=None):
        M = self.mats(ps)
        V = self.V if delta is None else self.V + delta
        Wt = self.Wt
        if sel is not None:
            V, Wt = V[sel], Wt[sel]
        out = np.zeros_like(V)
        for b, m in M.items():
            w = Wt[:, self.idx[b]]
            nz = w > 0
            if nz.any():
                out[nz] += w[nz, None] * (V[nz] @ m[:3, :3].T + m[:3, 3])
        return out

    def mask(self, *keys):
        m = np.zeros(len(self.V), bool)
        for key in keys:
            m |= np.abs(self.C - np.array(B.lin(B.COL[key]))).max(1) < 0.01
        return m


def rigid_points(ps, bone, pts_rest, height=S.REF_H):
    """Точки сетки, целиком висящей на одной кости (волосы на Head), при позе ps."""
    W = ps.world()
    M = np.array(W[bone] @ S.rest_world(height)[bone].inverted())
    return np.asarray(pts_rest) @ M[:3, :3].T + M[:3, 3]


# ---------------------------------------------------------------- общие части позы
def trunk(ps, lean=0.0, side=0.0, twist=0.0, breath=0.0):
    """Корпус по позвонкам: lean — вперёд (+), side — верх к левой стороне (+X), twist — поворот влево (+),
    breath — вдох (грудь чуть назад и вверх). Доли — как в «стоит» и в ходьбе."""
    for b, wl, wt, wb in (("Spine", 0.45, 0.30, 0.25), ("Chest", 0.35, 0.35, 0.45), ("UpperChest", 0.20, 0.35, 0.30)):
        ps.set_delta(b, (G.Ry(twist * wt) @ G.Rz(-side * wl) @ G.Rx(lean * wl - breath * wb)).to_quaternion())


def clavicles(ps, lift=-3.0, fwd=0.0):
    """Ключицы: lift — вверх (+), fwd — плечи вперёд (+)."""
    for side in (+1, -1):
        sfx = "Left" if side > 0 else "Right"
        ps.set_delta(sfx + "Shoulder", (G.Ry(-side * fwd) @ G.Rz(side * lift)).to_quaternion())


def head_to(ps, want):
    """Голова в мировой поворот want; шея берёт 45 %, как в «стоит»."""
    qn = (ps.G["UpperChest"].transposed() @ want).to_quaternion()
    qh = Quaternion().slerp(qn, 0.45)
    ps.set_delta("Neck", qh)
    ps.set_delta("Head", qh.inverted() @ qn)


def head_point(ps, J, p_rest):
    """Точка головы (место в исходной позе) в мире при позе ps — без world(), руки ещё могут быть не заданы."""
    return ps.pos("Head") + ps.G["Head"] @ (S.REST_AXES["Head"].transposed() @ (p_rest - J["Head"]))


def bone_point(ps, J, bone, p_rest):
    return ps.pos(bone) + ps.G[bone] @ (S.REST_AXES[bone].transposed() @ (p_rest - J[bone]))


def hang_arms(ps):
    """Руки висят (как в «стоит») — пока позу не дорешали; потом arm_to ставит их к цели."""
    for side in (+1, -1):
        sfx = "Left" if side > 0 else "Right"
        ps.set_delta(sfx + "UpperArm", (G.Rx(-2.0) @ G.Rz(-side * 81.0) @ S.rot((side, 0, 0), 12.0).to_matrix()).to_quaternion())
        ps.set_delta(sfx + "LowerArm", G.Ry(-side * 14.0).to_quaternion())
        ps.set_delta(sfx + "Hand", (G.Ry(-side * 3.0) @ G.Rz(-side * 8.0)).to_quaternion())


def arm_lengths(J, side):
    sfx = "Left" if side > 0 else "Right"
    return (J[sfx + "LowerArm"] - J[sfx + "UpperArm"]).length, (J[sfx + "Hand"] - J[sfx + "LowerArm"]).length


def arm_set(ps, side, Sj, E, wrist, hand_rot, stats=None):
    """Кости руки по плечу, локтю и запястью (как lift.Lift.arm_to: ось локтя — нормаль плоскости руки)."""
    sfx = "Left" if side > 0 else "Right"
    ya = (E - Sj).normalized()
    yf = (wrist - E).normalized()
    n = ya.cross(yf)
    if n.length < 1e-5:
        n = ya.cross(Vector((0, 0, 1)) if abs(ya.z) < 0.9 else Vector((1, 0, 0)))
    n.normalize()
    za = n if side > 0 else -n
    ps.set_global(sfx + "UpperArm", Matrix((ya.cross(za), ya, za)).transposed())
    ps.set_global(sfx + "LowerArm", Matrix((n, yf, n.cross(yf))).transposed())
    ps.set_global(sfx + "Hand", hand_rot)
    if stats is not None:
        el = math.degrees(math.acos(max(-1.0, min(1.0, ya.dot(yf)))))
        stats["elbow_max_deg"] = max(stats.get("elbow_max_deg", 0.0), el)
        hy = hand_rot @ Vector((0, 1, 0))
        wr = math.degrees(math.acos(max(-1.0, min(1.0, yf.dot(hy)))))
        kk = "wrist_bend_max_deg_" + ("L" if side > 0 else "R")
        stats[kk] = max(stats.get(kk, 0.0), wr)


def arm_to(ps, J, side, wrist, pole, hand_rot, stats=None):
    """Запястье в точку wrist (мир), локоть — к pole, кисть — поворот hand_rot (точное решение на два сустава)."""
    sfx = "Left" if side > 0 else "Right"
    Sj = ps.pos(sfx + "UpperArm")
    L1, L2 = arm_lengths(J, side)
    v = wrist - Sj
    if stats is not None:
        stats["reach_min_mm"] = min(stats.get("reach_min_mm", 9e3), 1000 * (L1 + L2 - v.length))
    d = min(v.length, L1 + L2 - 1e-4)
    u = v.normalized()
    w = (pole - u * pole.dot(u)).normalized()
    ca = max(-1.0, min(1.0, (L1 * L1 + d * d - L2 * L2) / (2 * L1 * d)))
    E = Sj + (u * ca + w * math.sqrt(max(0.0, 1 - ca * ca))) * L1
    wrist = Sj + u * d
    arm_set(ps, side, Sj, E, wrist, hand_rot, stats)


def arm_to_elbow_y(ps, J, side, wrist, ey, prefer, hand_rot, stats=None):
    """То же, но локоть — на высоте ey (лежит на лежанке); из двух мест на круге — ближе к prefer."""
    sfx = "Left" if side > 0 else "Right"
    Sj = ps.pos(sfx + "UpperArm")
    L1, L2 = arm_lengths(J, side)
    v = wrist - Sj
    d = min(v.length, L1 + L2 - 1e-4)
    u = v.normalized()
    ca = max(-1.0, min(1.0, (L1 * L1 + d * d - L2 * L2) / (2 * L1 * d)))
    C = Sj + u * (L1 * ca)
    rho = L1 * math.sqrt(max(0.0, 1 - ca * ca))
    e1 = (Vector((0, 1, 0)) - u * u.y)
    e1 = e1.normalized() if e1.length > 1e-6 else u.orthogonal().normalized()
    e2 = u.cross(e1)
    a, b, c = rho * e1.y, rho * e2.y, ey - C.y
    r = math.hypot(a, b)
    base = math.atan2(b, a)
    if r < 1e-9 or abs(c) > r:
        phis = [base if c > 0 else base + math.pi]
    else:
        dphi = math.acos(c / r)
        phis = [base + dphi, base - dphi]
    E = max((C + (e1 * math.cos(p) + e2 * math.sin(p)) * rho for p in phis), key=lambda e: e.dot(prefer))
    if stats is not None:
        stats["reach_min_mm"] = min(stats.get("reach_min_mm", 9e3), 1000 * (L1 + L2 - v.length))
    arm_set(ps, side, Sj, E, Sj + u * d, hand_rot, stats)


def wrist_for(gw, fing, palm, k):
    """Запястье и поворот кисти, когда середина ладони лежит в точке gw (palm — от ладони к опоре, fing — пальцы)."""
    palm = palm.normalized()
    fing = (fing - palm * fing.dot(palm)).normalized()
    return gw - fing * (0.075 * k) - palm * (0.022 * k), S.frame_from(fing, palm)


def periodic_keys(pairs):
    """Ключи петли (u, значение) с нулевым наклоном — первый и последний равны, шва нет."""
    return G.Keys([(u, v, 0.0) for u, v in pairs])


# ---------------------------------------------------------------- что в руке: ложка и веретено (оси кисти)
# Оси кисти RightHand: X — к большому пальцу, Y — вдоль пальцев, Z — нормаль ладони (от ладони наружу); начало — запястье.
# ложка в кулаке, как держат крестьяне: черенок поперёк ладони к большому пальцу, чашка за ним; раскрыта к пальцам и
# тыльной стороне — тогда у рта и над миской предплечье идёт вдоль кисти (запястье почти прямое)
SPOON = dict(u=Vector((1.0, 0.0, 0.0)), n=Vector((0.0, 0.81, -0.593)), grip=Vector((0.0, 0.072, 0.030)), bowl_at=0.100,
             handle=(-0.045, 0.070), bowl_r=(0.021, 0.032, 0.008),
             col_handle="#B5874F", col_bowl="#9C6B3B")
SPINDLE = dict(s=Vector((1.0, 0.18, 0.0)).normalized(), grip=Vector((0.030, 0.095, 0.020)), up=0.065, down=0.165,
               yarn=(-0.085, 0.050, 0.0145), whorl=(-0.137, 0.0115, 0.0055),
               col_wood="#C9A36B", col_yarn="#D9CDB2", col_whorl="#B9857E")


def spoon_frame_h():
    u = SPOON["u"].normalized()
    n = (SPOON["n"] - u * SPOON["n"].dot(u)).normalized()
    a = u.cross(n)
    return Matrix((a, u, n)).transposed()                    # столбцы: ширина, вдоль ложки, раскрытие чашки


def spoon_bowl_h(k=1.0):
    return (SPOON["grip"] + SPOON["u"] * SPOON["bowl_at"]) * k


def spindle_frame_h():
    s = SPINDLE["s"]
    z = Vector((0, 0, 1)) - s * s.z
    z.normalize()
    x = s.cross(z)
    return x, s, z


def _hand_mesh(name):
    return B.MeshW(name)


def spoon_mesh(height=S.REF_H):
    """Деревянная ложка (около 19 см: черенок 13, чашка 6,4 × 4,2) на кости RightHand."""
    k = height / S.REF_H
    RW = S.rest_world(height)["RightHand"]
    F = spoon_frame_h()
    a, u, n = F.col[0], F.col[1], F.col[2]
    g = SPOON["grip"] * k
    mb = _hand_mesh("prop_spoon")
    wf = lambda p, t: {"RightHand": 1.0}                     # noqa: E731
    p0, p1 = g + u * (SPOON["handle"][0] * k), g + u * (SPOON["handle"][1] * k)
    B.capsule(mb, RW @ p0, RW @ p1, [(0, 0.0042 * k), (0.5, 0.0052 * k), (1.0, 0.0040 * k)], 8, SPOON["col_handle"],
              wf, cap0=2, cap1=2)
    c = spoon_bowl_h(k) - n * (0.002 * k)
    R3 = RW.to_3x3()
    axes = (R3 @ a, R3 @ u, R3 @ n)
    r = SPOON["bowl_r"]
    B.ellipsoid_axes(mb, RW @ c, axes, (r[0] * k, r[1] * k, r[2] * k), 10, 7, SPOON["col_bowl"], {"RightHand": 1.0})
    return mb


def spindle_mesh(height=S.REF_H, offset=0.0):
    """Веретено 23 см: ось, намотанная нить, пряслице из розового шифера у низа (овручские пряслица — Древняя Русь).
    offset — сдвиг всей сетки от ладони наружу (подсадка проверки «веретено в руке»)."""
    k = height / S.REF_H
    RW = S.rest_world(height)["RightHand"]
    R3 = RW.to_3x3()
    x, s, z = spindle_frame_h()
    g = SPINDLE["grip"] * k + Vector((0, 0, offset))
    mb = _hand_mesh("prop_spindle")
    wf = lambda p, t: {"RightHand": 1.0}                     # noqa: E731
    bot, top = g - s * (SPINDLE["down"] * k), g + s * (SPINDLE["up"] * k)
    B.capsule(mb, RW @ bot, RW @ top, [(0, 0.0022 * k), (0.12, 0.0048 * k), (0.45, 0.0062 * k), (0.85, 0.0042 * k),
                                       (1.0, 0.0018 * k)], 8, SPINDLE["col_wood"], wf, cap0=2, cap1=2)
    axes = (R3 @ x, R3 @ s, R3 @ z)
    dy, ry, rr = SPINDLE["yarn"]
    B.ellipsoid_axes(mb, RW @ (g + s * (dy * k)), axes, (rr * k, ry * k, rr * k), 10, 8, SPINDLE["col_yarn"],
                     {"RightHand": 1.0})
    dw, rw, hw = SPINDLE["whorl"]
    B.ellipsoid_axes(mb, RW @ (g + s * (dw * k)), axes, (rw * k, hw * k, rw * k), 12, 5, SPINDLE["col_whorl"],
                     {"RightHand": 1.0})
    return mb, RW @ g


# ---------------------------------------------------------------- низ тела сидя (один на sit, eat, spin)
class Seat:
    """Таз на лавке, бёдра лежат на сиденье и на его переднем крае, стопы стоят на полу, голень чуть вперёд.
    buttock — сколько таз (Hips) выше сиденья в долях роста 1,70 (ягодицы рубахи ложатся на верх лавки)."""

    def __init__(self, height=S.REF_H, buttock=0.070, hip_z=-0.20, knee_x=0.105, ankle_x=0.115, shin_fwd=9.0,
                 toe_out=8.0, pelvis_tilt=0.0):
        self.h = height
        k = self.k = height / S.REF_H
        J = self.J = S.joints(height)
        self.L1 = (J["LeftLowerLeg"] - J["LeftUpperLeg"]).length
        self.L2 = (J["LeftFoot"] - J["LeftLowerLeg"]).length
        hip_off = {+1: J["LeftUpperLeg"] - J["Hips"], -1: J["RightUpperLeg"] - J["Hips"]}
        self.R = G.Rx(pelvis_tilt)
        self.hips = Vector((0.0, SEAT_Y + buttock * k, hip_z * k))
        ah = J["LeftFoot"].y                                  # голеностоп над подошвой
        self.legs = {}
        for side in (+1, -1):
            Hp = self.hips + self.R @ hip_off[side]
            ky = ah + self.L2 * math.cos(shin_fwd * D2R)
            kx = side * knee_x * k
            K = Vector((kx, ky, Hp.z + math.sqrt(max(1e-6, self.L1 ** 2 - (Hp.y - ky) ** 2 - (kx - Hp.x) ** 2))))
            ax = side * ankle_x * k
            hz = math.sqrt(max(1e-8, (self.L2 * math.sin(shin_fwd * D2R)) ** 2 - (ax - kx) ** 2))
            A = Vector((ax, ah, K.z + hz))
            self.legs[side] = dict(Hp=Hp, K=K, A=A, Y=G.Ry(side * toe_out))

    def pose(self):
        """Новая поза: Root, таз и ноги; корпус, руки и голову ставит клип."""
        ps = S.Pose(self.h)
        ps.hips_pos = self.hips.copy()
        ps.set_delta("Root", Quaternion())
        ps.set_global("Hips", self.R.copy())
        for side, L in self.legs.items():
            sfx = "Left" if side > 0 else "Right"
            _, Bt, Bs, _ = G.leg_ik(L["Hp"], L["A"], self.L1, self.L2, L["K"] - L["Hp"])
            ps.set_global(sfx + "UpperLeg", Bt)
            ps.set_global(sfx + "LowerLeg", Bs)
            ps.set_global(sfx + "Foot", L["Y"] @ S.REST_AXES[sfx + "Foot"])
            ps.set_global(sfx + "Toes", L["Y"] @ S.REST_AXES[sfx + "Toes"])
        return ps

    def reference(self):
        """Поза, под которую считается ключ подола: низ тела как в клипах, руки висят."""
        ps = self.pose()
        trunk(ps)
        clavicles(ps)
        hang_arms(ps)
        head_to(ps, Matrix.Identity(3))
        return ps


def lap_top(seat, x, z, sag=0.020):
    """Верх бёдер сидя в точке (x, z) — по осям бёдер и их толщине; между бёдрами ткань провисает на sag.
    None — точка не над коленями (сбоку от бёдер, позади тазобедренных суставов или дальше колен)."""
    k = seat.k
    best = None
    for side, L in seat.legs.items():
        Hp, K = L["Hp"], L["K"]
        t = (z - Hp.z) / (K.z - Hp.z)
        if t < 0.0 or t > 1.12:
            return None
        ax = Hp.x + (K.x - Hp.x) * min(t, 1.0)
        ay = Hp.y + (K.y - Hp.y) * min(t, 1.0)
        r = (0.046 + 0.012 * G.smoothstep(0.30, 0.75, t)) * k
        dx = abs(x - ax)
        if dx < r:
            h = ay + math.sqrt(r * r - dx * dx)
        elif abs(x) < abs(ax):
            h = ay + r - sag * k
        else:
            h = None
        if h is not None:
            best = h if best is None else max(best, h)
    return best


def skirt_key(sk, ps, box, mask, seat=None, lift=0.004, lap=0.010):
    """Ключ формы подола: сдвиги вершин в исходной позе (n, 3), после которых при позе ps ткань лежит как ткань.
    Задняя пола, что попала внутрь лавки, выходит к ближайшей из граней «верх» и «перед» с зазором lift; передняя
    пола, что стоит над коленями подносом, ложится на бёдра (зазор lap, внутренний купол подола — на 4 мм ниже).
    Кожа линейна по месту вершины, поэтому сдвиг в исходной позе — через обратную матрицу смешивания её костей."""
    M = sk.mats(ps)
    kk = seat.k if seat is not None else 1.0
    lo, hi = np.asarray(box[0], float), np.asarray(box[1], float)
    out = np.zeros_like(sk.V)
    moved, worst = 0, 0.0
    for i in np.where(mask)[0]:
        Mi = np.zeros((4, 4))
        for b, m in M.items():
            w = sk.Wt[i, sk.idx[b]]
            if w > 0:
                Mi += w * m
        X = Mi[:3, :3] @ sk.V[i] + Mi[:3, 3]
        Xt = None
        if np.all(X > lo) and np.all(X < hi):
            Xt = X.copy()
            if hi[1] - X[1] <= hi[2] - X[2]:
                Xt[1] = hi[1] + lift
            else:
                Xt[2] = hi[2] + lift
        elif seat is not None:
            pr = sk.V[i]
            w = 1.0 - G.smoothstep(0.78 * kk, 0.88 * kk, pr[1])
            top = lap_top(seat, X[0], X[2]) if w > 0 else None
            if top is not None:
                A_, B_, zc, pw = B.torso_section(pr[1] / kk)
                rn = ((abs(pr[0]) / (A_ * kk)) ** pw + (abs(pr[2] - zc * kk) / (B_ * kk)) ** pw) ** (1.0 / pw)
                top += lap * kk - (0.004 * kk if rn < 0.97 else 0.0)
                if X[1] > top:
                    Xt = X.copy()
                    Xt[1] = X[1] + (top - X[1]) * w
        if Xt is not None:
            p = np.linalg.solve(Mi[:3, :3], Xt - Mi[:3, 3])
            out[i] = p - sk.V[i]
            moved += 1
            worst = max(worst, float(np.linalg.norm(Xt - X)))
    return out, moved, worst


# ---------------------------------------------------------------- сидит на лавке
def sit_params(height=S.REF_H):
    """Сидит: руки на коленях, два вдоха за петлю, раз смотрит влево и раз вправо. 8 с."""
    return dict(name="anm_sit_bench", pose="sit", place="bench", height=height, T=8.0, breaths=2, lean=6.0,
                breath=0.8, sway=1.2, look_down=7.0, knee_grip=0.84, finger_in=12.0,
                look=[(0.0, 0.0), (0.18, 0.0), (0.28, 24.0), (0.40, 20.0), (0.50, 0.0), (0.68, 0.0), (0.77, -14.0),
                      (0.87, -11.0), (0.95, 0.0), (1.0, 0.0)])


def knee_grip(ps, seat, side, t, fin):
    """Ладонь на верху бедра у колена: пальцы вдоль бедра и чуть внутрь, ладонь вниз."""
    sfx = "Left" if side > 0 else "Right"
    L = seat.legs[side]
    up = (ps.G[sfx + "UpperLeg"] @ Vector((0, 0, 1))).normalized()     # ось Z бедра сидя смотрит вверх
    along = (L["K"] - L["Hp"]).normalized()
    gw = L["Hp"] + (L["K"] - L["Hp"]) * t + up * (0.057 * seat.k)
    return wrist_for(gw, G.Ry(-side * fin) @ along, -up, seat.k)


class Sit:
    def __init__(self, P, seat):
        self.P, self.seat, self.J, self.k = P, seat, seat.J, seat.k
        self.look = periodic_keys(P["look"])
        ps = seat.pose()
        self.grip = {s: knee_grip(ps, seat, s, P["knee_grip"], P["finger_in"]) for s in (+1, -1)}
        self.stats = {}

    def pose(self, u):
        P = self.P
        ps = self.seat.pose()
        br = math.sin(2 * math.pi * P["breaths"] * u)
        yaw = self.look(u)
        trunk(ps, lean=P["lean"] + 0.5 * br, side=P["sway"] * math.sin(2 * math.pi * u + 0.7), twist=0.15 * yaw,
              breath=P["breath"] * br)
        clavicles(ps, -2.5 + 0.9 * br)
        for side in (+1, -1):
            wrist, hr = self.grip[side]
            arm_to(ps, self.J, side, wrist, Vector((side * 0.8, -0.15, -0.6)), hr, self.stats)
        head_to(ps, G.Ry(yaw) @ G.Rx(P["look_down"] + 1.0 * math.sin(2 * math.pi * 3 * u)))
        return ps


# ---------------------------------------------------------------- ест за столом
def eat_params(height=S.REF_H):
    """Ест щи из миски: зачерпнуть — ко рту — у рта — обратно в миску — пауза; две ложки за 8 с.
    Левое предплечье лежит на столе, ладонь плашмя у миски, локоть чуть в сторону."""
    return dict(name="anm_eat_table", pose="eat", place="table", height=height, T=8.0, spoons=2, breaths=2,
                lean=15.0, breath=0.5, phases=(0.20, 0.50, 0.64, 0.90), look_bowl=24.0, look_spoon=9.0, meet=5.0,
                left_wrist=(0.165, 0.046, 0.30), left_fing=(-0.35, 0.0, 1.0), left_pole=(1.0, 0.25, -0.2),
                right_pole=(-0.7, -0.7, -0.15), mouth_in=0.012, mouth_out=0.024,
                d_bowl=(0.45, -0.80, 0.40), d_level=(0.72, -0.30, 0.60), d_mouth=(0.70, 0.05, -0.70),
                arc=(-0.05, 0.04, 0.03))


def spoon_world(d, up=Vector((0, 1, 0))):
    """Поворот ложки в мире: вдоль d, чашкой вверх (столбцы: ширина, вдоль, раскрытие)."""
    d = Vector(d).normalized()
    n = (up - d * up.dot(d)).normalized()
    return Matrix((d.cross(n), d, n)).transposed()


class Eat:
    def __init__(self, P, seat):
        self.P, self.seat, self.J, self.k = P, seat, seat.J, seat.k
        k = self.k
        self.Fh_T = spoon_frame_h().transposed()
        self.bowl_h = spoon_bowl_h(k)
        top = TABLE_Y + BOWL["soup"]
        self.pA = Vector((-0.035, top + 0.002, BOWL_Z - 0.035))       # ложка в щах у ближнего края миски
        self.pB = Vector((-0.010, top - 0.002, BOWL_Z + 0.015))       # провела по миске
        self.pC = Vector((-0.040, top + 0.075, BOWL_Z - 0.050))       # подняла над миской
        self.Q = {n: spoon_world(P[n]).to_quaternion() for n in ("d_bowl", "d_level", "d_mouth")}
        lx, ly, lz = P["left_wrist"]
        self.left = (Vector((lx * k, TABLE_Y + ly * k, lz)), S.frame_from(Vector(P["left_fing"]), Vector((0, -1, 0))))
        self.stats = {}

    def phase(self, s):
        """(вес «у рта» m, путь по миске, поворот по миске, взгляд-ложка 0..1, у рта ли)."""
        a, b, c, d = self.P["phases"]
        sm = G.smoothstep
        if s < a:                                     # зачерпнуть: A -> B -> C, ложка из наклона в ровно
            t = s / a
            if t < 0.5:
                p = self.pA.lerp(self.pB, sm(0.0, 1.0, t / 0.5))
            else:
                p = self.pB.lerp(self.pC, sm(0.0, 1.0, (t - 0.5) / 0.5))
            q = self.Q["d_bowl"].slerp(self.Q["d_level"], sm(0.2, 0.9, t))
            return 0.0, p, q, sm(0.6, 1.0, t) * 0.3, False
        if s < b:                                     # ко рту
            t = (s - a) / (b - a)
            return sm(0.0, 1.0, t), self.pC, self.Q["d_level"], 0.3 + 0.7 * sm(0.0, 0.7, t), False
        if s < c:                                     # у рта
            return 1.0, self.pC, self.Q["d_level"], 1.0, True
        if s < d:                                     # обратно в миску
            t = (s - c) / (d - c)
            q = self.Q["d_level"].slerp(self.Q["d_bowl"], sm(0.3, 1.0, t))
            return 1.0 - sm(0.0, 1.0, t), self.pA, q, 1.0 - sm(0.0, 0.8, t), False
        return 0.0, self.pA, self.Q["d_bowl"], 0.0, False

    def pose(self, u):
        P, k = self.P, self.k
        ps = self.seat.pose()
        n = P["spoons"]
        s = (u * n) % 1.0
        m, p_t, q_t, ls, at_mouth = self.phase(s)
        br = math.sin(2 * math.pi * P["breaths"] * u)
        trunk(ps, lean=P["lean"] + 1.5 * ls, side=-0.8, twist=-3.0, breath=P["breath"] * br)
        clavicles(ps, -1.5 + 0.6 * br, fwd=3.0)
        pitch = P["look_bowl"] + (P["look_spoon"] - P["look_bowl"]) * ls
        head_to(ps, G.Ry(-3.0 * ls) @ G.Rx(pitch))
        # рот и где у него ложка: чуть впереди губ, в конце — чуть дальше (вынимает)
        mouth = head_point(ps, self.J, MOUTH * k)
        fwd = ps.G["Head"] @ Vector((0, 0, 1))
        a_, b_, c_, d_ = P["phases"]
        out = P["mouth_in"] + (P["mouth_out"] - P["mouth_in"]) * G.smoothstep(b_ + 0.6 * (c_ - b_), c_, s)
        p_m = mouth + fwd * (out * k)
        bump = 4.0 * m * (1.0 - m)
        p = p_t.lerp(p_m, m) + Vector(P["arc"]) * (k * bump)
        q = q_t.slerp(self.Q["d_mouth"], m)
        Gh = q.to_matrix() @ self.Fh_T
        wrist = p - Gh @ self.bowl_h
        arm_to(ps, self.J, -1, wrist, Vector(P["right_pole"]), Gh, self.stats)
        lw, lr = self.left
        arm_to(ps, self.J, +1, lw, Vector(P["left_pole"]), lr, self.stats)
        return ps


# ---------------------------------------------------------------- прядёт
def spin_params(height=S.REF_H):
    """Прядёт: прялка слева на лавке (anchors.DISTAFF), левая рука тянет волокно из кудели — две тяги за 6 с;
    правая у колена крутит веретено (12 оборотов-покачиваний за петлю). Цели рук — в осях груди (UpperChest) и в
    долях роста: женщине 1,58 подходит тот же класс."""
    return dict(name="anm_spin_bench", pose="spin", place="bench", height=height, T=6.0, drafts=2, twirls=12,
                breaths=2, lean=15.0, side=-9.0, twist=-6.0, breath=0.4, look_yaw=16.0, look_down=30.0,
                twirl_deg=18.0, palm_r=(0.85, -0.25, -0.40), draft0=(0.140, 0.240, 0.250), draft1=(0.090, 0.100, 0.310),
                left_fing=(0.15, 0.45, 0.88), left_palm=(-1.0, -0.30, 0.10), left_pole=(0.45, -0.85, 0.25),
                spindle_knee=(-0.090, 0.170, -0.040),
                spindle=(-0.100, -0.125, 0.315), spindle_tilt=(0.12, 1.0, 0.18), bob=0.018)


class Spin:
    def __init__(self, P, seat):
        self.P, self.seat, self.J, self.k = P, seat, seat.J, seat.k
        x, s, z = spindle_frame_h()
        self.Fsp_h = Matrix((x, s, z)).transposed()
        self.grip_h = SPINDLE["grip"] * self.k
        self.kudel = Vector((AN.DISTAFF["x"], AN.DISTAFF["blade_top"] - 0.6 * KUDEL["h"], AN.DISTAFF["z"] + KUDEL["r"]))
        self.stats = {}

    def uc(self, ps, off):
        return ps.pos("UpperChest") + ps.G["UpperChest"] @ (Vector(off) * self.k)

    def pose(self, u):
        P, k = self.P, self.k
        ps = self.seat.pose()
        nd = P["drafts"]
        dph = (u * nd) % 1.0
        # тяга: держит (0–0,15), тянет вниз и вперёд (0,15–0,75), возвращается к кудели (0,75–1)
        if dph < 0.15:
            pull = 0.0
        elif dph < 0.75:
            pull = G.smoothstep(0.15, 0.75, dph)
        else:
            pull = 1.0 - G.smoothstep(0.75, 1.0, dph)
        br = math.sin(2 * math.pi * P["breaths"] * u)
        trunk(ps, lean=P["lean"] + 1.2 * pull, side=P["side"], twist=P["twist"] + 2.0 * pull, breath=P["breath"] * br)
        clavicles(ps, -1.0 + 0.5 * br + 2.0 * (1 - pull), fwd=4.0)
        yaw = P["look_yaw"] + 4.0 * (1 - pull)
        head_to(ps, G.Ry(yaw) @ G.Rx(P["look_down"] - 6.0 * (1 - pull)))
        # левая: середина ладони между началом и концом тяги, пальцы — к кудели, ладонь — вправо и вниз
        a0, a1 = self.uc(ps, P["draft0"]), self.uc(ps, P["draft1"])
        gw = a0.lerp(a1, pull)
        self.stats["left_palm_y_min_m"] = min(self.stats.get("left_palm_y_min_m", 9.0), gw.y)
        self.stats["left_palm_y_max_m"] = max(self.stats.get("left_palm_y_max_m", 0.0), gw.y)
        Guc = ps.G["UpperChest"]
        fing = Guc @ Vector(P["left_fing"])
        palm = Guc @ Vector(P["left_palm"])
        lw, lr = wrist_for(gw, fing, palm, k)
        arm_to(ps, self.J, +1, lw, Vector(P["left_pole"]), lr)
        # второй проход: пальцы на 60 % вдоль предплечья — запястье не выламывается
        yf = (ps.pos("LeftHand") - ps.pos("LeftLowerArm")).normalized()
        lw, lr = wrist_for(gw, (yf * 0.6 + fing.normalized() * 0.4).normalized(), palm, k)
        arm_to(ps, self.J, +1, lw, Vector(P["left_pole"]), lr, self.stats)
        # правая: веретено стоймя у колена, кисть покачивается вокруг оси веретена — крутит его пальцами
        sg = self.seat.legs[-1]["K"] + Vector(P["spindle_knee"]) * k + \
            Vector((0, P["bob"] * k * math.sin(2 * math.pi * nd * u - 0.6), 0))
        s_w = Vector(P["spindle_tilt"]).normalized()
        pn = Vector(P["palm_r"])                     # ладонь влево-назад: пальцы вперёд-влево, вдоль предплечья
        f_w = (pn - s_w * pn.dot(s_w)).normalized()
        x_w = s_w.cross(f_w)
        Fw = Matrix((x_w, s_w, f_w)).transposed()
        tw = P["twirl_deg"] * math.sin(2 * math.pi * P["twirls"] * u)
        Gh = Matrix.Rotation(tw * D2R, 3, s_w) @ Fw @ self.Fsp_h.transposed()
        wrist = sg - Gh @ self.grip_h
        arm_to(ps, self.J, -1, wrist, Vector((-0.8, -0.55, -0.2)), Gh, self.stats)
        return ps


# ---------------------------------------------------------------- спит
BACK = Matrix(((-1, 0, 0), (0, 0, 1), (0, 1, 0)))      # тело -> мир лёжа на спине: голова к +Z, лицо вверх


def sleep_params(height=S.REF_H):
    """Спит на спине: правая рука согнута за голову — голова лежит на кисти (чуть приподнята), левая ладонь на
    животе, колени чуть согнуты, пятки на лежанке. Дыхание медленное: два вдоха за 8 с — живот и грудь."""
    return dict(name="anm_sleep_bench", pose="sleep", place="bench", height=height, T=8.0, breaths=2,
                hip_flex=10.0, hip_abd=3.0, plantar=24.0, toe_out=16.0, pelvis=0.0, ext=2.0, breath=1.4,
                belly=0.010, hand_sink=0.004, wrist_y=0.048, elbow_y=0.050, right_fing=(-1.0, 0.0, -0.20),
                right_elbow_prefer=(0.30, 0.0, 1.0),
                left_belly=(-0.020, 1.060, 0.0), left_elbow_pole=(-0.35, 0.0, -1.0))


class Sleep:
    def __init__(self, P, parts):
        self.P = P
        self.h = P["height"]
        k = self.k = self.h / S.REF_H
        J = self.J = S.joints(self.h)
        self.L1 = (J["LeftLowerLeg"] - J["LeftUpperLeg"]).length
        self.L2 = (J["LeftFoot"] - J["LeftLowerLeg"]).length
        self.hip_off = {+1: J["LeftUpperLeg"] - J["Hips"], -1: J["RightUpperLeg"] - J["Hips"]}
        self.sk = Skinner(parts["chr_body"], self.h)
        sk = self.sk
        V = sk.V
        torso = sk.mask("shirt", "belt", "trim")
        dom = np.array([S.NAMES[i] for i in sk.Wt.argmax(1)])
        arm = np.array([d.endswith(("UpperArm", "LowerArm", "Hand")) for d in dom])
        self.back = np.where(torso & ~arm & (V[:, 2] < 0.02 * k) & (V[:, 1] > 0.70 * k) & (V[:, 1] < 1.40 * k))[0]
        self.heel = np.where(sk.mask("shoe") & (V[:, 2] < J["LeftFoot"].z - 0.01 * k))[0]
        head = sk.mask("skin", "nose", "eye") & (V[:, 1] > 1.47 * k)
        self.head = np.where(head)[0]
        self.hair = np.array([tuple(p) for p in parts["chr_hair"].V])
        self.kappa, self.nu, self.ty, self.tz = 30.0, 8.0, 0.0, 0.0
        self.stats = {}
        self.solve()

    def body_pose(self, u, kappa, nu, arms=True):
        """Поза в осях тела (как стоя), потом — поворот на спину и сдвиг на лежанку."""
        P, k = self.P, self.k
        br = math.sin(2 * math.pi * P["breaths"] * u)
        ps = S.Pose(self.h)
        ps.set_delta("Root", Quaternion())
        hips = self.J["Hips"].copy()
        R = G.Rx(P["pelvis"])
        ps.hips_pos = hips
        ps.set_global("Hips", R)
        for side in (+1, -1):
            sfx = "Left" if side > 0 else "Right"
            Hp = hips + R @ self.hip_off[side]
            Ra = G.Rz(side * P["hip_abd"])
            dt = Ra @ G.Rx(-P["hip_flex"]) @ Vector((0, -1, 0))
            ds = Ra @ G.Rx(-P["hip_flex"] + kappa) @ Vector((0, -1, 0))
            K = Hp + dt * self.L1
            A = K + ds * self.L2
            _, Bt, Bs, _ = G.leg_ik(Hp, A, self.L1, self.L2, K - Hp)
            ps.set_global(sfx + "UpperLeg", Bt)
            ps.set_global(sfx + "LowerLeg", Bs)
            ps.set_delta(sfx + "Foot", (G.Ry(side * P["toe_out"]) @ G.pitch(-P["plantar"])).to_quaternion())
            ps.set_delta(sfx + "Toes", Quaternion())
        trunk(ps, lean=-P["ext"], breath=P["breath"] * br)
        clavicles(ps, -1.0 + 0.6 * br)
        head_to(ps, G.Rx(nu + 0.6 * br))
        hang_arms(ps)
        # на спину и на лежанку: таз над точкой, нижняя точка спины — на верхе лежанки
        for b in S.NAMES:
            if b not in ("Root", "Prop"):
                ps.G[b] = BACK @ ps.G[b]
        ps.hips_pos = BACK @ hips + Vector((0.0, self.ty, self.tz))
        return ps

    def solve(self):
        """Касания: спина на верхе лежанки, пятки — тоже, голова — на кисти, что лежит под затылком."""
        k = self.k
        self.tz = -(BACK @ self.J["Hips"]).z
        ps = self.body_pose(0.0, self.kappa, self.nu)
        self.ty = -float(self.sk(ps, self.back)[:, 1].min())

        def heel_y(kap):
            return float(self.sk(self.body_pose(0.0, kap, self.nu), self.heel)[:, 1].min())

        lo, hi = 0.0, 80.0                      # колено больше — пятка ниже
        for _ in range(30):
            mid = 0.5 * (lo + hi)
            if heel_y(mid) > 0.001:
                lo = mid
            else:
                hi = mid
        self.kappa = 0.5 * (lo + hi)
        want = (self.P["wrist_y"] + 0.022) * k - self.P["hand_sink"]   # затылок на ладони: запястье + 2,2 см

        def head_y(nu):
            ps_ = self.body_pose(0.0, self.kappa, nu)
            hy = rigid_points(ps_, "Head", self.hair, self.h)[:, 1].min()
            return float(min(hy, self.sk(ps_, self.head)[:, 1].min()))

        lo, hi = -10.0, 40.0                    # голова к груди — затылок выше
        for _ in range(30):
            mid = 0.5 * (lo + hi)
            if head_y(mid) < want:
                lo = mid
            else:
                hi = mid
        self.nu = 0.5 * (lo + hi)
        ps = self.body_pose(0.0, self.kappa, self.nu)
        # живот: точка на рубахе спереди — в осях Spine, чтобы ладонь ехала с дыханием
        bx, by, bz = self.P["left_belly"]
        sec = B.torso_section(by)
        p_rest = Vector((bx * k, by * k, (sec[1] + sec[2]) * k))
        self.belly_local = S.REST_AXES["Spine"].transposed() @ (p_rest - self.J["Spine"])
        self.contact = dict(kappa_deg=round(self.kappa, 2), neck_flex_deg=round(self.nu, 2), hips_y_m=round(self.ty, 4))

    def pose(self, u):
        P, k = self.P, self.k
        ps = self.body_pose(u, self.kappa, self.nu)
        # правая под головой: середина ладони — под затылком, ладонь вверх, пальцы к левому плечу; локоть на лежанке
        occ = head_point(ps, self.J, OCCIPUT * k)
        gw = Vector((occ.x - 0.02 * k, (P["wrist_y"] + 0.022) * k - P["hand_sink"], occ.z - 0.005 * k))
        wr, hr = wrist_for(gw, Vector(P["right_fing"]), Vector((0, 1, 0)), k)
        arm_to_elbow_y(ps, self.J, -1, wr, P["elbow_y"] * k, Vector(P["right_elbow_prefer"]), hr, self.stats)
        # левая на животе: точка живота едет с Spine (дыхание), ладонь к животу, пальцы к правому боку
        Gs = ps.G["Spine"]
        bp = ps.pos("Spine") + Gs @ self.belly_local
        nrm = (Gs @ Vector((0, 0, 1))).normalized()
        fing = (Gs @ Vector((-1.0, -0.25, 0.0))).normalized()
        lw, lr = wrist_for(bp + nrm * (0.004 * k), fing, -nrm, k)
        arm_to(ps, self.J, +1, lw, Vector(P["left_elbow_pole"]), lr, self.stats)
        return ps


CLASSES = {"sit": (sit_params, Sit), "eat": (eat_params, Eat), "spin": (spin_params, Spin), "sleep": (sleep_params, Sleep)}
