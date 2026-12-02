"""Скелет людей «Вотчины»: кости и исходная Т-поза по профилю гуманоида Godot 4.7, сборка в Blender, прямая кинематика.

Движения считаем в системе glTF и Godot: Y вверх, лицом к +Z, левая сторона +X, метры.
В Blender та же точка: x_b = x, y_b = -z, z_b = y (лицом к -Y). Экспорт glTF из Blender возвращает её обратно.

Оси костей в исходной позе — ровно как в SkeletonProfileHumanoid (art/anim/godot_humanoid_profile.json, снято из
самого Godot 4.7.2): тогда при импорте с картой костей Godot нечего «чинить», а движения переносятся с тела на тело.
Кости 23: двадцать из совета разведки 08 и ещё UpperChest (в профиле от неё растут шея и ключицы) и Toes —
без пальцев стопа не перекатывается через носок и проскальзывает. 24-я — Prop, кость ноши вне профиля: дочь Root,
исходная поза — как у Root; на ней висит реквизит, клип ведёт её (поднял с земли — на спину, положил — обратно).
"""
import json
import math
import os

from mathutils import Matrix, Quaternion, Vector

HERE = os.path.dirname(os.path.abspath(__file__))

# (кость, родитель) в порядке от корня; имена — как в профиле Godot
BONES = [
    ("Root", None), ("Hips", "Root"), ("Spine", "Hips"), ("Chest", "Spine"), ("UpperChest", "Chest"),
    ("Neck", "UpperChest"), ("Head", "Neck"),
    ("LeftShoulder", "UpperChest"), ("LeftUpperArm", "LeftShoulder"), ("LeftLowerArm", "LeftUpperArm"),
    ("LeftHand", "LeftLowerArm"),
    ("RightShoulder", "UpperChest"), ("RightUpperArm", "RightShoulder"), ("RightLowerArm", "RightUpperArm"),
    ("RightHand", "RightLowerArm"),
    ("LeftUpperLeg", "Hips"), ("LeftLowerLeg", "LeftUpperLeg"), ("LeftFoot", "LeftLowerLeg"), ("LeftToes", "LeftFoot"),
    ("RightUpperLeg", "Hips"), ("RightLowerLeg", "RightUpperLeg"), ("RightFoot", "RightLowerLeg"),
    ("RightToes", "RightFoot"),
    ("Prop", "Root"),
]
PARENT = dict(BONES)
NAMES = [b for b, _ in BONES]
# Prop — кость ноши, вне профиля гуманоида (заявка «кость реквизита», ответ клиента 29.11): весь реквизит висит на ней
# с весом 1, клип ведёт её от земли на спину и обратно; без ноши стоит у Root. Карта костей Godot её не трогает.
EXTRA = ("Prop",)

