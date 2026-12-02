"""Женщина «Вотчины» 1,58 м кодом: рубаха до пят с поясом и напуском над ним, понёва, мягкая обувь, убор замужней.

Скелет — те же 24 кости (skel.py), суставы — свои, женские (skel.JOINTS_158). Всё в системе glTF в исходной Т-позе.
Одежда «с глубиной» (слово владельца 30.11): слои (понёва поверх рубахи — ступенькой у подола, напуск рубахи над
поясом), складки (рёбра по подолу и над поясом), вышивка полосами цвета вершин (ворот, разрез, подол, обшлага,
плечи), кайма понёвы, потёртость (край подола, колени понёвы, локти), заплаты (сукно на понёве, холст на рукаве).
Номер ткани — в альфе цвета вершин, развёртка — по частям (cloth.py, meshkit.py).

Длинный подол на скелете без лишних костей: ниже таза вес переходит с Hips на бёдра своей стороны, ниже колена —
большей частью на голень (до 85 % у подола): тогда голень и стопа в переносе остаются под тканью, а подол идёт за
ногой. Середина спереди и сзади — смесь двух ног. Подол сидя — свой ключ формы (как skirt_sit мужчины).
Разведка 4 — 02: рост 1,58; длинная рубаха с поясом, на поясе нож; замужние покрывают волосы убором (повойник и
убрус); мягкая кожаная обувь без каблука; понёва — по аналогии из этнографии (визуальный стиль её берёт).
"""
import math

from mathutils import Vector

import body as B
import meshkit as MK
import skel as S

H = 1.58
K = H / S.REF_H
TAU = 2.0 * math.pi
smooth = B.smooth

HEM = 0.065          # край рубахи над землёй («до пят»: закрывает щиколотку, туфля видна)
PON = 0.155          # край понёвы
PON_T = 0.008        # толщина слоя понёвы поверх рубахи
BELT = (0.950, 0.985)
N_RING = 32          # вершин в кольце рубахи: складки — 8 рёбер
SH_MAX = 0.90        # доля голени в весах у подола
FRONT_LEG = (0.04, 0.30)   # перед подола идёт за бедром от этой глубины ниже таза до этой (бока — от 0 до 0,27), м
# силуэт рубахи (без понёвы): (y, полуширина, полуглубина, сдвиг центра z, степень сечения), м — рост 1,58
# подол — эллипс 0,50 × 0,31 м (обхват около 1,3 м): спереди и сзади неглубокий — край подола, что идёт за голенью,
# меньше опускается, когда голень наклонена (в конце опоры спереди, при ударе пятки сзади)
SIL = [(0.045, 0.252, 0.152, 0.008, 2.0), (0.120, 0.249, 0.154, 0.008, 2.0), (0.22, 0.245, 0.158, 0.008, 2.0),
       (0.32, 0.232, 0.172, -0.004, 2.0), (0.45, 0.214, 0.184, -0.010, 2.05), (0.58, 0.202, 0.182, -0.006, 2.1),
       (0.70, 0.196, 0.169, 0.004, 2.2), (0.80, 0.192, 0.160, 0.000, 2.3), (0.88, 0.178, 0.147, 0.000, 2.4),
       (0.94, 0.160, 0.131, 0.004, 2.4), (0.955, 0.150, 0.124, 0.006, 2.4), (0.985, 0.150, 0.124, 0.008, 2.4),
       (1.000, 0.166, 0.136, 0.010, 2.4), (1.030, 0.170, 0.140, 0.012, 2.4), (1.060, 0.158, 0.130, 0.012, 2.4),
       (1.100, 0.160, 0.132, 0.016, 2.4), (1.150, 0.165, 0.137, 0.022, 2.4), (1.190, 0.165, 0.130, 0.016, 2.5),
       (1.220, 0.163, 0.118, 0.004, 2.6), (1.250, 0.156, 0.108, -0.006, 2.7), (1.270, 0.146, 0.099, -0.011, 2.7),
       (1.285, 0.128, 0.089, -0.014, 2.5), (1.297, 0.104, 0.078, -0.015, 2.3), (1.304, 0.082, 0.069, -0.015, 2.1),
       (1.308, 0.074, 0.065, -0.015, 2.1)]
# кольца рубахи снизу вверх: (y, полоса). Полосы цвета — парами колец в 2 мм: край полосы чёткий
UPPER = ([(0.948, "under"), (0.988, "shirt")]
         + [(y, "shirt") for y in (1.005, 1.030, 1.060, 1.100, 1.150, 1.190)]
         + [(1.220, "slit"), (1.250, "slit"), (1.270, "slit"), (1.283, "shirt"), (1.286, "trim"), (1.292, "orn"),
            (1.299, "trim_dark"), (1.304, "trim_dark"), (1.308, "trim_dark")])


def rings_for(pon, poneva):
    """Кольца рубахи снизу вверх: (y, полоса). Полосы цвета — парами колец в 2 мм. pon — край понёвы (людям —
    «до середины голени»), poneva — есть ли понёва (у девушки нет)."""
    out = [(HEM, "wear"), (HEM + 0.004, "wear"), (HEM + 0.006, "trim_dark"), (HEM + 0.012, "trim_dark"),
           (HEM + 0.014, "orn_hem"), (HEM + 0.032, "orn_hem"), (HEM + 0.034, "trim_dark"), (HEM + 0.040, "trim_dark"),
           (HEM + 0.042, "shirt")]
    body = (0.15, 0.20, 0.26, 0.34, 0.42, 0.50, 0.58, 0.66, 0.74, 0.81, 0.87, 0.92, 0.944)
    if poneva:
        out += [(y, "shirt") for y in (0.15, 0.20) if y < pon - 0.02]
        out += [(pon - 0.004, "shirt"), (pon, "pwear"), (pon + 0.058, "pwear"), (pon + 0.062, "pon")]
        out += [(y, "pon") for y in body if y > pon + 0.07]
    else:
        out += [(y, "shirt") for y in body]
    return out + UPPER


