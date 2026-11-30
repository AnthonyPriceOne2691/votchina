"""Огород — три варианта по разведке 7 — 01 (§10 «Огород», сводка): участок 3×3 клетки, 9×9 м.

Признак с камеры у всех: тёмные полосы гряд (пашня #6B5140) с кочанами и ботвой, у калитки — лопата с оковкой.
Гряды настоящих размеров: шириной 1 м, высотой 0,15 м, борозды 0,4 м; растения — низкие простые формы в цвете
вершин с пятнами и разным тоном: капуста — кочаны, репа — ботва, лук — узкие полосы перьев, горох — кусты
на прутьях-тычинах.
- А — гряды в тыне усадьбы (реконструкция; вывод разведки): тын 2,2 м с калиткой, дорожка из плах посередине,
  у калитки лопата и короб с репой — рабочий двор;
- Б — огород за плетнём (из раскопок: плетень редко и рано): гряды вдоль участка, плетень 1 м, проход без створки;
- В — огород с садом (из раскопок: сад конца XII века): четыре яблони и груша, клеть для семян, дрань,
  гряды спереди, тын с калиткой; клеть стоит в углу на земле, без стульев: её стены — часть ограды (бюджет дерева: тын и дрань дороги).
Общие руки — из bld_foragers (тело вращения, бревно со счётом, плетень, короб) и bld_healer (тын).
"""
import math

from mathutils import Vector

import vgeo as g
import vsrub
from bld_foragers import DARK, GREY, LIGHT, TAU, boardx, korob, lathe, logx, pleten, speckle
from bld_healer import SOIL, tyn

NAME = "огород"
LOT = (9.0, 9.0)
CHOSEN = 2            # выбран владельцем 30.11; по умолчанию для стройки (bld_game.py)
E = 4.3                                       # линия ограды

CAB = [g.hexs("#6F9363"), g.hexs("#86A876"), g.hexs("#B9CE96"), g.hexs("#CAD9A8")]
TOPS = [g.hexs("#4F7A35"), g.hexs("#5E8A3E"), g.hexs("#6E9A48")]
ONION, PEA, IRON = g.hexs("#5E8C3E"), g.hexs("#6F9B4A"), g.hexs("#55575C")
LEAF, BARKT = g.hexs("#5F8A46"), g.hexs("#6A5A4A")
APPLE, PEAR = g.hexs("#B33A2E"), g.hexs("#C8B04A")
Z0 = 0.13                                     # верх гряды (растения чуть утоплены)


def _axes(along):
    return ((1, 0, 0), (0, 1, 0)) if along == "x" else ((0, 1, 0), (-1, 0, 0))


def bed(props, rng, cx, cy, L, along="x", w=1.0, hgt=0.16):
    """Гряда: вал с покатыми боками, тёмная земля с комьями (пятна в цвете вершин)."""
    ex, ey = _axes(along)
    n0 = len(props.V)
    g.add_board(props, (cx, cy, hgt / 2 - 0.02), ex, ey, (0, 0, 1), L / 2, w / 2, hgt / 2 + 0.01, 0.12, SOIL,
                SOIL, nw=max(1, round(L / 1.0)))
    for i in range(n0, len(props.V)):
        props.C[i] = g.lin(speckle(rng, SOIL, [(g.mixs(SOIL, DARK, 0.4), 0.3), (g.hexs("#8A6E52"), 0.2)], 0.08))


def strip(props, rng, cx, cy, L, along, hw, hh, col, spots, z=Z0):
    """Сплошная полоса зелени вдоль гряды (лук, горох): узкий вал с рисунком в цвете вершин."""
    ex, ey = _axes(along)
    n0 = len(props.V)
    g.add_board(props, (cx, cy, z + hh), ex, ey, (0, 0, 1), L / 2, hw, hh, min(hw, hh) * 0.8, col, col,
                nw=max(1, round(L / 0.6)))
    for i in range(n0, len(props.V)):
        props.C[i] = g.lin(speckle(rng, col, spots, 0.12))