# Суставы мужчины ростом 1,70 м (разведка 4 — 02: мужчина 1,70, женщина 1,58), система glTF, метры.
# Доли роста — по антропометрии (Drillis, Contini): бедро 0,242 H, голень 0,244 H, плечо 0,174 H, предплечье 0,144 H.
REF_H = 1.70
JOINTS_170 = {
    "Root": (0.0, 0.0, 0.0),
    "Hips": (0.0, 0.902, 0.0),          # между тазобедренными суставами
    "Spine": (0.0, 1.000, -0.012),
    "Chest": (0.0, 1.115, -0.018),
    "UpperChest": (0.0, 1.235, -0.016),
    "Neck": (0.0, 1.395, -0.022),
    "Head": (0.0, 1.488, -0.006),       # основание черепа
    "LeftShoulder": (0.030, 1.372, -0.004),
    "LeftUpperArm": (0.172, 1.352, -0.010),   # плечевой сустав
    "LeftLowerArm": (0.467, 1.352, -0.010),   # локоть: плечо 0,295
    "LeftHand": (0.712, 1.352, -0.010),       # запястье: предплечье 0,245
    "LeftUpperLeg": (0.088, 0.902, 0.0),
    "LeftLowerLeg": (0.088, 0.490, 0.0),      # колено: бедро 0,412
    "LeftFoot": (0.088, 0.075, 0.0),          # голеностоп: голень 0,415, высота над подошвой 0,075
    "Prop": (0.0, 0.0, 0.0),
    "LeftToes": (0.088, 0.003, 0.135),        # сгиб у плюсны: у самой подошвы (3 мм), 13,5 см вперёд — так подошва под
                                              # сгибом не едет по земле; мягкая туфля и гнётся у подошвы
}
# Суставы женщины ростом 1,58 м (разведка 4 — 02) — свои доли, а не мужчина в масштабе: ноги чуть короче (бедро 0,374,
# голень 0,382), таз шире (тазобедренные суставы ±0,084), плечи уже (плечевые суставы ±0,150), предплечье короче
# (плечо 0,272, предплечье 0,219). Шея, голова и стопа — как у мужчины в масштабе роста k = 1,58 / 1,70: на них сидят
# сетка головы и модель шага стопы (дуги пятки и носка, сгиб у плюсны).
KW = 1.58 / REF_H
JOINTS_158 = {
    "Root": (0.0, 0.0, 0.0),
    "Hips": (0.0, 0.826, 0.0),
    "Spine": (0.0, 0.916, -0.011),
    "Chest": (0.0, 1.024, -0.017),
    "UpperChest": (0.0, 1.140, -0.015),
    "Neck": (0.0, 1.395 * KW, -0.022 * KW),
    "Head": (0.0, 1.488 * KW, -0.006 * KW),
    "LeftShoulder": (0.026, 1.274, -0.004),
    "LeftUpperArm": (0.150, 1.254, -0.009),
    "LeftLowerArm": (0.422, 1.254, -0.009),
    "LeftHand": (0.641, 1.254, -0.009),
    "LeftUpperLeg": (0.084, 0.826, 0.0),
    "LeftLowerLeg": (0.084, 0.452, 0.0),
    "LeftFoot": (0.084, 0.075 * KW, 0.0),
    "Prop": (0.0, 0.0, 0.0),
    "LeftToes": (0.084, 0.003 * KW, 0.135 * KW),
}
# фигуры: рост -> свои суставы. Тело другого роста без своей таблицы — мужчина в масштабе (как раньше).
# Рост внутри пола (женщины 1,53…1,63) — масштабом всей фигуры в игре, клипы и суставы — общие на пол.
FIGURES = {"man": dict(height=REF_H, joints=JOINTS_170), "woman": dict(height=1.58, joints=JOINTS_158)}


def add_figure(name, height, base="woman"):
    """Своя фигура того же сложения другого роста (женщины 1,55 и 1,62 — суставы JOINTS_158 в масштабе): свой файл,
    свои клипы против настоящей мебели и ноши. Мужчина и уже заведённые фигуры не меняются."""
    if figure_of(height) is None:
        b = FIGURES[base]
        s = height / b["height"]
        FIGURES[name] = dict(height=height, joints={j: tuple(c * s for c in v) for j, v in b["joints"].items()})
    return figure_of(height)


def figure_of(height):
    """Имя фигуры с этим ростом или None (тогда — мужчина в масштабе)."""
    for name, f in FIGURES.items():
        if abs(height - f["height"]) < 1e-9:
            return name
    return None


# длина кости для показа в Blender (в glTF длины нет: Godot видит только суставы)
SHOW_LEN = {"Prop": 0.15, "Root": 0.10, "Head": 0.20, "LeftHand": 0.17, "LeftToes": 0.08, "LeftFoot": 0.135, "Neck": 0.09}


def mirror_name(b):
    if b.startswith("Left"):
        return "Right" + b[4:]
    if b.startswith("Right"):
        return "Left" + b[5:]
    return b


