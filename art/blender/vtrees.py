"""Деревья «Вотчины» в настоящий рост, кодом (техарт: болванки 29.11, живые породы и ветер 30.11.2026).

Слово владельца 30.11: «нужно проработать текстуры деревьев, сделать их более живыми, они должны чувствовать
ветер, как и дым из трубы». Было: ствол и несколько гладких комьев — с камеры игры леденец на палке. Стало:
- ствол со сбегом, комлем (корневые лапы у земли) и лёгкой кривизной, толщина лесная (заявка аниматора 30.11:
  высота / диаметр на 1,3 м — 80–85, у рябины около 50). Кора — цвет вершин и лист фактуры
  art/blender/vbark.py: берёза белая с чёрными чечевичками и тёмным низом в трещинах, сосна рыжая вверху и
  серо-бурая в бороздах внизу, ель тёмная серо-бурая; у ели и сосны ниже кроны — сухие сучья. Крупные чёрные
  метки берёзы — ещё и сеткой: их видно и без листа фактуры, и издали;
- крона (переделка 30.11 по образцам: Шишкин, Куинджи, Левитан, снимки берёз, сосен и елей, игры с камерой
  сверху — список в art/reference/trees/list.md, сами картинки только локально): комья на концах ветвей —
  бугристые, лист на лицевую сторону кома ложится одной проекцией (швов на гранях больше нет — «гранёный» ком
  пропал); у половины комьев наружу торчит розетка листвы — купол с рваным краем (изнанку видно: шейдер игры
  рисует обе стороны), так край кроны рваный, а не круглый. Между ветвями просветы, в них ветви первого порядка
  и тёмная глубина кроны. У каждого кома свой оттенок; глубина и низ кроны темнее, солнечный бок светлее, край
  кроны на солнце светлый и тёплый (лист на просвет);
- берёза — широкий овал, по краю кроны плакучие пряди-ленты, зимой гуще дымка тонких веточек; сосна — кривые
  рыжие ветви с коленами, на концах лапы хвои: бугристый тёмный ком, сверху и по краю звёзды хвои (щетинистый
  край); ель — конус шире, ярусы узких лап: сечение крышей, края свисают бахромой, по краю зубцы, внутри тёмная
  сердцевина (сквозь ярусы не видно земли); рябина — один-два стволика, круглая крона и гроздья ягод; куст —
  пучок стволиков, комья по ним и у самой земли;
- сезоны: summer, autumn (берёза жёлтая, рябина красная, куст бурый, хвоя та же), winter (у лиственных листвы
  нет — голые ветви и тонкие веточки, у берёзы висят тонкие пряди, у рябины остаются ягоды; снег кладёт
  материал vgeo.snow_material), spring (молодая зелень, рябина в цвету).
Ветер — веса в вершинах для шейдера Godot: mb.wind — по вершине (sway, flutter, phase), всё от 0 до 1:
- sway — качание от ствола: 0 у земли, растёт к макушке, к концам ветвей и вниз по плакучим прядям. Размах в
  метрах шейдер берёт один на все породы, поэтому sway помнит рост: у 24-метрового дерева на макушке 1, у рябины
  около 0,35, у куста около 0,2. Ком качается целиком (одно число на ком) — не рвётся и не тянется;
- flutter — дрожь листвы: у комьев берёзы 1, рябины 0,85, куста 0,75, у пучков сосны 0,45, у еловых лап до 0,35
  к концу (лапы тяжёлые); у ствола и толстых ветвей 0, к тонкому концу ветви растёт до 0,3;
- phase — свой сдвиг у каждого кома, лапы и ветви, чтобы не качались разом; комья одной ветви — около фазы
  своей ветви.
Развёртка (mb.UV): кора, листва и хвоя — на полосы листа vbark (ком — проекцией по своим осям, без швов у граней
одной стороны; розетка, прядь и лапа — плоской проекцией по своим осям, совсем без швов). С листом материал — цвет вершин × лист
(vgeo.make_material_tex), цвет вершин тогда заранее делят на vbark.MEAN, как у построек; с материалом без листа
(vgeo.make_material) дерево держится на одной палитре — так его видят диорама и деревня, пока им не дали лист.
build(kind, x, y, H, seed, season) -> vgeo.MB. Одно зерно — та же сетка; у одного зерна во все сезоны те же ствол
и ветви, осень меняет только цвет. Высоты — art/scale.json. Бюджет треугольников: большое дерево 20–30 м — до
4000, молодое и рябина — до 2500, куст — до 1200 (проба art/blender/trees_look.py).
"""
import bisect
import math
import random

from mathutils import Vector

import vgeo as g
import vbark as bk

TAU = g.TAU
GOLD = 2.399963229728653                             # золотой угол: ветви вокруг ствола без повторов
SUN = Vector((-0.45, -0.5, 0.75)).normalized()       # на солнце, как в vgeo.render_png и vlook «день»
UP = Vector((0.0, 0.0, 1.0))
SEASONS = ("spring", "summer", "autumn", "winter")
hx = g.hexs


def _p(*codes):
    return tuple(hx(c) for c in codes)


# листва и хвоя: основной, светлее, темнее, «чужой» тон (редкая розетка), на просвет (край кроны на солнце) — sRGB.
# Основные — коды визуального стиля §4 (хвоя #3E6B4A, листва берёзы #9BBF6A), их не трогаем; тёмный тон и «чужой»
# с 30.11 дальше от основного: на образцах у кроны много тени и разброса, светлое — только на солнечном боку.
_PINE = _p("#4F7A4E", "#628A55", "#36593E", "#6C8049", "#8AAA68")
_SPRUCE = _p("#3E6B4A", "#4A7552", "#294A36", "#4F6A47", "#6E9762")
LEAF = {
    "birch": {"spring": _p("#A6CB6B", "#BAD77E", "#7FA552", "#C3D57A", "#DCEB9E"),
              "summer": _p("#9BBF6A", "#B0CC79", "#6E994C", "#B2B95E", "#D2E294"),
              "autumn": _p("#D8A63F", "#E8C55E", "#B97A33", "#B3AE4E", "#F2D77E")},
    "rowan": {"spring": _p("#93B663", "#A3C26F", "#6E964E", "#A5B862", "#CBDE90"),
              "summer": _p("#86A85C", "#97B567", "#628848", "#9AA95A", "#C2D688"),
              "autumn": _p("#BC5430", "#CC6E36", "#8A3226", "#C9893B", "#E59A5A")},
    "bush": {"spring": _p("#6C8E4E", "#7C9C58", "#52753F", "#869A52", "#ACC47A"),
             "summer": _p("#5F8048", "#6E8E4F", "#476638", "#7A8C47", "#A2BA70"),
             "autumn": _p("#9C5A34", "#B07A3A", "#76402A", "#8E8A44", "#D09A5A")},
    "pine": {s: _PINE for s in SEASONS},
    "spruce": {s: _SPRUCE for s in SEASONS},
}
BARK = {k: hx(v) for k, v in {
    "birch": "#E6E2D8", "birch_grey": "#CDC7BC", "birch_mid": "#79716A", "birch_dark": "#3A3531",
    "birch_twig": "#6E534B", "mark": "#2B2725",
    "pine_low": "#6B5A4B", "pine_low2": "#5A4A3E", "pine_high": "#C27A45", "pine_high2": "#D49460",
    "spruce": "#5B4C42", "spruce2": "#4B3E36", "spruce_top": "#4E5E44",
    "rowan": "#80766D", "rowan2": "#6D645C", "bush": "#6E6052", "dead": "#8A8178", "dead2": "#6F675F"}.items()}
TWIG = {k: hx(v) for k, v in {"birch": "#5F4A45", "rowan": "#5A4B42", "bush": "#635548"}.items()}
BERRY = {k: hx(v) for k, v in {"spring": "#EDE6D6", "summer": "#D58A3A", "autumn": "#B8272B",
                                "winter": "#9E2328"}.items()}     # весной — цветки, летом — рыжие, осенью — красные
FLUTTER = {"birch": 1.0, "rowan": 0.85, "bush": 0.75, "pine": 0.45, "spruce": 0.35}


def cl(x, a=0.0, b=1.0):
    return a if x < a else (b if x > b else x)


def sstep(a, b, x):
    t = cl((x - a) / (b - a))
    return t * t * (3.0 - 2.0 * t)


def shade(col, f):
    return tuple(min(1.0, c * f) for c in col)