def cabbage(props, rng, x, y, z=Z0):
    s = rng.uniform(0.85, 1.1)
    lathe(props, x, y, [(z, 0.09 * s), (z + 0.07 * s, 0.19 * s), (z + 0.16 * s, 0.16 * s), (z + 0.23 * s, 0.05 * s)],
          CAB, segs=6, rng=rng, jit=0.3, spots=[(g.hexs("#5D7F55"), 0.25), (g.hexs("#D3DFB2"), 0.12)], tone=0.08)


def turnip(props, rng, x, y, z=Z0):
    c, s = rng.choice(TOPS), rng.uniform(0.85, 1.15)
    lathe(props, x, y, [(z, 0.06 * s), (z + 0.05 * s, 0.11 * s), (z + 0.13 * s, 0.09 * s), (z + 0.17 * s, 0.025 * s)],
          [g.hexs("#D9C47E"), c, c, g.mixs(c, (1, 1, 1), 0.15)], segs=5, rng=rng, jit=0.35,
          spots=[(g.mixs(c, DARK, 0.35), 0.25)], tone=0.1)


def planted(wood, info, props, rng, cx, cy, L, along, crop):
    """Гряда с посадкой: капуста и репа — двумя рядами, лук — тремя полосами, горох — кустами на тычинах."""
    bed(props, rng, cx, cy, L, along)
    P = (lambda t, o: (cx + t, cy + o)) if along == "x" else (lambda t, o: (cx - o, cy + t))
    if crop in ("kapusta", "repa"):
        n = max(1, int(L / (0.55 if crop == "kapusta" else 0.5)))
        for o in (-0.22, 0.22):
            for i in range(n):
                x, y = P(-L / 2 + L * (i + 0.5) / n + rng.uniform(-0.04, 0.04), o + rng.uniform(-0.03, 0.03))
                (cabbage if crop == "kapusta" else turnip)(props, rng, x, y)
    elif crop == "luk":
        for o in (-0.25, 0.0, 0.25):
            x, y = P(0.0, o)
            strip(props, rng, x, y, L - 0.3, along, 0.035, 0.10, ONION,
                  [(g.hexs("#A9B86A"), 0.2), (g.mixs(ONION, DARK, 0.3), 0.2)])
    elif crop == "goroh":
        nb = max(2, round((L - 0.3) / 0.45))                         # кусты гороха разной высоты, внахлёст
        for i in range(nb):
            x, y = P(-L / 2 + 0.15 + (L - 0.3) * (i + 0.5) / nb, rng.uniform(-0.03, 0.03))
            strip(props, rng, x, y, (L - 0.3) / nb * 1.12, along, rng.uniform(0.09, 0.13), rng.uniform(0.2, 0.3),
                  PEA, [(g.hexs("#EEEDE4"), 0.15), (g.mixs(PEA, DARK, 0.35), 0.3)])
        n = max(2, int(L / 0.6))
        for i in range(n):
            x, y = P(-L / 2 + 0.15 + (L - 0.3) * i / (n - 1), rng.uniform(-0.04, 0.04))
            logx(wood, info, rng, (x, y, -0.05), (x + rng.uniform(-0.05, 0.05), y + rng.uniform(-0.05, 0.05),
                 0.95 + rng.uniform(-0.08, 0.08)), 0.013, GREY, segs=4)


def lopata(wood, info, props, rng, base, top):
    """Лопата с оковкой (62 находки в Новгороде [НС]): деревянная, по нижнему краю железо; прислонена к ограде."""
    b, t = Vector(base), Vector(top)
    d = (t - b).normalized()
    ex = Vector((1.0, 0.0, 0.0)) if abs(d.x) < 0.5 else Vector((0.0, 1.0, 0.0))
    ex = (ex - d * ex.dot(d)).normalized()
    ez = ex.cross(d)
    boardx(wood, info, b + d * 0.24, ex, d, ez, 0.10, 0.20, 0.015, g.mixs(LIGHT, GREY, 0.3), c=0.006)
    logx(wood, info, rng, b + d * 0.40, t, 0.02, g.mixs(LIGHT, GREY, 0.2), segs=6)
    g.add_board(props, b + d * 0.035, ex, d, ez, 0.104, 0.035, 0.019, 0.004, IRON, g.mixs(IRON, DARK, 0.3))


