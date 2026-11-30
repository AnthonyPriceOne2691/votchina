"""Дым по ветру для превью Blender — струя из дымника и струйка из волокового окошка (техарт, 30.11.2026).

Изба курная: трубы нет, дым выходит через дымник у конька и волоковые окошки (визуальный стиль §12).
Слово владельца: деревья «должны чувствовать ветер, как и дым из трубы»; §9: от силы ветра — наклон дыма,
качание деревьев и травы, рябь на воде. Отзыв владельца 30.11: «дым нужен ещё объёмнее, сейчас он как
порошок» — вид переделан из тонкой дымки в крупные мягкие клубы.

Ветер один на сцену: set_wind(vx, vy) кладёт вектор в м/с в свойство сцены «wind_ms» (оси Blender: x — восток,
y — север), get_wind() его читает. Дым берёт его, когда wind не задан; деревья, трава и рябь возьмут тот же.

Как считается струя (plume_path). Ось — путь клуба дыма шагами по времени:
- из короба дымника дым выходит почти без скорости вбок и за полсекунды набирает скорость ветра;
- тёплый дым всплывает, всплытие слабеет со временем; в ветер дым быстрее мешается с воздухом: всплывает
  слабее и перестаёт всплывать, пройдя около 12 м по ветру (как у Бриггса: подъём ~ t^(2/3));
- вихри качают струю вбок и вверх-вниз (случайный процесс с памятью от зерна seed) — ровной трубы нет;
- струя толстеет по мере подмешивания воздуха (сигма), по ней разбросаны клубы.
Время жизни дыма — такое, чтобы в полный штиль столб поднялся на height метров. При ветре дым за то же время
уходит дальше и ниже: тихо — почти столбом, 3–5 м/с — шлейф ложится по ветру.

Как он выглядит (EEVEE) — клубы «цветной капустой»:
- клуб — отдельная коробка с объёмом (Principled Volume): плотный шар с мягким краем; край мнут крупные
  кочаны шума (шум в осях клуба, у каждого клуба свой), мелкий шум — слабо и только по краю;
- клуб растёт как корень из времени: поперечник 0,5 м у устья, 1,5 м в конце жизни; клубы идут внахлёст
  (шаг — полрадиуса), а где струя уже толстая — по 2–3 клуба поперёк, вразброс;
- у устья клубы плотные, почти непрозрачные, к концу тают; дыры и рваньё — только в хвосте: порыв (гладкий
  шум вдоль пути) вырывает куски шлейфа, в самих клубах хвоста появляются дыры;
- свет: верх клуба светлее, низ темнее — цвет клуба темнеет книзу (тень дыма на себя в EEVEE при свете
  из-за спины камеры почти не видна); у устья дым теплее, дальше — светлый серо-голубой;
- в ветер клубы чуть вытянуты по ветру.
Плотность, возраст, сдвиг шума и рваньё клуба лежат в цвете объекта (Object Info). Одно зерно — тот же дым:
случайность только от seed, лист пробы повторяется до байта.
Цена (проба 30.11, 640×360, 32 выборки, Apple M): дым добавляет к кадру 0,2–0,7 с (кадр с дымом 0,5–1,3 с;
прежняя тонкая дымка добавляла 0,6–1,5 с). Тень дыма на себя — даром по времени, низ клубов от неё темнее.

Пример (из скрипта в art/blender):
    import vsmoke
    vsmoke.set_wind(3.0, 0.0)                               # 3 м/с с запада на восток
    objs = vsmoke.plume("smoke_izba", (0.66, -0.80, 4.97), seed=1)
    vsmoke.eevee_volumes(bpy.context.scene, dist=28.0)     # сетка объёма EEVEE под камеру игры с 28 м
    objs[0]["length_m"], objs[0]["height_m"]               # числа струи — в пустышке
    win = vsmoke.window_smoke("smoke_okno", (1.26, -2.90, 1.50), (0.0, -1.0), ceiling=roof_under,
                              overhang=0.62, span=(-4.66, 2.15), seed=1)  # roof_under(x, y) -> z низа кровли
    vsmoke.remove(objs + win)                               # убрать струи
Проба: art/blender/smoke_probe.py.
"""
import math
import random

import bpy
from mathutils import Vector

import vgeo as g

WIND_KEY = "wind_ms"