def mix(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def bez(p0, p1, p2, t):
    return p0.lerp(p1, t).lerp(p1.lerp(p2, t), t)


def _ico():
    """Икосаэдр: 12 вершин, 20 граней наружу — ком листвы (сглаженный, с неровным краем)."""
    q = (1.0 + 5.0 ** 0.5) / 2.0
    V = [Vector(v).normalized() for v in ((-1, q, 0), (1, q, 0), (-1, -q, 0), (1, -q, 0), (0, -1, q), (0, 1, q),
                                          (0, -1, -q), (0, 1, -q), (q, 0, -1), (q, 0, 1), (-q, 0, -1), (-q, 0, 1))]
    F = ((0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6),
         (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10),
         (8, 6, 7), (9, 8, 1))
    out = []
    for a, b, c in F:
        n = (V[b] - V[a]).cross(V[c] - V[a])
        out.append((a, b, c) if n.dot(V[a] + V[b] + V[c]) > 0 else (a, c, b))
    return [tuple(v) for v in V], out


ICO_V, ICO_F = _ico()



# ---------------------------------------------------------------- дерево: потоки случайных чисел, ветер
class Tree:
    """Общее у одного дерева: сетка, свои потоки случайных чисел, ветер, палитра сезона."""

    def __init__(self, mb, x, y, H, rng, season, kind):
        self.mb, self.x, self.y, self.H, self.kind = mb, x, y, H, kind
        self.season = season if season in SEASONS else "summer"
        if not hasattr(mb, "wind"):
            mb.wind = []
        s = [rng.getrandbits(32) for _ in range(6)]
        self.rs = random.Random(s[0])      # ствол и ветви — одни и те же во все сезоны
        self.rl = random.Random(s[1])      # листва и хвоя: места, размеры, оттенки
        self.rt = random.Random(s[2])      # зимние веточки
        self.rb = random.Random(s[3])      # кора: оттенки по вершинам
        self.rf = random.Random(s[4])      # ягоды
        self.ru = random.Random(s[5])      # сдвиги развёртки
        self.size = cl(0.15 + 0.85 * H / 24.0)
        self.phase = self.rs.random()
        self.R, self.k_out = 0.3 * H, 0.25
        self.bare = self.season == "winter" and kind in ("birch", "rowan", "bush")
        self.pal = None if self.bare else LEAF[kind][self.season]
        self.smooth = True                 # False — грани без сглаживания (зимние веточки: снег на них не ляжет)

    def sway(self, p, extra=0.0):
        """Качание: растёт с высотой (доля роста в степени 1,4), к концам ветвей; помнит рост дерева."""
        z = cl(max(0.0, p[2]) / self.H)
        rh = cl(math.hypot(p[0] - self.x, p[1] - self.y) / max(self.R, 0.3))
        return cl(self.size * (z ** 1.4 + self.k_out * rh * z + extra))

    def v(self, p, col, sw, fl, ph):
        self.mb.wind.append((round(cl(sw), 4), round(cl(fl), 4), round(ph % 1.0, 4)))
        return self.mb.v(p, col)

    def f(self, idx, uv):
        self.mb.f(*idx, uv=uv, smooth=self.smooth)

    def leaf_col(self):
        """Свой оттенок кома: между тёмным и светлым вариантом, изредка «чужой» тон. Чисел берётся всегда
        поровну — летом и осенью у кома одно место и один размер."""
        u, w, o = self.rl.random(), self.rl.random(), self.rl.random()
        base, light, dark, odd, _ = self.pal
        c = mix(dark, base, 2.0 * u) if u < 0.5 else mix(base, light, 2.0 * u - 1.0)
        return mix(c, odd, 0.6 + 0.4 * w) if o < 0.1 else c


def outward(T, p):
    d = Vector((p[0] - T.x, p[1] - T.y, 0.0))
    return d.normalized() if d.length > 1e-6 else Vector((1.0, 0.0, 0.0))


# ---------------------------------------------------------------- трубки и развёртка коры
def reps(nu, circ, strip):
    """Сколько раз полоса коры обходит ствол по кругу: ближе всего к её ширине, и чтобы nu делилось."""
    want = max(1e-3, circ / bk.period(strip))
    return min((k for k in range(1, nu + 1) if nu % k == 0), key=lambda k: abs(math.log(k / want)))


def skin(T, rings, cen, per, tip, tip_p, strip_of, nu, kk):
    """Грани между кольцами (по nu вершин) и острый конец tip; развёртка коры на полосы листа vbark.
    strip_of(i, j) — полоса для граней от кольца i; kk — повторов полосы по кругу; per — длина окружности колец.
    Вдоль оси точек листа на метр столько же, сколько по кругу: шаг U идёт от окружности кольца."""
    n_r = len(rings)
    rows_ = range(n_r if tip is not None else n_r - 1)
    U = {}
    for s in sorted({strip_of(i, j) for i in rows_ for j in range(nu)}):
        k = kk.get(s, 1)
        acc = [T.ru.random()]
        for i in range(1, n_r):
            asp = max(0.2, 0.5 * (per[i] + per[i - 1]) / k / bk.period(s))
            acc.append(acc[-1] + (cen[i] - cen[i - 1]).length / (asp * bk.T_BARK))
        if tip is not None:
            asp = max(0.2, 0.5 * per[-1] / k / bk.period(s))
            acc.append(acc[-1] + (tip_p - cen[-1]).length / (asp * bk.T_BARK))
        U[s] = acc
    for i in rows_:
        A = rings[i]
        for j in range(nu):
            s = strip_of(i, j)
            m = nu // kk.get(s, 1)
            jl = j % m
            v0, v1 = bk.v_uv(s, jl / m), bk.v_uv(s, (jl + 1) / m)
            ua, ub = U[s][i], U[s][i + 1]
            jn = (j + 1) % nu
            if i == n_r - 1:
                T.f((A[j], A[jn], tip), ((ua, v0), (ua, v1), (ub, 0.5 * (v0 + v1))))
            else:
                B = rings[i + 1]
                T.f((A[j], A[jn], B[jn], B[j]), ((ua, v0), (ua, v1), (ub, v1), (ub, v0)))


def frames(pts):
    """Касательные и опорные векторы вдоль ломаной — перенос без кручения."""
    n = len(pts)
    tans = []
    for i in range(n):
        d = pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]
        tans.append(d.normalized() if d.length > 1e-9 else UP.copy())
    ref = UP if abs(tans[0].z) < 0.9 else Vector((1.0, 0.0, 0.0))
    u = ref.cross(tans[0]).normalized()
    us = []
    for t in tans:
        u = u - t * u.dot(t)
        if u.length < 1e-9:
            u = (UP if abs(t.z) < 0.9 else Vector((1.0, 0.0, 0.0))).cross(t)
        u = u.normalized()
        us.append(u.copy())
    return tans, us


def tube(T, pts, rads, nu, cols, sws, fls, ph, strip, ridge=False):
    """Ветвь, сук, веточка: трубка по точкам pts с радиусами rads (последний 0 — острый конец)."""
    tans, us = frames(pts)
    if ridge:      # одно ребро кольца — вверх: грани трубки смотрят вбок и вниз, вверх ни одна (снег не держат)
        for i, t in enumerate(tans):
            up_p = UP - t * UP.dot(t)
            if up_p.length > 1e-3:
                us[i] = up_p.normalized()
    rings, cen, per = [], [], []
    tip = tip_p = None
    for i, p in enumerate(pts):
        if i == len(pts) - 1 and rads[i] <= 1e-6:
            tip, tip_p = T.v(p, cols[i], sws[i], fls[i], ph), p
            break
        w = tans[i].cross(us[i])
        rings.append([T.v(p + (us[i] * math.cos(TAU * j / nu) + w * math.sin(TAU * j / nu)) * rads[i],
                          cols[i], sws[i], fls[i], ph) for j in range(nu)])
        cen.append(p)
        per.append(TAU * rads[i])
    skin(T, rings, cen, per, tip, tip_p, lambda i, j: strip, nu, {strip: 1})


# ---------------------------------------------------------------- ствол
def ring_z(h, step, grow):
    """Высоты колец ствола: от −0,4 м (в землю) до h, внизу чаще (там кора видна ближе всего)."""
    zs, z = [-0.4, 0.0], 0.0
    while True:
        z += step + grow * z
        if z >= h - 0.5 * step:
            break
        zs.append(z)
    zs.append(h)
    return zs