RINGS = rings_for(PON, True)
PONEVA_BANDS = ("pwear", "pon")
DRESS_KEYS = ("shirt", "trim", "trim_hem", "trim_dark", "wear", "poneva", "poneva_worn", "patch")
LEG_KEYS = ("pants", "wrap")
TORSO_KEYS = DRESS_KEYS + ("belt", "lining")     # туловище для касаний (лавка, спина лёжа)
RIM = 0.045          # нижняя полоса подола: из-под неё стопа выглядывает — это не прокол


def section(y):
    """Сечение рубахи на высоте y (м, рост 1,58): (полуширина, полуглубина, сдвиг z, степень)."""
    T = SIL
    if y <= T[0][0]:
        return T[0][1:]
    for r0, r1 in zip(T[:-1], T[1:]):
        if r0[0] <= y <= r1[0]:
            t = (y - r0[0]) / (r1[0] - r0[0])
            return tuple(a + (b - a) * t for a, b in zip(r0[1:], r1[1:]))
    return T[-1][1:]


def section_norm_for(height, pon=None, poneva=True):
    """Сечение в долях мужчины 1,70 для тела роста height (сетка 1,58 в масштабе), с понёвой или без."""
    s_ = height / H
    kk = height / S.REF_H
    pon = PON if pon is None else pon

    def f(yn):
        y0 = yn * kk / s_
        A, B_, zc, p = section(y0)
        if poneva and pon < y0 < BELT[0]:
            A, B_ = A + PON_T, B_ + PON_T
        return A * s_ / kk, B_ * s_ / kk, zc * s_ / kk, p
    return f


def section_norm(yn):
    """То же в долях мужчины 1,70 (как body.torso_section): для poses.skirt_key и живота лёжа."""
    A, B_, zc, p = section(yn * K)
    if PON < yn * K < BELT[0]:
        A, B_ = A + PON_T, B_ + PON_T
    return A / K, B_ / K, zc / K, p


def dress_weights(q, J, k):
    """Веса рубахи и понёвы: выше таза — как у мужчины (body.torso_weights); ниже — бёдра своей стороны, ниже колена —
    голень. Не больше 4 костей: Hips уходит раньше, чем приходит голень."""
    yh = J["Hips"].y + 0.03 * k
    if q.y >= yh:
        return B.torso_weights(q, J, k)
    leg = smooth(yh, yh - 0.27, q.y)       # бёдер сеткой нет — передней поле у паха незачем ложиться на них
    # перед подола: колокол стоит на 0,17 м впереди оси бёдер. Идя за бедром, в глубоком приседе (бедро за 100°) он
    # вставал бы над ним подносом на те же 0,17 м — к животу, сквозь пояс и узел (Нежка 1,62 с мешком: узел 10 мм,
    # лента 2). У паха его держит таз, бедру он отдаётся ниже (FRONT_LEG): от пояса к коленям ткань идёт хордой, а не
    # подносом — в приседе Нежки до ленты 21 мм, до узла 14. Бока и колени — как были; сидя перед ложится на бёдра
    # ключом формы (woman_build.lap_rise)
    fm = smooth(0.03, 0.12, q.z) * smooth(0.12, 0.05, abs(q.x))
    if fm > 0.0:
        leg += fm * (smooth(yh - FRONT_LEG[0], yh - FRONT_LEG[1], q.y) - leg)
    ky = J["LeftLowerLeg"].y
    # голень: спереди доля растёт у колена (10 см выше — 10 см ниже), сзади — выше, с подколенки (15 см выше — 5 см
    # ниже): задняя пола идёт за голенью, и при сгибе колена (перенос, присед) икра остаётся под ней
    bk = smooth(0.02, -0.10, q.z)
    sh = SH_MAX * smooth(ky + 0.10 + 0.05 * bk, ky - 0.10 + 0.05 * bk, q.y)
    fr = smooth(0.02, 0.12, q.z)                          # перед подола у края: четверть — за бедром
    sh *= 1.0 - 0.25 * fr * smooth(0.20, HEM, q.y)
    side = smooth(-0.5, 0.5, q.x / (0.19 * k))
    th, sn = leg * (1 - sh), leg * sh
    return {"LeftUpperLeg": th * side, "RightUpperLeg": th * (1 - side), "LeftLowerLeg": sn * side,
            "RightLowerLeg": sn * (1 - side), "Hips": 1.0 - leg}


def _ring_key(band, y, a, j, parity, who=None):
    who = who or {}
    if band in ("wear", "trim_dark", "shirt", "trim"):
        return band if (band != "wear" or who.get("hem_wear", True)) else "shirt"
    if band == "under":
        return "shirt"
    if band in ("orn", "orn_hem"):                      # узор ромбиком: тёмная точка со сдвигом от кольца к кольцу
        return "trim_dark" if (j + 2 * parity) % 4 == 0 else ("trim" if band == "orn" else "trim_hem")
    if band == "slit":                                  # вышивка по разрезу ворота спереди
        return "trim" if j == 0 else "shirt"
    if band == "pwear":                                 # полоса у края понёвы: ношеная — темнее и серее
        return "poneva_worn" if who.get("poneva_worn") else "poneva"
    # понёва: латка у бедра справа (у кого описана)
    pz = who.get("poneva_patch")
    if pz and pz[0] < y < pz[1] and pz[2] < a < pz[3]:
        return "patch"
    return "poneva"