# ---------------------------------------------------------------- ось струи (прикидка, правит проба)
W0 = 1.5            # м/с: скорость всплытия у выхода при rise = 1
TAU_W = 0.8         # с: всплытие слабеет как (1 + t/TAU_W)^(-1/3)
U1 = 1.0            # м/с: ветер u ослабляет всплытие в (1 + u/U1)^(1/3) раз
LF = 12.0           # м: пройдя столько по ветру, дым перестаёт всплывать
TAU_H = 0.45        # с: за столько дым набирает скорость ветра
SIG0 = 0.12         # м: толщина струи у выхода (сигма)
GROW = (0.10, 0.07, 0.04)   # рост сигмы: на метр всплытия, на метр пути по ветру, за секунду
D0 = 14.0           # 1/м: плотность на оси у выхода (физика струи; вид берёт TAU0)

# ---------------------------------------------------------------- клубы (вид)
R_P = (0.25, 0.75)  # м: радиус клуба у устья и в конце жизни (поперечник 0,5–1,5 м), r² растёт с временем
TAU0 = 3.0          # оптическая толщина клуба через середину у устья (внахлёст — почти непрозрачно)
MELT = (0.1, 0.85)  # клубы тают от этой доли жизни до этой
MELT_POW = 2.0      # как круто тают
SUN_VOL = 5.0       # солнце на дыме ×SUN_VOL: в EEVEE рассеяние однократное, а настоящий дым светлеет от
                    # многократного — без этого плотный дым выходит серо-синим (светит одно небо)
SP = (0.5, 1.2)     # шаг клубов вдоль оси: SP[0]·r у устья, ×(1 + SP[1]·возраст²) к хвосту
SPREAD = (0.45, 1.1)        # разброс середин клубов поперёк оси: доля сигмы струи, но не больше, м
PUFF_MAX = 3        # клубов поперёк оси, не больше
BOXR = 1.9          # полуширина коробки в радиусах клуба: мягкий край старого клуба в неё влезает
# кочаны (масштаб и сила), мелочь по краю, мягкость края у устья и её рост к концу жизни
LOBE = dict(big=1.0, a_big=0.28, fine=3.5, a_fine=0.06, edge=0.3, edge_age=0.25)
BOTTOM = (0.62, 0.65, 0.70)  # низ клуба: доля цвета верха (с холодком неба)
TEAR = (0.35, 0.8)  # хвост: рвётся с этой доли жизни, к этой — рвётся сильнее всего
TEAR_GAP = 0.7      # сколько хвоста уходит в разрывы от порывов
GUST_M = 3.0        # м: длина порыва вдоль пути
DMAX = 16.0         # плотность клуба лежит в цвете объекта, делённая на это
VIS_TAU = 0.05      # струя видна, пока клуб гасит через середину не меньше 5 % света

WARM = "#D6C8B6"    # у истока: гуще и теплее (смола и сажа дров)
COOL = "#E4EBF2"    # дальше: светлый серо-голубой
# Свет (vlook) меняет дым: сырым утром и в мороз дым гуще и держится дольше.
LOOKS = {
    "day": dict(dens=1.0, life=1.0, cool=COOL),
    "morning": dict(dens=1.25, life=1.15, cool=COOL),
    "evening": dict(dens=1.1, life=1.1, cool=COOL),
    "winter": dict(dens=1.4, life=1.25, cool="#EEF2F6"),
}


# ---------------------------------------------------------------- ветер сцены
def set_wind(vx, vy, sc=None):
    """Ветер сцены, м/с, оси Blender (x — восток, y — север). Один на сцену: дым, деревья, трава, рябь."""
    sc = sc or bpy.context.scene
    sc[WIND_KEY] = (float(vx), float(vy))
    return float(vx), float(vy)


def get_wind(sc=None):
    sc = sc or bpy.context.scene
    w = sc.get(WIND_KEY)
    return (float(w[0]), float(w[1])) if w is not None else (0.0, 0.0)


# ---------------------------------------------------------------- ось струи
def life_time(height, rise=1.0, w0=W0):
    """Время жизни дыма, с: за него в полный штиль столб всплывает на height м
    (всплытие без ветра w0·rise·(1 + t/TAU_W)^(-1/3), интеграл обращён прямо)."""
    a = 1.5 * w0 * max(rise, 0.05) * TAU_W
    return TAU_W * ((1.0 + height / a) ** 1.5 - 1.0)