def tree(props, rng, x, y, h=3.2, cr=1.2, fruit=APPLE, tall=False):
    """Плодовое дерево: ствол и крона из трёх кругляков листвы; плоды — редкими пятнами в цвете вершин."""
    bark = g.mixs(BARKT, DARK, rng.uniform(0.0, 0.3))
    top = (x + rng.uniform(-0.15, 0.15), y + rng.uniform(-0.15, 0.15), h * 0.5)
    g.add_log(props, (x, y, -0.05), top, 0.09, rng, segs=7, profile=((0.0, 0.9), (0.06, 1.0)), wobble=0.03, lump=0.08,
              taper=0.25, sag=0.0, col_side=bark, col_end=bark, col_heart=bark, col_ring=bark, cap_rings=0, dome=0.0)
    sp = [(g.mixs(LEAF, DARK, 0.35), 0.3), (g.hexs("#86AD5E"), 0.2), (fruit, 0.035)]
    blobs = [(0.0, 0.0, 0.6, 1.0)]
    for k in range(2):
        a = TAU * k / 2 + rng.uniform(-0.8, 0.8)
        blobs.append(((0.15 if tall else 0.5) * cr * math.cos(a), (0.15 if tall else 0.5) * cr * math.sin(a),
                      (1.25 if tall else 0.55) if k == 0 else 0.35, 0.7))
    for dx, dy, dz, f in blobs:
        R = cr * f
        zc = top[2] + dz * cr
        prof = [(zc - 0.75 * R, 0.2 * R), (zc - 0.4 * R, 0.85 * R), (zc + 0.05 * R, R), (zc + 0.45 * R, 0.8 * R),
                (zc + 0.8 * R, 0.25 * R)]
        lathe(props, top[0] + dx, top[1] + dy, prof, [g.mixs(LEAF, DARK, 0.25), LEAF, LEAF, LEAF,
              g.mixs(LEAF, (1, 1, 1), 0.12)], segs=8, rng=rng, jit=0.25, spots=sp, tone=0.08)


def _info():
    return dict(logs=0, boards=0, log_m=0.0, vol_est=0.0)


RING = [(-E, -E), (E, -E), (E, E), (-E, E), (-E, -E)]           # против часовой: внутрь — слева


def v_gryady_v_tynu(rng, wood, props):
    info = _info()
    tyn(wood, info, rng, RING, inside=1, gate=(E, 1.0))
    crops = ["kapusta", "repa", "luk", "repa", "kapusta", "goroh"]
    for k, crop in enumerate(crops):
        yc = -3.45 + 1.4 * k
        for x0, x1 in ((-3.95, -0.5), (0.5, 3.95)):
            planted(wood, info, props, rng, (x0 + x1) / 2, yc, x1 - x0, "x", crop)
    vsrub.vymostka(rng, wood, info, -0.38, 0.38, -4.15, 3.9, along="x")      # дорожка: плахи поперёк
    lopata(wood, info, props, rng, (1.05, -4.78, 0.0), (1.05, -E - 0.09, 1.30))
    korob(wood, info, props, rng, -0.95, -4.75, r=0.21, h=0.30, fill="repa")
    info["facts"] = "гряды в тыне 9×9 м: 12 гряд по 1 м, борозды 0,4 м — капуста, репа, лук, горох; тын 2,2 м с калиткой"
    info["figure"] = (-1.7, -5.0, -25.0)
    return info