def dress(mb, J, k, who=None):
    """Рубаха до пят и понёва одним лофтом: купол под подолом -> край -> вверх -> ворот внутрь к шее."""
    who = who or {}
    rings_list = rings_for(who.get("pon", PON), who.get("poneva", True))
    n = N_RING
    mb.part("dress", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0))

    def ring(y, band, parity, dA=0.0, dome=False):
        A, B_, zc, p = section(y)
        if band in PONEVA_BANDS and who.get("poneva", True):
            A, B_ = A + PON_T, B_ + PON_T
        A, B_ = A + dA, B_ + dA
        ids = []
        for j in range(n):
            a = TAU * j / n
            x, z = B.superellipse(a, A, B_, p)
            f = 1.0
            if not dome:
                # складки: 8 рёбер, к подолу глубже (до ±4 мм); над поясом — напуск рубахи
                f += 0.017 * smooth(0.90, 0.40, y) * math.cos(8 * a + 0.4)
                f += 0.012 * smooth(0.99, 1.00, y) * smooth(1.07, 1.05, y) * math.cos(8 * a)
            key = "lining" if dome else _ring_key(band, y, a, j, parity, who)
            if key == "patch":                          # заплата лежит поверх: на 3 мм наружу
                f += 0.003 / max(A, B_)
            q = Vector((x * f, y, z * f + zc))
            ids.append(mb.vk(q, key, dress_weights(q, J, k)))
        return ids

    rings = [ring(HEM + dy, "shirt", 0, dA, dome=True) for dy, dA in ((0.10, -0.045), (0.035, -0.026), (0.008, -0.010))]
    for i, (y, band) in enumerate(rings_list):
        rings.append(ring(y, band, i % 2, -0.002 if band == "under" else 0.0))
    rings.append(ring(1.298, "trim_dark", 0, -0.012))           # ворот загнут внутрь
    apex = mb.vk(Vector((0, HEM + 0.13, 0.01)), "lining", dress_weights(Vector((0, HEM + 0.13, 0.01)), J, k))
    top = mb.vk(Vector((0, 1.255, -0.018)), "shirt", {"UpperChest": 1.0})
    B.loft(mb, rings, apex, top)
    mb.end()


def belt(mb, J, k, shrink=0.0):
    """Пояс: тканая лента поверх рубахи, узел слева спереди, два конца с кистями. shrink — подсадка (пояс в рубахе)."""
    n = N_RING
    mb.part("belt", (0.0, 0.0, 0.0), (0.0, 1.0, 0.0))
    y0, y1 = BELT
    rings = []
    for y, d in ((y0, 0.006), (y0 + 0.002, 0.018), (y1 - 0.002, 0.018), (y1, 0.006)):
        A, B_, zc, p = section(y)
        d -= shrink
        ids = []
        for j in range(n):
            x, z = B.superellipse(TAU * j / n, A + d, B_ + d, p)
            q = Vector((x, y, z + zc))
            ids.append(mb.vk(q, "belt", dress_weights(q, J, k)))
        rings.append(ids)
    for a, b in zip(rings, rings[1:] + rings[:1]):
        for j in range(n):
            jj = (j + 1) % n
            mb.f(a[j], a[jj], b[jj], b[j])
    mb.end()
    # узел и концы: веса — как у ткани под ними (едут с тазом)
    A, B_, zc, p = section(0.967)
    kx = 0.055
    kz = zc + B_ * (1 - (kx / A) ** p) ** (1 / p) + 0.018
    w = dress_weights(Vector((kx, 0.967, kz)), J, k)
    mb.part("belt_knot", (kx, 0.967, kz), (1.0, 0.0, 0.0))
    i0 = len(mb.V)
    B.ellipsoid(mb, (kx, 0.967, kz), (0.020, 0.016, 0.011), 8, 5, mb.pal["belt"], w)
    for i in range(i0, len(mb.V)):                       # узел гнётся с тканью под ним, вершина к вершине
        ww = dress_weights(mb.V[i], J, k)
        top = sorted(((b, x) for b, x in ww.items() if x > 1e-4), key=lambda t: (-t[1], t[0]))[:4]
        s_ = sum(x for _, x in top)
        mb.W[i] = [(b, x / s_) for b, x in top]
    wv = lambda p_, t: dress_weights(p_, J, k)          # noqa: E731 — концы гнутся с тканью под ними
    mb.end()
    for i, (dx, yl) in enumerate(()):        # концы пояса сняты: в приседе бёдра поднимают понёву к животу — сквозь них
        A2, B2, zc2, p2 = section(yl)
        zl = zc2 + B2 + PON_T + 0.012
        top, bot = Vector((kx + dx, 0.958, kz - 0.004)), Vector((kx + dx * 1.6, yl, zl))
        mb.part("belt_end_%d" % i, top, (bot - top).normalized())
        B.capsule(mb, top, bot, [(0, 0.0065), (0.85, 0.0060), (1.0, 0.0105)], 6,
                  lambda t, a: mb.pal["ochre"] if t > 0.86 else mb.pal["belt"], wv, cap0=2, cap1=2)
        mb.end()


