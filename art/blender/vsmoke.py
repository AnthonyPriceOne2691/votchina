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
import vroof

WIND_KEY = "wind_ms"

# ---------------------------------------------------------------- ось струи (прикидка, правит проба)
W0 = 1.5            # м/с: скорость всплытия у выхода при rise = 1
TAU_W = 0.8         # с: всплытие слабеет как (1 + t/TAU_W)^(-1/3)
U1 = 0.6            # м/с: ветер u (у проёма) ослабляет всплытие в (1 + u/U1)^(1/3) раз; честно для одного окна 0,3,
                    # 1 — запас на читаемость (разведка 30.11); 0,6 — середина: в сильный ветер дым стелется
LF = 12.0           # м: пройдя столько по ветру, дым перестаёт всплывать
TAU_H = 0.45        # с: за столько дым набирает скорость ветра
SIG0 = 0.12         # м: толщина струи у выхода (сигма)
GROW = (0.10, 0.07, 0.04)   # рост сигмы: на метр всплытия, на метр пути по ветру, за секунду
D0 = 14.0           # 1/м: плотность на оси у выхода (физика струи; вид берёт TAU0)
# Ветер у дыма (30.11; слово владельца «дым сильно в сторону уходит»; разведка docs/research/2026-11-30-дым-курной-избы.md).
# Ветер сцены (set_wind, окно игры: Wind.Speed) — как у метеостанции: 10 м в открытом поле. У окна избы в деревне среди
# леса он вчетверо слабее: u(z) = Speed · SHELTER · (max(z, 1)/10)^α, α = 0,35 днём и 0,6 утром, вечером и зимой
# (тихий, устойчивый воздух). У окна (2 м) это 0,26 Speed днём и 0,17 утром, на 6 м — 0,38 и 0,33: у стены дым идёт
# почти столбом, выше крыш гнётся. Как видит глаз: столб — до 0,5 м/с у окна (наклон до 20°), гнётся — 0,5–1,5,
# стелется — от 2–3 м/с.
# За домом при ветре у окна от DOWN_U дым подветренных проёмов тянет вниз (вихрь за домом): DOWN_K·u, на DOWN_REACH
# высот дома по ветру. Наветренный проём при ветре у окна от WINDWARD_U не дымит: напор ветра перебивает тягу.
# Утром, вечером и зимой — «крышка» инверсии: выше LID_CALM/(1 + 1,5 u) м над проёмом дым не всплывает и расплывается
# пеленой (сигма вбок растёт ×LID_SPREAD). В ветер столб живёт короче (U_LIFE) — дым быстрее разбавляется.
# PROFILE = False — как было до 30.11 (ветер на любой высоте сразу полный).
PROFILE = True
SHELTER = 0.45      # доля полевого ветра в деревне среди леса на 10 м
ALPHA = {"day": 0.35, "morning": 0.6, "evening": 0.6, "winter": 0.6}
DOWN_U, DOWN_K, DOWN_REACH = 2.0, 0.2, 2.5
WINDWARD_U = 1.7    # м/с у окна
LID_CALM, LID_SPREAD = 12.0, 2.5   # 06.12: 18 → 12 — до 16 м ось всплывала 19–29 с при жизни 12–14 с
U_LIFE = 2.0        # м/с у окна: на таком ветре столб живёт вдвое короче
# Пелена (06.12; клиент: «до крышки не доходит» — при крышке 15 м видимый верх был 8–9 м). В инверсию комок доходит до
# крышки к LID_AGE своей жизни, пока ещё густой; под крышкой стареет в LID_SLOW раз медленнее и держится пеленой:
# k растёт плавно 1 → LID_SPREAD, LID_K_RATE в секунду (как у клиента: скачок давал прыжок комков вбок), с k растёт
# и предел разброса SPREAD[1]·k; клубы пелены — по горизонтали, по вертикали — LID_FLAT от разброса вбок, крупнее
# (×(1 + LID_GROW) у пелены целиком) и реже; ставятся и по времени, раз в LID_DT с: где дым стоит, там он копится.
# Жизнь — не дольше LID_TMAX прежней.
LID_AGE, LID_SLOW, LID_K_RATE = 0.45, 3.0, 0.6
LID_FLAT, LID_GROW, LID_DT, LID_TMAX = 0.35, 0.6, 1.0, 2.0
LID_U = (0.2, 0.8)  # м/с у проёма: пелена в полную силу до первого, со второго дым под крышкой не задерживается —
                    # ветер мешает воздух: живёт и стареет, как без крышки (сама крышка остаётся). Без этого утром у
                    # двери при 3 и 8 м/с полевого ветра шлейф тянулся на 23 и 30 м (пелена 12 и 6 с); с ним — 11 и
                    # 7 м: в лёгкий ветер дым тянется под крышкой лентой, в сильный мешается и короче