class Stem:
    """Ствол: ось с лёгкой кривизной и наклоном, сбег к верху, комель с корневыми лапами у земли."""

    def __init__(self, T, x, y, h, r0, r_top=0.15, bend=0.012, lean=0.012, lean_dir=None, flare=0.45, lobes=5,
                 lobe=0.12, top=0.3, taper=0.85):
        rs = T.rs
        self.x, self.y, self.h, self.r0, self.r_top, self.top = x, y, h, r0, r_top, top
        self.taper = taper               # сбег: больше 1 — ствол держит толщину выше, к макушке тоньше быстрее
        a = rs.uniform(0.0, TAU) if lean_dir is None else lean_dir
        self.lx, self.ly = lean * math.cos(a), lean * math.sin(a)
        self.bends = [(bend * h * rs.uniform(0.4, 1.0), rs.uniform(0.7, 1.8), rs.uniform(0.0, TAU),
                       rs.uniform(0.0, TAU)) for _ in range(2)]
        self.flare, self.fz = flare, 0.35 + 2.5 * r0
        self.lobes, self.lobe, self.lph = lobes, lobe, rs.uniform(0.0, TAU)

    def center(self, z):
        zz = max(0.0, z)
        t = zz / self.h
        cx, cy = self.x + self.lx * zz, self.y + self.ly * zz
        for amp, f, ph, az in self.bends:
            s = amp * t * math.sin(math.pi * f * t + ph)
            cx += s * math.cos(az)
            cy += s * math.sin(az)
        return Vector((cx, cy, z))

    def radius(self, z, th=None):
        zz = max(0.0, z)
        r = self.r0 * (1.0 - (1.0 - self.r_top) * min(1.0, zz / self.h) ** self.taper)
        r *= 1.0 + self.flare * math.exp(-zz / self.fz)
        if th is not None and self.lobe > 0.0:
            r *= 1.0 + self.lobe * math.cos(self.lobes * th + self.lph) * math.exp(-zz / (0.6 * self.fz))
        return r

    def build(self, T, zs, nu, col_of, strip_of, kk, top_col):
        rings, cen, per = [], [], []
        self.zs, self.nu, self.rp = list(zs), nu, []
        for z in zs:
            c = self.center(z)
            sw = T.sway((self.x, self.y, z))
            ring, pos = [], []
            for j in range(nu):
                th = TAU * j / nu
                r = self.radius(z, th)
                q = Vector((c.x + r * math.cos(th), c.y + r * math.sin(th), z))
                ring.append(T.v(q, col_of(z, j), sw, 0.0, T.phase))
                pos.append(q)
            rings.append(ring)
            self.rp.append(pos)
            cen.append(c)
            per.append(TAU * self.radius(z))
        zt = self.h + self.top
        tip_p = self.center(zt)
        tip = T.v(tip_p, top_col, T.sway((self.x, self.y, zt)), 0.0, T.phase)
        skin(T, rings, cen, per, tip, tip_p, strip_of, nu, kk)

    def surf(self, z, a):
        """Точка на гранях ствола (а не на круге): высота z, угол a."""
        zs = self.zs
        i = max(0, min(len(zs) - 2, bisect.bisect_right(zs, z) - 1))
        f = cl((z - zs[i]) / (zs[i + 1] - zs[i]))
        q = (a % TAU) / (TAU / self.nu)
        j = int(q) % self.nu
        jn, gq = (j + 1) % self.nu, q - math.floor(q)
        A = self.rp[i][j].lerp(self.rp[i][jn], gq)
        B = self.rp[i + 1][j].lerp(self.rp[i + 1][jn], gq)
        return A.lerp(B, f)

    def dash(self, T, z, th, w, hh, col, strip="birch"):
        """Чёрная метка на бересте поперёк ствола: лежит на гранях в 3 мм над корой — видна и без листа фактуры,
        и издали; за край ствола не торчит."""
        half = 0.5 * w / self.radius(z, th)
        step = TAU / self.nu
        angs = ([th - half] + [k * step for k in range(int(math.floor((th - half) / step)) + 1,
                                                       int(math.ceil((th + half) / step)))] + [th + half])
        rows_ = []
        for zz in (z - 0.5 * hh, z + 0.5 * hh):
            c = self.center(zz)
            sw = T.sway((self.x, self.y, zz))
            row = []
            for a in angs:
                p = self.surf(zz, a)
                nrm = Vector((p.x - c.x, p.y - c.y, 0.0))
                row.append(T.v(p + nrm.normalized() * 0.003, col, sw, 0.0, T.phase))
            rows_.append(row)
        u0, v0 = T.ru.random(), bk.v_uv(strip, T.ru.random())
        uv = ((u0, v0), (u0 + 1e-3, v0), (u0 + 1e-3, v0 + 1e-3), (u0, v0 + 1e-3))
        for k in range(len(angs) - 1):
            T.f((rows_[0][k], rows_[0][k + 1], rows_[1][k + 1], rows_[1][k]), uv)


class Limb:
    """Ось ветви: точки, радиусы, фаза; at(t) — точка и направление на доле длины t."""

    def __init__(self, pts, rads, ph):
        self.pts, self.rads, self.ph = pts, rads, ph
        self.acc = [0.0]
        for a, b in zip(pts, pts[1:]):
            self.acc.append(self.acc[-1] + (b - a).length)
        self.L = self.acc[-1]

    def _seg(self, t):
        s = cl(t) * self.L
        for i in range(1, len(self.pts)):
            if s <= self.acc[i] or i == len(self.pts) - 1:
                ln = self.acc[i] - self.acc[i - 1]
                return i, (cl((s - self.acc[i - 1]) / ln) if ln > 1e-9 else 0.0)

    def at(self, t):
        i, f = self._seg(t)
        a, b = self.pts[i - 1], self.pts[i]
        d = b - a
        return a.lerp(b, f), (d.normalized() if d.length > 1e-9 else UP.copy())

    def radius(self, t):
        i, f = self._seg(t)
        return self.rads[i - 1] + (self.rads[i] - self.rads[i - 1]) * f


def limb(T, p0, tip, lift, rb, nu, cols, strip, fl_tip=0.3, rng=None):
    """Ветвь дугой от p0 к tip (середина приподнята на lift долей длины), конец острый."""
    L = (tip - p0).length
    mid = p0.lerp(tip, 0.5) + UP * (lift * L)
    pts = [bez(p0, mid, tip, t) for t in (0.0, 0.34, 0.68, 1.0)]
    rads = [rb, rb * 0.62, rb * 0.32, 0.0]
    ph = (rng or T.rs).random()
    tube(T, pts, rads, nu, cols, [T.sway(p) for p in pts], [0.0, fl_tip / 6.0, fl_tip / 2.0, fl_tip], ph, strip)
    return Limb(pts, rads, ph)


def twig(T, lb, t, rng, ang, length, up, col, strip="birch", fl=0.3, nu=3, rmin=0.012, ridge=False):
    """Веточка от ветви lb на доле t: в сторону на угол ang от её направления, вверх на up долей длины."""
    p, d = lb.at(t)
    side = d.cross(UP)
    side = side.normalized() if side.length > 1e-6 else Vector((1.0, 0.0, 0.0))
    dirv = (d * math.cos(ang) + side * math.sin(ang)).normalized()
    tip = p + dirv * length + UP * (up * length)
    pts = [p, p.lerp(tip, 0.5) + UP * (0.1 * length), tip]
    r = max(rmin, 0.55 * lb.radius(t))
    rads = [r, 0.55 * r, 0.0]
    ph = rng.random()
    tube(T, pts, rads, nu, [col] * 3, [T.sway(q) for q in pts], [0.3 * fl, 0.6 * fl, fl], ph, strip, ridge=ridge)
    return Limb(pts, rads, ph)


def stubs(T, st, n, z0, z1, L0, L1, strip):
    """Сухие сучья на стволе ниже живой кроны (ель, сосна): тонкие, серые, чуть вниз."""
    rs = T.rs
    for _ in range(n):
        z = rs.uniform(z0, max(z0 + 0.1, z1))
        a = rs.uniform(0.0, TAU)
        L = rs.uniform(L0, L1)
        dh = Vector((math.cos(a), math.sin(a), 0.0))
        p0 = st.center(z) + dh * (0.5 * st.radius(z))
        dirv = (dh + UP * rs.uniform(-0.35, 0.05)).normalized()
        pts = [p0, p0 + dirv * (0.55 * L) - UP * (0.04 * L), p0 + dirv * L - UP * (0.12 * L)]
        r = 0.016 + 0.012 * L
        col = mix(BARK["dead"], BARK["dead2"], rs.random())
        tube(T, pts, [r, 0.6 * r, 0.0], 3, [col] * 3, [T.sway(p) for p in pts], [0.0, 0.08, 0.15], rs.random(), strip)