def plume_path(origin, wind, rise=1.0, height=6.0, seed=1, look="day", life=None, dt=0.02,
               sig0=SIG0, d0=D0, w0=W0, v0=(0.0, 0.0, 0.0), sway=1.0, guard=None):
    """Ось струи шагами dt. Точка — dict(t, p, sig, d, age, s): время, место, толщина (сигма), плотность на оси,
    доля жизни, путь вдоль оси. v0 — начальный толчок (из окошка), гаснет за 0,4 с; sway — сила вихрей;
    guard(p, v, dt) -> новое место — ограничения (стена, свес кровли). Возвращает (точки, время жизни)."""
    L = LOOKS[look]
    T = (life if life is not None else life_time(height, rise, w0)) * L["life"]
    wv = Vector((float(wind[0]), float(wind[1]), 0.0))
    u = wv.length
    rng = random.Random(7919 * int(seed) + 101)
    sig_v = (0.15 + 0.08 * u) * sway              # м/с: вихри
    tm = 1.0                                      # с: память вихрей
    fw = (1.0 + u / U1) ** (-1.0 / 3.0)
    p = Vector(origin)
    m = Vector((0.0, 0.0, 0.0))
    v0 = Vector(v0)
    zb = s = 0.0
    pts = []
    for i in range(int(math.ceil(T / dt)) + 1):
        t = i * dt
        sg = sig0 + GROW[0] * zb + GROW[1] * u * t + GROW[2] * t
        fade = max(0.0, 1.0 - (t / T) ** 2) ** 2
        d = d0 * L["dens"] * (sig0 / sg) ** 1.4 * (1.0 + u / 2.5) ** -0.6 * fade
        pts.append(dict(t=t, p=p.copy(), sig=sg, d=d, age=min(1.0, t / T), s=s))
        w = w0 * rise * (1.0 + t / TAU_W) ** (-1.0 / 3.0) * fw * math.exp(-t * u / LF)
        k = sig_v * math.sqrt(2.0 * dt / tm)
        m = m * (1.0 - dt / tm) + Vector((rng.gauss(0.0, k), rng.gauss(0.0, k), 0.5 * rng.gauss(0.0, k)))
        v = wv * (1.0 - math.exp(-t / TAU_H)) + Vector((0.0, 0.0, w)) + m + v0 * math.exp(-t / 0.4)
        q = guard(p, v, dt) if guard else p + v * dt
        s += (q - p).length
        p = q
        zb += w * dt
    return pts, T


def _smooth(a, b, x):
    t = min(1.0, max(0.0, (x - a) / (b - a)))
    return t * t * (3.0 - 2.0 * t)


def puff_radius(age, rp=R_P):
    """Радиус клуба, м: r² растёт с временем (как у пятна, что расплывается), от rp[0] у устья до rp[1]."""
    return math.sqrt(rp[0] ** 2 + (rp[1] ** 2 - rp[0] ** 2) * age)


def puff_tau(age, u, look="day", tau0=TAU0):
    """Оптическая толщина клуба через середину: у устья tau0, в ветер жиже, с MELT[0] доли жизни тает."""
    return tau0 * LOOKS[look]["dens"] * (1.0 + u / 3.0) ** -0.5 * (1.0 - _smooth(MELT[0], MELT[1], age)) ** MELT_POW


def _spread(sig, k=SPREAD[0]):
    return min(k * sig, SPREAD[1])


def path_stats(pts, origin, wind, look="day", tau0=TAU0, rp=R_P, spk=SPREAD[0]):
    """Числа видимой части струи (клуб гасит через середину не меньше VIS_TAU света): высота оси и верхнего
    края клубов над origin, длина по ветру, путь вдоль оси, сколько секунд дым виден, ширина в конце, наклон
    первых 2 м от вертикали."""
    o = Vector(origin)
    wv = Vector((float(wind[0]), float(wind[1]), 0.0))
    u = wv.length
    dw = wv.normalized() if u > 1e-6 else Vector((1.0, 0.0, 0.0))
    vis = []
    for q in pts:
        if puff_tau(q["age"], u, look, tau0) < VIS_TAU:
            break
        vis.append(q)
    if not vis:
        return dict(height_m=0.0, top_m=0.0, length_m=0.0, path_m=0.0, visible_s=0.0, width_end_m=0.0, lean_deg=0.0)
    last = vis[-1]
    q2 = next((q for q in vis if q["s"] >= 2.0), last)
    dv = q2["p"] - o
    lean = math.degrees(math.atan2(Vector((dv.x, dv.y, 0.0)).length, max(dv.z, 1e-6)))
    return dict(height_m=round(max(q["p"].z for q in vis) - o.z, 2),
                top_m=round(max(q["p"].z + _spread(q["sig"], spk) + puff_radius(q["age"], rp) for q in vis) - o.z, 2),
                length_m=round(max((q["p"] - o).dot(dw) for q in vis), 2),
                path_m=round(last["s"], 2), visible_s=round(last["t"], 2),
                width_end_m=round(2.0 * (_spread(last["sig"], spk) + puff_radius(last["age"], rp)), 2),
                lean_deg=round(lean, 1))