LID_LOOKS = ("morning", "evening", "winter")   # свет с крышкой инверсии; проба судит по нему же
OPEN_EDGE = 0.25    # м: середины комков — по ширине проёма до ±(ширина/2 − OPEN_EDGE): край комка доходит до косяка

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


def _rise_time(dz, w0r, fw, u, tmax, dt=0.02):
    """Когда ось всплывёт на dz м (всплытие как в plume_path, без вихрей); не успела к tmax — None."""
    z = t = 0.0
    while t < tmax:
        z += w0r * (1.0 + t / TAU_W) ** (-1.0 / 3.0) * fw * math.exp(-t * u / LF) * dt
        t += dt
        if z >= dz:
            return t
    return None


def wind_at(z, look="day"):
    """Доля ветра сцены (полевого, 10 м) у дыма на высоте z над землёй в деревне среди леса."""
    if not PROFILE:
        return 1.0
    return SHELTER * (max(z, 1.0) / 10.0) ** ALPHA.get(look, ALPHA["day"])


def plume_path(origin, wind, rise=1.0, height=6.0, seed=1, look="day", life=None, dt=0.02,
               sig0=SIG0, d0=D0, w0=W0, v0=(0.0, 0.0, 0.0), sway=1.0, guard=None, lee_top=None):
    """Ось струи шагами dt. Точка — dict(t, p, sig, d, age, s): время, место, толщина (сигма), плотность на оси,
    доля жизни, путь вдоль оси. v0 — начальный толчок (из окошка), гаснет за 0,4 с; sway — сила вихрей;
    guard(p, v, dt, age) -> новое место — ограничения (стена, свес кровли); age — доля жизни (радиус клуба);
    lee_top — высота конька, если проём на подветренной стене: там за домом на ветру дым тянет вниз (DOWN_*).
    Ветер у дыма — wind_at(z) от полевого ветра сцены; в ветер столб живёт короче (U_LIFE); утром, вечером и зимой —
    крышка инверсии (LID_*). Возвращает (точки, время жизни)."""
    L = LOOKS[look]
    wv = Vector((float(wind[0]), float(wind[1]), 0.0))
    if PROFILE:
        w0 = w0 * (1.15 if look == "winter" else 1.0)           # в мороз дым теплее воздуха сильнее — всплывает живее
        u0 = wv.length * wind_at(Vector(origin).z, look)        # ветер у проёма
    else:
        u0 = wv.length
    T = (life if life is not None else life_time(height, rise, w0)) * L["life"]
    if PROFILE and life is None:
        T = T / (1.0 + u0 / U_LIFE)
    lid = LID_CALM / (1.0 + 1.5 * u0) if (PROFILE and look in LID_LOOKS) else None
    o2 = Vector((float(origin[0]), float(origin[1]), 0.0))
    u = u0
    rng = random.Random(7919 * int(seed) + 101)
    sig_v = (0.15 + 0.08 * u) * sway              # м/с: вихри
    tm = 1.0                                      # с: память вихрей
    fw = (1.0 + u / U1) ** (-1.0 / 3.0)
    slow = 1.0                                    # во сколько раз медленнее стареет под крышкой
    if lid is not None:                           # пелена: до крышки — к LID_AGE жизни, пока комок густой
        vk = 1.0 - _smooth(LID_U[0], LID_U[1], u0)                # сила пелены: в ветер слабее
        t_lid = _rise_time(lid, w0 * rise, fw, u, T * LID_TMAX)
        if t_lid is not None:
            T = T + (min(max(T, t_lid / LID_AGE), T * LID_TMAX) - T) * vk
        slow = 1.0 + (LID_SLOW - 1.0) * vk
    p = Vector(origin)
    m = Vector((0.0, 0.0, 0.0))
    v0 = Vector(v0)
    zb = s = 0.0
    pts = []
    spread_k = 1.0
    t_l = None                                    # когда ось дошла до крышки
    n_max = int(math.ceil(T / dt)) + 1 if lid is None else int(math.ceil(T * slow / dt)) + 2
    for i in range(n_max):
        t = i * dt
        if lid is not None and t_l is None and zb >= lid:
            t_l = t
        age = t / T if t_l is None else t_l / T + (t - t_l) / (T * slow)   # под крышкой стареет медленнее
        sg = sig0 + (GROW[0] * zb + GROW[1] * u * t + GROW[2] * t) * spread_k
        fade = max(0.0, 1.0 - age ** 2) ** 2
        d = d0 * L["dens"] * (sig0 / sg) ** 1.4 * (1.0 + u / 2.5) ** -0.6 * fade
        pts.append(dict(t=t, p=p.copy(), sig=sg, d=d, age=min(1.0, age), s=s, k=spread_k, lid=t_l is not None))
        if lid is not None and age >= 1.0:
            break
        w = w0 * rise * (1.0 + t / TAU_W) ** (-1.0 / 3.0) * fw * math.exp(-t * u / LF)
        if t_l is not None:                                     # под крышкой инверсии: не всплывает, расплывается
            w = 0.0
            spread_k = min(LID_SPREAD, spread_k + LID_K_RATE * dt)
        k = sig_v * math.sqrt(2.0 * dt / tm)
        m = m * (1.0 - dt / tm) + Vector((rng.gauss(0.0, k), rng.gauss(0.0, k), 0.5 * rng.gauss(0.0, k)))
        k_w = wind_at(p.z, look) if PROFILE else 1.0
        v = wv * (k_w * (1.0 - math.exp(-t / TAU_H))) + Vector((0.0, 0.0, w)) + m + v0 * math.exp(-t / 0.4)
        if PROFILE and lee_top is not None:                     # за домом на ветру дым тянет вниз, во двор
            u_here = wv.length * k_w
            reach = DOWN_REACH * lee_top
            if u_here >= DOWN_U and p.z < lee_top and (Vector((p.x, p.y, 0.0)) - o2).length < reach:
                v.z -= DOWN_K * u_here
        q = guard(p, v, dt, min(1.0, t / T)) if guard else p + v * dt
        s += (q - p).length
        p = q
        zb += w * dt
    pts[0]["lid_m"] = 0.0 if lid is None else lid
    return pts, (T if t_l is None else pts[-1]["t"])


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