def knife(mb, J, k):
    """Нож на поясе справа: ножны вдоль бока понёвы, черен у пояса."""
    w = dress_weights(Vector((-0.19, 0.90, -0.030)), J, k)
    for y_top, y_bot, r, key in ((0.940, 0.820, 0.0105, "knife"), (0.992, 0.938, 0.0115, "knife_wood")):
        A0, _, _, _ = section(y_top)
        A1, _, _, _ = section(y_bot)
        x0 = -(A0 + (PON_T if y_top < BELT[0] else 0.016) + r + 0.004)
        x1 = -(A1 + PON_T + r + 0.004)
        p0, p1 = Vector((x0, y_top, -0.030)), Vector((x1, y_bot, -0.034))
        mb.part(key, p0, (p1 - p0).normalized())
        B.capsule(mb, p0, p1, [(0, r), (0.5, r * 1.08), (1.0, r * 0.55)], 6, mb.pal[key],
                  lambda p_, t: dress_weights(p_ + Vector((0.006, 0, 0)), J, k), cap0=2, cap1=2)
        mb.end()


def arm_left(mb, J, k):
    """Рукав до запястья: вышитая полоса у плеча, обшлаг с узором, локоть потёрт, на локте — заплата холстом."""
    S_, E, Wr = J["LeftUpperArm"], J["LeftLowerArm"], J["LeftHand"]
    X = (E - S_).normalized()

    def col_up(t, a):
        if 0.10 < t < 0.17:
            return mb.pal["trim"]
        if t > 0.80 and math.sin(a) < -0.45 and mb.who.get("sleeve_patch", True):     # сзади над локтем — заплата
            return mb.pal["patch_linen"]
        return mb.pal["shirt"]

    def col_lo(t, a):
        if t > 0.93:
            return mb.pal["trim"]
        if t > 0.89:
            return mb.pal["trim_dark"]
        if t < 0.22 and math.sin(a) < -0.40:            # локоть вытерт
            return mb.pal["wear"]
        return mb.pal["shirt"]

    mb.part("sleeve_L", S_, X, back=(0.0, 0.0, -1.0))
    B.capsule(mb, S_, E, [(0, 0.050 * k), (0.25, 0.052 * k), (0.7, 0.049 * k), (1.0, 0.047 * k)], 10, col_up,
              lambda p, t: {"LeftUpperArm": 1.0}, cap0=3, cap1=3)
    mb.end()
    cuff = Wr - X * (0.004 * k)
    mb.part("forearm_L", E, X)
    B.capsule(mb, E, cuff, [(0, 0.044 * k), (0.5, 0.042 * k), (0.85, 0.040 * k), (1.0, 0.044 * k)], 10, col_lo,
              lambda p, t: {"LeftLowerArm": 1.0}, cap0=2, cap1=2)
    mb.end()
    wh = lambda p, t: {"LeftHand": 1.0}   # noqa: E731
    mb.part("hand_L", Wr, X)
    B.capsule(mb, Wr - X * (0.035 * k), Wr + X * (0.018 * k), [(0, 0.025 * k), (1, 0.025 * k)], 8, mb.pal["skin"], wh,
              cap0=2, cap1=2)
    hc = Wr + X * (0.078 * k)
    ry = 0.078 * k

    def cup(p, s, a):
        along = (p - hc).dot(X)
        bend = max(0.0, along) / ry
        return p + Vector((0, -0.019 * k * bend * bend, 0)) - X * (0.006 * k * bend * bend)

    B.ellipsoid_axes(mb, hc, (Vector((0, 0, -1)), X, Vector((0, -1, 0))), (0.041 * k, ry, 0.022 * k), 10, 7,
                     mb.pal["skin"], {"LeftHand": 1.0}, cup)
    B.capsule(mb, Wr + Vector((0.030 * k, -0.004 * k, 0.025 * k)), Wr + Vector((0.066 * k, -0.017 * k, 0.044 * k)),
              [(0, 0.0118 * k), (1, 0.0108 * k)], 6, mb.pal["skin"], wh, cap0=2, cap1=2)
    mb.end()


SHIN_TOP = 0.084     # нога под рубахой — только низ голени до 8,4 см (выше её не видно ни в одной позе)


def leg_left(mb, J, k, thigh=1.0):
    """Нога под рубахой: низ голени в онучах до SHIN_TOP и туфля. Бедра и колена сеткой нет: их не видно ни в одной
    позе (подол до пят, сидя — понёва на коленях, лёжа — покрывало), а форму колен даёт подол, что идёт за костями.
    Так скрытая нога не протыкает подол в сгибе колена. thigh — толщина голени для подсадки (толще — протыкает)."""
    Kn, An = J["LeftLowerLeg"], J["LeftFoot"]
    top = An + Vector((0, 0.012 * k, 0))
    t0 = (Kn.y - SHIN_TOP) / (Kn.y - top.y)
    p0 = Kn + (top - Kn) * t0 + Vector((0.008, 0.0, 0.0))          # верх наружу: изнутри дальше от середины подола
    mb.part("shin_L", p0, (top - p0).normalized())
    B.capsule(mb, p0, top, [(0, 0.028 * k * thigh), (0.40, 0.029 * k * thigh), (0.75, 0.030 * k * thigh),
                            (1.0, 0.030 * k * thigh)], 10, mb.pal["wrap"], lambda p, t: {"LeftLowerLeg": 1.0},
              cap0=2, cap1=2)
    mb.end()
    shoe_left(mb, J, k)