# ---------------------------------------------------------------- листва
class Crown:
    """Объём кроны — эллипсоид: у кома глубина и низ кроны темнее, солнечный бок светлее, край кроны на солнце —
    светлее и теплее (лист на просвет)."""

    def __init__(self, cx, cy, cz, ax, az, rim, k_rim=0.42):
        self.c = Vector((cx, cy, cz))
        self.ax, self.az = max(ax, 0.2), max(az, 0.2)
        self.rim, self.k_rim = rim, k_rim

    def normal(self, p):
        """Нормаль эллипсоида кроны в точке p: куда смотрит листва у края."""
        q = Vector(((p.x - self.c.x) / self.ax ** 2, (p.y - self.c.y) / self.ax ** 2, (p.z - self.c.z) / self.az ** 2))
        return q.normalized() if q.length > 1e-9 else UP.copy()

    def shade(self, p, d, col):
        q = Vector(((p.x - self.c.x) / self.ax, (p.y - self.c.y) / self.ax, (p.z - self.c.z) / self.az))
        rho = q.length
        n = q / rho if rho > 1e-6 else UP
        f = 0.40 + 0.60 * sstep(0.15, 1.0, rho)             # глубина кроны темнее (по образцам — густая тень)
        f *= 0.80 + 0.25 * (n.dot(d) + 1.0) / 2.0           # бок кома, что смотрит внутрь кроны, темнее
        f *= 0.76 + 0.34 * cl((q.z + 1.0) / 2.0)            # низ кроны темнее, верх светлее
        f *= 0.90 + 0.15 * (d.z + 1.0) / 2.0                # низ кома темнее
        m = n + d
        m = m.normalized() if m.length > 1e-6 else d
        s = m.dot(SUN)
        f *= 1.0 + 0.10 * s                                 # солнечный бок светлее
        c = shade(col, min(f, 1.25))
        if self.rim is None:
            return c
        return mix(c, self.rim, self.k_rim * sstep(0.75, 1.05, rho) * max(0.0, s) ** 1.3)


class Berry:
    """Гроздь ягод: верх светлее, низ темнее."""

    def shade(self, p, d, col):
        return shade(col, 0.72 + 0.4 * (d.z + 1.0) / 2.0)


def clump(T, crown, c, rx, rz, col, fl, ph, sw, strip="leaf", jit=0.06, face=None):
    """Ком листвы (или пучок хвои, гроздь): икосаэдр с неровным краем (каждая четвёртая вершина — бугор), свой
    поворот; качается целиком.
    Лист ложится на ком проекцией по его осям (сверху, сбоку, спереди): грани, что смотрят в одну сторону,
    берут лист без шва; плотность — bk.MM мм на точку, ком крупнее полосы — реже. face — куда смотрит лицо кома (наружу кроны):
    грани лица берут лист одной проекцией, без швов (иначе ком читается гранёным); изнанка — по осям."""
    rl = T.rl
    rot = rl.uniform(0.0, TAU)
    cr, sr = math.cos(rot), math.sin(rot)
    ids, L = [], []
    for dx, dy, dz in ICO_V:
        j = 1.0 + rl.uniform(-jit, jit) + (0.14 if rl.random() < 0.25 else 0.0)
        lx, ly, lz = dx * rx * j, dy * rx * j, dz * rz * j
        p = Vector((c[0] + lx * cr - ly * sr, c[1] + lx * sr + ly * cr, c[2] + lz))
        ids.append(T.v(p, crown.shade(p, Vector((dx * cr - dy * sr, dx * sr + dy * cr, dz)), col), sw, fl, ph))
        L.append((lx, ly, lz))
    r0, n = bk.rows(strip)
    e = 2.0 * max(rx, rz) * (1.14 + jit)
    mpp = max(bk.MM / 1000.0, e / (0.96 * n))
    u0 = T.ru.random()
    v0 = T.ru.uniform(0.0, max(0.0, n - e / mpp - 1.0))
    if face is not None:
        fn = face.normalized()
        pu, pw = _basis(fn, 0.0)
        Wl = [Vector((q[0] * cr - q[1] * sr, q[0] * sr + q[1] * cr, q[2])) for q in L]
    for a, b, k in ICO_F:
        A, B, C = L[a], L[b], L[k]
        nx = (B[1] - A[1]) * (C[2] - A[2]) - (B[2] - A[2]) * (C[1] - A[1])
        ny = (B[2] - A[2]) * (C[0] - A[0]) - (B[0] - A[0]) * (C[2] - A[2])
        nz = (B[0] - A[0]) * (C[1] - A[1]) - (B[1] - A[1]) * (C[0] - A[0])
        if face is not None and ((nx * cr - ny * sr) * fn.x + (nx * sr + ny * cr) * fn.y + nz * fn.z
                                 > 0.3 * math.sqrt(nx * nx + ny * ny + nz * nz)):
            uv = tuple((u0 + (Wl[i].dot(pu) + 0.5 * e) / (mpp * bk.W),
                        1.0 - (r0 + v0 + (Wl[i].dot(pw) + 0.5 * e) / mpp) / bk.H) for i in (a, b, k))
        else:
            ax_ = max(range(3), key=lambda i: abs((nx, ny, nz)[i]))
            iu, iv = ((1, 2), (0, 2), (0, 1))[ax_]
            du = u0 + 0.17 * ax_
            uv = tuple((du + (q[iu] + 0.5 * e) / (mpp * bk.W), 1.0 - (r0 + v0 + (q[iv] + 0.5 * e) / mpp) / bk.H)
                       for q in (A, B, C))
        T.f((ids[a], ids[b], ids[k]), uv)


def _basis(n, rot):
    """Два вектора в плоскости с нормалью n, повёрнутые на угол rot; (u, w, n) — правая тройка."""
    a = n.orthogonal().normalized()
    b = n.cross(a)
    u = a * math.cos(rot) + b * math.sin(rot)
    return u, n.cross(u)


def _planar_uv(T, strip, ev):
    """Плоская развёртка куска на полосу strip листа vbark: x — вдоль полосы (по ширине лист повторяется без шва,
    длина любая), y — поперёк, от −ev/2 до ev/2: кусок ложится в высоту полосы (шире полосы — точек на метр
    меньше). Сдвиг по листу у каждого куска свой."""
    r0, n = bk.rows(strip)
    mpp = max(bk.MM / 1000.0, ev / (0.96 * n))
    u0 = T.ru.random()
    v0 = T.ru.uniform(0.0, max(0.0, n - ev / mpp - 1.0))
    return lambda x, y: (u0 + x / (mpp * bk.W), 1.0 - (r0 + v0 + (y + 0.5 * ev) / mpp) / bk.H)


def _face_out(T, items, out):
    """Грань из пар (вершина, uv) лицом в сторону out: смотрит не туда — обход наоборот."""
    V = T.mb.V
    a, b, c = (V[items[k][0]] for k in range(3))
    if (b - a).cross(c - a).dot(out) < 0.0:
        items = items[::-1]
    T.f(tuple(i for i, _ in items), tuple(uv for _, uv in items))


def shell(T, crown, c, n, r, col, fl, ph, sw, lobes=6, notch=0.76, cup=0.55, strip="leaf"):
    """Розетка листвы (или звезда хвои): купол с рваным краем — lobes лопастей и вырезы между ними (notch — во
    сколько раз вырез ближе к середине), край отогнут назад на cup·r (листва — круглый ком снаружи, как чешуя
    на кроне, а не плоская звезда: плоские звёзды на пробе читались бумажными листьями), длина и угол лопастей
    вразброс. Лицом
    по n (наружу кроны и к небу), изнанку видно (шейдер игры — cull_disabled). Веер из 2·lobes граней, плоская
    развёртка по своим осям — без швов. Качается целиком (одно sway на розетку), край дрожит сильнее середины."""
    rl = T.rl
    n = n.normalized() if n.length > 1e-9 else UP.copy()
    u, w = _basis(n, rl.uniform(0.0, TAU))
    uvf = _planar_uv(T, strip, 2.3 * r)
    k = 2 * lobes
    ring = []
    for i in range(k):
        th = TAU * (i + rl.uniform(-0.22, 0.22)) / k
        rho = rl.uniform(0.8, 1.12) if i % 2 == 0 else notch * rl.uniform(0.8, 1.15)
        lx, ly = math.cos(th) * rho * r, math.sin(th) * rho * r
        p = c + u * lx + w * ly + n * (r * (rl.uniform(-0.07, 0.07) - cup * rho * rho))
        d = (u * math.cos(th) + w * math.sin(th)) * 0.8 + n * 0.6
        ring.append((T.v(p, crown.shade(p, d.normalized(), col), sw, fl * (0.7 + 0.3 * rho), ph), uvf(lx, ly)))
    mid = c + n * (0.22 * r)
    m = (T.v(mid, crown.shade(mid, n, col), sw, 0.55 * fl, ph), uvf(0.0, 0.0))
    for i in range(k):
        _face_out(T, (m, ring[i], ring[(i + 1) % k]), n)