def _spread_q(q, k=SPREAD[0]):
    """Разброс клубов вбок у точки оси q: под крышкой предел растёт вместе с k (пелена)."""
    return min(k * q["sig"], SPREAD[1] * q.get("k", 1.0))


def _veil(q):
    """Насколько точка оси — пелена: 0 у струи, 1 — k дорос до LID_SPREAD."""
    return (q.get("k", 1.0) - 1.0) / (LID_SPREAD - 1.0)


def _flat(q):
    """Доля разброса по вертикали: 1 у струи, LID_FLAT у пелены."""
    return 1.0 - _veil(q) * (1.0 - LID_FLAT)


def _radius_q(q, rp=R_P):
    """Радиус клуба у точки оси q: у пелены крупнее (×(1 + LID_GROW))."""
    return puff_radius(q["age"], rp) * (1.0 + LID_GROW * _veil(q))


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
    lid = round(pts[0].get("lid_m", 0.0), 2)
    if not vis:
        return dict(height_m=0.0, top_m=0.0, length_m=0.0, path_m=0.0, visible_s=0.0, width_end_m=0.0, lean_deg=0.0,
                    lid_m=lid, veil_s=0.0, veil_width_m=0.0)
    last = vis[-1]
    under = [q for q in vis if q.get("lid")]                    # пелена: видимая часть под крышкой
    q2 = next((q for q in vis if q["s"] >= 2.0), last)
    dv = q2["p"] - o
    lean = math.degrees(math.atan2(Vector((dv.x, dv.y, 0.0)).length, max(dv.z, 1e-6)))
    return dict(height_m=round(max(q["p"].z for q in vis) - o.z, 2),
                top_m=round(max(q["p"].z + _spread_q(q, spk) * _flat(q) + _radius_q(q, rp) for q in vis) - o.z, 2),
                length_m=round(max((q["p"] - o).dot(dw) for q in vis), 2),
                path_m=round(last["s"], 2), visible_s=round(last["t"], 2),
                width_end_m=round(2.0 * (_spread_q(last, spk) + _radius_q(last, rp)), 2),
                lean_deg=round(lean, 1), lid_m=lid,
                veil_s=round(under[-1]["t"] - under[0]["t"], 2) if under else 0.0,
                veil_width_m=round(2.0 * max(_spread_q(q, spk) + _radius_q(q, rp) for q in under), 2)
                if under else 0.0)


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