def shoe_left(mb, J, k):
    """Мягкая кожаная туфля без каблука — форма мужской (body.SHOE) в масштабе роста: по ней же модель шага."""
    An = J["LeftFoot"]
    n = 10
    ground = An.y - 0.075 * k

    def wfoot(z):
        t = smooth(0.105, 0.165, z)
        return {"LeftFoot": 1 - t, "LeftToes": t}

    mb.part("shoe_L", Vector((An.x, ground + 0.05 * k, An.z)), (0.0, 0.0, 1.0), back=(0.0, 1.0, 0.0))
    rings = []
    for z, w, top, bot in B.SHOE:
        cx = -0.006 * smooth(0.05, 0.20, z)
        mid, hh = (top + bot) / 2, (top - bot) / 2
        ids = []
        for j in range(n):
            a = TAU * j / n
            ca, sa = math.cos(a), math.sin(a)
            x = cx + w * math.copysign(abs(ca) ** (2 / 2.6), ca)
            ex = 2 / 2.2 if sa > 0 else 2 / 6.0
            y = mid + hh * math.copysign(abs(sa) ** ex, sa)
            q = Vector((An.x + x * k, ground + y * k, An.z + z * k))
            ids.append(mb.vk(q, "shoe", wfoot(z)))
        rings.append(ids)
    sp = mb.vk(Vector((An.x, ground + 0.050 * k, An.z - 0.0565 * k)), "shoe", wfoot(-0.06))
    ep = mb.vk(Vector((An.x - 0.006 * k, ground + 0.016 * k, An.z + 0.2165 * k)), "shoe", wfoot(0.22))
    B.loft(mb, rings, sp, ep)
    mb.end()


def head(mb, J, k):
    """Шея, голова-овал (передняя половина — лицо, ткань 7), глаза-бусины, нос. Голова — мужская в масштабе роста:
    суставы шеи и головы у женщины — те же доли (skel.JOINTS_158)."""
    def wneck(p, t):
        s = smooth(1.46 * k, 1.50 * k, p.y)
        return {"Neck": 1 - s, "Head": s}
    n0 = Vector((0, 1.385 * k, -0.022 * k))
    mb.part("neck", n0, (0.0, 1.0, 0.0))
    B.capsule(mb, n0, (0, 1.53 * k, -0.010 * k), [(0, 0.046 * k), (1, 0.043 * k)], 10, mb.pal["skin"], wneck,
              cap0=2, cap1=2)
    mb.end()
    c, r = B.head_center(k)
    r = Vector((r.x * 0.97, r.y, r.z * 0.98))          # чуть уже мужской
    i0 = len(mb.V)
    mb.part("head", c, (0.0, 1.0, 0.0))
    mb.parts[-1]["face"] = (c.copy(), r.copy())
    B.ellipsoid(mb, c, r, 16, 12, mb.pal["skin"], {"Head": 1.0})
    mb.end()
    for i in range(i0, len(mb.V)):                      # лицо — передняя половина головы
        if mb.V[i].z > c.z + 0.15 * r.z:
            mb.set_key(i, MK.FACE)
    # глаза — в атласе лица (шары убраны по договору о ткани); точка глаза для сверки атласа — EYE
    nz = Vector((0, 1.578 * k, 0.0975 * k))
    mb.part("nose", nz, (0.0, 1.0, 0.0))
    B.ellipsoid(mb, nz, (0.0100 * k, 0.015 * k, 0.010 * k), 6, 5, mb.pal["nose"], {"Head": 1.0})
    mb.end()
    return c, r


EYE = (0.030, 1.603, 0.0925)      # глаз мужчины (доли роста 1,70) — у женщины та же голова в масштабе


def head_wife(mb, J, k, c, rh):
    """Убор замужней: повойник (край у лба — красная полоса) и белый убрус поверх головы, закрывает волосы, уши и
    затылок; кромка убруса вышита. Жёсткая часть на кости Head, 288 треугольников."""
    rc = Vector((rh.x + 0.017 * k, rh.y + 0.015 * k, rh.z + 0.017 * k))
    n, nc = 16, 5

    def yb(al):                     # край над центром головы: лоб +2,6 см, щёки и затылок −7
        return (-0.070 + 0.096 * smooth(0.25, 0.95, math.cos(al))) * k

    def pt(R, th, al, ripple=0.0):
        f = 1.0 + ripple * math.sin(5 * al) * smooth(0.6, 1.6, th)
        return c + Vector((R.x * f * math.sin(th) * math.sin(al), R.y * math.cos(th), R.z * f * math.sin(th) * math.cos(al)))

    def ring(fn, key_of):
        ids = []
        for j in range(n):
            al = TAU * j / n
            th_b = math.acos(max(-1.0, min(1.0, yb(al) / rc.y)))
            ids.append(mb.vk(fn(th_b, al), key_of(al), {"Head": 1.0}))
        return ids

    mid = (rh + rc) * 0.5
    mb.part("head_wife", c, (0.0, 1.0, 0.0))
    rings = [ring(lambda tb, al: pt(rh * 0.90, tb, al), lambda al: "povoi"),
             ring(lambda tb, al: pt(rh * 0.99, tb + 0.06, al), lambda al: "povoi"),
             ring(lambda tb, al: pt(mid, tb + 0.05, al), lambda al: "border"),
             ring(lambda tb, al: pt(rc, tb, al, 0.020), lambda al: "border")]
    for q in range(nc - 1, 0, -1):
        rings.append(ring(lambda tb, al, q=q: pt(rc, tb * q / nc, al, 0.020 * q / nc), lambda al: "ubrus"))
    pole_in = mb.vk(c, "ubrus", {"Head": 1.0})
    pole_top = mb.vk(c + Vector((0, rc.y, 0)), "ubrus", {"Head": 1.0})
    B.loft(mb, rings, pole_in, pole_top)
    mb.end()