def curtain(T, crown, p, o, L, wd, col, fl, ph, strip="leaf"):
    """Плакучая прядь берёзы: лента листвы висит от конца ветви вниз на L, шириной wd; край волной (торчат концы
    веточек), книзу уже и острее, низ чуть отходит наружу. Лицом наружу кроны (o); книзу качается сильнее
    (sway растёт по пряди), дрожит вся."""
    rl = T.rl
    o = Vector((o.x, o.y, 0.0))
    o = o.normalized() if o.length > 1e-6 else Vector((1.0, 0.0, 0.0))
    side = UP.cross(o)
    uvf = _planar_uv(T, strip, 1.4 * wd)
    rows_ = []
    for k in range(4):
        s = k / 4.0
        cen = p + o * (L * (0.04 * s + 0.12 * s * s)) - UP * (L * s) + side * (wd * rl.uniform(-0.06, 0.06))
        half = 0.5 * wd * (0.55 + 0.45 * math.sin(math.pi * (0.2 + 0.8 * s))) * (1.18 if k % 2 else 0.88)
        sw = T.sway(cen, 0.05 * k)
        row = []
        for dx, back in ((-1.0, -0.2), (0.0, 0.1), (1.0, -0.2)):
            hx_ = dx * half * rl.uniform(0.85, 1.12)
            q = cen + side * hx_ + o * (back * half)
            d = (o + side * (0.5 * dx) - UP * 0.2).normalized()
            row.append((T.v(q, crown.shade(q, d, col), sw, fl, ph), uvf(L * s, hx_)))
        rows_.append(row)
    tp = p + o * (0.16 * L) - UP * L
    tip = (T.v(tp, crown.shade(tp, o, col), T.sway(tp, 0.2), fl, ph), uvf(L, 0.0))
    for k in range(3):
        A, B = rows_[k], rows_[k + 1]
        for a in range(2):
            _face_out(T, (A[a], A[a + 1], B[a + 1], B[a]), o)
    A = rows_[-1]
    for a in range(2):
        _face_out(T, (A[a], A[a + 1], tip), o)


def leaves_on(T, crown, lb, n, t0, rc, fl, flat=1.0, up=0.15, out=0.25, strip="leaf", fringe=0.5):
    """n комьев по ветви lb от доли t0 до конца: вокруг оси, чуть наружу и вверх; к концу крупнее. Ком бугристый,
    лицом наружу кроны и к небу (лист на лицо — без швов); у доли fringe комьев из лица торчит розетка — рваный
    край кроны (лопасти выходят за ком)."""
    rl = T.rl
    for k in range(n):
        t = t0 + (1.0 - t0) * (k + rl.random()) / n
        p, d = lb.at(t)
        side = d.cross(UP)
        side = side.normalized() if side.length > 1e-6 else Vector((1.0, 0.0, 0.0))
        up2 = side.cross(d).normalized()
        a = rl.uniform(0.0, TAU)
        c = (p + (side * math.cos(a) + up2 * math.sin(a)) * (rc * rl.uniform(0.25, 0.75))
             + outward(T, p) * (out * rc) + UP * (up * rc))
        r = rc * rl.uniform(0.75, 1.2) * (0.8 + 0.3 * t)
        ph = (lb.ph + 0.35 * rl.random()) % 1.0
        nrm = (crown.normal(c) + UP * 0.3 + Vector((rl.uniform(-0.3, 0.3), rl.uniform(-0.3, 0.3),
                                                     rl.uniform(-0.2, 0.2)))).normalized()
        clump(T, crown, c, r, r * flat * rl.uniform(0.85, 1.05), T.leaf_col(), fl, ph, T.sway(c), strip, jit=0.12,
              face=nrm)
        if rl.random() < fringe:
            shell(T, crown, c + nrm * (0.72 * r), nrm, 0.55 * r, T.leaf_col(), fl, ph, T.sway(c), lobes=5,
                  notch=0.62, cup=0.4, strip=strip)


def pad(T, crown, c, R, fl, ph, lean):
    """Лапа хвои сосны на конце ветви: внутри тёмный приплюснутый ком, сверху и по краю — звёзды хвои, концы
    отогнуты вниз, вразброс (щетинистый рваный край, как на «Ржи» Шишкина); клонится наружу (lean), качается
    целиком."""
    rl = T.rl
    sw = T.sway(c)
    clump(T, crown, c - UP * (0.08 * R), 0.85 * R, 0.36 * R, shade(T.leaf_col(), 0.72), 0.5 * fl, ph, sw, "needle",
          jit=0.2, face=UP)
    a0 = rl.uniform(0.0, TAU)
    for k in range(3):
        a = a0 + TAU * (k + rl.uniform(-0.2, 0.2)) / 3.0
        dh = Vector((math.cos(a), math.sin(a), 0.0))
        q = c + dh * (R * rl.uniform(0.6, 0.75)) + UP * (R * rl.uniform(0.0, 0.08))
        shell(T, crown, q, UP + dh * rl.uniform(0.6, 1.0) + lean * 0.3, R * rl.uniform(0.32, 0.42),
              shade(T.leaf_col(), 0.9), fl, ph, sw, lobes=7, notch=0.45, cup=0.42, strip="needle")
    q = c + UP * (0.2 * R)
    shell(T, crown, q, UP + lean * 0.3, 0.45 * R, shade(T.leaf_col(), 0.95), fl, ph, sw, lobes=7, notch=0.45,
          cup=0.36, strip="needle")


def crooked(T, p0, tip, rb, nu, cols, strip, fl_tip=0.2, kink=0.10):
    """Ветвь сосны: не дуга, а ломаная с коленами (как у старой сосны), конец острый."""
    rs = T.rs
    d = tip - p0
    L = d.length
    side = d.cross(UP)
    side = side.normalized() if side.length > 1e-6 else Vector((1.0, 0.0, 0.0))
    pts = [p0]
    for t in (0.34, 0.68):
        pts.append(p0 + d * t + side * (rs.uniform(-kink, kink) * L) + UP * (rs.uniform(-0.5, 1.0) * kink * L))
    pts.append(tip)
    rads = [rb, rb * 0.66, rb * 0.36, 0.0]
    ph = rs.random()
    tube(T, pts, rads, nu, cols, [T.sway(p) for p in pts], [0.0, fl_tip / 6.0, fl_tip / 2.0, fl_tip], ph, strip)
    return Limb(pts, rads, ph)


def crown_tips(T, rs, nb, cx, cy, cz, ax, az, top=0.82, span=1.42):
    """Концы главных ветвей — по поверхности кроны-эллипсоида, сверху вниз, по кругу золотым углом."""
    out = []
    for i in range(nb):
        zq = top - span * (i + rs.uniform(0.25, 0.75)) / nb
        ang = i * GOLD + rs.uniform(-0.35, 0.35)
        rq = math.sqrt(max(0.0, 1.0 - zq * zq)) * rs.uniform(0.82, 1.0)
        out.append((Vector((cx + ax * rq * math.cos(ang), cy + ax * rq * math.sin(ang), cz + az * zq)), ax * rq, zq))
    return out