def _puffs(pts, seed, wind, look, tau0, rp, spk, body=None, hint=None, width=None):
    """Клубы вдоль оси: шаг SP·r внахлёст; где струя толстая — до PUFF_MAX клубов поперёк вразброс; хвост
    рвут порывы (гладкий шум вдоль пути) и редкие пропуски. Случайность — только от seed. body — тело постройки
    (vroof.Body): клуб, что после разброса вошёл в кровлю или в сруб, выталкивается наружу (hint — куда из сруба).
    width — ширина проёма, м: середины клубов сдвинуты вдоль стены до ±(width/2 − OPEN_EDGE) (сдвиг с рождения).
    Под крышкой (пелена) разброс ложится по горизонтали, а клубы ставятся и по времени (LID_DT)."""
    rng = random.Random(104729 * int(seed) + 7)
    u = math.hypot(wind[0], wind[1])
    S = pts[-1]["s"]
    gust = [rng.random() for _ in range(int(S / GUST_M) + 3)]
    a_w = max(0.0, width / 2.0 - OPEN_EDGE) if width else 0.0
    tw = Vector((-hint[1], hint[0], 0.0)) if (a_w > 0.0 and hint is not None) else None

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
        r = _radius_q(q, rp)
        tear = _smooth(TEAR[0], TEAR[1], age)
        sp = _spread_q(q, spk)
        b = _veil(q)                                       # 0 у струи, 1 у пелены
        tg = pts[min(j + 3, len(pts) - 1)]["p"] - pts[max(j - 3, 0)]["p"]
        tg = tg.normalized() if tg.length > 1e-6 else Vector((0.0, 0.0, 1.0))
        n1 = tg.cross(Vector((0.0, 0.0, 1.0)) if abs(tg.z) < 0.9 else Vector((1.0, 0.0, 0.0))).normalized()
        n2 = tg.cross(n1)
        if b > 0.0:                                        # пелена: разброс ложится по горизонтали
            n1 = n1 * (1.0 - b) + Vector((1.0, 0.0, 0.0)) * b
            n2 = n2 * (1.0 - b) + Vector((0.0, 1.0, 0.0)) * b
        ds = SP[0] * r * (1.0 + SP[1] * age * age)
        n = min(PUFF_MAX, 1 + int((sp / r) ** 2 * 1.2 + rng.random()))
        for _ in range(n):
            k_r, g1, g2, a_ = rng.uniform(0.8, 1.15), rng.gauss(0.0, sp), rng.gauss(0.0, sp), rng.uniform(-0.25, 0.25)
            k_d, off, drop = rng.uniform(0.85, 1.1), rng.random(), rng.random()
            if gust_at(s) < TEAR_GAP * tear or drop < 0.3 * tear:
                continue                                   # порыв вырвал кусок хвоста
            rr = r * k_r
            pos = q["p"] + n1 * g1 + n2 * g2 + tg * (a_ * ds)
            if b > 0.0:
                pos = pos + Vector((0.0, 0.0, rng.gauss(0.0, LID_FLAT * sp * b)))
            if tw is not None:
                pos = pos + tw * rng.uniform(-a_w, a_w)
            if body is not None:
                pos = body.push_out(pos, rr, hint)
            out.append(dict(p=pos, r=rr, d=tau / (2.0 * rr) * k_d, age=age, off=off, tear=tear))
        s += ds
        if q.get("lid"):                                   # пелена: дым стоит — клубы ставятся и по времени
            jt = j
            while jt + 1 < len(pts) and pts[jt + 1]["t"] <= q["t"] + LID_DT:
                jt += 1
            if jt + 1 < len(pts) and pts[jt + 1]["s"] < s:
                s = pts[jt + 1]["s"]
    return out