# ---------------------------------------------------------------- вид: EEVEE, материал, клубы
def eevee_volumes(sc, dist, tile="2", steps=96, shadows=True):
    """Объём EEVEE под камеру игры с расстояния dist: сетка 2 пикселя, 96 слоёв в глубину на отрезке вокруг
    цели (а не на всю дальность камеры), тень дыма на сам дым; солнце светит на объём ×SUN_VOL (на поверхности
    не влияет)."""
    for ob in sc.objects:
        if ob.type == "LIGHT" and ob.data.type == "SUN":
            ob.data.volume_factor = SUN_VOL
    ee = sc.eevee
    ee.volumetric_tile_size = tile
    ee.volumetric_samples = steps
    ee.volumetric_sample_distribution = 0.5
    ee.use_volume_custom_range = True
    ee.volumetric_start = max(0.3, 0.3 * dist)
    ee.volumetric_end = 1.2 * dist + 45.0
    ee.use_volumetric_shadows = shadows
    ee.volumetric_shadow_samples = 12
    return dict(tile_px=int(tile), steps=steps, start_m=round(ee.volumetric_start, 2),
                end_m=round(ee.volumetric_end, 2), self_shadow=shadows, sun_on_volume=SUN_VOL)


def smoke_material(name, look="day"):
    """Объём клуба в осях его коробки: плотный шар с мягким краем, край мнут кочаны шума и слабая мелочь,
    в хвосте — дыры; цвет темнеет книзу. Свойства клуба — в цвете объекта: R — плотность / DMAX, G — доля
    жизни, B — сдвиг шума, A — рваньё хвоста."""
    L = LOOKS[look]
    m = bpy.data.materials.new(name)
    try:
        m.use_nodes = True
    except Exception:
        pass
    nt = m.node_tree
    nt.nodes.clear()
    nn, ln = nt.nodes.new, nt.links.new

    def op(kind, a, b=None, c=None, clamp=False):
        node = nn("ShaderNodeMath")
        node.operation = kind
        node.use_clamp = clamp
        for i, x in enumerate((a, b, c)):
            if x is None:
                continue
            if isinstance(x, (int, float)):
                node.inputs[i].default_value = float(x)
            else:
                ln(x, node.inputs[i])
        return node.outputs[0]

    def vec(kind, a, b=None, scale=None):
        node = nn("ShaderNodeVectorMath")
        node.operation = kind
        for i, x in enumerate((a, b)):
            if x is None:
                continue
            if isinstance(x, tuple):
                node.inputs[i].default_value = x
            else:
                ln(x, node.inputs[i])
        if scale is not None:
            if isinstance(scale, (int, float)):
                node.inputs["Scale"].default_value = float(scale)
            else:
                ln(scale, node.inputs["Scale"])
        return node

    def ramp(x, a, b, lo=0.0, hi=1.0):
        node = nn("ShaderNodeMapRange")
        node.interpolation_type = "SMOOTHSTEP"
        ln(x, node.inputs["Value"])
        node.inputs["From Min"].default_value = a
        node.inputs["From Max"].default_value = b
        node.inputs["To Min"].default_value = lo
        node.inputs["To Max"].default_value = hi
        return node.outputs["Result"]

    def noise(v, scale, detail):
        tex = nn("ShaderNodeTexNoise")
        tex.noise_dimensions = "3D"
        try:
            tex.noise_type = "FBM"
            tex.normalize = True
        except Exception:
            pass
        ln(v, tex.inputs["Vector"])
        tex.inputs["Scale"].default_value = scale
        tex.inputs["Detail"].default_value = detail
        tex.inputs["Roughness"].default_value = 0.5
        tex.inputs["Distortion"].default_value = 0.0
        return tex.outputs["Fac"]

    out = nn("ShaderNodeOutputMaterial")
    vol = nn("ShaderNodeVolumePrincipled")
    tc = nn("ShaderNodeTexCoord")
    oi = nn("ShaderNodeObjectInfo")
    sep = nn("ShaderNodeSeparateColor")
    ln(oi.outputs["Color"], sep.inputs[0])
    dn, age, seed = sep.outputs[0], sep.outputs[1], sep.outputs[2]
    tear = oi.outputs["Alpha"]
    p = vec("SCALE", tc.outputs["Object"], scale=BOXR).outputs["Vector"]          # в радиусах клуба
    rho = vec("LENGTH", p).outputs["Value"]
    q = vec("ADD", p, vec("SCALE", (71.3, 37.9, 53.1), scale=seed).outputs["Vector"]).outputs["Vector"]
    nb = noise(q, LOBE["big"], 2.0)               # кочаны
    nf = noise(q, LOBE["fine"], 1.0)              # мелочь по краю
    a, b = LOBE["a_big"], LOBE["a_fine"]
    rho2 = op("ADD", op("ADD", rho, op("MULTIPLY_ADD", nb, -2.0 * a, a)), op("MULTIPLY_ADD", nf, -2.0 * b, b))
    w = op("MULTIPLY_ADD", age, LOBE["edge_age"], LOBE["edge"])         # старый клуб — мягче
    edge = nn("ShaderNodeMapRange")                                     # 1 внутри, мягко к 0 на краю
    edge.interpolation_type = "SMOOTHSTEP"
    ln(rho2, edge.inputs["Value"])
    ln(op("SUBTRACT", 1.0, w), edge.inputs["From Min"])
    ln(op("ADD", 1.0, w), edge.inputs["From Max"])
    edge.inputs["To Min"].default_value = 1.0
    edge.inputs["To Max"].default_value = 0.0
    shape = edge.outputs["Result"]
    hole = op("MULTIPLY", ramp(nb, 0.36, 0.56, 1.0, 0.0), tear)        # дыры — только в хвосте
    dens = op("MULTIPLY", op("MULTIPLY", shape, op("SUBTRACT", 1.0, hole)), op("MULTIPLY", dn, DMAX))
    # цвет: у устья теплее, к середине жизни — серо-голубой; низ клуба темнее верха
    mix = nn("ShaderNodeMix")
    mix.data_type = "RGBA"
    ln(ramp(age, 0.0, 0.45), mix.inputs[0])
    ca, cb = [s for s in mix.inputs if s.type == "RGBA"][:2]
    ca.default_value = g.lin(g.hexs(WARM)) + (1.0,)
    cb.default_value = g.lin(g.hexs(L["cool"])) + (1.0,)
    top = [s for s in mix.outputs if s.type == "RGBA"][0]
    low = vec("MULTIPLY", top, BOTTOM).outputs["Vector"]
    zs = nn("ShaderNodeSeparateXYZ")
    ln(p, zs.inputs[0])
    mz = nn("ShaderNodeMix")
    mz.data_type = "RGBA"
    ln(ramp(zs.outputs["Z"], -0.9, 0.7), mz.inputs[0])
    za, zb = [s for s in mz.inputs if s.type == "RGBA"][:2]
    ln(low, za)
    ln(top, zb)
    ln([s for s in mz.outputs if s.type == "RGBA"][0], vol.inputs["Color"])
    ln(dens, vol.inputs["Density"])
    vol.inputs["Anisotropy"].default_value = 0.0      # солнце обычно за спиной камеры: назад рассеивать не хуже
    vol.inputs["Absorption Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    ln(vol.outputs["Volume"], out.inputs["Volume"])
    return m


def _box(name, mat):
    """Коробка [-1, 1]³ с гранями наружу (объём EEVEE берёт «внутри» по граням)."""
    me = bpy.data.meshes.new(name)
    v = [(x, y, z) for x in (-1.0, 1.0) for y in (-1.0, 1.0) for z in (-1.0, 1.0)]
    f = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    me.from_pydata(v, [], f)
    me.update()
    me.materials.append(mat)
    return me


def _puffs(pts, seed, wind, look, tau0, rp, spk):
    """Клубы вдоль оси: шаг SP·r внахлёст; где струя толстая — до PUFF_MAX клубов поперёк вразброс; хвост
    рвут порывы (гладкий шум вдоль пути) и редкие пропуски. Случайность — только от seed."""
    rng = random.Random(104729 * int(seed) + 7)
    u = math.hypot(wind[0], wind[1])
    S = pts[-1]["s"]
    gust = [rng.random() for _ in range(int(S / GUST_M) + 3)]

    def gust_at(s):
        x = s / GUST_M
        i = int(x)
        f = x - i
        f = f * f * (3.0 - 2.0 * f)
        return gust[i] * (1.0 - f) + gust[i + 1] * f

    out, j, s = [], 0, 0.0
    while True:
        while j + 1 < len(pts) and pts[j + 1]["s"] <= s:
            j += 1
        if j + 1 >= len(pts):
            break
        q = pts[j]
        age = q["age"]
        tau = puff_tau(age, u, look, tau0)
        if tau < 0.02:
            break
        r = puff_radius(age, rp)
        tear = _smooth(TEAR[0], TEAR[1], age)
        sp = _spread(q["sig"], spk)
        tg = pts[min(j + 3, len(pts) - 1)]["p"] - pts[max(j - 3, 0)]["p"]
        tg = tg.normalized() if tg.length > 1e-6 else Vector((0.0, 0.0, 1.0))
        n1 = tg.cross(Vector((0.0, 0.0, 1.0)) if abs(tg.z) < 0.9 else Vector((1.0, 0.0, 0.0))).normalized()
        n2 = tg.cross(n1)
        ds = SP[0] * r * (1.0 + SP[1] * age * age)
        n = min(PUFF_MAX, 1 + int((sp / r) ** 2 * 1.2 + rng.random()))
        for _ in range(n):
            k_r, g1, g2, a_ = rng.uniform(0.8, 1.15), rng.gauss(0.0, sp), rng.gauss(0.0, sp), rng.uniform(-0.25, 0.25)
            k_d, off, drop = rng.uniform(0.85, 1.1), rng.random(), rng.random()
            if gust_at(s) < TEAR_GAP * tear or drop < 0.3 * tear:
                continue                                   # порыв вырвал кусок хвоста
            rr = r * k_r
            out.append(dict(p=q["p"] + n1 * g1 + n2 * g2 + tg * (a_ * ds), r=rr, d=tau / (2.0 * rr) * k_d, age=age,
                            off=off, tear=tear))
        s += ds
    return out


def _build(name, pts, seed, look, wind, info, tau0=TAU0, rp=R_P, spk=SPREAD[0]):
    """Клубы в своей коллекции; первая — пустышка name с числами струи."""
    sc = bpy.context.scene
    col = bpy.data.collections.new(name)
    sc.collection.children.link(col)
    me = _box("box_" + name, smoke_material("mat_" + name, look))
    root = bpy.data.objects.new(name, None)
    col.objects.link(root)
    root.location = pts[0]["p"]
    objs = [root]
    u = math.hypot(wind[0], wind[1])
    yaw = math.atan2(wind[1], wind[0]) if u > 1e-6 else 0.0
    sx = 1.0 + 0.3 * min(1.0, u / 4.0)            # в ветер клуб чуть вытянут по ветру
    for i, c in enumerate(_puffs(pts, seed, wind, look, tau0, rp, spk)):
        ob = bpy.data.objects.new("%s_%04d" % (name, i), me)
        col.objects.link(ob)
        b = BOXR * c["r"]
        ob.location = c["p"]
        ob.rotation_euler = (0.0, 0.0, yaw)
        ob.scale = (b * sx, b, b)
        ob.color = (min(1.0, c["d"] / DMAX), c["age"], c["off"], c["tear"])
        objs.append(ob)
    info = dict(info, puffs=len(objs) - 1)
    for k, v in info.items():
        root[k] = v
    return objs


# ---------------------------------------------------------------- струи
def plume(name, origin, wind=None, rise=1.0, height=6.0, seed=1, look="day"):
    """Дым из дымника: струя от точки origin (середина верха дымника) по ветру.
    wind — (vx, vy) м/с, оси Blender; None — ветер сцены (get_wind).
    rise — сила всплытия (тепло дыма): 1 — обычная топка, 0,5 — тлеет, 1,5 — жарко топят;
    height — на сколько метров всплывает видимый столб в полный штиль (задаёт время жизни дыма);
    seed — зерно: то же зерно — тот же дым; look — свет vlook («day», «morning», «evening», «winter»).
    Возвращает объекты: первый — пустышка name с числами струи (path_stats, время жизни), дальше — клубы."""
    wind = get_wind() if wind is None else (float(wind[0]), float(wind[1]))
    pts, T = plume_path(origin, wind, rise, height, seed, look)
    info = path_stats(pts, origin, wind, look)
    info.update(life_s=round(T, 2), wind_ms=list(wind), rise=float(rise), height_calm_m=float(height),
                seed=int(seed), look=look)
    return _build(name, pts, seed, look, wind, info)


WINDOW_LOOK = dict(tau0=0.6, rp=(0.15, 0.45), spk=0.25)   # струйка из окошка: жиже, клубы мельче, кучнее


def window_smoke(name, origin, normal, wind=None, ceiling=None, overhang=0.6, span=None, rise=1.0, life=2.6,
                 seed=1, look="day"):
    """Слабая струйка из волокового окошка: выходит из стены, жмётся к стене и под свес кровли, из-под свеса
    уходит по ветру. origin — середина окошка на наружной плоскости стены; normal — (x, y) наружу от стены;
    ceiling(x, y) -> высота низа кровли над точкой или None; overhang — вынос кровли от стены, м;
    span — (от, до), м: где кончается стена вдоль неё от окошка (за углом к стене не жмёт);
    rise — сила всплытия; life — сколько секунд струйку видно. Возвращает объекты, как plume."""
    wind = get_wind() if wind is None else (float(wind[0]), float(wind[1]))
    n = Vector((normal[0], normal[1], 0.0)).normalized()
    tw = Vector((-n.y, n.x, 0.0))
    o = Vector(origin)

    def near(p):
        a = (p - o).dot(tw)
        d = (p - o).dot(n)
        return d < overhang + 0.05 and (span is None or span[0] - 0.1 <= a <= span[1] + 0.1), d, a

    def guard(p, v, dt):
        inside, d, a = near(p)
        if inside:                                   # у стены ветер слабее, к стене дым не идёт
            vh = Vector((v.x, v.y, 0.0))
            v = tw * (vh.dot(tw) * 0.55) + n * (max(vh.dot(n), 0.0) * 0.6) + Vector((0.0, 0.0, v.z))
            zc = ceiling(p.x, p.y) if ceiling else None
            if zc is not None and p.z > zc - 0.3:    # под свесом вверх некуда: ползёт наружу
                v = Vector((v.x, v.y, min(v.z, 0.0))) + n * 0.5
        q = p + v * dt
        inside, d, a = near(q)
        if inside:
            if d < 0.12 and (span is None or span[0] <= a <= span[1]):
                q = q + n * (0.12 - d)
            zc = ceiling(q.x, q.y) if ceiling else None
            if zc is not None and q.z > zc - 0.15:
                q.z = zc - 0.15
        return q

    start = o + n * 0.06
    pts, T = plume_path(start, wind, rise, seed=int(seed) + 31, look=look, life=life, sig0=0.08, d0=18.0, w0=0.6,
                        v0=tuple(n * 0.35), sway=0.5, guard=guard)
    info = path_stats(pts, start, wind, look, **WINDOW_LOOK)
    info.update(life_s=round(T, 2), wind_ms=list(wind), rise=float(rise), seed=int(seed), look=look)
    return _build(name, pts, int(seed) + 31, look, wind, info, **WINDOW_LOOK)


def remove(objs):
    """Убрать струю: объекты, их коллекции, сетку и материал."""
    cols, mes, mats = set(), set(), set()
    for o in objs:
        cols.update(c for c in o.users_collection if c.name in bpy.data.collections)
        if o.type == "MESH":
            mes.add(o.data)
            mats.update(m for m in o.data.materials if m is not None)
        bpy.data.objects.remove(o, do_unlink=True)
    for me in mes:
        if me.users == 0:
            bpy.data.meshes.remove(me)
    for m in mats:
        if m.users == 0:
            bpy.data.materials.remove(m)
    for c in cols:
        if not c.objects:
            bpy.data.collections.remove(c)