def joints(height=REF_H):
    """Суставы тела заданного роста. Рост фигуры из FIGURES (женщина 1,58) — её своя таблица; иначе мужчина в масштабе:
    все размеры растут вместе с ростом."""
    k = height / REF_H
    fig = figure_of(height)
    own = FIGURES[fig]["joints"] if fig not in (None, "man") else None     # своя таблица — без масштаба
    out = {}
    for b in NAMES:
        src = b if b in JOINTS_170 else mirror_name(b)
        if own is not None:
            x, y, z = own[src]
            out[b] = Vector((-x if src != b else x, y, z))
            continue
        x, y, z = JOINTS_170[src]
        if src != b:
            x = -x
        out[b] = Vector((x * k, y * k, z * k))
    return out


# ---------------------------------------------------------------- профиль Godot: оси костей в исходной позе
def load_profile(path=None):
    path = path or os.path.join(HERE, "godot_humanoid_profile.json")
    with open(path) as fh:
        doc = json.load(fh)
    by = {b["name"]: b for b in doc["bones"]}
    glob = {}

    def g(name):
        if name in glob:
            return glob[name]
        if name not in by:                       # кость вне профиля (Prop): оси как у родителя
            m = g(PARENT[name]).copy()
            glob[name] = m
            return m
        b = by[name]
        m = Matrix((b["basis_x"], b["basis_y"], b["basis_z"])).transposed()   # столбцы — оси
        if b["parent"]:
            m = g(b["parent"]) @ m
        glob[name] = m
        return m

    return {b: g(b).copy() for b in NAMES}, doc


REST_AXES, PROFILE = load_profile()     # кость -> 3×3, столбцы — оси кости в мире (glTF) в исходной позе


def rest_world(height=REF_H):
    """Исходная поза: мировые матрицы 4×4 (glTF) каждой кости — оси из профиля, начало — в суставе."""
    J = joints(height)
    out = {}
    for b in NAMES:
        m = REST_AXES[b].to_4x4()
        m.translation = J[b]
        out[b] = m
    return out


def rest_local(height=REF_H):
    """Исходная поза относительно родителя: (поворот Quaternion, сдвиг Vector) — так их увидит Godot."""
    W = rest_world(height)
    out = {}
    for b in NAMES:
        p = PARENT[b]
        m = W[b] if p is None else W[p].inverted() @ W[b]
        out[b] = (m.to_quaternion().normalized(), m.translation.copy())
    return out


# ---------------------------------------------------------------- переход в Blender и обратно
K_TO_B = Matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0)))     # glTF -> Blender
K_TO_G = K_TO_B.transposed()                             # Blender -> glTF


def to_b(v):
    return Vector((v[0], -v[2], v[1]))


def to_g(v):
    return Vector((v[0], v[2], -v[1]))


def build_armature(name="chr_rig", height=REF_H):
    """Арматура в Blender: голова кости в суставе, оси — профиль Godot (через поворот систем)."""
    import bpy
    arm = bpy.data.armatures.new(name)
    arm.display_type = "STICK"
    ob = bpy.data.objects.new(name, arm)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    for o in bpy.context.view_layer.objects:
        o.select_set(o == ob)
    bpy.ops.object.mode_set(mode="EDIT")
    W = rest_world(height)
    k = height / REF_H
    ebs = {}
    for b in NAMES:
        eb = arm.edit_bones.new(b)
        eb.head = (0.0, 0.0, 0.0)
        eb.tail = (0.0, 0.1, 0.0)
        mb = (K_TO_B @ W[b].to_3x3()).to_4x4()
        mb.translation = to_b(W[b].translation)
        eb.matrix = mb
        L = SHOW_LEN.get(b, SHOW_LEN.get(mirror_name(b)))
        if L is None:      # до ребёнка
            kids = [c for c, p in BONES if p == b]
            L = (W[kids[0]].translation - W[b].translation).length if kids else 0.1
        eb.length = max(0.02, L * (k if b in SHOW_LEN or mirror_name(b) in SHOW_LEN else 1.0))
        eb.use_deform = b != "Root"
        ebs[b] = eb
    for b in NAMES:
        if PARENT[b]:
            ebs[b].parent = ebs[PARENT[b]]
            ebs[b].use_connect = False
    bpy.ops.object.mode_set(mode="OBJECT")
    # сверка: оси в Blender совпали с задуманными
    worst = 0.0
    for b in NAMES:
        mb = arm.bones[b].matrix_local
        want = K_TO_B @ W[b].to_3x3()
        worst = max(worst, max(abs(mb[i][j] - want[i][j]) for i in range(3) for j in range(3)))
        worst = max(worst, (mb.translation - to_b(W[b].translation)).length)
    return ob, worst