def _build(name, pts, seed, look, wind, info, tau0=TAU0, rp=R_P, spk=SPREAD[0], body=None, hint=None, width=None):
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
    for i, c in enumerate(_puffs(pts, seed, wind, look, tau0, rp, spk, body, hint, width)):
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
                 seed=1, look="day", full=None, lee_top=None, body=None, width=None):
    """Слабая струйка из волокового окошка: выходит из стены, жмётся к стене и под свес кровли, из-под свеса
    уходит по ветру. origin — середина окошка на наружной плоскости стены; normal — (x, y) наружу от стены;
    ceiling(x, y) -> высота низа кровли над точкой или None; overhang — вынос кровли от стены, м;
    span — (от, до), м: где кончается стена вдоль неё от окошка (за углом к стене не жмёт);
    rise — сила всплытия; life — сколько секунд струйку видно. Возвращает объекты, как plume.
    full — dict из SOURCE_LOOK: изба топится по-чёрному, весь дым идёт через окна и дверь — клубы и время жизни
    как у струи дымника (plume), со стеной и свесом; life тогда не нужен.
    lee_top — высота конька, если проём на подветренной стене: до неё дым в затишье дома (plume_path).
    body — тело постройки (vroof.Body; слово владельца 30.11: «Главное избежать дефекта, где дым идет через крышу»):
    шар клуба радиуса r не входит ни в кровлю, ни в сруб; под кровлей вверх некуда — дым ползёт наружу по нормали
    стены, у края свеса опускается под него и встаёт только за краем (визуальный стиль §12). С body ceiling не нужен,
    а origin — уже середина комка снаружи стены (json стадий: на vroof.R_OUT от наружной плоскости).
    width — ширина проёма, м (json стадий, smoke[].width): середины клубов — по ширине до ±(width/2 − OPEN_EDGE)."""
    wind = get_wind() if wind is None else (float(wind[0]), float(wind[1]))
    n = Vector((normal[0], normal[1], 0.0)).normalized()
    tw = Vector((-n.y, n.x, 0.0))
    o = Vector(origin)

    def near(p):
        a = (p - o).dot(tw)
        d = (p - o).dot(n)
        return d < overhang + 0.05 and (span is None or span[0] - 0.1 <= a <= span[1] + 0.1), d, a

    rp_ = R_P if full else WINDOW_LOOK["rp"]

    def guard(p, v, dt, age=0.0):
        inside, d, a = near(p)
        if inside:                                   # у стены ветер слабее, к стене дым не идёт
            vh = Vector((v.x, v.y, 0.0))
            v = tw * (vh.dot(tw) * 0.55) + n * (max(vh.dot(n), 0.0) * 0.6) + Vector((0.0, 0.0, v.z))
        if body is not None:                         # тело постройки: клуб целиком снаружи кровли и сруба
            r = puff_radius(age, rp_)
            vh = Vector((v.x, v.y, 0.0))
            vn = vh.dot(n)
            if body.under(p, r):
                # под кровлей вверх некуда (поднимись клуб на 0,25 м — заденет кровлю): ползёт наружу по нормали
                # стены, к краю свеса — под стрехой затишье, ветер в стену его не давит; у края торец досок
                # отталкивает клуб вбок и вниз, и за краем он встаёт
                v = vh - n * vn + n * max(vn, 0.5) + Vector((0.0, 0.0, min(v.z, 0.0)))
            elif vn < 0.0 and body.boxes:
                # ветер в стену: у наветренной стены поток поворачивает вверх и уходит над стрехой (в 1,5 м от
                # стены — уже нет); дым из наветренного окна в слабый ветер поднимается по стене и идёт над кровлей
                dw = min(b.outside(p.x, p.y) for b in body.boxes)
                k = max(0.0, 1.0 - dw / 1.5)
                v = v - n * (vn * k) + Vector((0.0, 0.0, -vn * k * 0.7))
            return body.push_out(p + v * dt, r, hint=(n.x, n.y))
        if inside:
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

    start = o + n * 0.06 if body is None else body.push_out(o, rp_[0], hint=(n.x, n.y))
    if full:
        fl = dict(tau0=TAU0 * full["tau_k"], rp=R_P, spk=SPREAD[0])
        pts, T = plume_path(start, wind, rise, full["height"], seed=int(seed) + 31, look=look, sig0=full["sig0"],
                            w0=full.get("w0", W0), v0=tuple(n * full["push"]), guard=guard, lee_top=lee_top)
        info = path_stats(pts, start, wind, look, **fl)
        info.update(life_s=round(T, 2), wind_ms=list(wind), rise=float(rise), seed=int(seed), look=look, full=True)
        return _build(name, pts, int(seed) + 31, look, wind, info, **fl, body=body, hint=(n.x, n.y), width=width)
    pts, T = plume_path(start, wind, rise, seed=int(seed) + 31, look=look, life=life, sig0=0.08, d0=18.0, w0=0.6,
                        v0=tuple(n * 0.35), sway=0.5, guard=guard)
    info = path_stats(pts, start, wind, look, **WINDOW_LOOK)
    info.update(life_s=round(T, 2), wind_ms=list(wind), rise=float(rise), seed=int(seed), look=look)
    return _build(name, pts, int(seed) + 31, look, wind, info, **WINDOW_LOOK, body=body, hint=(n.x, n.y),
                  width=width)