def v_ogorod_za_pletnyom(rng, wood, props):
    info = _info()
    pleten(wood, info, rng, [(-0.6, -E), (-E, -E), (-E, E), (E, E), (E, -E), (0.6, -E)], h=1.0)
    for s_ in (-1, 1):                                                 # столбы прохода
        logx(wood, info, rng, (s_ * 0.6, -E, -0.3), (s_ * 0.6, -E, 1.35), 0.075, g.mixs(GREY, DARK, 0.3), segs=8)
    crops = ["repa", "kapusta", "luk", "goroh", "kapusta", "repa"]
    gw = getattr(props, "wood", None) or wood                    # тычины, лопата, короб — вещи двора
    for k, crop in enumerate(crops):
        xc = (-3.5, -2.1, -0.75, 0.75, 2.1, 3.5)[k]
        planted(gw, info, props, rng, xc, -0.2, 7.0, "y", crop)
    lopata(gw, info, props, rng, (-1.25, -E + 0.42, 0.0), (-1.25, -E + 0.13, 0.95))   # внутри участка, у плетня
    korob(gw, info, props, rng, 1.2, -E + 0.45, r=0.2, h=0.3, fill="repa")
    info["facts"] = ("гряды за плетнём 9×9 м: 6 гряд по 1 м длиной 7 м, борозды 0,4 м — репа, капуста, лук, горох; "
                     "плетень 1 м, проход без створки")
    info.update(stakes_at=[(sx * (E - 0.25), sy * (E - 0.25)) for sx in (-1, 1) for sy in (-1, 1)],
                entry=dict(at=(0.0, -E), width=1.05, normal=(0.0, -1.0)))      # сруба нет: колышки — по углам плетня
    info["figure"] = (1.9, -5.0, -25.0)
    return info


def v_ogorod_s_sadom(rng, wood, props):
    kx, ky = -2.8, 2.8                         # клеть в углу: её задняя и левая стены — часть ограды
    info = vsrub.srub(rng, wood, 3.0, 3.0, height=2.0, courses=8, pitch=40.0, eave=0.35, gable_over=0.3,
                      roof_kind="dran", segs=8, protrude=0.2, openings=[("y-", 0.0, 0.8, 1, 5)], origin=(kx, ky, 0.0))
    tyn(wood, info, rng, [(-E, -E), (E, -E), (E, E), (-0.9, E)], r=(0.072, 0.088), inside=1, gate=(E, 1.0))
    tyn(wood, info, rng, [(-E, 0.9), (-E, -E)], r=(0.072, 0.088), inside=1)
    for x, y, h, cr in ((0.9, 3.1, 3.3, 1.15), (3.05, 3.2, 3.0, 1.1), (3.1, 1.05, 3.4, 1.2), (1.05, 0.95, 3.1, 1.1)):
        tree(props, rng, x, y, h, cr)
    tree(props, rng, 3.2, -1.15, 4.0, 0.95, fruit=PEAR, tall=True)
    for k, crop in enumerate(["kapusta", "repa", "luk"]):
        yc = -3.45 + 1.4 * k
        for x0, x1 in ((-3.95, -0.5), (0.5, 2.0)):
            planted(wood, info, props, rng, (x0 + x1) / 2, yc, x1 - x0, "x", crop)
    vsrub.vymostka(rng, wood, info, -0.38, 0.38, -4.15, -0.2, along="x")
    lopata(wood, info, props, rng, (1.05, -4.78, 0.0), (1.05, -E - 0.09, 1.30))
    info["facts"] = ("огород с садом: 4 яблони и груша, клеть для семян 3×3 м в углу ограды, тонкий лес — 8 венцов на 2 м, конёк %.1f м, дрань; 6 гряд по "
                     "1 м; тын 2,2 м с калиткой" % info["ridge_m"])
    info["figure"] = (-1.7, -5.0, -25.0)
    return info


VARIANTS = [
    dict(title="Гряды в тыне усадьбы",
         src="реконструкция: усадьба за тыном [НС, ТА]; лопаты с оковкой — 62 находки [НС] (разведка 7 — 01, §10); "
             "вывод разведки. Участок 9×12 м — доп., ужат до 9×9 (доп., под участок); высота тына 2,2 м — доп.",
         build=v_gryady_v_tynu),
    dict(title="Огород за плетнём",
         src="из раскопок: плетень — редко и в раннее время [НС] (разведка 7 — 01, §10); 9×9 м и высота плетня 1 м — доп.",
         build=v_ogorod_za_pletnyom),
    dict(title="Огород с садом",
         src="из раскопок: сад новгородской усадьбы конца XII в. — четыре яблони и груша [НС] (разведка 7 — 01, §10); "
             "клеть 3×3 м для семян — доп.; тын — как у А",
         build=v_ogorod_s_sadom),
]