# ---------------------------------------------------------------- породы
def birch(mb, x, y, H, rng, season="summer"):
    """Берёза: белый ствол; крона — широкий овал из розеток листвы на концах ветвей, между ними просветы, в них
    ветви и тёмная глубина; по краю висят плакучие пряди-ленты (у молодой короче). Зимой — голые ветви, густая
    дымка тонких веточек и тонкие пряди с нижних ветвей."""
    T = Tree(mb, x, y, H, rng, season, "birch")
    rs = T.rs
    young = H < 10.0
    h = 0.93 * H
    nu = 7 if young else 9
    st = Stem(T, x, y, h, 0.005 * H + 0.02, r_top=0.12, bend=0.010, lean=0.022 if young else 0.012,
              flare=0.40, lobes=4, lobe=0.10, top=0.04 * H, taper=1.0)      # 24 м — Ø 0,28 на 1,3 м
    zc0 = (0.30 if young else 0.34) * H
    ax = (0.26 if young else 0.24) * H * rs.uniform(0.92, 1.08)          # по образцам крона шире: 0,5 роста
    az = 0.5 * (H - zc0)
    cz = zc0 + az
    T.R, T.k_out = ax, 0.35
    crown = Crown(x, y, cz, ax, az, T.pal[4] if T.pal else None)
    zd = (0.45 if young else 1.3) * rs.uniform(0.85, 1.2)          # тёмный низ ствола
    zcol = [zd * rs.uniform(0.6, 1.4) for _ in range(nu)]          # граница тёмного низа неровная
    zsw = [zd * rs.uniform(1.3, 1.9) for _ in range(nu)]           # выше — береста с чечевичками
    rb_ = T.rb

    def col_of(z, j):
        w = rb_.random()
        dk = 1.0 - sstep(0.6 * zcol[j], 1.25 * zcol[j], z)
        return mix(mix(BARK["birch"], BARK["birch_grey"], 0.4 * w),
                   mix(BARK["birch_mid"], BARK["birch_dark"], 0.45 + 0.55 * w), dk)

    zs = ring_z(h, 0.20 if young else 0.25, 0.12)
    st.build(T, zs, nu, col_of, lambda i, j: "birch_base" if zs[i] < zsw[j] else "birch",
             {"birch": reps(nu, TAU * st.radius(1.5 if young else 3.0), "birch"),
              "birch_base": reps(nu, TAU * st.radius(0.4), "birch_base")},
             mix(BARK["birch"], BARK["birch_twig"], 0.6))
    z_top = min(zc0 + 2.0, 0.8 * h)
    for _ in range(int(0.5 * H)):                                   # крупные чёрные метки бересты
        z = zsw[0] + (z_top - zsw[0]) * rs.random() ** 1.3
        st.dash(T, z, rs.uniform(0.0, TAU),
                min(0.9 * TAU * st.radius(z) / nu, rs.uniform(0.10, 0.22) * (0.5 if young else 1.0)),
                rs.uniform(0.025, 0.06) * (0.6 if young else 1.0), BARK["mark"])
    cols_b = [mix(BARK["birch"], BARK["birch_twig"], t ** 0.8) for t in (0.0, 0.34, 0.68, 1.0)]
    limbs = []
    for tip, hd, zq in crown_tips(T, rs, 10 if young else 14, x, y, cz, ax, az):
        zb = min(h - 0.8, max(zc0 - 0.3, tip.z - hd * rs.uniform(0.8, 1.3)))
        p0 = st.center(zb)
        rb = min(0.55 * st.radius(zb), 0.016 * (tip - p0).length + 0.03)
        limbs.append(limb(T, p0, tip, 0.16, rb, 4 if young else 5, cols_b, "birch"))
    twig_col = mix(BARK["birch"], BARK["birch_twig"], 0.6)
    twigs = [twig(T, lb, rs.uniform(0.45, 0.7), rs, s * rs.uniform(0.6, 1.1), 0.35 * lb.L, 0.15, twig_col)
             for lb in limbs for s in ((1,) if young else (1, -1))]
    low = [lb for lb in limbs if lb.pts[-1].z < cz + 0.45 * az]     # с этих ветвей висят пряди
    rc = (0.30 + 0.02 * H) if young else (0.42 + 0.022 * H)
    fl = FLUTTER["birch"]
    if not T.bare:
        rl = T.rl
        for lb in limbs:
            leaves_on(T, crown, lb, 5, 0.42, rc, fl)
        for tw in twigs:
            leaves_on(T, crown, tw, 1, 0.75, 0.9 * rc, fl)
        for _ in range(2 if young else 3):                          # макушка
            a = rl.uniform(0.0, TAU)
            c = Vector((x + 0.5 * rc * math.cos(a), y + 0.5 * rc * math.sin(a), H - 0.9 * rc))
            clump(T, crown, c, 0.9 * rc, 0.95 * rc, T.leaf_col(), fl, rl.random(), T.sway(c), jit=0.12, face=UP)
        for lb in low:                                              # плакучие пряди — ленты листвы
            for _ in range(1 if young else 2):
                p, _ = lb.at(rl.uniform(0.7, 1.0))
                o = outward(T, p)
                curtain(T, crown, p + o * (0.2 * rc), o, rl.uniform(0.6, 1.0) * (0.9 + 0.1 * H),
                        rc * rl.uniform(0.7, 1.0), T.leaf_col(), fl, (lb.ph + 0.5 * rl.random()) % 1.0)
    else:                                                           # зима: голые ветви, дымка веточек, пряди
        rt = T.rt
        T.smooth = False                    # тонкое снег не держит: зимняя берёза у Левитана — бурая дымка
        w1 = [twig(T, lb, rt.uniform(0.5, 0.9), rt, s * rt.uniform(0.5, 1.2), 0.3 * lb.L, -0.1, TWIG["birch"],
                   fl=0.45, rmin=0.022, ridge=True) for lb in limbs + twigs for s in (1, -1)]
        for lb in w1:                                               # веточки на веточках — зимняя дымка кроны
            for s in (1, -1):
                twig(T, lb, rt.uniform(0.35, 0.85), rt, s * rt.uniform(0.5, 1.0), 0.5 * lb.L, -0.2, TWIG["birch"],
                     fl=0.5, rmin=0.02, ridge=True)
        for lb in low:
            for _ in range(2 if young else 3):
                p, _ = lb.at(rt.uniform(0.72, 1.0))
                o = outward(T, p)
                drop = rt.uniform(0.6, 1.0) * (1.2 + 0.07 * H)
                pts = [p, p + o * 0.25 - UP * (0.35 * drop), p + o * 0.38 - UP * (0.72 * drop), p + o * 0.45 - UP * drop]
                r = 0.02 if young else 0.03
                tube(T, pts, [r, 0.8 * r, 0.6 * r, 0.0], 3, [TWIG["birch"]] * 4,
                     [T.sway(q, 0.04 * k) for k, q in enumerate(pts)], [0.3, 0.4, 0.5, 0.5], rt.random(), "birch",
                     ridge=True)


def pine(mb, x, y, H, rng, season="summer"):
    """Сосна: высокий ствол — серо-бурый в бороздах внизу, рыжий вверху; сухие сучья; крона наверху — кривые рыжие
    ветви с коленами, на концах лапы хвои (тёмный ком, сверху и по краю звёзды хвои), между лапами просветы и
    ветви — как на «Ржи» и «Корабельной роще» Шишкина."""
    T = Tree(mb, x, y, H, rng, season, "pine")
    rs = T.rs
    h = 0.95 * H
    nu = 9
    st = Stem(T, x, y, h, 0.0055 * H + 0.011, r_top=0.16, bend=0.016, lean=0.010, flare=0.35, lobes=5, lobe=0.08,
              top=0.035 * H, taper=1.3)                                  # 28 м — Ø 0,34 на 1,3 м
    zc0 = rs.uniform(0.60, 0.68) * H
    ax = 0.17 * H * rs.uniform(0.9, 1.1)
    az = 0.5 * (H - zc0)
    T.R, T.k_out = ax, 0.18
    crown = Crown(x, y, zc0 + 1.05 * az, ax, az, T.pal[4])
    z1, z2 = H * rs.uniform(0.30, 0.38), H * rs.uniform(0.50, 0.58)      # серо-бурая кора внизу, рыжая вверху
    zsw = [z1 + (z2 - z1) * rs.uniform(0.3, 0.8) for _ in range(nu)]
    rb_ = T.rb

    def col_of(z, j):
        w = rb_.random()
        return mix(mix(BARK["pine_low"], BARK["pine_low2"], w), mix(BARK["pine_high"], BARK["pine_high2"], 0.6 * w),
                   sstep(z1, z2, z))

    zs = ring_z(h, 0.35, 0.09)
    st.build(T, zs, nu, col_of, lambda i, j: "pine_low" if zs[i] < zsw[j] else "pine_high",
             {"pine_low": reps(nu, TAU * st.radius(1.5), "pine_low"),
              "pine_high": reps(nu, TAU * st.radius(0.6 * H), "pine_high")}, BARK["pine_high"])
    stubs(T, st, rs.randint(8, 12), 0.18 * H, zc0 - 0.8, 0.4, 1.6, "pine_high")
    nb = rs.randint(8, 10)
    cols_b = [mix(BARK["pine_high"], BARK["pine_low2"], t) for t in (0.0, 0.34, 0.68, 1.0)]
    limbs = []
    for i in range(nb):
        zb = zc0 - 0.6 + (i + rs.uniform(0.2, 0.8)) / nb * (0.92 * H - zc0)
        u = cl((zb - zc0) / (H - zc0))
        ang = i * GOLD + rs.uniform(-0.4, 0.4)
        L = ax * rs.uniform(0.75, 1.05) * (1.05 - 0.5 * u * u)
        el = math.radians(rs.uniform(5.0, 22.0) + 28.0 * u)
        p0 = st.center(zb)
        dh = Vector((math.cos(ang), math.sin(ang), 0.0))
        tip = p0 + dh * (L * math.cos(el)) + UP * (L * math.sin(el) + 0.10 * L)
        limbs.append(crooked(T, p0, tip, min(0.5 * st.radius(zb), 0.02 * L + 0.04), 5, cols_b, "pine_high"))
    subs = [twig(T, lb, rs.uniform(0.45, 0.7), rs, s * rs.uniform(0.6, 1.0), 0.45 * lb.L, 0.18, BARK["pine_low2"],
                 strip="pine_high", fl=0.2) for lb in limbs for s in (1, -1, 0.25)]   # 0,25 — развилка у конца
    Rp = 0.55 + 0.034 * H                                           # лапа хвои: 28 м — около 3 м поперёк
    fl = FLUTTER["pine"]
    for lb in limbs:
        p = lb.pts[-1]
        pad(T, crown, p + UP * (0.15 * Rp), Rp * T.rl.uniform(0.9, 1.15), fl, lb.ph, outward(T, p))
    for tw in subs:
        p = tw.pts[-1]
        pad(T, crown, p + UP * (0.12 * Rp), Rp * T.rl.uniform(0.7, 0.9), fl, tw.ph, outward(T, p))
    for _ in range(2):                                              # макушка
        a = T.rl.uniform(0.0, TAU)
        c = Vector((x + 0.4 * Rp * math.cos(a), y + 0.4 * Rp * math.sin(a), H - 0.4 * Rp))
        pad(T, crown, c, 0.8 * Rp, fl, T.rl.random(), Vector((math.cos(a), math.sin(a), 0.0)))