# Изба по-чёрному (слово владельца 30.11: «топили по черному, и дым выходил через окна»): дымника нет, весь дым — через
# волоковые окна и верх открытой двери. Клубы — как у струи дымника, которую владелец принял («дым отличный»):
# у окна выход уже (sig0) и дым жиже (tau_k — доля оптической толщины), у двери проём шире и дым гуще.
# height — на сколько метров в полный штиль всплывает видимый столб (задаёт время жизни), w0 — всплытие у выхода
# (разведка 30.11: у двери тепла больше — 1,7 м/с). tau_k — доля плотности струи дымника: весь дым избы делится
# на два окна и дверь, вместе их примерно столько же, сколько шло из дымника (иначе в штиль избу окутывает облаком).
SOURCE_LOOK = {
    "волоковое окно": dict(sig0=0.10, push=0.45, height=10.0, tau_k=0.5, w0=W0),
    "дверь": dict(sig0=0.16, push=0.55, height=11.0, tau_k=0.75, w0=1.7),
}


def stage_range(st, key):
    """Куски стадии key (от, до) из json стадий постройки или None."""
    return next((x["pieces"] for x in st["stages"] if x["key"] == key), None)


def piece_box(meshes, lo, hi):
    """Рамка кусков стройки lo…hi (номер куска — u второго UV) в осях мира: (min, max)."""
    pts = []
    for o in meshes:
        me = o.data
        if len(me.uv_layers) < 2:
            continue
        lay = (me.uv_layers["Piece"] if "Piece" in me.uv_layers else me.uv_layers[1]).data
        mw = o.matrix_world
        for poly in me.polygons:
            if lo - 0.5 < lay[poly.loop_start].uv[0] < hi + 0.5:
                pts += [mw @ me.vertices[i].co for i in poly.vertices]
    if not pts:
        raise SystemExit("мимо: в постройке нет кусков %d–%d" % (lo, hi))
    return Vector([min(p[k] for p in pts) for k in range(3)]), Vector([max(p[k] for p in pts) for k in range(3)])