def darken(hx, f):
    c = [int(hx[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02X%02X%02X" % tuple(max(0, min(255, round(x * f))) for x in c)


def person_of(people_json, pid):
    return next(p for p in people_json["people"] if p["id"] == pid)


def palette(person, people_json):
    """Цвета человека из people.json поверх своих по умолчанию (ключ цвета -> sRGB)."""
    pal = dict(MK.PAL)
    if person is None:
        return pal
    cl, hw = person["clothes"], person.get("headwear") or {}
    emb = cl.get("embroidery") or {}
    pal.update(shirt=cl["shirt"]["color"], belt=cl["belt"]["color"], shoe=cl["shoes"]["color"],
               wrap=(cl.get("onuchi") or {}).get("color", pal["wrap"]),
               skin=people_json["skin_tones"][person["skin"]]["hex"])
    pal["nose"] = darken(pal["skin"], 0.94)
    pal["trim"] = emb.get("color", pal["trim"])
    hem_col = "#A8493A" if "подол — марена" in emb.get("where", "") else pal["trim"]
    pal["trim_hem"] = hem_col
    pal["trim_dark"] = darken(hem_col, 0.62)
    w = [x for x in person["wear"].get("worn", []) if "подол рубахи" in x["where"]]
    pal["wear"] = darken(pal["shirt"], 0.92 if not w else (0.92 if "8" in w[0]["how"] else 0.95))
    if cl.get("poneva"):
        pal["poneva"] = cl["poneva"]["tone"]
        wp = [x for x in person["wear"].get("worn", []) if "понёв" in x["where"]]
        pal["poneva_worn"] = "#E6E0D8" if wp else darken(pal["poneva"], 0.92)
    for pt in person["wear"].get("patches", []):
        if "рукав" in pt["where"]:
            pal["patch_linen"] = pt["color"]
        if "понёв" in pt["where"]:
            pal["patch"] = pt["color"]
    if hw.get("povoinik"):
        pal["povoi"] = hw["povoinik"]["color"]
        pal["ubrus"] = hw["kerchief"]["color"]
        pal["border"] = hw["kerchief"]["border"]
    if hw.get("venchik"):
        pal["venchik"] = hw["venchik"]["color"]
        pal["plaque"] = hw["venchik"]["plaques"]
        pal["hair_girl"] = person["hair"]["color"]
        pal["braid_dark"] = darken(person["hair"]["color"], 0.80)
        pal["ribbon"] = "#A8402F"
    if cl.get("bracelets"):
        pal["bracelet"] = cl["bracelets"]["color"]
    used = set(MK.BODY_KEYS)
    if not cl.get("poneva"):
        used -= {"poneva", "poneva_worn", "patch"}
    if not cl.get("bracelets"):
        used -= {"bracelet"}
    used |= {"hair_girl", "braid_dark", "ribbon", "venchik", "plaque"} if hw.get("venchik") else {"povoi", "ubrus", "border"}
    # онучи почти не видны (под подолом): если их цвет не отличить от соседней части — чуть темнее, на 6 % за шаг
    def near(x, y):
        la, lb = B.lin(pal[x]), B.lin(pal[y])
        return max(abs(p_ - q_) for p_, q_ in zip(la, lb)) <= 0.025
    for _ in range(6):
        if any(near("wrap", y) for y in used if y != "wrap" and y in pal):
            pal["wrap"] = darken(pal["wrap"], 0.94)
    MK.check_palette(pal, used)
    return pal


SHIRT_KEYS = ("shirt", "trim", "trim_hem", "trim_dark", "wear", "patch_linen", "lining")


def fabric_fn(person):
    """Ткань по ключу цвета у человека: части из people.json — cloth.person_fabric, уборы — из headwear."""
    if person is None:
        return None
    hw = person.get("headwear") or {}

    def fab(key):
        if key in SHIRT_KEYS:
            return MK.CLO.person_fabric(person, "shirt")
        if key in ("poneva", "poneva_worn", "patch"):
            return MK.CLO.person_fabric(person, "poneva")
        if key in ("belt", "wrap", "shoe"):
            return MK.CLO.person_fabric(person, key)
        if key == "povoi":
            return hw["povoinik"]["fabric"]
        if key in ("ubrus", "border"):
            return hw["kerchief"]["fabric"]
        if key in ("venchik", "plaque"):
            return hw["venchik"]["fabric"]
        if key in ("hair_girl", "braid_dark", "bracelet", "skin", "nose"):
            return "skin"
        if key == "ribbon":
            return "wool"
        return MK.CLO.PART_FABRIC[key]
    return fab


def who_of(person):
    """Что у человека есть и где: понёва, её длина, ношеные полосы, латки."""
    if person is None:
        return dict(poneva=True, pon=PON, poneva_worn=False, poneva_patch=(0.64, 0.76, 1.10 * math.pi, 1.36 * math.pi),
                    sleeve_patch=True, hem_wear=True, girl=False)
    cl = person["clothes"]
    pats = person["wear"].get("patches", [])
    return dict(poneva=bool(cl.get("poneva")), pon=0.25,
                poneva_worn=any("понёв" in x["where"] for x in person["wear"].get("worn", [])),
                poneva_patch=(0.66, 0.78, 1.38 * math.pi, 1.62 * math.pi) if any("понёва справа" in x["where"] for x in pats)
                else None,
                sleeve_patch=any("рукав" in x["where"] for x in pats),
                hem_wear=True, girl=not person.get("married", True), bracelets=bool(cl.get("bracelets")))


def bracelets(mb, J, k):
    """Два стеклянных браслета на левом запястье (правое — зеркалом): кольца поверх основания кисти."""
    Wr, E = J["LeftHand"], J["LeftLowerArm"]
    X = (Wr - E).normalized()
    for off in (0.004, 0.016):
        c = Wr + X * (off * k)
        mb.part("bracelet", c, X)
        rings = []
        R, r, n, m = 0.031 * k, 0.0035 * k, 12, 4
        for i in range(n):
            a = TAU * i / n
            ca, sa = math.cos(a), math.sin(a)
            ctr = c + Vector((0, ca, sa)) * R
            rad = Vector((0, ca, sa))
            ids = []
            for j in range(m):
                b = TAU * j / m
                pnt = ctr + (rad * math.cos(b) + X * math.sin(b)) * r
                ids.append(mb.vk(pnt, "bracelet", {"LeftHand": 0.7, "LeftLowerArm": 0.3}))
            rings.append(ids)
        for ra, rb in zip(rings, rings[1:] + rings[:1]):
            for j in range(m):
                jj = (j + 1) % m
                mb.f(ra[j], rb[j], rb[jj], ra[jj])
        mb.end()


def head_girl(mb, J, k, c, rh):
    """Голова девушки: гладкие волосы с пробором (шапочка), лента-венчик на лбу 3 см с бляшками точками цвета, одна
    коса по спине до пояса с лентой на конце. Волосы и венчик — на Head; коса — от Head к спине: веса ткани спины."""
    rc = Vector((rh.x + 0.010 * k, rh.y + 0.009 * k, rh.z + 0.010 * k))
    n, nc = 16, 5

    def yb(al):                      # край волос: лоб +4 см, над ушами −1, затылок −6
        return (-0.012 + 0.050 * math.cos(al) - 0.004 * math.cos(2 * al)) * k

    def pt(R, th, al):
        return c + Vector((R.x * math.sin(th) * math.sin(al), R.y * math.cos(th), R.z * math.sin(th) * math.cos(al)))

    def key_hair(al, q=None):        # пробор: тёмная линия по темени спереди
        return "braid_dark" if (q is not None and abs(math.sin(al)) < 0.2 and math.cos(al) > 0) else "hair_girl"

    def ring(fn, kf):
        ids = []
        for j in range(n):
            al = TAU * j / n
            th_b = math.acos(max(-1.0, min(1.0, yb(al) / rc.y)))
            ids.append(mb.vk(fn(th_b, al), kf(al), {"Head": 1.0}))
        return ids

    mid = (rh + rc) * 0.5
    mb.part("hair_girl", c, (0.0, 1.0, 0.0))
    rings = [ring(lambda tb, al: pt(rh * 0.90, tb, al), key_hair),
             ring(lambda tb, al: pt(rh * 0.99, tb + 0.07, al), key_hair),
             ring(lambda tb, al: pt(mid, tb + 0.055, al), key_hair),
             ring(lambda tb, al: pt(rc, tb, al), key_hair)]
    for q in range(nc - 1, 0, -1):
        rings.append(ring(lambda tb, al, q=q: pt(rc, tb * q / nc, al), lambda al, q=q: key_hair(al, q)))
    B.loft(mb, rings, mb.vk(c, "hair_girl", {"Head": 1.0}), mb.vk(c + Vector((0, rc.y, 0)), "hair_girl", {"Head": 1.0}))
    mb.end()
    # венчик: кольцевая лента вокруг головы по лбу и над ушами, бляшки спереди — точками цвета
    nv = 20
    mb.part("venchik", c, (0.0, 1.0, 0.0))
    vr = []
    for y_, d_ in ((0.022, 0.002), (0.024, 0.006), (0.050, 0.006), (0.052, 0.002)):
        ids = []
        for j in range(nv):
            al = TAU * j / nv
            yy = c.y + (y_ - 0.030 * (1 - math.cos(al)) * 0.5) * k
            th = math.acos(max(-1.0, min(1.0, (yy - c.y) / rc.y)))
            pp = pt(rc + Vector((d_, d_, d_)) * k, th, al)
            front = math.cos(al) > 0.55 and j % 2 == 0 and 0.03 < y_ < 0.05
            ids.append(mb.vk(pp, "plaque" if front else "venchik", {"Head": 1.0}))
        vr.append(ids)
    for a_, b_ in zip(vr, vr[1:] + vr[:1]):
        for j in range(nv):
            jj = (j + 1) % nv
            mb.f(a_[j], a_[jj], b_[jj], b_[j])
    mb.end()
    # коса: от затылка по спине до пояса; веса — у затылка Head, ниже — ткани спины под ней
    path = []
    for y_ in (1.44, 1.38, 1.31, 1.22, 1.14, 1.07, 1.02):          # до пояса: кончик над поясом
        yy = y_ * k / K
        A_, B_, zc_, p_ = section(min(yy, 1.30))
        zb = (zc_ - B_) - (0.026 + 0.014 * smooth(1.18, 1.30, yy)) if yy < 1.33 else c.z - rh.z * 0.85 - 0.012
        path.append(Vector((0.0, yy, zb)))
    w_back = []
    for q_ in path:                     # затылок — Head, ниже — шея, со спины — веса ткани спины под косой
        wd = dress_weights(Vector((0.0, min(q_.y, 1.28), q_.z + 0.026)), J, k)
        th = smooth(1.39, 1.44, q_.y)                 # Head — только у самого затылка: голова откидывается, коса — нет
        tn = smooth(1.32, 1.39, q_.y) - th
        tb = 1.0 - th - tn
        wv = {b: x * tb for b, x in wd.items()}
        wv["Head"] = wv.get("Head", 0.0) + th
        wv["Neck"] = wv.get("Neck", 0.0) + tn
        w_back.append(wv)
    nb_ = 8
    mb.part("braid", path[0], (path[-1] - path[0]).normalized())
    rings = []
    for i, q_ in enumerate(path):
        r_ = (0.017 - 0.008 * i / (len(path) - 1)) * k
        d_ = (path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]).normalized()
        dd, u_, w_ = B.perp_frame(d_)
        for sub in (0.0, 0.5):                     # переплёт: каждое пол-звена — темнее
            if sub and i == len(path) - 1:
                continue
            qq = q_.lerp(path[i + 1], sub) if sub else q_
            key = "ribbon" if i == len(path) - 1 else ("braid_dark" if sub else "hair_girl")
            rr = r_ * (0.82 if sub else 1.0)
            ids = [mb.vk(qq + (u_ * math.cos(TAU * j / nb_) + w_ * math.sin(TAU * j / nb_)) * rr, key,
                         w_back[i] if not sub else w_back[i]) for j in range(nb_)]
            rings.append(ids)
    B.loft(mb, rings, mb.vk(path[0] - (path[1] - path[0]).normalized() * 0.01, "hair_girl", w_back[0]),
           mb.vk(path[-1] + (path[-1] - path[-2]).normalized() * 0.012 * k, "ribbon", w_back[-1]))
    mb.end()


def build_person(person=None, people_json=None, height=H, thigh=1.0, belt_shrink=0.0):
    """Женщина по people.json (или своя по умолчанию) в рост height: сетка 1,58 и суставы JOINTS_158 в масштабе
    height / 1,58. -> {"chr_body", "chr_hair"} и для касаний: "_braid" (коса девушки), "_cap" (голова без косы)."""
    pal = palette(person, people_json)
    fab = fabric_fn(person)
    who = who_of(person)
    k = K
    J = S.joints(H)
    body = MK.MeshT("chr_body", pal, fab)
    body.who = who
    dress(body, J, k, who)
    belt(body, J, k, belt_shrink)
    if not who.get("girl"):                           # нож на поясе — у замужних
        knife(body, J, k)
    c, r = head(body, J, k)
    left = MK.MeshT("left", pal, fab)
    left.who = who
    arm_left(left, J, k)
    if who.get("bracelets"):
        bracelets(left, J, k)
    leg_left(left, J, k, thigh)
    body.extend(left)
    right = MK.mirrored_t(left)
    for i, key in enumerate(right.K):                 # латка — только на левом рукаве
        if key == "patch_linen":
            right.set_key(i, "shirt")
    body.extend(right)
    hair = MK.MeshT("chr_hair", pal, fab)
    out = {"chr_body": body, "chr_hair": hair}
    if who.get("girl"):
        cap = MK.MeshT("cap", pal, fab)
        head_girl(cap, J, k, c, r)
        hair.extend(cap)
        nb = next(pt["i0"] for pt in cap.parts if pt["name"] == "braid")
        braid = MK.MeshT("braid", pal, fab)
        braid.V, braid.W, braid.C, braid.K = cap.V[nb:], cap.W[nb:], cap.C[nb:], cap.K[nb:]
        head_only = MK.MeshT("head_only", pal, fab)
        head_only.V, head_only.W, head_only.C, head_only.K = cap.V[:nb], cap.W[:nb], cap.C[:nb], cap.K[:nb]
        out["_braid"], out["_cap"] = braid, head_only
    else:
        head_wife(hair, J, k, c, r)
    s_ = height / H
    for mb_ in out.values():
        mb_.V = [v * s_ for v in mb_.V]
        for pt in mb_.parts:
            pt["origin"] = pt["origin"] * s_
            if pt.get("face"):
                pt["face"] = (pt["face"][0] * s_, pt["face"][1] * s_)
    body.head = dict(center=[round(x * s_, 4) for x in c], radii=[round(x * s_, 4) for x in r])
    body.pal, body.who = pal, who
    return out


def build(thigh=1.0, belt_shrink=0.0):
    """-> {"chr_body": тело с одеждой, "chr_hair": убор замужней}. thigh — толщина бедра, belt_shrink — пояс внутрь
    (подсадка: толстое бедро протыкает понёву, пояс уходит в рубаху)."""
    k = K
    J = S.joints(H)
    body = MK.MeshT("chr_body")
    dress(body, J, k)
    belt(body, J, k, belt_shrink)
    knife(body, J, k)
    c, r = head(body, J, k)
    left = MK.MeshT("left")
    arm_left(left, J, k)
    leg_left(left, J, k, thigh)
    body.extend(left)
    body.extend(MK.mirrored_t(left))
    hair = MK.MeshT("chr_hair")
    head_wife(hair, J, k, c, r)
    body.head = dict(center=[round(x, 4) for x in c], radii=[round(x, 4) for x in r])
    return {"chr_body": body, "chr_hair": hair}