def paw(T, st, z0, a, l, t_tier):
    """Еловая лапа: узкая, провисает, кончик тупой и чуть вверх. Сечение — крыша: конёк светлее, края свисают
    бахромой (висят веточки второго порядка, как у ели на снимках), по краю зубцы — концы веточек, испод тёмный
    (видна изнанка). У каждой лапы свой наклон и тон, молодые концы светлее. Хвоя — полоса needle листа vbark
    вдоль лапы; к концу лапа дрожит сильнее."""
    rl = T.rl
    col = T.leaf_col()
    ph = rl.random()
    roll = rl.uniform(-0.25, 0.25)
    ca, sa = math.cos(a), math.sin(a)
    fwd = Vector((ca, sa, 0.0))
    side0 = Vector((-sa, ca, 0.0))
    side = side0 * math.cos(roll) + UP * math.sin(roll)
    up_ = UP * math.cos(roll) - side0 * math.sin(roll)
    c0 = st.center(z0)
    r_in = 0.5 * st.radius(z0)
    e = -0.10 + 0.55 * t_tier                    # подъём у ствола: нижние лапы почти вбок, верхние вверх
    dr = 0.55 - 0.35 * t_tier                    # провис к концу
    W = min(0.42, 0.11 * l + 0.08)               # полуширина: лапа узкая, широкой её делают зубцы и бахрома
    fz = 0.66 + 0.34 * t_tier                    # нижние ярусы в тени (по образцам ель почти чёрная внизу)
    fs = 1.0 + 0.12 * (ca * SUN.x + sa * SUN.y)  # солнечный бок светлее
    uvf = _planar_uv(T, "needle", 3.0 * W)

    def axis(tt):
        d = r_in + l * tt
        return Vector((c0.x + ca * d, c0.y + sa * d, z0 + l * (e * tt - dr * tt * tt + 0.10 * tt ** 4)))

    ts, wfs = (0.0, 0.22, 0.45, 0.68, 0.88), (0.30, 0.80, 1.0, 0.86, 0.55)
    rows_, fresh = [], []
    for tt, wf in zip(ts, wfs):
        cp = axis(tt)
        w = W * wf * rl.uniform(0.9, 1.1)
        hang = (0.45 + 0.5 * tt) * w                                 # края свисают ниже к концу лапы
        base = shade(col, (0.55 + 0.45 * tt ** 0.7) * fz * fs * rl.uniform(0.9, 1.08))
        fr = mix(base, T.pal[4], 0.22 * sstep(0.5, 0.9, tt))         # молодые концы светлее
        fresh.append(fr)
        sw, fl = T.sway(cp), FLUTTER["spruce"] * tt ** 1.2
        pts = (cp + side * w - up_ * hang, cp + up_ * (0.22 * w), cp - side * w - up_ * hang)
        cols = (shade(fr, 0.78), shade(fr, 1.08), shade(fr, 0.78))
        rows_.append([(T.v(q, cc, sw, fl, ph), uvf(l * tt, yy)) for q, cc, yy in zip(pts, cols, (w, 0.0, -w))])
    tp = axis(1.0) + up_ * (0.1 * W)
    tip = (T.v(tp, shade(mix(col, T.pal[4], 0.3), 1.05), T.sway(tp), FLUTTER["spruce"], ph), uvf(l, 0.0))
    for i in range(len(ts) - 1):
        A, B = rows_[i], rows_[i + 1]
        _face_out(T, (A[0], B[0], B[1], A[1]), up_)
        _face_out(T, (A[1], B[1], B[2], A[2]), up_)
        tm = 0.5 * (ts[i] + ts[i + 1])
        cp, w = axis(tm), W * 0.5 * (wfs[i] + wfs[i + 1])
        cc = shade(mix(fresh[i], fresh[i + 1], 0.5), 0.66)
        sw, fl = T.sway(cp), FLUTTER["spruce"] * tm ** 1.2
        for sg, ia in ((1.0, 0), (-1.0, 2)):                         # зубцы: концы веточек торчат и свисают
            q = (cp + side * (sg * rl.uniform(1.2, 1.7) * w) - up_ * (rl.uniform(0.7, 1.2) * (0.8 + 0.5 * tm) * w)
                 + fwd * (rl.uniform(-0.02, 0.08) * l))
            _face_out(T, (A[ia], B[ia], (T.v(q, cc, sw, fl, ph), uvf(l * tm, sg * 1.45 * w))), up_ + side * (0.6 * sg))
    A = rows_[-1]
    _face_out(T, (A[0], tip, A[1]), up_)
    _face_out(T, (A[1], tip, A[2]), up_)


def core(T, st, z0, z1, R_of, col):
    """Тёмная сердцевина ели: конус внутри лап — сквозь ярусы видна густая тень, а не земля и не небо."""
    zs = [z0 + (z1 - z0) * k / 5.0 for k in range(6)]
    pts = [st.center(z) for z in zs]
    tube(T, pts, [R_of(z) for z in zs[:-1]] + [0.0], 7, [shade(col, 0.9 + 0.02 * k) for k in range(6)],
         [T.sway(p) for p in pts], [0.0] * 6, T.phase, "needle")


def spruce(mb, x, y, H, rng, season="summer"):
    """Ель: тёмный ствол, внизу сухие сучья; ярусы лап конусом, концы лап опущены, у верха лапы смотрят вверх."""
    T = Tree(mb, x, y, H, rng, season, "spruce")
    rs = T.rs
    h = 0.96 * H
    nu = 8
    st = Stem(T, x, y, h, 0.0055 * H + 0.012, r_top=0.10, bend=0.005, lean=0.006, flare=0.42, lobes=6, lobe=0.12,
              top=H - h, taper=1.1)                                      # 26 м — Ø 0,32 на 1,3 м
    zb = rs.uniform(0.07, 0.11) * H
    Rb = 0.17 * H * rs.uniform(0.92, 1.08)                             # по образцам конус шире: 0,34 роста
    T.R, T.k_out = Rb, 0.12
    rb_ = T.rb

    def col_of(z, j):
        return mix(mix(BARK["spruce"], BARK["spruce2"], rb_.random()), BARK["spruce_top"], sstep(H - 3.0, H, z))

    zs = ring_z(h, 0.5, 0.18)
    st.build(T, zs, nu, col_of, lambda i, j: "spruce", {"spruce": reps(nu, TAU * st.radius(1.0), "spruce")},
             BARK["spruce_top"])
    stubs(T, st, rs.randint(6, 9), 0.5, zb + 0.4, 0.4, 1.4, "spruce")
    dz0 = min(1.5, max(0.7, 0.055 * H))
    core(T, st, zb + 0.4, H - 1.6, lambda zz: 0.5 * (Rb * (1.0 - (zz - zb) / (H - zb)) ** 0.95 + 0.3),
         shade(T.pal[2], 0.42))
    z, i = zb, 0
    while z < H - 1.0:
        t = (z - zb) / (H - zb)
        R = Rb * (1.0 - t) ** 0.95 + 0.3
        m = max(4, min(8, int(round(4 + 5 * R / Rb))))
        rot = i * GOLD
        for k in range(m):
            paw(T, st, z + rs.uniform(-0.15, 0.15) * dz0, rot + TAU * k / m + rs.uniform(-0.25, 0.25),
                R * rs.uniform(0.85, 1.12), t)
        z += dz0 * (1.0 - 0.35 * t) * rs.uniform(0.85, 1.15)
        i += 1