def roof_ceiling(rmin, rmax, kmin, kmax):
    """Низ кровли над точкой (x, y): два ската от конька (рамка kmin…kmax) к свесам (рамка кровли), без толщины тёса."""
    along_y = (kmax.y - kmin.y) > (kmax.x - kmin.x)
    zt, ze = rmax.z, rmin.z
    c = (kmin + kmax) / 2

    def f(x, y):
        a, b = (x - c.x, y) if along_y else (y - c.y, x)
        lo, hi = (rmin.y, rmax.y) if along_y else (rmin.x, rmax.x)
        half = max(rmax.x - c.x, c.x - rmin.x) if along_y else max(rmax.y - c.y, c.y - rmin.y)
        if not (lo <= b <= hi and abs(a) <= half):
            return None
        return zt - (zt - ze) * abs(a) / half - 0.10
    return f


def izba_smoke(prefix, meshes, st, seed=1, look="day", wind=None, rise=1.0):
    """Дым курной избы по её json стадий: поле smoke — волоковые окна и дверь (середина и наружу, оси Godot).
    meshes — сетки импортированного GLB (где стоят — там и дым). Тело постройки (vroof) — из полей roof и walls
    json стадий, у старого json без них — по кускам сетки: клуб не входит ни в кровлю, ни в сруб. Дымник (kind
    «дымник», если есть) — струёй plume вверх. Возвращает [(kind, точка, объекты)]."""
    mw = next(o.matrix_world for o in meshes if len(o.data.uv_layers) > 1)
    body = vroof.from_json(st, mw) if st.get("roof") else vroof.from_meshes(meshes, st)
    if st.get("roof") and st["roof"].get("ridge_top_m") is not None:
        ridge_top = (mw @ Vector((0.0, 0.0, st["roof"]["ridge_top_m"]))).z
    else:
        ridge_top = max(p.z for f in body.faces for p in f.pts) + 0.45
    out = []
    for i, src in enumerate(st.get("smoke", [])):
        gx, gy, gz = src["center"]
        p = mw @ Vector((gx, -gz, gy))                       # оси Godot (x, вверх, на зрителя) -> Blender
        if src["kind"] == "дымник":
            out.append((src["kind"], p, plume("%s_%d" % (prefix, i), tuple(p), wind=wind, rise=rise,
                                              seed=int(seed) + 7 * i, look=look)))
            continue
        nx, _, nz = src.get("normal", (0.0, 0.0, 1.0))
        nv = (mw.to_3x3() @ Vector((nx, -nz, 0.0)))
        nv.z = 0.0
        nv.normalize()
        tv = Vector((-nv.y, nv.x, 0.0))
        ph = Vector((p.x, p.y, 0.0))
        box = min(body.boxes, key=lambda b: b.outside(p.x, p.y)) if body.boxes else None
        if box is not None:
            corners = [Vector((x, y, 0.0)) for x in (box.x0, box.x1) for y in (box.y0, box.y1)]
            span = (min((c - ph).dot(tv) for c in corners), max((c - ph).dot(tv) for c in corners))
        else:
            span = None
        overhang = max([0.0] + [(Vector((q.x, q.y, 0.0)) - ph).dot(nv) for f in body.faces for q in f.pts])
        look_k = SOURCE_LOOK.get(src["kind"], SOURCE_LOOK["волоковое окно"])
        w2 = get_wind() if wind is None else (float(wind[0]), float(wind[1]))
        wv = Vector((w2[0], w2[1], 0.0))
        facing = nv.dot(wv.normalized()) if wv.length > 1e-6 else 0.0
        u_win = wv.length * wind_at(p.z, look)
        if PROFILE and facing < -0.3 and u_win >= WINDWARD_U:  # наветренный проём: ветер дует внутрь, дыма нет
            out.append((src["kind"] + " (наветренный — без дыма)", p, []))
            continue
        lee = ridge_top if facing > 0.3 else None              # проём смотрит по ветру: за домом тянет вниз
        objs = window_smoke("%s_%d" % (prefix, i), tuple(p), (nv.x, nv.y), wind=wind, overhang=overhang, span=span,
                            rise=rise, seed=int(seed) + 7 * i, look=look, full=look_k, lee_top=lee, body=body,
                            width=src.get("width"))
        out.append((src["kind"], p, objs))
    return out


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