# ---------------------------------------------------------------- поза и прямая кинематика (всё в glTF)
class Pose:
    """Поза: мировые повороты костей (глобальные, glTF) и место Hips. Прямая кинематика — в locals()."""

    def __init__(self, height=REF_H):
        self.h = height
        self.RW = rest_world(height)
        self.RL = rest_local(height)
        self.G = {}            # кость -> Matrix 3×3 мировой поворот в позе
        self.hips_pos = self.RW["Hips"].translation.copy()
        self.prop_pos = self.RW["Prop"].translation.copy()   # ноша: место начала модели (середина низа) в мире

    FREE = ("Hips", "Prop")     # кости, у которых в клипе едет и место, а не только поворот

    def set_prop(self, M4):
        """Ноша в мире: Matrix 4×4 (поворот и место начала модели)."""
        self.G["Prop"] = M4.to_3x3().normalized()
        self.prop_pos = M4.translation.copy()

    def prop_world(self):
        m = self.G.get("Prop", self.G["Root"]).to_4x4()
        m.translation = self.prop_pos
        return m

    def _free_pos(self, b):
        return self.hips_pos if b == "Hips" else self.prop_pos

    # поворот кости относительно родителя «как если бы родитель стоял в исходной позе»: Q в мировых осях исходной позы
    def set_delta(self, b, Q):
        p = PARENT[b]
        Gp = self.G[p] if p else Matrix.Identity(3)
        Rp = REST_AXES[p] if p else Matrix.Identity(3)
        self.G[b] = Gp @ Rp.transposed() @ Q.to_matrix() @ REST_AXES[b]

    def set_global(self, b, M3):
        self.G[b] = M3.copy()

    def pos(self, b):
        """Мировое место сустава кости b, когда повороты всех её предков уже заданы."""
        p = PARENT[b]
        if p is None:
            return self.RW[b].translation.copy()
        if b in self.FREE:
            return self._free_pos(b).copy()
        return self.pos(p) + self.G[p] @ self.RL[b][1]

    def world(self):
        """Мировые 4×4 всех костей: сдвиги суставов от родителя — из исходной позы (кроме Hips)."""
        W = {}
        self.G.setdefault("Prop", self.G["Root"].copy())
        for b in NAMES:
            p = PARENT[b]
            m = self.G[b].to_4x4()
            if p is None:
                m.translation = self.RW[b].translation
            elif b in self.FREE:
                m.translation = self._free_pos(b)
            else:
                off = self.RL[b][1]                               # сдвиг в осях родителя (исходная поза)
                m.translation = W[p].translation + self.G[p] @ off
            W[b] = m
        return W

    def locals(self):
        """(поворот, сдвиг) каждой кости относительно родителя — то, что ляжет в дорожки glTF."""
        out = {}
        self.G.setdefault("Prop", self.G["Root"].copy())
        for b in NAMES:
            p = PARENT[b]
            q = (self.G[b] if p is None else self.G[p].transposed() @ self.G[b]).to_quaternion().normalized()
            if b in self.FREE:
                t = self.G[p].transposed() @ (self._free_pos(b) - self.RW[p].translation)
            else:
                t = self.RL[b][1].copy()
            out[b] = (q, t)
        return out


def frame_from(y_axis, z_hint):
    """Ортонормированный базис (столбцы X, Y, Z): Y — вдоль кости, Z — ближе всего к подсказке."""
    y = Vector(y_axis).normalized()
    z = Vector(z_hint) - y * Vector(z_hint).dot(y)
    z.normalize()
    x = y.cross(z)
    return Matrix((x, y, z)).transposed()


def rot(axis, deg):
    return Quaternion(Vector(axis).normalized(), math.radians(deg))