def rowan(mb, x, y, H, rng, season="summer"):
    """Рябина у двора: один-два стволика, круглая крона из комьев, гроздья ягод (осенью красные, зимой остаются)."""
    T = Tree(mb, x, y, H, rng, season, "rowan")
    rs = T.rs
    n_st = 2 if rs.random() < 0.6 else 1
    ax = 0.36 * H * rs.uniform(0.9, 1.1)
    az = 0.30 * H
    cz = H - az
    T.R, T.k_out = ax, 0.3
    crown = Crown(x, y, cz, ax, az, T.pal[4] if T.pal else None)
    a0 = rs.uniform(0.0, TAU)
    rb_ = T.rb
    stems = []
    for s in range(n_st):
        a = a0 + math.pi * s
        off = 0.0 if n_st == 1 else 0.10
        st = Stem(T, x + off * math.cos(a), y + off * math.sin(a), H * rs.uniform(0.62, 0.75),
                  (0.011 * H + 0.022) * (1.0 if n_st == 1 else 0.85), r_top=0.25, bend=0.03,
                  lean=0.02 if n_st == 1 else 0.07, lean_dir=None if n_st == 1 else a, flare=0.30, lobes=3,
                  lobe=0.06, top=0.25)
        st.build(T, ring_z(st.h, 0.3, 0.15), 6, lambda z, j: mix(BARK["rowan"], BARK["rowan2"], rb_.random()),
                 lambda i, j: "birch", {"birch": reps(6, TAU * st.radius(0.8), "birch")}, BARK["rowan2"])
        stems.append(st)
    cols_b = [mix(BARK["rowan"], TWIG["rowan"], t) for t in (0.0, 0.34, 0.68, 1.0)]
    limbs = []
    for i, (tip, hd, zq) in enumerate(crown_tips(T, rs, 8, x, y, cz, ax, az, top=0.85, span=1.5)):
        st = stems[i % n_st]
        p0 = st.center(st.h * rs.uniform(0.55, 0.95))
        limbs.append(limb(T, p0, tip, 0.12, min(0.55 * st.radius(p0.z), 0.03 + 0.012 * (tip - p0).length), 4,
                          cols_b, "birch"))
    twigs = [twig(T, lb, rs.uniform(0.45, 0.7), rs, (1 if k % 2 else -1) * rs.uniform(0.6, 1.1), 0.35 * lb.L, 0.15,
                  TWIG["rowan"]) for k, lb in enumerate(limbs + limbs[:4])]
    rc = 0.22 + 0.045 * H
    fl = FLUTTER["rowan"]
    if not T.bare:
        rl = T.rl
        for lb in limbs:
            leaves_on(T, crown, lb, 6, 0.38, rc, fl, flat=0.78)
        for tw in twigs:
            leaves_on(T, crown, tw, 1, 0.8, 0.9 * rc, fl, flat=0.78)
        for _ in range(2):
            a = rl.uniform(0.0, TAU)
            c = Vector((x + 0.4 * rc * math.cos(a), y + 0.4 * rc * math.sin(a), H - 0.8 * rc))
            clump(T, crown, c, rc, 0.8 * rc, T.leaf_col(), fl, rl.random(), T.sway(c), jit=0.12, face=UP)
    else:
        rt = T.rt
        T.smooth = False
        w1 = [twig(T, lb, rt.uniform(0.5, 0.9), rt, s * rt.uniform(0.5, 1.1), 0.3 * lb.L, 0.1, TWIG["rowan"], fl=0.45,
                   rmin=0.018, ridge=True) for lb in limbs + twigs for s in (1, -1)]
        for lb in w1:
            twig(T, lb, rt.uniform(0.4, 0.8), rt, (1 if rt.random() < 0.5 else -1) * rt.uniform(0.5, 1.0),
                 0.45 * lb.L, 0.1, TWIG["rowan"], fl=0.5, rmin=0.015, ridge=True)
        T.smooth = True
    rf, berry = T.rf, Berry()                                       # гроздья на концах ветвей и веточек
    for lb in twigs + limbs:
        keep = rf.random()
        p, _ = lb.at(rf.uniform(0.8, 1.0))
        c = (p + outward(T, p) * (0.35 * rc) - UP * (0.45 * rc)
             + Vector((rf.uniform(-0.1, 0.1), rf.uniform(-0.1, 0.1), 0.0)))
        r = rf.uniform(0.08, 0.11) * (H / 5.5) ** 0.5
        col = shade(BERRY[T.season], rf.uniform(0.9, 1.08))
        ph = rf.random()
        if keep > (0.6 if T.season == "winter" else 0.8):
            continue
        clump(T, berry, c, r, 0.75 * r, col, 0.4, ph, T.sway(c))


def bush(mb, x, y, H, rng, season="summer"):
    """Куст у избы: пучок стволиков из одной точки, комья по ним и у самой земли."""
    T = Tree(mb, x, y, H, rng, season, "bush")
    rs = T.rs
    ax = 0.62 * H * rs.uniform(0.9, 1.1)
    T.R, T.k_out = ax, 0.3
    crown = Crown(x, y, 0.5 * H, ax, 0.55 * H, T.pal[4] if T.pal else None, k_rim=0.3)
    r0 = 0.018 + 0.012 * H
    limbs = []
    for i in range(rs.randint(5, 7)):
        a = i * GOLD + rs.uniform(-0.4, 0.4)
        tilt = math.radians(rs.uniform(12.0, 38.0))
        L = H * rs.uniform(0.8, 1.0) / math.cos(tilt)
        dh = Vector((math.cos(a), math.sin(a), 0.0))
        p0 = Vector((x, y, -0.1)) + dh * 0.06
        tip = p0 + dh * (L * math.sin(tilt)) + UP * (L * math.cos(tilt))
        limbs.append(limb(T, p0, tip, 0.12, r0, 4, [BARK["bush"]] * 4, "birch", fl_tip=0.4))
    rc = 0.14 + 0.12 * H
    fl = FLUTTER["bush"]
    if not T.bare:
        rl = T.rl
        for lb in limbs:                                            # 7 стволиков — по 6 комьев: бюджет 1200
            leaves_on(T, crown, lb, 7 if len(limbs) < 7 else 6, 0.28, rc, fl, flat=0.88, up=0.05, out=0.15,
                      fringe=0.25)
        for _ in range(4):                                          # комья у земли
            a = rl.uniform(0.0, TAU)
            r = rc * rl.uniform(0.85, 1.15)
            c = Vector((x + 0.55 * ax * math.cos(a), y + 0.55 * ax * math.sin(a), 0.5 * r))
            clump(T, crown, c, r, 0.75 * r, T.leaf_col(), fl, rl.random(), T.sway(c), jit=0.12,
                  face=crown.normal(c) + UP * 0.6)
    else:
        rt = T.rt
        T.smooth = False
        w1 = [twig(T, lb, rt.uniform(0.4, 0.85), rt, s * rt.uniform(0.5, 1.1), 0.35 * lb.L, 0.25, TWIG["bush"],
                   fl=0.45, rmin=0.015, ridge=True) for lb in limbs for s in (1, -1)]
        for lb in w1:
            twig(T, lb, rt.uniform(0.4, 0.8), rt, (1 if rt.random() < 0.5 else -1) * rt.uniform(0.5, 1.0),
                 0.45 * lb.L, 0.2, TWIG["bush"], fl=0.5, rmin=0.012, ridge=True)


KIND = {"spruce": spruce, "pine": pine, "birch": birch, "rowan": rowan, "bush": bush}


def build(kind, x, y, H, seed, season="summer"):
    """Дерево вида kind в точке (x, y) высотой H, своё зерно, сезон; возвращает сетку vgeo.MB с mb.wind."""
    mb = g.MB()
    mb.wind = []
    KIND[kind](mb, x, y, H, random.Random(seed), season=season)
    assert len(mb.wind) == len(mb.V), (len(mb.wind), len(mb.V))
    return mb
