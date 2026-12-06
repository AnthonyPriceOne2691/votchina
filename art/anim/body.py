"""Тело человека «Вотчины» кодом: одежда слоями, гладкие формы, веса костей по формуле.

Всё строится в системе glTF (Y вверх, лицом к +Z, левая сторона +X) в исходной Т-позе скелета skel.py.
Части замкнутые, нормали наружу. Суставы рук и ног — шары вокруг центра сустава (как у куклы): кость
поворачивает часть целиком, сгиб на любой угол не мнёт и не рвёт сетку. Мягко гнутся только подол рубахи
(вслед за бёдрами), туловище по позвоночнику, шея и обувь на сгибе пальцев.

Одежда — лето, мужчина (справка §3; разведка 4 — 02), слоями:
  рубаха до колен: кромка и полоса вышивки по подолу, складки от пояса, напуск над поясом, ворот-стойка с вышивкой,
  разрез с обшивкой и пуговицей, рукава со складками у локтя и обшлагами; пояс с узлом и концами;
  порты со складками у колен и напуском над онучами; онучи с оборами крест-накрест; мягкие туфли без каблука
  с завязкой у щиколотки; волосы, борода и усы — отдельные сетки на кости Head.
Вышивка, потёртость и заплаты — цветом по месту: ворот, подол, обшлага, колени, локти.

Договор о ткани — cloth.py. У вершины — часть (ключ COL), у грани — своя часть (полосы вышивки, напуск порток):
цвет в GLB кладётся по углам граней (RGB — вид, альфа — номер ткани / 7), поэтому граница ткани резкая, без полосы
чужих номеров; развёртка UVMap — кольцами каждой части в метрах (шов сзади, у рукавов — снизу), лицо — прямой
проекцией (cloth.face_uv). Опознавательный цвет вершины (MeshW.C) — всегда COL[часть]: по нему проверки на Python
узнают части. Цвет вида в GLB — палитра человека (palette) и узоры; у m1 палитра = COL.
"""
import json
import math
import re
import os

from mathutils import Matrix, Vector

import cloth as CL
import skel as S

TAU = 2.0 * math.pi

# Опознавательные цвета частей (sRGB) — они же цвет вида у первого мужчины (m1). Один hex — одна часть.
# Холст, тени, акцент — из визуального стиля §4; кожа, волосы, обувь — открыто, согласует техарт.
COL = {
    "shirt": "#E8DFCB",     # холст рубахи
    "trim": "#A8493A",      # вышивка ворота, подола и обшлагов (приглушённый красный)
    "belt": "#B23A2E",      # пояс — красный акцент
    "pants": "#857561",     # порты: некрашеная шерсть
    "wrap": "#C4B89F",      # онучи: тень холста, чуть темнее рубахи
    "strap": "#6E5A45",     # оборы на онучах и завязки туфель
    "shoe": "#5A4030",      # мягкая кожа
    "skin": "#E2B496",
    "nose": "#D9A386",
    "eye": "#2B1E14",
    "hair": "#9C7650",      # русые
    "beard": "#8C6845",
    "svita": "#7A6452",     # свита — сукно (осень, весна)
    "kozhukh": "#4B3A2F",   # кожух — овчина кожей наружу (зима)
    "kozhukh_trim": "#CEC0A5",  # опушка кожуха — мех
    "hat": "#5D5045",       # шапка — сукно
    "hat_trim": "#8D7B67",  # околыш шапки — мех
}


def lin(hexstr):
    h = hexstr.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)


def smooth(e0, e1, x):
    t = min(1.0, max(0.0, (x - e0) / (e1 - e0)))
    return t * t * (3 - 2 * t)


def _mix(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def _pad(lst, n):
    return list(lst) + [None] * (n - len(lst))


class MeshW:
    """Сетка с весами костей и цветом вершин (линейный). По договору о ткани (необязательно): у вершины — часть,
    развёртка кольца и цвет вида, у грани — часть и цвет вида. Сетки без частей (ноша, мебель) — как прежде."""

    def __init__(self, name):
        self.name = name
        self.V, self.C, self.W, self.F = [], [], [], []
        self._pk, self._uv, self._lk = [], [], []      # у вершины: часть, (u | None, v, обхват), цвет вида
        self._fk, self._fc = [], []                    # у грани: часть (ткань), цвет вида
        self._cur = None                               # часть для вершин, что ставят старые помощники (capsule…)
        self.face_frame = None                         # (центр, полуоси) головы — развёртка лица
        self._rv, self._rf = {}, {}                    # роли для проверок слоёв: имя -> индексы вершин / граней
        self.person = None                             # запись people.json: ткань части — cloth.person_fabric
        self.probe_mix = False                         # подсадка проверки «одна ткань на грань»

    def role(self, name, verts=(), faces=()):
        self._rv.setdefault(name, []).extend(verts)
        self._rf.setdefault(name, []).extend(faces)

    def v(self, p, col, w, part=None, uv=None, look=None):
        tot = sum(w.values())
        top = sorted(((b, x / tot) for b, x in w.items() if x > 1e-4), key=lambda t: (-t[1], t[0]))[:4]
        s = sum(x for _, x in top)
        self.V.append(Vector(p))
        self.C.append(lin(col) if isinstance(col, str) else col)
        self.W.append([(b, x / s) for b, x in top])
        n = len(self.V)
        for lst in (self._pk, self._uv, self._lk):
            if len(lst) < n - 1:
                lst.extend([None] * (n - 1 - len(lst)))
        self._pk.append(part if part is not None else self._cur)
        self._uv.append(uv)
        self._lk.append(look)
        return n - 1

    def f(self, *idx, part=None, look=None):
        n = len(self.F)
        for lst in (self._fk, self._fc):
            if len(lst) < n:
                lst.extend([None] * (n - len(lst)))
        self.F.append(tuple(idx))
        self._fk.append(part)
        self._fc.append(look)

    def tris(self):
        return sum(len(f) - 2 for f in self.F)

    def extend(self, other):
        o, nv, nf = len(self.V), len(other.V), len(other.F)
        self._pk, self._uv, self._lk = (_pad(x, o) for x in (self._pk, self._uv, self._lk))
        self._fk, self._fc = (_pad(x, len(self.F)) for x in (self._fk, self._fc))
        self.V += other.V
        self.C += other.C
        self.W += other.W
        self._pk += _pad(getattr(other, "_pk", []), nv)
        self._uv += _pad(getattr(other, "_uv", []), nv)
        self._lk += _pad(getattr(other, "_lk", []), nv)
        self._fk += _pad(getattr(other, "_fk", []), nf)
        self._fc += _pad(getattr(other, "_fc", []), nf)
        of = len(self.F)
        self.F += [tuple(i + o for i in f) for f in other.F]
        for name, ids in getattr(other, "_rv", {}).items():
            self._rv.setdefault(name, []).extend(i + o for i in ids)
        for name, ids in getattr(other, "_rf", {}).items():
            self._rf.setdefault(name, []).extend(i + of for i in ids)
        if self.face_frame is None:
            self.face_frame = getattr(other, "face_frame", None)


def loft(mb, rings, start_pole=None, end_pole=None):
    """rings — списки индексов одной длины, каждое кольцо против часовой вокруг направления хода колец.
    Полюса — индексы вершин до первого и после последнего кольца."""
    n = len(rings[0])
    for a, b in zip(rings[:-1], rings[1:]):
        for j in range(n):
            k = (j + 1) % n
            mb.f(a[j], a[k], b[k], b[j])
    if start_pole is not None:
        r = rings[0]
        for j in range(n):
            mb.f(start_pole, r[(j + 1) % n], r[j])
    if end_pole is not None:
        r = rings[-1]
        for j in range(n):
            mb.f(r[j], r[(j + 1) % n], end_pole)


def loft_p(mb, rings, start_pole, end_pole, strip_parts, pole_parts=(None, None)):
    """Как loft, но у каждой полосы между кольцами i и i+1 — своя часть (ткань и цвет полосы резкие)."""
    n = len(rings[0])
    for s, (a, b) in enumerate(zip(rings[:-1], rings[1:])):
        for j in range(n):
            k = (j + 1) % n
            mb.f(a[j], a[k], b[k], b[j], part=strip_parts[s])
    if start_pole is not None:
        r = rings[0]
        for j in range(n):
            mb.f(start_pole, r[(j + 1) % n], r[j], part=pole_parts[0])
    if end_pole is not None:
        r = rings[-1]
        for j in range(n):
            mb.f(r[j], r[(j + 1) % n], end_pole, part=pole_parts[1])


def rings_uv(mb, rings, poles, origin, axis, back):
    """Развёртка по договору (cloth.ring_uv): u — дуга от шва (back), м; v — высота вдоль оси части от origin, м.
    У полюса u нет — угол грани возьмёт среднее соседей."""
    axis = Vector(axis).normalized()
    bk = Vector(back) - axis * Vector(back).dot(axis)
    bk = bk.normalized() if bk.length > 1e-9 else Vector(S.perp_any(axis)) if hasattr(S, "perp_any") else bk
    o = tuple(origin)
    for r in rings:
        uvs, circ = CL.ring_uv([tuple(mb.V[i]) for i in r], o, tuple(axis), tuple(bk))
        for i, (u, v) in zip(r, uvs):
            mb._uv[i] = (u, v, circ)
    for p in poles:
        if p is not None:
            mb._uv[p] = (None, (mb.V[p] - Vector(origin)).dot(axis), 0.0)


def perp_frame(d):
    d = Vector(d).normalized()
    a = Vector((0, 1, 0)) if abs(d.y) < 0.9 else Vector((1, 0, 0))
    u = (a - d * a.dot(d)).normalized()
    w = d.cross(u)
    return d, u, w


def capsule(mb, p0, p1, radii, n, col, wfun, cap0=4, cap1=4, offs=None):
    """Труба от p0 к p1 с полусферами на концах. radii — [(доля 0..1, радиус)], offs(t) — сдвиг центра кольца.
    col — цвет или функция (t, угол) -> цвет; wfun(p, t) -> веса. -> (кольца, полюс начала, полюс конца)."""
    p0, p1 = Vector(p0), Vector(p1)
    L = (p1 - p0).length
    d, u, w = perp_frame(p1 - p0)

    def rad(t):
        for (t0, r0), (t1, r1) in zip(radii[:-1], radii[1:]):
            if t <= t1:
                return r0 + (r1 - r0) * smooth(t0, t1, t) if t1 > t0 else r1
        return radii[-1][1]

    def colat(t, a):
        return col(t, a) if callable(col) else col

    rings = []

    def ring(c, r, t):
        ids = []
        for j in range(n):
            a = TAU * j / n
            p = c + (u * math.cos(a) + w * math.sin(a)) * r
            ids.append(mb.v(p, colat(t, a), wfun(p, t)))
        return ids

    r0, r1 = radii[0][1], radii[-1][1]
    for k in range(1, cap0):
        g = (math.pi / 2) * k / cap0
        c = p0 - d * (r0 * math.cos(g))
        rings.append(ring(c + (offs(0.0) if offs else Vector()), r0 * math.sin(g), 0.0))
    ts = [t for t, _ in radii]
    for t0, t1 in zip(list(ts[:-1]), list(ts[1:])):
        if t1 - t0 > 0.35:
            ts.append((t0 + t1) / 2)
    ts = sorted(set(ts))
    for t in ts:
        c = p0 + d * (L * t) + (offs(t) if offs else Vector())
        rings.append(ring(c, rad(t), t))
    for k in range(cap1 - 1, 0, -1):
        g = (math.pi / 2) * k / cap1
        c = p1 + d * (r1 * math.cos(g)) + (offs(1.0) if offs else Vector())
        rings.append(ring(c, r1 * math.sin(g), 1.0))
    sp = p0 - d * r0 + (offs(0.0) if offs else Vector())
    ep = p1 + d * r1 + (offs(1.0) if offs else Vector())
    s = mb.v(sp, colat(0.0, 0.0), wfun(sp, 0.0))
    e = mb.v(ep, colat(1.0, 0.0), wfun(ep, 1.0))
    loft(mb, rings, s, e)
    return rings, s, e


def ellipsoid(mb, c, r, n_u, n_v, col, w, warp=None):
    """Эллипсоид вдоль +Y (полюса низ и верх). warp(p, s, a) -> новая точка (s — доля от низа 0..1).
    -> (кольца, полюс низа, полюс верха)."""
    c = Vector(c)
    rings = []
    for k in range(1, n_v):
        th = math.pi * k / n_v                     # от низа
        y = -math.cos(th)
        rr = math.sin(th)
        ids = []
        for j in range(n_u):
            a = TAU * j / n_u
            p = c + Vector((math.sin(a) * rr * r[0], y * r[1], math.cos(a) * rr * r[2]))
            if warp:
                p = warp(p, k / n_v, a)
            ids.append(mb.v(p, col(p) if callable(col) else col, w))
        rings.append(ids)
    pb = c + Vector((0, -r[1], 0))
    pt = c + Vector((0, r[1], 0))
    if warp:
        pb, pt = warp(pb, 0.0, 0.0), warp(pt, 1.0, 0.0)
    b = mb.v(pb, col(pb) if callable(col) else col, w)
    t = mb.v(pt, col(pt) if callable(col) else col, w)
    loft(mb, rings, b, t)
    return rings, b, t


def superellipse(a, A, B, p):
    s, c = math.sin(a), math.cos(a)
    return (math.copysign(abs(s) ** (2.0 / p), s) * A, math.copysign(abs(c) ** (2.0 / p), c) * B)


def se_ring(A, B, zc, p, n, M=192, gap=None):
    """Сечение-суперэллипс n точками ровно по длине дуги: первая — спереди посередине, дальше против часовой, если
    смотреть сверху (к левому боку +X). gap — дуга от середины переда до соседних вершин (м; остальные — поровну):
    у полы рубахи редкая середина, иначе середина полы, что висит с тазом, в приседе уходит в пах. -> [(x, z)]."""
    pts = [superellipse(TAU * i / M, A, B, p) for i in range(M)]
    cum = [0.0]
    for i in range(M):
        (x0, z0), (x1, z1) = pts[i], pts[(i + 1) % M]
        cum.append(cum[-1] + math.hypot(x1 - x0, z1 - z0))
    out, i = [], 0
    tot = cum[-1]
    for j in range(n):
        s = tot * j / n
        if gap is not None and j:
            s = gap + (tot - 2 * gap) * (j - 1) / (n - 2)
        while cum[i + 1] < s:
            i += 1
        f = (s - cum[i]) / max(1e-12, cum[i + 1] - cum[i])
        (x0, z0), (x1, z1) = pts[i], pts[(i + 1) % M]
        out.append((x0 + (x1 - x0) * f, z0 + (z1 - z0) * f + zc))
    return out


def flex_dir(bone):
    """Куда уходит конец кости при сгибе сустава (поворот вокруг своей +X): у локтя и колена там — сгиб."""
    R = S.REST_AXES[bone]
    y0 = R @ Vector((0.0, 1.0, 0.0))
    y1 = R @ (Matrix.Rotation(math.radians(10.0), 3, "X") @ Vector((0.0, 1.0, 0.0)))
    return (y1 - y0).normalized()


# ---------------------------------------------------------------- люди
# Три мужчины: палитра — цвет вида частей (ключи COL; чего нет — как в COL), look — оттенки узоров и потёртости,
# cut — мелочи кроя, hair и beard — стрижка и борода (функции ниже). Рост — масштабом узла в игре (÷ рост / 1,70).
LOOK_BASE = dict(accent="#33384A", button="#7C6236", tassel="#C99A45", dust="#8E806A", scuff="#7A5C44",
                 sole="#3A2A1E", wear_wool="#655A4C", wear_linen="#B9AC90")
MEN = {
    # m1 — прежний носильщик (цвета COL): его берут сборки, что зовут build() без имени
    "m1": dict(height=1.70, pal={}, look=dict(LOOK_BASE),
               cut=dict(hem=0.556, knot_x=0.058, sleeve=1.0, belt="knot", boots=False,
                        embroidery=("collar", "hem", "cuffs"), patches=[("elbow", +1, "#D2C3A2", (8, 6)),
                                                                        ("knee", -1, "#6A5B49", (9, 8))],
                        worn=[("knees", "темнее на 12 %"), ("elbows", "серее на 10 %")]),
               hair="cap", beard="full", mustache="droop", person=None),
}
PEOPLE_FILE = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "people", "people.json"))
HAIR_TO_SHOULDERS = -0.185   # «до плеч»: край сзади на 18,5 см ниже середины головы — на линии плеч (1,407 при 1,70)
HAIR_GAP = 0.006             # волосы ниже основания черепа лежат на вороте и спине с зазором 6 мм (внутрь — men_check 3 мм)
MEN_IDS = ("zhdan", "tretyak", "zavid")           # мужчины из people.json (техарт), по порядку
HEIGHTS = {"zhdan": 1.70, "tretyak": 1.75, "zavid": 1.65}   # роста в people.json нет: поле height, если появится
# стрижка, борода, усы — словами people.json (hair.cut, beard.form, mustache.form)
STYLE = {"zhdan": ("bowl", "spade", "thick"), "tretyak": ("long", "wedge_short", "short"),
         "zavid": ("back", "wedge_long", "long")}
SIDE = {"прав": -1, "лев": +1}                       # правая сторона человека — −X glTF


def _shade(h, f):
    c = [int(h.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    return "#%02X%02X%02X" % tuple(max(0, min(255, round(x * f))) for x in c)


def _unique(pal):
    """Один hex — одна часть (проверки по цвету узнают части): совпавший цвет сдвигаем на единицу."""
    seen = set()
    for key in sorted(pal):
        h = pal[key].upper()
        while h in seen:
            h = "#%06X" % ((int(h[1:], 16) + 1) & 0xFFFFFF)
        pal[key] = h
        seen.add(h)
    return pal


def _season_cols(p):
    """Цвет вида свиты, кожуха, опушки, шапки и околыша — people.json seasons."""
    se = p.get("seasons") or {}
    get = lambda *ks: (lambda n: n.get("color") if isinstance(n, dict) else None)(  # noqa: E731
        __import__("functools").reduce(lambda a, b: (a or {}).get(b), ks, se))
    return {key: get(*path) or COL[key] for key, path in (
        ("svita", ("svita",)), ("kozhukh", ("kozhukh",)), ("kozhukh_trim", ("kozhukh", "trim")),
        ("hat", ("hat", "crown")), ("hat_trim", ("hat", "trim")))}


def _man_of(p, js):
    cl = p["clothes"]
    skin = js["skin_tones"][p["skin"]]["hex"]
    pal = _unique(dict(shirt=cl["shirt"]["color"], trim=cl["embroidery"]["color"], belt=cl["belt"]["color"],
                       pants=cl["pants"]["color"], wrap=cl["onuchi"]["color"],
                       strap=cl["onuchi"].get("straps", {}).get("color", COL["strap"]), shoe=cl["shoes"]["color"],
                       skin=skin, nose=_shade(skin, 0.95), eye=COL["eye"], hair=p["hair"]["color"],
                       beard=p["beard"]["color"], **_season_cols(p)))
    where = cl["embroidery"].get("where", "")
    emb = tuple(z for z, w in (("collar", "ворот"), ("hem", "подол"), ("cuffs", "обшлаг")) if w in where)
    patches = []
    for pt in p.get("wear", {}).get("patches", []):
        w = pt["where"]
        zone = "elbow" if "локот" in w else ("knee" if "колен" in w else ("shoulder" if "плеч" in w else None))
        sd = next((v for key, v in SIDE.items() if key in w), +1)
        size = tuple(float(x) for x in re.findall(r"\d+", pt.get("size_cm", "8 × 6")))[:2] or (8.0, 6.0)
        if zone:
            patches.append((zone, sd, pt["color"], size))
    worn = []
    for wr in p.get("wear", {}).get("worn", []):
        w = wr["where"]
        zone = ("cuffs" if "обшлаг" in w else "knees" if "колен" in w else "elbows" if "локт" in w
                else "back" if "спин" in w else "hem" if "подол" in w else None)
        if zone:
            worn.append((zone, wr["how"]))
    look = dict(LOOK_BASE, accent=_shade(cl["embroidery"]["color"], 0.55),
                tassel=_shade(cl["belt"]["color"], 1.25), button=cl["belt"].get("buckle", LOOK_BASE["button"]))
    hair, beard, must = STYLE[p["id"]]
    hair_len = HAIR_TO_SHOULDERS if "до плеч" in p["hair"].get("cut", "") else None     # «до плеч» — до линии плеч
    return dict(hair_len=hair_len, height=float(p.get("height_m", p.get("height", HEIGHTS.get(p["id"], 1.70)))), pal=pal, look=look,
                cut=dict(hem=0.556, knot_x={"zhdan": 0.058, "tretyak": -0.055, "zavid": 0.030}[p["id"]], sleeve=1.0,
                         belt="buckle" if cl["belt"].get("fabric") == "leather" else "knot",
                         boots="сапог" in cl["shoes"].get("kind", ""), embroidery=emb, patches=patches, worn=worn),
                hair=hair, beard=beard, mustache=must, person=p)


def _load_men():
    try:
        with open(PEOPLE_FILE, encoding="utf-8") as fh:
            js = json.load(fh)
    except OSError:
        return ()
    got = []
    for p in js.get("people", []):
        if p.get("id") in MEN_IDS:
            MEN[p["id"]] = _man_of(p, js)
            got.append(p["id"])
    return tuple(i for i in MEN_IDS if i in got)


MEN_ORDER = _load_men()


def palette(man="m1"):
    """Цвет вида частей человека (hex по ключам COL): по нему проверки по GLB узнают части этого человека."""
    out = dict(COL)
    out.update(MEN[man]["pal"])
    return out


# ---------------------------------------------------------------- части тела
# Рубаха: (y, полуширина, полуглубина, сдвиг центра по z, степень сечения) — для роста 1,70 м. Опора сечения:
# складки и напуск ложатся только наружу от неё (poses.skirt_key узнаёт по ней внутренний купол подола).
TORSO = [(0.560, 0.214, 0.174, 0.008, 2.0), (0.582, 0.213, 0.172, 0.007, 2.0), (0.585, 0.212, 0.172, 0.007, 2.0),
         (0.640, 0.204, 0.163, 0.005, 2.0), (0.740, 0.194, 0.150, 0.000, 2.1), (0.840, 0.187, 0.143, -0.005, 2.2),
         (0.915, 0.176, 0.133, -0.002, 2.3), (0.942, 0.161, 0.121, 0.000, 2.4), (0.975, 0.163, 0.122, 0.002, 2.4),
         (1.010, 0.171, 0.128, 0.006, 2.4), (1.080, 0.170, 0.127, 0.006, 2.4), (1.160, 0.172, 0.128, 0.004, 2.5),
         (1.240, 0.177, 0.128, 0.002, 2.6), (1.295, 0.178, 0.123, -0.004, 2.7), (1.333, 0.176, 0.116, -0.009, 2.8),
         (1.362, 0.166, 0.105, -0.013, 2.7), (1.385, 0.138, 0.089, -0.016, 2.4), (1.398, 0.104, 0.077, -0.017, 2.2),
         (1.404, 0.082, 0.070, -0.017, 2.1), (1.406, 0.080, 0.069, -0.017, 2.1), (1.428, 0.060, 0.058, -0.016, 2.0)]
TRIM_HEM = 0.598      # ниже — кромка и полоса вышивки подола
TRIM_NECK = 1.400     # выше — ворот-стойка с вышивкой
TORSO_N = 28          # вершин в кольце рубахи и пояса: складки подола ложатся на 3–4 вершины
# складки подола от пояса: (угол от переда к левому боку, рад; сила) — неровно, как у живой ткани
# бока (±π/2) — без складок: там ходят кисти (с 30.11 проверка men_check.hands_body)
SKIRT_FOLDS = ((0.55, 0.8), (-0.62, 0.9), (1.05, 0.7), (-1.10, 0.8), (2.05, 0.9), (-2.15, 1.0), (2.75, 0.7),
               (-2.85, 0.6))
# напуск над поясом: (высота, на сколько рубаха над опорой, м); кольцо 0,962 ниже 0,967 — нижний край напуска
LIP = ((0.958, 0.0), (0.967, 0.010), (0.962, 0.0135), (0.972, 0.017), (0.990, 0.013), (1.015, 0.006), (1.050, 0.002))
# ворот-стойка: (y, A, B, zc, p); последнее кольцо уходит внутрь, к шее
COLLAR = ((1.402, 0.076, 0.067, -0.017, 2.1), (1.413, 0.071, 0.064, -0.017, 2.05), (1.424, 0.067, 0.061, -0.016, 2.0),
          (1.432, 0.065, 0.059, -0.016, 2.0), (1.436, 0.061, 0.056, -0.016, 2.0), (1.428, 0.054, 0.051, -0.016, 2.0))
SLIT = (1.300, 1.402)  # разрез ворота спереди, слева от середины: высоты низа и верха
WAIST = (0.945, 0.958)  # кольца рубахи под поясом: проверка слоёв смотрит, не вышли ли они сквозь пояс


def torso_section(y):
    """Сечение рубахи на высоте y (рост 1,70): (полуширина, полуглубина, сдвиг z, степень)."""
    T = TORSO
    if y <= T[0][0]:
        return T[0][1:]
    for r0, r1 in zip(T[:-1], T[1:]):
        if r0[0] <= y <= r1[0]:
            t = (y - r0[0]) / (r1[0] - r0[0])
            return tuple(a + (b - a) * t for a, b in zip(r0[1:], r1[1:]))
    return T[-1][1:]


def fold_amp(y):
    """Глубина складок подола на высоте y (рост 1,70), м: от пояса растёт, к подолу чуть спадает."""
    return 0.0065 * smooth(0.925, 0.86, y) * (0.55 + 0.45 * smooth(0.58, 0.80, y))


def fold_shape(a):
    s = 0.0
    for phi, w in SKIRT_FOLDS:
        d = (a - phi + math.pi) % TAU - math.pi
        s += w * math.exp(-(d / 0.24) ** 2)
    return min(1.2, s)


def torso_weights(p, J, k):
    hips_y, spine_y, chest_y, up_y = (J[b].y for b in ("Hips", "Spine", "Chest", "UpperChest"))
    y = p.y
    w = {}
    if y < hips_y + 0.03 * k:
        # подол идёт за бёдрами: тем сильнее, чем ниже; левая и правая половины — за своей ногой
        t = smooth(hips_y + 0.03 * k, 0.56 * k, y)
        front = (smooth(0.02 * k, 0.12 * k, p.z) * smooth(hips_y + 0.03 * k, hips_y - 0.06 * k, y)
                 * smooth(0.02 * k, 0.07 * k, abs(p.x)))     # середина полы между ног висит с тазом
        leg = 0.90 * t + 0.55 * (1 - t) * front       # передняя пола ложится на бедро и в глубоком приседе
        side = smooth(-0.5, 0.5, p.x / (0.19 * k))
        w = {"LeftUpperLeg": leg * side, "RightUpperLeg": leg * (1 - side), "Hips": 1.0 - leg}
        return w
    stops = [(hips_y + 0.03 * k, "Hips"), (spine_y + 0.06 * k, "Spine"), (chest_y + 0.06 * k, "Chest"),
             (up_y + 0.05 * k, "UpperChest")]
    if y >= stops[-1][0]:
        w["UpperChest"] = 1.0
    else:
        for (y0, b0), (y1, b1) in zip(stops[:-1], stops[1:]):
            if y0 <= y < y1:
                t = smooth(y0, y1, y)
                w[b0] = 1 - t
                w[b1] = t
    if y > 1.25 * k and abs(p.x) > 0.11 * k:        # верх плеча идёт за ключицей
        s = smooth(0.11 * k, 0.16 * k, abs(p.x)) * smooth(1.25 * k, 1.34 * k, y) * 0.45
        b = "LeftShoulder" if p.x > 0 else "RightShoulder"
        w = {kk: vv * (1 - s) for kk, vv in w.items()}
        w[b] = w.get(b, 0) + s
    if y > 1.395 * k:                                 # ворот чуть следует за шеей
        s = smooth(1.395 * k, 1.428 * k, y) * 0.35
        w = {kk: vv * (1 - s) for kk, vv in w.items()}
        w["Neck"] = w.get("Neck", 0) + s
    return w


FRONT_GAP = 0.070      # у полы ниже пояса: дуга от середины переда до соседней вершины, м (бревно вдвоём, присед)


def torso_rings(cut):
    """Кольца рубахи снизу вверх: (y, A, B, zc, p, что наружу, часть полосы над кольцом)."""
    y0, A0, B0, zc0, p0 = TORSO[0]
    hem = cut.get("hem", 0.556)
    out = [(y, A0 + dr, B0 + dr, zc0, p0, None, "shirt")                      # купол под подолом (изнанка)
           for y, dr in ((0.660, -0.045), (0.595, -0.026), (0.568, -0.010))]
    emb = cut.get("embroidery", ("collar", "hem", "cuffs"))
    hm = "trim" if "hem" in emb else "shirt"
    cl = "trim" if "collar" in emb else "shirt"
    out += [(hem, A0 - 0.004, B0 - 0.004, zc0, p0, "fold", hm),               # кромка подола: низ и валик
            (hem + 0.004, A0 + 0.002, B0 + 0.002, zc0, p0, "fold", hm)]
    for y, part in ((0.566, hm), (0.582, hm), (TRIM_HEM, "shirt"), (0.640, "shirt"), (0.700, "shirt"),
                    (0.770, "shirt"), (0.840, "shirt"), (0.915, "shirt"), (0.931, "shirt"), (0.945, "shirt")):
        out.append((y,) + torso_section(y) + ("fold", part))
    for y, e in LIP:
        out.append((y,) + torso_section(y) + (("lip", e), "shirt"))
    for y in (1.10, 1.17, 1.24, 1.295, 1.333, 1.362, 1.385, 1.396):
        out.append((y,) + torso_section(y) + (None, "shirt"))
    out += [row + (None, cl) for row in COLLAR]
    return out


def torso(mb, J, k, man=None, probe=False, coat=None):
    """Рубаха до колен одним лофтом по меридиану: купол под подолом -> кромка -> складки подола -> под поясом ->
    напуск -> грудь и плечи -> ворот-стойка -> внутрь к шее. Вышивка — полосами граней, разрез — полосой слева."""
    M = MEN[man or "m1"]
    n = TORSO_N
    specs = torso_rings(M["cut"])
    rings, parts = [], []
    for y, A, B, zc, p, kind, part in specs:
        ids = []
        for j, (x, z) in enumerate(se_ring(A, B, zc, p, n, gap=FRONT_GAP if y < 0.93 else None)):
            rx, rz = x, z - zc
            rl = math.hypot(rx, rz)
            out = 0.0
            if kind == "fold":
                out = fold_amp(y) * fold_shape(math.atan2(x, rz))
            elif kind is not None and coat is None:         # напуск: спереди и с боков больше, сзади меньше
                out = kind[1] * (0.45 + 0.55 * (0.5 + 0.5 * rz / max(1e-9, rl)))
            if j == 0 and SLIT[0] <= y <= SLIT[1]:          # край разреза чуть стоит
                out += 0.0015
            if probe and coat is None and y in WAIST:       # подсадка: рубаха под поясом толще пояса
                out += 0.014
            if probe and coat is not None and len(rings) >= 3 and 0.60 <= y <= 1.385:
                out += 0.032                                # подсадка: рубаха толще свиты и кожуха
            if coat is not None and len(rings) >= 3 and y < 0.62:
                out = min(out, 0.0) - 0.006                 # под полой подол рубахи без складок и чуть уже
            s = (rl + out) / max(1e-9, rl)
            q = Vector((rx * s * k, y * k, (rz * s + zc) * k))
            ids.append(mb.v(q, COL[part], torso_weights(q, J, k), part=part))
        rings.append(ids)
        parts.append(part)
    apex = mb.v(Vector((0, 0.80 * k, 0)), COL["shirt"], {"Hips": 1.0}, part="shirt")
    top = mb.v(Vector((0, 1.36 * k, -0.02 * k)), COL[parts[-1]], {"UpperChest": 1.0}, part=parts[-1])
    f0 = len(mb.F)
    loft_p(mb, rings, apex, top, parts[:-1], ("shirt", parts[-1]))
    ys = [sp[0] for sp in specs]
    i_hem = next(i for i, y in enumerate(ys) if abs(y - M["cut"].get("hem", 0.556)) < 1e-9)
    i_top = next(i for i, y in enumerate(ys) if abs(y - 0.915) < 1e-9)      # выше — под поясом (как y < 0,93 в clips)
    i_col = next(i for i, y in enumerate(ys) if abs(y - COLLAR[0][0]) < 1e-9)
    mb.role("skirt_f", faces=range(f0 + i_hem * n, f0 + i_top * n))            # наружная пола: от кромки до пояса
    mb.role("collar_f", faces=range(f0 + i_col * n, f0 + (i_col + 4) * n))     # ворот-стойка снаружи
    if coat is None:
        mb.role("torso_f", faces=range(f0, len(mb.F)))
        mb.role("waist_v", verts=[i for s, y in enumerate(ys) if y in WAIST for i in rings[s]])
    else:                                            # снаружи — свита или кожух; рубаха под ними — внутренний слой
        mb.role("shirt_under_v", verts=[i for s, y in enumerate(ys) if s >= 3 and 0.60 <= y <= 1.385 for i in rings[s]])
    rings_uv(mb, rings, (apex, top), (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, -1.0))
    # узор: строчка второго цвета посередине ворота; разрез — полоса вышивки слева от середины
    look = {key: lin(h) for key, h in M["look"].items()}
    i_mid = next(i for i, y in enumerate(ys) if abs(y - COLLAR[1][0]) < 1e-6)
    for s in range(len(rings) - 1):
        for j in range(n):
            fi = f0 + s * n + j
            if s == i_mid and "collar" in M["cut"].get("embroidery", ()):
                mb._fc[fi] = look["accent"]
            y_lo, y_hi = sorted((ys[s], ys[s + 1]))
            if j == 0 and y_lo >= SLIT[0] - 1e-6 and y_hi <= SLIT[1] + 1e-6 and "collar" in M["cut"].get("embroidery", ()):
                mb._fk[fi] = "trim"


def belt(mb, J, k, man=None, over=0.0):
    """Пояс: замкнутая лента по сечению рубахи в перехвате; узел слева спереди, два конца с кистями."""
    M = MEN[man or "m1"]
    n = TORSO_N
    prof = [(0.926, -0.004), (0.929, 0.007), (0.961, 0.007), (0.964, -0.004)]
    rings = []
    mb._cur = "belt"
    for y, d in prof:
        A, B, zc, p = torso_section(y)
        ids = []
        for x, z in se_ring(A + d + over, B + d + over, zc, p, n):
            q = Vector((x * k, y * k, z * k))
            ids.append(mb.v(q, COL["belt"], torso_weights(q, J, k), part="belt"))
        rings.append(ids)
    for a, b in zip(rings, rings[1:] + rings[:1]):
        for j in range(n):
            jj = (j + 1) % n
            mb.f(a[j], a[jj], b[jj], b[j], part="belt")
    mb.role("belt_f", faces=range(len(mb.F) - 4 * n, len(mb.F)))
    rings_uv(mb, rings, (), (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, -1.0))

    def front_z(x, y, extra):                          # перед рубахи (опора + складка) на высоте y, м (рост 1,70)
        A, B, zc, p = torso_section(y)
        u = min(0.999, abs(x) / A)
        return zc + B * (1.0 - u ** p) ** (1.0 / p) + extra + over

    kx = M["cut"].get("knot_x", 0.058)
    wf = lambda p, t=None: torso_weights(p, J, k)      # noqa: E731
    kc = Vector((kx * k, 0.944 * k, (front_z(kx, 0.944, 0.007) + 0.009) * k))
    buckle = M["cut"].get("belt") == "buckle"
    f_knot = len(mb.F)
    kr = (0.019 * k, 0.021 * k, 0.006 * k) if buckle else (0.016 * k, 0.014 * k, 0.010 * k)
    if buckle:
        kc = Vector((kx * k, 0.945 * k, (front_z(kx, 0.945, 0.007) + 0.006) * k))
    rr, b0, b1 = ellipsoid(mb, kc, kr, 8, 5, COL["belt"], torso_weights(kc, J, k))
    rings_uv(mb, rr, (b0, b1), kc, (0.0, 1.0, 0.0), (0.0, 0.0, -1.0))
    if buckle:                                         # пряжка — бронза цветом вершин (people.json belt.buckle)
        for fi in range(f_knot, len(mb.F)):
            mb._fc[fi] = lin(M["look"]["button"])
    look = lin(M["look"]["tassel"]) if not buckle else None
    ends = ((0.004, 0.872, 0.004),) if buckle else ((-0.010, 0.838, -0.006), (0.011, 0.850, 0.008))
    for dx, y_end, tilt in ends:
        # конец пояса: плоская лента 2,2 × 0,6 см вниз по поле, на кончике — кисть другой нитью
        rings_e, ts = [], (0.0, 0.35, 0.72, 0.90, 1.0)
        for t in ts:
            y = 0.936 + (y_end - 0.936) * t
            x = kx + dx + tilt * t
            zf = front_z(x, y, fold_amp(y) * 1.2 + 0.006)
            c = Vector((x * k, y * k, zf * k))
            wdt = (0.011 if t < 0.85 else 0.013 + 0.004 * (t - 0.85) / 0.15) * k
            ids = []
            for j in range(6):
                a = TAU * j / 6
                q = c + Vector((math.cos(a) * wdt, 0.0, math.sin(a) * 0.0032 * k))
                ids.append(mb.v(q, COL["belt"], wf(q), part="belt"))
            rings_e.append(ids)
        top = mb.v(Vector(((kx + dx) * k, 0.941 * k, (front_z(kx + dx, 0.941, 0.010)) * k)), COL["belt"],
                   wf(kc), part="belt")
        cend = mb.V[rings_e[-1][0]] * 0.5 + mb.V[rings_e[-1][3]] * 0.5 + Vector((0, -0.006 * k, 0))
        bot = mb.v(cend, COL["belt"], wf(cend), part="belt")
        f0 = len(mb.F)
        loft_p(mb, rings_e, top, bot, ["belt"] * 4, ("belt", "belt"))
        rings_uv(mb, rings_e, (top, bot), mb.V[top], (0.0, -1.0, 0.0), (0.0, 0.0, -1.0))
        for fi in range(f0, len(mb.F)):                 # кисть: последняя полоса и колпачок
            if fi >= f0 + 3 * 6 and look is not None:
                mb._fc[fi] = look
    mb._cur = None


def head_center(k):
    return Vector((0.0, 1.592 * k, 0.008 * k)), Vector((0.083 * k, 0.108 * k, 0.096 * k))


def head(mb, J, k, probe=False):
    def wneck(p, t):
        s = smooth(1.46 * k, 1.50 * k, p.y)
        return {"Neck": 1 - s, "Head": s}
    mb._cur = "skin"
    p0, p1 = Vector((0, 1.385 * k, -0.022 * k)), Vector((0, 1.53 * k, -0.010 * k))
    dn = 0.016 * k if probe else 0.0
    v0 = len(mb.V)
    # кольца шеи и на высоте ворота (1,414 и 1,434): проверка слоёв видит шею под воротом
    rr, s, e = capsule(mb, p0, p1, [(0, 0.050 * k + dn), (0.2, 0.0496 * k + dn), (0.34, 0.0492 * k + dn),
                                    (0.6, 0.0475 * k + dn), (1, 0.046 * k + dn)], 10, COL["skin"], wneck, cap0=2, cap1=2)
    rings_uv(mb, rr, (s, e), p0, p1 - p0, (0.0, 0.0, -1.0))
    mb.role("neck_v", verts=[i for i in range(v0, len(mb.V)) if 1.405 * k < mb.V[i].y < 1.437 * k])
    c, r = head_center(k)
    f0 = len(mb.F)
    rr, b, t = ellipsoid(mb, c, r, 16, 12, COL["skin"], {"Head": 1.0})
    rings_uv(mb, rr, (b, t), c, (0.0, 1.0, 0.0), (0.0, 0.0, -1.0))
    for fi in range(f0, len(mb.F)):                     # перед головы — лицо: номер 7, прямая проекция на атлас
        cz = sum(mb.V[i].z for i in mb.F[fi]) / len(mb.F[fi])
        if cz > c.z:
            mb._fk[fi] = "face"
    mb.face_frame = (Vector(c), Vector(r))
    mb.role("head_f", faces=range(f0, len(mb.F)))
    # шаров глаз нет: глаза нарисованы в атласе лица на их месте (cloth.py п. 7; u 0,5 ± 0,187, v 0,551)
    mb._cur = "nose"
    cn = Vector((0, 1.577 * k, 0.1005 * k))
    rr, b, t = ellipsoid(mb, cn, (0.0115 * k, 0.017 * k, 0.012 * k), 6, 5, COL["nose"], {"Head": 1.0})
    rings_uv(mb, rr, (b, t), cn, (0.0, 1.0, 0.0), (0.0, 0.0, -1.0))
    mb._cur = None


def button(mb, J, k):
    """Пуговица у ворота, на краю разреза."""
    A, B, zc, p = torso_section(1.392)
    c = Vector((0.012 * k, 1.392 * k, (zc + B * (1 - (0.012 / A) ** p) ** (1 / p) + 0.003) * k))
    mb._cur = "trim"
    rr, b, t = ellipsoid(mb, c, (0.0055 * k, 0.0055 * k, 0.0035 * k), 6, 4, COL["trim"], torso_weights(c, J, k))
    rings_uv(mb, rr, (b, t), c, (0.0, 1.0, 0.0), (0.0, 0.0, -1.0))
    mb._cur = None
    return rr, b, t


# стрижки: (над лбом, над ушами, на затылке — высота края над центром головы, м; толщина, м)
HAIR = {"cap": (0.045, -0.005, -0.065, 0.009),       # шапочкой: лоб открыт, затылок прикрыт
        "bowl": (0.030, -0.036, -0.046, 0.013),      # «в кружок» до мочек ушей, прямая чёлка до бровей (Ждан)
        "long": (0.052, 0.000, -0.118, 0.012),       # до плеч, на пробор, за ушами: сзади занавесью (Третьяк)
        "back": (0.058, -0.012, -0.042, 0.008),      # коротко, до середины уха, назад (Завид)
        "short": (0.050, 0.004, -0.048, 0.006)}


def hair_cap(mb, J, k, drop=0.0, style="cap", back=None):
    """Волосы шапочкой: край по кругу — лоб, над ушами, затылок; кромка закруглена внутрь головы."""
    c, rh = head_center(k)
    c = c - Vector((0.0, drop, 0.0))
    yf, ys, yk, th = HAIR[style]
    rc = Vector((rh.x + th * k, rh.y + (th - 0.001) * k, rh.z + th * k))
    n, nc = 16, 6
    a0, a1, a2 = (yf + 2 * ys + yk) / 4, (yf - yk) / 2, (yf - 2 * ys + yk) / 4   # край: a0 + a1·cos + a2·cos 2α

    def yb(al):      # высота края над центром головы
        return (a0 + a1 * math.cos(al) + a2 * math.cos(2 * al)) * k

    curtain = style == "long"
    if style == "long":                  # край по углу от лба: у висков над ухом, за ушами вниз, сзади — длина back
        L = back if back is not None else yk
        tab = [(0.0, yf), (55.0, 0.040), (82.0, 0.014), (100.0, -0.006), (118.0, -0.050), (140.0, 0.85 * L), (180.0, L)]

        def yb(al):
            a = abs(math.degrees((al + math.pi) % TAU - math.pi))
            for (a0, y0), (a1, y1) in zip(tab[:-1], tab[1:]):
                if a <= a1:
                    return (y0 + (y1 - y0) * smooth(a0, a1, a)) * k
            return L * k

    def pt(R, th, al):           # «до плеч»: ниже середины головы — отвесно, как висят волосы
        sh = 1.0 if (curtain and math.cos(th) < 0.0) else math.sin(th)
        cy = math.cos(th)
        if curtain and cy < 0.0:     # занавесь ниже сферы головы: край — на высоте по таблице (yb), а не не ниже rc.y
            cy *= max(1.0, -yb(al) / rc.y)
        return c + Vector((R.x * sh * math.sin(al), R.y * cy, R.z * sh * math.cos(al)))

    def ring(fn):
        ids = []
        for j in range(n):
            al = TAU * j / n
            th_b = math.acos(max(-1.0, min(1.0, yb(al) / rc.y)))
            ids.append(mb.v(fn(th_b, al), COL["hair"], {"Head": 1.0}, part="hair"))
        return ids

    mid = Vector(((rh.x + rc.x) / 2, (rh.y + rc.y) / 2, (rh.z + rc.z) / 2))
    rings = [ring(lambda tb, al: pt(rh * 0.90, tb, al)),
             ring(lambda tb, al: pt(rh * 0.985, tb + 0.07, al)),
             ring(lambda tb, al: pt(mid, tb + 0.055, al)),
             ring(lambda tb, al: pt(rc, tb, al))]
    for q in range(nc - 1, 0, -1):
        rings.append(ring(lambda tb, al, q=q: pt(rc, tb * q / nc, al)))
    pole_in = mb.v(c, COL["hair"], {"Head": 1.0}, part="hair")
    pole_top = mb.v(c + Vector((0, rc.y, 0)), COL["hair"], {"Head": 1.0}, part="hair")
    if style == "long":                  # прямой пробор: по середине темени волосы чуть вдавлены
        for r in rings[3:]:
            for j in (0, n // 2):
                q = mb.V[r[j]] - c
                if q.y > 0.045 * k:
                    mb.V[r[j]] = c + q * (1.0 - 0.0025 * k / q.length)
    loft(mb, rings, pole_in, pole_top)
    rings_uv(mb, rings, (pole_in, pole_top), c, (0.0, 1.0, 0.0), (0.0, 0.0, -1.0))
    mb.role("hair_v", verts=range(len(mb.V)))


def drape_hair(hair, body, J, k, gap=HAIR_GAP):
    """Волосы ниже основания черепа («до плеч») лежат на стане, а не в нём (производство §16).
    Место: вершина — наружу от самой внешней ткани туловища (роль torso_f: рубаха, свита или кожух) по лучу от оси шеи,
    с зазором gap. Вес: от Head к весам ткани под ней (torso_weights) — низ лежит на плечах и идёт за грудью:
    жёсткая на Head прядь при опущенной голове ушла бы в спину. Выше основания черепа волосы не трогает."""
    from mathutils.bvhtree import BVHTree
    faces = [body.F[i] for i in body._rf.get("torso_f", [])]
    used = sorted({i for f in faces for i in f})
    rm = {i: n for n, i in enumerate(used)}
    bvh = BVHTree.FromPolygons([body.V[i] for i in used], [tuple(rm[i] for i in f) for f in faces])
    y0 = J["Head"].y                                   # основание черепа: выше волосы лежат на голове
    yl = min(p.y for p in hair.V)
    if yl >= y0:
        return 0
    moved = 0
    for i, p in enumerate(hair.V):
        if p.y >= y0:
            continue
        ax = Vector((0.0, p.y, J["Neck"].z))           # ось шеи на высоте вершины
        d = Vector((p.x, 0.0, p.z - ax.z))
        r = d.length
        if r > 1e-6:
            d /= r
            far, o = None, ax.copy()
            for _ in range(8):                         # все пересечения луча: нужна самая дальняя (внешняя) ткань
                hit = bvh.ray_cast(o, d, 0.5 * k)
                if hit[0] is None:
                    break
                far = (hit[0] - ax).dot(d)
                o = hit[0] + d * 1e-5
            if far is not None and r < far + gap * k:
                hair.V[i] = ax + d * (far + gap * k)
                moved += 1
        s = smooth(y0, y0 + 0.6 * (yl - y0), p.y)      # нижние 40 % — целиком за тканью: голова с мешком запрокинута
        w = {"Head": 1.0 - s}
        for b, x in torso_weights(hair.V[i], J, k).items():
            w[b] = w.get(b, 0.0) + s * x
        tot = sum(w.values())
        top = sorted(((b, x / tot) for b, x in w.items() if x > 1e-4), key=lambda t: (-t[1], t[0]))[:4]
        sm = sum(x for _, x in top)
        hair.W[i] = [(b, x / sm) for b, x in top]
    return moved


# бороды: (центр y, z; полуоси x, y, z; сужение низа; вынос низа вперёд, м)
# Жёсткая борода на Head не входит в грудь ни в одном клипе (men_check.head_parts), только пока она в объёме
# прежней окладистой: низ 1,449 м — 3,5 см ниже подбородка. В people.json у Ждана лопата 7 см, у Завида клин 12 см:
# такие при опущенной голове (прялка, еда, подъём мешка) уходят в грудь на 31 и 67 мм — сделаны той же длины, что
# прежняя, формой по описанию (лопата — ровный низ, клин — уже книзу). Длиннее — только мягкой (низ на Neck и груди).
BEARD = {"full": (1.513, 0.060, 0.072, 0.064, 0.056, 0.30, 0.012, None),       # окладистая (прежняя)
         "spade": (1.513, 0.060, 0.072, 0.064, 0.056, 0.28, 0.012, 1.456),     # лопатой, низ ровный (Ждан)
         "wedge_short": (1.512, 0.058, 0.068, 0.055, 0.052, 0.55, 0.010, None),  # клинышком 3 см, рот открыт (Третьяк)
         "wedge_long": (1.513, 0.060, 0.070, 0.064, 0.056, 0.58, 0.012, None)}   # клином, той же длины (Завид)
# усы: (полуоси x, y, z; насколько опущены концы, м)
MUSTACHE = {"droop": (0.030, 0.0085, 0.011, 0.010), "thick": (0.035, 0.012, 0.013, 0.016),
            "short": (0.026, 0.0065, 0.009, 0.004), "long": (0.037, 0.009, 0.012, 0.026)}


def beard(mb, J, k, drop=0.0, style="full", mustache="droop", cut_y=None):
    cy, cz, rx, ry, rz, narrow, fwd, flat = BEARD[style]
    if cut_y is not None:                                 # короче, чем в описании (поза опускает голову)
        flat = max(flat or 0.0, cut_y)
    c = Vector((0.0, cy * k - drop, cz * k))
    r = (rx * k, ry * k, rz * k)

    def warp(p, s, a):       # низ бороды уже и чуть вперёд; у лопаты низ срезан ровно
        d = max(0.0, (c.y - p.y) / r[1])
        y = p.y if flat is None else max(p.y, flat * k - drop + 0.004 * k * (1.0 - min(1.0, d)))
        return Vector((p.x * (1 - narrow * d), y, p.z + fwd * k * d))

    mb._cur = "beard"
    rr, b, t = ellipsoid(mb, c, r, 12, 8, COL["beard"], {"Head": 1.0}, warp)
    rings_uv(mb, rr, (b, t), c, (0.0, 1.0, 0.0), (0.0, 0.0, -1.0))

    mx, my, mz, md = MUSTACHE[mustache]

    def droop(p, s, a):      # усы: концы вниз
        return Vector((p.x, p.y - md * k * (p.x / (mx * k)) ** 2, p.z))

    cm = Vector((0, 1.553 * k - drop, 0.097 * k))
    rr, b, t = ellipsoid(mb, cm, (mx * k, my * k, mz * k), 10, 5, COL["beard"], {"Head": 1.0}, droop)
    rings_uv(mb, rr, (b, t), cm, (0.0, 1.0, 0.0), (0.0, 0.0, -1.0))
    mb._cur = None
    mb.role("beard_v", verts=range(len(mb.V)))


def limb(mb, p0, p1, spec, n, wfun, back, cap0=3, cap1=3, offs=None, bump=None):
    """Часть руки или ноги: трубка от p0 к p1 с шарами на концах (сустав куклы). spec — кольца [(t, r, часть полосы
    от этого кольца к следующему)]; t — доля длины, может идти и назад (нижний край напуска). bump(t, rdir) ->
    добавка радиуса (складки; у концов — ноль). Развёртка — кольцами вокруг оси части, шов в сторону back.
    -> (кольца, полюс начала, полюс конца)."""
    p0, p1 = Vector(p0), Vector(p1)
    L = (p1 - p0).length
    d, u, w = perp_frame(p1 - p0)
    dirs = [u * math.cos(TAU * j / n) + w * math.sin(TAU * j / n) for j in range(n)]
    off = offs or (lambda t: Vector())

    def ring(c, t, r, part, scale=1.0):
        ids = []
        for dr in dirs:
            rr = (r + (bump(t, dr) if bump else 0.0)) * scale
            q = c + dr * rr
            ids.append(mb.v(q, COL[part], wfun(q, t), part=part))
        return ids

    rings, parts = [], []
    t0, r0, pt0 = spec[0]
    t1, r1, pt1 = spec[-1]
    for kk in range(1, cap0):
        g = (math.pi / 2) * kk / cap0
        rings.append(ring(p0 - d * (r0 * math.cos(g)) + off(0.0), 0.0, r0, pt0, math.sin(g)))
        parts.append(pt0)
    for t, r, part in spec:
        rings.append(ring(p0 + d * (L * t) + off(t), t, r, part))
        parts.append(part)
    for kk in range(cap1 - 1, 0, -1):
        g = (math.pi / 2) * kk / cap1
        rings.append(ring(p1 + d * (r1 * math.cos(g)) + off(1.0), 1.0, r1, pt1, math.sin(g)))
        parts.append(pt1)
    sp = p0 - d * r0 + off(0.0)
    ep = p1 + d * r1 + off(1.0)
    s = mb.v(sp, COL[pt0], wfun(sp, 0.0), part=pt0)
    e = mb.v(ep, COL[pt1], wfun(ep, 1.0), part=pt1)
    mb.last_f0 = len(mb.F)
    loft_p(mb, rings, s, e, parts[:-1], (pt0, pt1))
    rings_uv(mb, rings, (s, e), p0, d, back)
    return rings, s, e


def arm_left(mb, J, k, man=None, probe=False, coat=None):
    M = MEN[man or "m1"]
    sw = M["cut"].get("sleeve", 1.0)
    S_, E, Wr = J["LeftUpperArm"], J["LeftLowerArm"], J["LeftHand"]
    X = (E - S_).normalized()
    fl = flex_dir("LeftLowerArm")              # сгиб локтя: туда сминается рукав
    down = Vector((0.0, -1.0, 0.0))            # шов рукава — снизу

    def crumple(t, dr, at, amp):
        s = 0.35 + 0.65 * max(0.0, dr.dot(fl))
        return k * amp * s * sum(a * math.exp(-((t - c) / wd) ** 2) for c, wd, a in at)

    sh = coat or "shirt"
    cs = COAT[coat] if coat else None
    du = cs["sleeve"] * k if cs else 0.0             # рукав свиты и кожуха толще рубахи
    df = 0.6 * du

    def thick(spec, dd, cuff=None):
        out = []
        for t, r, part in spec:
            if cuff and t >= 0.86:                      # опушка обшлага — валик меха
                out.append((t, r + dd + cuff[0] * k * smooth(0.86, 0.90, t), cuff[1]))
            else:
                out.append((t, r + dd, part))
        return out

    limb(mb, S_, E, thick([(0.0, 0.053 * k, sh), (0.30, 0.054 * k * sw, sh), (0.62, 0.0525 * k * sw, sh),
                     (0.80, 0.0505 * k, sh), (0.865, 0.050 * k, sh), (0.93, 0.049 * k, sh), (1.0, 0.049 * k, sh)], du),
         12, lambda p, t: {"LeftUpperArm": 1.0}, down, cap0=3, cap1=3,
         bump=lambda t, dr: crumple(t, dr, ((0.865, 0.035, 1.0), (0.945, 0.028, 0.8)), 0.0032))
    cuff = Wr - X * (0.004 * k)
    cuffs = "cuffs" in M["cut"].get("embroidery", ("cuffs",)) and not coat
    tr = "trim" if cuffs else sh
    limb(mb, E, cuff, thick([(0.0, 0.046 * k, sh), (0.09, 0.046 * k, sh), (0.18, 0.0455 * k, sh), (0.32, 0.0445 * k, sh),
                       (0.58, 0.0435 * k, sh), (0.80, 0.0415 * k, sh), (0.858, 0.0418 * k, tr), (0.868, 0.0450 * k, tr),
                       (0.905, 0.0452 * k, tr), (0.925, 0.0452 * k, tr), (1.0, 0.0445 * k, tr)], df,
                      (cs["cuff"], cs["trim"]) if cs and cs["trim"] else None),
         12, lambda p, t: {"LeftLowerArm": 1.0}, down, cap0=2, cap1=2,
         bump=lambda t, dr: crumple(t, dr, ((0.085, 0.03, 1.0), (0.18, 0.035, 0.7)), 0.0030))
    # строчка второго цвета посередине обшлага: полоса от кольца 0,905 к 0,925 (кольцо колпачка + 8 колец до неё)
    look = lin(M["look"]["accent"])
    n = 12
    for j in range(n if cuffs else 0):
        mb._fc[mb.last_f0 + 9 * n + j] = look
    # кисть-варежка: длина вдоль руки, большой палец вперёд (+Z), ладонь вниз (−Y) в Т-позе
    mb._cur = "skin"
    v_hand = len(mb.V)
    fat = 2.3 if probe else 1.0                         # подсадка: кисть толще — входит в бедро и в туловище
    wh = lambda p, t: {"LeftHand": 1.0}   # noqa: E731
    a0, a1 = Wr - X * (0.035 * k), Wr + X * (0.018 * k)
    rr, s, e = capsule(mb, a0, a1, [(0, 0.027 * k), (1, 0.027 * k)], 8, COL["skin"], wh, cap0=2, cap1=2)
    rings_uv(mb, rr, (s, e), a0, X, down)
    hc = Wr + X * (0.080 * k)
    ry = 0.082 * k

    def cup(p, s, a):            # пальцы чуть подогнуты к ладони
        along = (p - hc).dot(X)
        bend = max(0.0, along) / ry
        return p + Vector((0, -0.020 * k * bend * bend, 0)) - X * (0.006 * k * bend * bend)

    rr, b, t = ellipsoid_axes(mb, hc, (Vector((0, 0, -1)), X, Vector((0, -1, 0))), (0.044 * k * fat, ry, 0.023 * k * fat), 10, 7,
                              COL["skin"], {"LeftHand": 1.0}, cup)
    rings_uv(mb, rr, (b, t), hc, X, down)
    t0, t1 = Wr + Vector((0.030 * k, -0.004 * k, 0.026 * k)), Wr + Vector((0.068 * k, -0.018 * k, 0.046 * k))
    rr, s, e = capsule(mb, t0, t1, [(0, 0.0125 * k), (1, 0.0115 * k)], 6, COL["skin"], wh, cap0=2, cap1=2)
    rings_uv(mb, rr, (s, e), t0, t1 - t0, down)
    mb._cur = None
    mb.role("hand_v", verts=range(v_hand, len(mb.V)))


def ellipsoid_axes(mb, c, axes, r, n_u, n_v, col, w, warp=None):
    """Эллипсоид с полюсами вдоль axes[1]; axes — (X, Y, Z) правой тройкой; r — полуоси по ним."""
    ax, ay, az = axes

    def to_world(p, s, a):
        q = Vector(c) + ax * ((p.x - c[0]) / 1.0) + ay * (p.y - c[1]) + az * (p.z - c[2])
        return warp(q, s, a) if warp else q

    return ellipsoid(mb, c, (r[0], r[1], r[2]), n_u, n_v, col, w, to_world)


SHIN_TIE = 0.955      # завязка туфли на голени (доля от колена)
OBORY = (0.20, 0.86, 2.0)   # оборы: от и до (доли голени), витков


BOOT_TOP = 0.475      # сапог до икры: верх голенища (доля голени от колена)


def shin_spec(k, boot=False):
    """Голень: (t, r, часть полосы) — порты с напуском над онучами, ниже онучи (икра — сдвигом центра назад).
    boot — мягкий сапог до икры: ниже BOOT_TOP голенище (кожа) поверх онучи, с валиком по верху."""
    pa, wr, sh = "pants", "wrap", "shoe"
    top = [(0.0, 0.052 * k, pa), (0.055, 0.0575 * k, pa), (0.105, 0.0605 * k, pa), (0.132, 0.0595 * k, pa),
           (0.124, 0.0558 * k, wr), (0.16, 0.0566 * k, wr), (0.22, 0.0572 * k, wr), (0.38, 0.053 * k, wr)]
    if not boot:
        return top + [(0.62, 0.044 * k, wr), (0.86, 0.036 * k, wr), (1.0, 0.034 * k, wr)]
    return top + [(0.465, 0.0496 * k, wr), (0.462, 0.0546 * k, sh), (0.475, 0.0552 * k, sh), (0.50, 0.0532 * k, sh),
                  (0.62, 0.0475 * k, sh), (0.86, 0.0395 * k, sh), (1.0, 0.0375 * k, sh)]


def shin_radius(t, spec):
    """Радиус онучи на доле t (по кольцам ниже напуска, линейно)."""
    rows = [(tt, r) for tt, r, part in spec if part == "wrap"]
    if t <= rows[0][0]:
        return rows[0][1]
    for (ta, ra), (tb, rb) in zip(rows[:-1], rows[1:]):
        if ta <= t <= tb:
            return ra + (rb - ra) * (t - ta) / (tb - ta)
    return rows[-1][1]


def leg_left(mb, J, k, thigh=1.0, man=None):
    Hp, Kn, An = J["LeftUpperLeg"], J["LeftLowerLeg"], J["LeftFoot"]
    kb = flex_dir("LeftLowerLeg")              # подколенная ямка: туда сминаются порты
    back = Vector((0.0, 0.0, -1.0))
    pa = "pants"

    def knee_folds(t, dr):
        s = 0.40 + 0.60 * max(0.0, dr.dot(kb))
        return k * 0.0028 * s * (math.exp(-((t - 0.87) / 0.03) ** 2) + 0.8 * math.exp(-((t - 0.945) / 0.025) ** 2))

    # под подолом бедро тоньше: его не видно, а толстое протыкает рубаху, когда нога выносится вперёд;
    # кольца под подолом — прежние (0, 0,225, 0,45, 0,72): проверка подола видит то же бедро
    v0 = len(mb.V)
    limb(mb, Hp, Kn, [(0.0, 0.046 * k * thigh, pa), (0.225, 0.048 * k * thigh, pa), (0.45, 0.050 * k * thigh, pa),
                      (0.72, 0.058 * k, pa), (0.80, 0.0583 * k, pa), (0.87, 0.058 * k, pa), (0.91, 0.0572 * k, pa),
                      (0.945, 0.0562 * k, pa), (1.0, 0.055 * k, pa)],
         10, lambda p, t: {"LeftUpperLeg": 1.0}, back, cap0=2, cap1=3, bump=knee_folds)
    mb.role("thigh_f", faces=range(mb.last_f0, len(mb.F)))
    # под подолом — как у проверки подола в clips.py: выше 0,60 м, кроме кольца у паха
    mb.role("thigh_v", verts=[i for i in range(v0, len(mb.V)) if mb.V[i].y > 0.60 * k
                              and not (mb.V[i].y > 0.795 * k and abs(mb.V[i].x) < 0.15 * k)])

    def calf(t):
        return Vector((0, 0, -0.009 * k * math.sin(math.pi * min(1.0, t / 0.55)) if t < 0.55 else 0.0))

    a1 = An + Vector((0, 0.012 * k, 0))
    boot = MEN[man or "m1"]["cut"].get("boots", False)
    spec = shin_spec(k, boot)
    limb(mb, Kn, a1, spec, 10, lambda p, t: {"LeftLowerLeg": 1.0}, back, cap0=2, cap1=2, offs=calf)
    mb.role("shin_f", faces=range(mb.last_f0, len(mb.F)))
    obory(mb, Kn, a1, spec, calf, k, (0.20, 0.43, 1.0) if boot else OBORY)
    if not boot:
        shin_tie(mb, Kn, a1, spec, calf, k)
    shoe_left(mb, J, k)


def obory(mb, Kn, a1, spec, calf, k, span=OBORY):
    """Оборы крест-накрест: два шнура навстречу витками по онуче, сходятся спереди и сзади; второй — поверх."""
    d, u, w = perp_frame(a1 - Kn)
    L = (a1 - Kn).length
    fr = Vector((0.0, 0.0, 1.0))
    thf = math.atan2(w.dot(fr), u.dot(fr))
    t0, t1, turns = span
    cord = 0.0030 * k
    m = 18
    for sgn, lift in ((1.0, 0.0025 * k), (-1.0, 0.0057 * k)):
        P, Nn = [], []
        for i in range(m + 1):
            s = i / m
            t = t0 + (t1 - t0) * s
            th = thf + sgn * TAU * turns * s
            dr = u * math.cos(th) + w * math.sin(th)
            c = Kn + d * (L * t) + calf(t)
            P.append(c + dr * (shin_radius(t, spec) + lift + cord))
            Nn.append(dr)
        rings, vs, acc = [], [], 0.0
        for i in range(m + 1):
            T = (P[min(m, i + 1)] - P[max(0, i - 1)]).normalized()
            N = (Nn[i] - T * Nn[i].dot(T)).normalized()
            Bn = T.cross(N)
            if i:
                acc += (P[i] - P[i - 1]).length
            vs.append(acc)
            ids = [mb.v(P[i] + (N * math.cos(TAU * j / 3) + Bn * math.sin(TAU * j / 3)) * cord, COL["strap"],
                        {"LeftLowerLeg": 1.0}, part="strap") for j in range(3)]
            uvs, circ = CL.ring_uv([tuple(mb.V[x]) for x in ids], tuple(P[i]), tuple(T), tuple(-N))
            for x, (uu, _) in zip(ids, uvs):
                mb._uv[x] = (uu, acc, circ)
            rings.append(ids)
        T0 = (P[1] - P[0]).normalized()
        T1 = (P[m] - P[m - 1]).normalized()
        sp = mb.v(P[0] - T0 * cord, COL["strap"], {"LeftLowerLeg": 1.0}, part="strap", uv=(None, -cord, 0.0))
        ep = mb.v(P[m] + T1 * cord, COL["strap"], {"LeftLowerLeg": 1.0}, part="strap", uv=(None, acc + cord, 0.0))
        loft_p(mb, rings, sp, ep, ["strap"] * m, ("strap", "strap"))


def shin_tie(mb, Kn, a1, spec, calf, k):
    """Завязка туфли: шнур кольцом вокруг онучи над щиколоткой (на голени: щиколотка гнётся — шнур не мнётся)."""
    d, u, w = perp_frame(a1 - Kn)
    L = (a1 - Kn).length
    t = SHIN_TIE
    c = Kn + d * (L * t) + calf(t)
    rmin = 0.0032 * k
    R = shin_radius(t, spec) + 0.0012 * k + rmin
    n = 10
    rings = []
    for m in range(3):
        ph = -math.pi / 2 + TAU * m / 3
        ids = []
        for j in range(n):
            dr = u * math.cos(TAU * j / n) + w * math.sin(TAU * j / n)
            q = c + dr * (R + rmin * math.cos(ph)) + d * (rmin * math.sin(ph))
            ids.append(mb.v(q, COL["strap"], {"LeftLowerLeg": 1.0}, part="strap"))
        rings.append(ids)
    for a, b in zip(rings, rings[1:] + rings[:1]):
        for j in range(n):
            jj = (j + 1) % n
            mb.f(a[j], a[jj], b[jj], b[j], part="strap")
    rings_uv(mb, rings, (), c, d, Vector((0.0, 0.0, -1.0)))


# Туфля (рост 1,70): (z от голеностопа, полуширина, верх, низ). Пятка и носок — дуги R 3 и 1,5 см, как в модели шага.
SHOE = [(-0.052, 0.026, 0.080, 0.0169), (-0.045, 0.034, 0.090, 0.0076), (-0.035, 0.039, 0.096, 0.0017),
        (-0.020, 0.042, 0.100, 0.0), (0.000, 0.043, 0.102, 0.0), (0.030, 0.045, 0.090, 0.0), (0.060, 0.048, 0.074, 0.0),
        (0.095, 0.051, 0.058, 0.0), (0.125, 0.052, 0.048, 0.0), (0.150, 0.050, 0.043, 0.0), (0.175, 0.046, 0.038, 0.0),
        (0.195, 0.039, 0.033, 0.0), (0.207, 0.030, 0.028, 0.0017), (0.213, 0.020, 0.024, 0.0075)]
SOLE_Y = 0.003        # вершины подошвы в исходной позе ниже этой высоты (м, рост 1,70) — по ним меряем касание


def shoe_left(mb, J, k):
    An = J["LeftFoot"]
    n = 10
    ground = An.y - 0.075 * k          # подошва на земле

    def wfoot(z):
        t = smooth(0.105, 0.165, z)
        return {"LeftFoot": 1 - t, "LeftToes": t}

    rings = []
    for z, w, top, bot in SHOE:
        cx = -0.006 * smooth(0.05, 0.20, z)        # носок чуть к середине (к большому пальцу)
        mid, hh = (top + bot) / 2, (top - bot) / 2
        ids = []
        for j in range(n):
            a = TAU * j / n
            ca, sa = math.cos(a), math.sin(a)
            x = cx + w * math.copysign(abs(ca) ** (2 / 2.6), ca)
            ex = 2 / 2.2 if sa > 0 else 2 / 6.0
            y = mid + hh * math.copysign(abs(sa) ** ex, sa)
            q = Vector((An.x + x * k, ground + y * k, An.z + z * k))
            ids.append(mb.v(q, COL["shoe"], wfoot(z), part="shoe"))
        rings.append(ids)
    sp = mb.v(Vector((An.x, ground + 0.050 * k, An.z - 0.0565 * k)), COL["shoe"], wfoot(-0.06), part="shoe")
    ep = mb.v(Vector((An.x - 0.006 * k, ground + 0.016 * k, An.z + 0.2165 * k)), COL["shoe"], wfoot(0.22), part="shoe")
    loft(mb, rings, sp, ep)
    rings_uv(mb, rings, (sp, ep), An, (0.0, 0.0, 1.0), (0.0, -1.0, 0.0))


def mirrored(src, name=None):
    out = MeshW(name or src.name)
    out.V = [Vector((-p.x, p.y, p.z)) for p in src.V]
    out.C = list(src.C)
    out.W = [[(S.mirror_name(b), x) for b, x in w] for w in src.W]
    out.F = [tuple(reversed(f)) for f in src.F]
    out._pk = _pad(getattr(src, "_pk", []), len(src.V))
    out._uv = _pad(getattr(src, "_uv", []), len(src.V))
    out._lk = _pad(getattr(src, "_lk", []), len(src.V))
    out._fk = _pad(getattr(src, "_fk", []), len(src.F))
    out._fc = _pad(getattr(src, "_fc", []), len(src.F))
    out._rv = {k: list(v) for k, v in getattr(src, "_rv", {}).items()}
    out._rf = {k: list(v) for k, v in getattr(src, "_rf", {}).items()}
    return out


# ---------------------------------------------------------------- цвет вида: палитра, потёртость, заплаты
def _wear(c, how):
    """«темнее на 6 %», «светлее и серее на 6 %», «светлее и выцветше на 10 %» -> новый цвет (линейный)."""

    m = re.findall(r"(\d+)\s*%", how)
    f = float(m[0]) / 100.0 if m else 0.08
    out = tuple(c)
    if "темн" in how:
        out = tuple(x * (1.0 - f) for x in out)
    if "светл" in how:
        out = tuple(x + (1.0 - x) * f for x in out)
    if "сер" in how or "выцвет" in how:
        g = sum(out) / 3.0
        out = tuple(x + (g - x) * min(1.0, 2.5 * f) for x in out)
    return out


# Потёртость, что кладём только когда проверки по GLB узнают части по месту (men_check), а не по цвету: спина и
# подол — там clips.check_glb и poses_build ищут рубаху цветом. Пока выключено; ведущий включает после перевода.
WEAR_IN_CHECKED = False


def paint(mb, J, k, man="m1"):
    """Цвет вида по месту. Вершина — палитра своей части; пыль на онучах, носки и подошва туфель; потёртость
    people.json (колени, локти, обшлага; спина и подол — после перевода проверок, WEAR_IN_CHECKED). Грань — резкая
    полоса своей части и заплаты people.json (локоть, колено, плечо — со своей стороны, своего размера)."""
    M = MEN[man]
    cut = M["cut"]
    pal = {key: lin(h) for key, h in palette(man).items()}
    look = {key: lin(h) for key, h in M["look"].items()}
    n = len(mb.V)
    mb._pk, mb._uv, mb._lk = (_pad(x, n) for x in (mb._pk, mb._uv, mb._lk))
    mb._fk, mb._fc = (_pad(x, len(mb.F)) for x in (mb._fk, mb._fc))
    fl = {+1: flex_dir("LeftLowerArm"), -1: flex_dir("RightLowerArm")}
    knees = {+1: J["LeftLowerLeg"], -1: J["RightLowerLeg"]}
    elbows = {+1: J["LeftLowerArm"], -1: J["RightLowerArm"]}
    wrists = {+1: J["LeftHand"], -1: J["RightHand"]}
    arm_x = {+1: (J["LeftLowerArm"] - J["LeftUpperArm"]).normalized(),
             -1: (J["RightLowerArm"] - J["RightUpperArm"]).normalized()}
    toe_z = J["LeftFoot"].z + 0.165 * k

    def zone(z, p, part, sd):
        if z == "knees" and part in ("pants", "wrap") and p.y < 0.56 * k:
            dk = p - knees[sd]
            return smooth(0.075 * k, 0.025 * k, dk.length) * smooth(0.0, 0.03 * k, dk.z)
        if z in ("elbows", "cuffs") and part in ("shirt", "trim") and p.y > 1.2 * k and abs(p.x) > 0.30 * k:
            if z == "cuffs":
                return smooth(0.06 * k, 0.03 * k, abs((p - wrists[sd]).dot(arm_x[sd])))
            de = p - elbows[sd]
            along = de.dot(arm_x[sd])
            rad = de - arm_x[sd] * along
            if rad.length > 1e-6:
                return smooth(0.07 * k, 0.02 * k, abs(along)) * smooth(0.1, 0.7, rad.normalized().dot(-fl[sd]))
        if WEAR_IN_CHECKED and z == "back" and part == "shirt" and p.z < 0.0 and p.y > 1.15 * k:
            return smooth(1.15 * k, 1.30 * k, p.y)
        if WEAR_IN_CHECKED and z == "hem" and part in ("shirt", "trim") and p.y < 0.60 * k:
            return 1.0
        return 0.0

    for i, p in enumerate(mb.V):
        part = mb._pk[i]
        if part is None or part not in pal:
            continue
        c = pal[part]
        sd = 1 if p.x >= 0 else -1
        if part == "wrap":                                  # низ онучей в пыли
            c = _mix(c, look["dust"], 0.55 * smooth(0.24 * k, 0.10 * k, p.y))
        if part == "shoe":
            c = _mix(c, look["scuff"], 0.45 * smooth(toe_z - 0.02 * k, toe_z + 0.04 * k, p.z))
            c = _mix(c, look["sole"], 0.7 * smooth(0.012 * k, 0.004 * k, p.y))
        for z, how in cut.get("worn", ()):
            w = zone(z, p, part, sd)
            if w > 0:
                c = _mix(c, _wear(c, how), w)
        mb._lk[i] = c
    for fi, f in enumerate(mb.F):
        fk = mb._fk[fi]
        if fk is None or fk == "face":
            continue
        if mb._fc[fi] is None and any(mb._pk[i] != fk for i in f) and fk in pal:
            mb._fc[fi] = pal[fk]                             # полоса другой части — резкая
    for z, sd, hexc, size in cut.get("patches", ()):
        w, h = size[0] / 200.0 * k, size[1] / 200.0 * k     # полуразмеры, м
        colp = lin(hexc)
        for fi, f in enumerate(mb.F):
            c = sum((mb.V[i] for i in f), Vector()) / len(f)
            part = mb._fk[fi] or mb._pk[f[0]]
            if (1 if c.x >= 0 else -1) != sd:
                continue
            hit = False
            if z == "knee" and part == "pants":
                dk = c - knees[sd]
                hit = abs(dk.x) < w and -1.2 * h < dk.y < 0.9 * h and dk.z > 0.022 * k
            elif z == "elbow" and part == "shirt" and abs(c.x) > 0.30 * k:
                de = c - elbows[sd]
                along = de.dot(arm_x[sd])
                rad = de - arm_x[sd] * along
                hit = abs(along) < h and rad.length > 1e-6 and rad.normalized().dot(-fl[sd]) > math.cos(w / 0.05)
            elif z == "shoulder" and part == "shirt":
                hit = abs(c.x - sd * 0.165 * k) < w and abs(c.z + 0.008 * k) < h and c.y > 1.33 * k
            if hit:
                mb._fc[fi] = colp


def paint_plain(mb, man="m1"):
    pal = {key: lin(h) for key, h in palette(man).items()}
    mb._lk = [pal.get(p) if p is not None else None for p in _pad(mb._pk, len(mb.V))]


# ---------------------------------------------------------------- свита, кожух, шапка (сезоны)
SEASON_COAT = {"summer": None, "autumn": "svita", "winter": "kozhukh"}
# свита — сукно до колен поверх рубахи; кожух — овчина кожей наружу, мех — опушкой по подолу, вороту, обшлагам и запаху.
# d — насколько стан и пола над рубахой, м; hem — низ полы (ниже подола рубахи: рубаха не видна); fold — доля складок;
# sleeve — рукав толще рубахи; cuff — валик опушки на обшлаге
COAT = {"svita": dict(d=0.012, hem=0.515, fold=0.6, sleeve=0.008, cuff=0.0, trim=None),
        "kozhukh": dict(d=0.022, hem=0.505, fold=0.3, sleeve=0.014, cuff=0.009, trim="kozhukh_trim")}
SKIRT_KEYS = ("shirt", "trim", "svita", "kozhukh", "kozhukh_trim")
ARM_HIP = 0.55          # от плечевого сустава до кисти у бедра, м (рост 1,70)


def coat_arm_abd(season):
    """Свита и кожух толще рубахи: руки отведены ещё на угол, под которым толщина полы со складками (d + 1 см) видна
    от плеча до кисти у бедра. Летом 0. Масштаб роста сокращается: угол тот же."""
    c = SEASON_COAT.get(season)
    return math.degrees(math.atan2(COAT[c]["d"] + 0.010, ARM_HIP)) if c else 0.0   # что ключи подола (сидя и лёжа) кладут на лавку


def coat_rings(c):
    """Кольца свиты или кожуха снизу вверх: (y, A, B, zc, p, складки, часть полосы над кольцом)."""
    part, tr, d = c["part"], (c["trim"] or c["part"]), c["d"]
    y0, A0, B0, zc0, p0 = TORSO[0]
    hem = c["hem"]
    out = [(0.640, A0 + d - 0.050, B0 + d - 0.050, zc0, p0, None, part),          # изнанка под полой
           (hem + 0.020, A0 + d - 0.022, B0 + d - 0.022, zc0, p0, None, part),
           (hem + 0.008, A0 + d - 0.010, B0 + d - 0.010, zc0, p0, None, tr)]
    if c["trim"]:                                                                 # опушка подола — валик меха
        out += [(hem - 0.004, A0 + d + 0.002, B0 + d + 0.002, zc0, p0, "fold", tr),
                (hem + 0.006, A0 + d + 0.012, B0 + d + 0.012, zc0, p0, "fold", tr),
                (hem + 0.022, A0 + d + 0.010, B0 + d + 0.010, zc0, p0, "fold", part)]
    else:
        out += [(hem, A0 + d - 0.003, B0 + d - 0.003, zc0, p0, "fold", part),
                (hem + 0.004, A0 + d + 0.002, B0 + d + 0.002, zc0, p0, "fold", part)]
    for y in (0.556, 0.60, 0.66, 0.74, 0.84, 0.915, 0.931, 0.945, 0.958, 0.975, 1.01, 1.08, 1.16, 1.24, 1.295, 1.333,
              1.362, 1.385, 1.396):
        A, B, zc, p = torso_section(y)
        out.append((y, A + d, B + d, zc, p, "fold" if y < 0.93 else None, part))
    cA, cB = (0.094, 0.084) if c["trim"] else (0.088, 0.078)                     # ворот ниже стойки рубахи
    out += [(1.402, cA, cB, -0.017, 2.1, None, tr), (1.410, cA - 0.004, cB - 0.004, -0.017, 2.05, None, tr),
            (1.403, cA - 0.008, cB - 0.008, -0.017, 2.0, None, tr)]
    return out


def coat_torso(mb, J, k, man, coat, probe=False):
    """Свита или кожух поверх рубахи: стан и пола одним лофтом, как у рубахи; запах — левая пола поверх правой,
    край на 7 см левее середины (у кожуха опушка, у свиты тёмный кант). Подсадка: пола уже бёдер, стан под поясом толще."""
    c = dict(COAT[coat], part=coat)
    M = MEN[man or "m1"]
    n = TORSO_N
    specs = coat_rings(c)
    # вес вершины полы — как у ближней вершины рубахи под ней: слой идёт за слоем. Своим местом пола у пояса и ниже
    # получала другой вес «передней полы» (torso_weights зависит от z и x) — в приседе и сидя рубаха под поясом
    # выходила сквозь полу на d + 2 мм (men_check: coat, shirt, Hips, y = 0,92…0,97)
    from mathutils.kdtree import KDTree
    ns = len(mb.V)                                   # до полы в сетке только рубаха (torso)
    kd = KDTree(max(1, ns))
    for i in range(ns):
        kd.insert(mb.V[i], i)
    kd.balance()
    rings, parts, edge = [], [], []
    for idx, (y, A, B, zc, p, kind, part) in enumerate(specs):
        je = 1 if y < 0.93 else 2
        ids = []
        for j, (x, z) in enumerate(se_ring(A, B, zc, p, n, gap=FRONT_GAP if y < 0.93 else None)):
            rx, rz = x, z - zc
            rl = math.hypot(rx, rz)
            out = c["fold"] * fold_amp(y) * fold_shape(math.atan2(x, rz)) if kind == "fold" else 0.0
            if idx >= 3 and j == je and y <= 1.36:
                out += 0.004                                     # край запаха чуть стоит
            if probe and idx >= 3 and y < 0.90:              # подсадка: пола спереди уже бёдер и рубахи; бока целы —
                out -= 0.060 * max(0.0, rz / max(1e-9, rl)) ** 2     # о них ловится кисть (hands_body)
            if probe and y in WAIST:
                out += 0.014                                     # подсадка: стан под поясом толще пояса
            sc = (rl + out) / max(1e-9, rl)
            q = Vector((rx * sc * k, y * k, (rz * sc + zc) * k))
            w = dict(mb.W[kd.find(q)[1]]) if ns else torso_weights(q, J, k)
            ids.append(mb.v(q, COL[part], w, part=part))
        rings.append(ids)
        parts.append(part)
        edge.append(je)
    apex = mb.v(Vector((0, 0.80 * k, 0)), COL[coat], {"Hips": 1.0}, part=coat)
    top = mb.v(Vector((0, 1.36 * k, -0.02 * k)), COL[parts[-1]], {"UpperChest": 1.0}, part=parts[-1])
    f0 = len(mb.F)
    loft_p(mb, rings, apex, top, parts[:-1], (coat, parts[-1]))
    rings_uv(mb, rings, (apex, top), (0.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, -1.0))
    ys = [sp[0] for sp in specs]
    i_out, i_col, i_sk = 3, len(specs) - 3, ys.index(0.915)
    mb.role("torso_f", faces=range(f0, len(mb.F)))
    mb.role("coat_outer_f", faces=range(f0 + i_out * n, f0 + i_col * n))         # наружу: от низа полы до ворота
    mb.role("over_skirt_f", faces=range(f0 + i_out * n, f0 + i_sk * n))          # пола: от низа до 0,915
    mb.role("waist_v", verts=[i for s_, y in enumerate(ys) if s_ >= 3 and y in WAIST for i in rings[s_]])
    kant = lin(_shade(palette(man or "m1")[coat], 0.78))
    for s_ in range(i_out, i_col):
        if max(ys[s_], ys[s_ + 1]) <= 1.36:
            fi = f0 + s_ * n + edge[s_]
            if c["trim"]:
                mb._fk[fi] = c["trim"]
            else:
                mb._fc[fi] = kant


def hat(mb, J, k, man, probe=False):
    """Шапка: суконный верх, меховой околыш валиком; жёсткая на Head, поверх волос. Отдельная сетка chr_hat.
    Подсадка: шапка на 26 мм меньше — уходит в голову (волосы подсадки ниже на 16 см, в них её не поймать)."""
    c, rh = head_center(k)
    th = HAIR[MEN[man]["hair"]][3]
    R = Vector((rh.x + (th + 0.007) * k, rh.y + (th + 0.006) * k, rh.z + (th + 0.007) * k))
    if probe:
        R = R - Vector((0.026, 0.026, 0.026)) * k
    n = 16
    yf, yk = 0.036 * k, 0.010 * k                      # низ околыша над серединой головы: спереди и сзади

    def yb(al):
        return yk + (yf - yk) * (0.5 + 0.5 * math.cos(al))

    def pt(Rr, y, al):
        t = max(-0.995, min(0.995, y / Rr.y))
        sn = math.sqrt(1.0 - t * t)
        return c + Vector((Rr.x * sn * math.sin(al), y, Rr.z * sn * math.cos(al)))

    rings, parts = [], []

    def ring(fn, part):
        rings.append([mb.v(fn(TAU * j / n), COL[part], {"Head": 1.0}, part=part) for j in range(n)])
        parts.append(part)

    ring(lambda al: pt(rh * 0.90, yb(al) + 0.004 * k, al), "hat_trim")
    ring(lambda al: pt(R * 1.03, yb(al) - 0.003 * k, al), "hat_trim")
    ring(lambda al: pt(R * 1.09, yb(al) + 0.012 * k, al), "hat_trim")
    ring(lambda al: pt(R * 1.05, yb(al) + 0.030 * k, al), "hat")
    for q in (0.30, 0.55, 0.75, 0.90):
        ring(lambda al, q=q: pt(R, yb(al) + 0.030 * k + (R.y * 0.985 - yb(al) - 0.030 * k) * q, al), "hat")
    pole_in = mb.v(c + Vector((0.0, yf * 0.5, 0.0)), COL["hat_trim"], {"Head": 1.0}, part="hat_trim")
    pole_top = mb.v(c + Vector((0.0, R.y, 0.0)), COL["hat"], {"Head": 1.0}, part="hat")
    loft_p(mb, rings, pole_in, pole_top, parts[:-1], ("hat_trim", "hat"))
    rings_uv(mb, rings, (pole_in, pole_top), c, (0.0, 1.0, 0.0), (0.0, 0.0, -1.0))
    mb.role("hat_v", verts=range(len(mb.V)))
    mb.role("hat_shell_v", verts=[i for r in rings[1:] for i in r] + [pole_top])     # наружу; кольцо 0 — в голове


def build(height=None, thigh=1.0, man="m1", names=None, probe=False, season="summer"):
    """thigh — толщина бедра под подолом (1 — как надо; подсадка проверки берёт толще). man — кто из MEN.
    probe — подсадка проверок men_check: рубаха под поясом и шея под воротом толще, кисти толще, борода и волосы ниже;
    у свиты и кожуха — пола уже бёдер, рубаха толще полы.
    height — рост; по умолчанию рост человека (people.json height_m): скелет и клипы собирать в том же росте.
    season — summer (рубаха), autumn (свита поверх), winter (кожух и шапка — ещё сетка chr_hat).
    names — имена сеток (тело, волосы, борода[, шапка]); по умолчанию chr_body, chr_hair, chr_beard, chr_hat."""
    if height is None:
        height = MEN[man]["height"]
    coat = SEASON_COAT[season]
    k = height / S.REF_H
    J = S.joints(height)
    nb, nh, nd, nt = (tuple(names) + ("chr_hat",))[:4] if names else ("chr_body", "chr_hair", "chr_beard", "chr_hat")
    body = MeshW(nb)
    torso(body, J, k, man, probe, coat)
    if coat:
        coat_torso(body, J, k, man, coat, probe)
    belt(body, J, k, man, over=COAT[coat]["d"] if coat else 0.0)
    if not coat:
        button(body, J, k)
    head(body, J, k, probe)
    left = MeshW("left")
    arm_left(left, J, k, man, probe, coat)
    leg_left(left, J, k, thigh, man)
    body.extend(left)
    body.extend(mirrored(left))
    if coat:                                          # порты под полой свиты и кожуха — те же вершины бедра
        body.role("under_v", verts=body._rv.get("thigh_v", []))
    paint(body, J, k, man)
    hair = MeshW(nh)
    hair_cap(hair, J, k, drop=0.16 * k if probe else 0.0, style=MEN[man]["hair"], back=MEN[man].get("hair_len"))
    if not probe:                 # подсадка: волосы ниже на 16 см обязаны войти в туловище — их не раскладываем
        drape_hair(hair, body, J, k)
    bd = MeshW(nd)
    beard(bd, J, k, drop=0.07 * k if probe else 0.0, style=MEN[man]["beard"], mustache=MEN[man]["mustache"],
          cut_y=MEN[man].get("beard_cut"))
    out = {"chr_body": body, "chr_hair": hair, "chr_beard": bd}
    if season == "winter":
        ht = MeshW(nt)
        hat(ht, J, k, man, probe)
        out["chr_hat"] = ht
    for x in out.values():
        x.person = MEN[man]["person"]
        x.probe_mix = probe
        if x is not body:
            paint_plain(x, man)
    return out


def build_men(season="summer"):
    """Все мужчины people.json, каждый в свой рост: {body_<id>, hair_<id>, beard_<id>[, hat_<id>], …}."""
    out = {}
    for m in MEN_ORDER:
        parts = build(man=m, names=("body_" + m, "hair_" + m, "beard_" + m, "hat_" + m), season=season)
        out.update({mb.name: mb for mb in parts.values()})
    return out


# ---------------------------------------------------------------- проверки сетки
def edge_errors(mb):
    """Рёбер не по правилу «ровно две грани, обход навстречу»: 0 — все части замкнуты и согласованы."""
    from collections import Counter
    de = Counter()
    for f in mb.F:
        for i in range(len(f)):
            de[(f[i], f[(i + 1) % len(f)])] += 1
    bad = 0
    for (a, b), c in de.items():
        if c != 1 or de.get((b, a), 0) != 1:
            bad += 1
    return bad


def component_volumes(mb):
    """Объём каждой связной части (м³): все должны быть > 0 — нормали наружу."""
    par = list(range(len(mb.V)))

    def find(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i

    for f in mb.F:
        for i in f[1:]:
            a, b = find(f[0]), find(i)
            if a != b:
                par[a] = b
    vol = {}
    for f in mb.F:
        p0 = mb.V[f[0]]
        for i in range(1, len(f) - 1):
            v = p0.dot(mb.V[f[i]].cross(mb.V[f[i + 1]])) / 6.0
            r = find(f[0])
            vol[r] = vol.get(r, 0.0) + v
    return sorted(vol.values())


# ---------------------------------------------------------------- по договору о ткани: части граней, цвет, развёртка
def has_parts(mb):
    return any(p is not None for p in getattr(mb, "_pk", []))


def face_part(mb, fi):
    """Часть грани: своя (полоса) или самая частая у её углов."""
    fk = mb._fk[fi] if fi < len(mb._fk) else None
    if fk is not None:
        return fk
    ks = [mb._pk[i] for i in mb.F[fi]]
    return max(ks, key=lambda x: (ks.count(x), -ks.index(x)))


def corner_colors(mb):
    """Цвет по углам граней (как пойдёт в GLB): RGB — цвет грани, иначе вид вершины, иначе опознавательный;
    альфа — номер ткани части грани / 7 (cloth.py)."""
    flat = []
    person = getattr(mb, "person", None)
    for fi, f in enumerate(mb.F):
        part = face_part(mb, fi)
        a = CL.person_alpha(person, part) if person is not None else CL.part_alpha(part)
        fc = mb._fc[fi] if fi < len(mb._fc) else None
        for ci, i in enumerate(f):
            c = fc if fc is not None else (mb._lk[i] if mb._lk[i] is not None else mb.C[i])
            aa = a
            if getattr(mb, "probe_mix", False) and fi % 37 == 0 and ci == 0:
                aa = ((round(a * CL.STEPS) + 1) % (CL.STEPS + 1)) / CL.STEPS
            flat += [c[0], c[1], c[2], aa]
    return flat


def corner_uvs(mb):
    """Развёртка по углам граней: кольца частей (u, v в метрах), у грани через шов малые u + обхват (cloth.seam_fix),
    у полюса — среднее соседей; лицо — прямая проекция (cloth.face_uv). -> (плоский список, сколько углов сдвинуто)."""
    flat, shifted = [], 0
    ff = mb.face_frame
    for fi, f in enumerate(mb.F):
        if ff is not None and fi < len(mb._fk) and mb._fk[fi] == "face":
            for i in f:
                flat += list(CL.face_uv(mb.V[i], ff[0], ff[1]))
            continue
        uv = [mb._uv[i] or (0.0, 0.0, 0.0) for i in f]
        circ = max(c for _, _, c in uv)
        known = [u for u, _, _ in uv if u is not None]
        if known and circ > 0:
            fixed = CL.seam_fix(known, circ)
            shifted += sum(1 for a, b in zip(known, fixed) if b != a)
        else:
            fixed = known
        mean = sum(fixed) / len(fixed) if fixed else 0.0
        it = iter(fixed)
        for u, v, _ in uv:
            flat += [next(it) if u is not None else mean, v]
    return flat, shifted


def make_object(mb, arm_ob, mat):
    """Сетка в Blender (перевод осей glTF -> Blender), группы вершин по костям, модификатор арматуры.
    Сетка с частями (тело, волосы, борода) — цвет по углам граней с альфой ткани и развёртка UVMap по договору."""
    import bpy
    me = bpy.data.meshes.new(mb.name)
    me.from_pydata([tuple(S.to_b(p)) for p in mb.V], [], [tuple(f) for f in mb.F])
    me.polygons.foreach_set("use_smooth", [True] * len(mb.F))
    if has_parts(mb):
        attr = me.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
        attr.data.foreach_set("color", corner_colors(mb))
        lay = me.uv_layers.new(name="UVMap")
        uv, mb.uv_seam_shifted = corner_uvs(mb)
        lay.data.foreach_set("uv", uv)
        me.uv_layers.active = lay
    else:
        attr = me.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="POINT")
        flat = []
        for c in mb.C:
            flat += [c[0], c[1], c[2], 1.0]
        attr.data.foreach_set("color", flat)
    me.color_attributes.active_color = attr
    me.update()
    me.materials.append(mat)
    ob = bpy.data.objects.new(mb.name, me)
    bpy.context.scene.collection.objects.link(ob)
    ob.parent = arm_ob
    groups = {}
    for b in S.NAMES:          # постоянный порядок групп — постоянный файл
        if any(bb == b for w in mb.W for bb, _ in w):
            groups[b] = ob.vertex_groups.new(name=b)
    for i, w in enumerate(mb.W):
        for b, x in w:
            groups[b].add([i], x, "REPLACE")
    md = ob.modifiers.new("arm", "ARMATURE")
    md.object = arm_ob
    return ob


# ---------------------------------------------------------------- ноша (реквизит на кости)
PROP_COL = {"bark": "#6E4E33", "end": "#D9B07C", "sack": "#C2B08E", "sack_dark": "#A8956F", "seam": "#A89470"}


class Prop:
    """Ноша: сетка в своих осях (glTF: Y вверх, начало — середина низа, как она лежит на земле; ответ клиента 29.11),
    вся на кости Prop с весом 1. Хваты — в осях ноши: (точка, нормаль ладони, пальцы). Масса и центр масс — для
    проверки равновесия. carry — как ноша сидит на теле в ходьбе: (кость, Matrix 4×4 ноши в осях кости в позе)."""

    def __init__(self, name, mb, grips, mass, com, size, carry=None, symmetric_yaw=False):
        self.name, self.mb, self.grips, self.mass, self.com, self.size = name, mb, grips, mass, com, size
        self.carry = carry
        self.symmetric_yaw = symmetric_yaw


W_PROP = {"Prop": 1.0}


def prop_log(length=2.0, radius=0.072, lift=0.0, height=S.REF_H):
    """Короткое бревно (2 м, около 26 кг): ось вдоль Z, лежит на земле; начало — середина бревна снизу.
    В ходьбе — на правом плече, передний конец на 8° выше (как было на кости RightShoulder)."""
    mb = MeshW("prop_log")
    r = radius
    n = 12
    d, u, w = Vector((0, 0, 1)), Vector((0, 1, 0)), Vector((-1, 0, 0))     # кольца против часовой вокруг +Z
    c0 = Vector((0, r, 0))
    p0, p1 = c0 - d * (length / 2), c0 + d * (length / 2)
    rings = []
    for cc, rr, col in ((p0 + d * 0.004, r * 0.86, PROP_COL["end"]), (p0 + d * 0.012, r, PROP_COL["bark"]),
                        (c0 - d * 0.36, r * 1.02, PROP_COL["bark"]), (c0 + d * 0.29, r * 0.99, PROP_COL["bark"]),
                        (p1 - d * 0.012, r * 0.97, PROP_COL["bark"]), (p1 - d * 0.004, r * 0.83, PROP_COL["end"])):
        ids = [mb.v(cc + (u * math.cos(TAU * j / n) + w * math.sin(TAU * j / n)) * rr, col, W_PROP) for j in range(n)]
        rings.append(ids)
    loft(mb, rings, mb.v(p0, PROP_COL["end"], W_PROP), mb.v(p1, PROP_COL["end"], W_PROP))
    # прежняя посадка на плечо (исходная поза, рост 1,70): ось бревна через c, вперёд и на 8° вверх
    a = math.radians(8.0)
    dw = Vector((0.0, math.sin(a), math.cos(a)))
    up = Vector((0.0, math.cos(a), -math.sin(a)))
    kk = height / S.REF_H
    c = Vector((-0.168 * kk, 1.478 * kk + lift, -0.02 * kk))        # lift — плечо свиты и кожуха толще
    M = Matrix((up.cross(dw), up, dw)).transposed().to_4x4()                # оси ноши -> мир
    M.translation = c + dw * (0.03 * length) - up * r                       # середина бревна снизу
    carry = ("RightShoulder", S.rest_world(height)["RightShoulder"].inverted() @ M)
    g_pt = Vector((-0.60 * r, r - 0.80 * r, 0.30))                         # снизу справа, на 36 см впереди плеча
    palm = Vector((0.60, 0.80, 0.0)).normalized()                            # ладонь вверх и к оси бревна
    grips = {"RightHand": (g_pt, palm, Vector((0.0, 0.0, 1.0)))}
    vol = math.pi * r * r * length
    return Prop("log", mb, grips, mass=round(vol * 800.0, 1), com=Vector((0, r, 0)), size=(2 * r, 2 * r, length),
                carry=carry, symmetric_yaw=True)


# мешок: сечения снизу вверх — (высота, полуширина X, полутолщина Z, сдвиг центра по Z, показатель суперэллипса)
SACK = [(0.000, 0.150, 0.088, 0.000, 2.2), (0.012, 0.196, 0.118, 0.000, 2.4), (0.045, 0.226, 0.134, 0.000, 2.6),
        (0.140, 0.240, 0.142, 0.000, 2.7), (0.360, 0.244, 0.143, 0.000, 2.7), (0.600, 0.238, 0.138, 0.004, 2.6),
        (0.720, 0.228, 0.124, 0.014, 2.5), (0.790, 0.216, 0.090, 0.040, 2.3), (0.835, 0.207, 0.056, 0.068, 2.2),
        (0.862, 0.200, 0.032, 0.088, 2.1), (0.878, 0.192, 0.016, 0.100, 2.0)]
SACK_TOP = (0.886, 0.106)        # шов наверху: высота, сдвиг по Z
SACK_EARS = ((0.188, 0.868, 0.098), (0.226, 0.902, 0.122))     # ушко: от угла шва — наружу, вверх, к +Z


def sack_section(y):
    for a, b in zip(SACK[:-1], SACK[1:]):
        if y <= b[0]:
            t = (y - a[0]) / (b[0] - a[0])
            return tuple(a[i] + (b[i] - a[i]) * t for i in range(1, 5))
    return SACK[-1][1:]


def prop_sack():
    """Мешок зерна или муки: 4 меры = 4 пуда, около 64 кг (механика ядра §1 и 13.6). Стоит на дне; верх зашит, край
    шва завален к стороне +Z, по углам шва — ушки, за них берут через плечи. Объём ~0,085 м³ при насыпной плотности
    зерна ~750 кг/м³. Носят на спине: сторона +Z прижата к спине, ушки у плеч, корпус вперёд."""
    mb = MeshW("prop_sack")
    n = 20
    rings = []
    for (y, A, B, zc, pw) in SACK:
        ids = []
        for j in range(n):
            t = TAU * j / n                         # против часовой, если смотреть сверху вниз по ходу +Y: x=cos, z=-sin
            cx, sz = math.cos(t), -math.sin(t)
            x = A * math.copysign(abs(cx) ** (2.0 / pw), cx)
            z = zc + B * math.copysign(abs(sz) ** (2.0 / pw), sz)
            col = PROP_COL["sack_dark"] if y < 0.05 else (PROP_COL["seam"] if y > 0.85 else PROP_COL["sack"])
            ids.append(mb.v((x, y, z), col, W_PROP))
        rings.append(ids)
    bottom = mb.v((0, 0, 0), PROP_COL["sack_dark"], W_PROP)
    top = mb.v((0, SACK_TOP[0], SACK_TOP[1]), PROP_COL["seam"], W_PROP)
    loft(mb, rings, bottom, top)
    grips = {}
    for sx, hand in ((1, "LeftHand"), (-1, "RightHand")):
        (x0, y0, z0), (x1, y1, z1) = SACK_EARS
        capsule(mb, (sx * x0, y0, z0), (sx * x1, y1, z1), [(0, 0.024), (1, 0.015)], 8, PROP_COL["seam"],
                lambda p, t: W_PROP, cap0=2, cap1=2)
        gp = Vector((sx * 0.212, 0.886, 0.112))                     # кулак на ушке
        fing = Vector((-sx * 0.10, -0.62, -0.78)).normalized()      # пальцы через плечо назад и вниз
        palm = Vector((0, -1.0, 0.35))
        palm = (palm - fing * palm.dot(fing)).normalized()           # ладонью вниз, на ушко
        grips[hand] = (gp, palm, fing)
    # объём и центр масс по сечениям (площадь суперэллипса 4AB·Γ(1+1/p)²/Γ(1+2/p))
    vol, my, mz = 0.0, 0.0, 0.0
    ys = [i * 0.886 / 400 for i in range(401)]
    for a, b in zip(ys[:-1], ys[1:]):
        y = 0.5 * (a + b)
        A, B, zc, pw = sack_section(y)
        area = 4 * A * B * math.gamma(1 + 1 / pw) ** 2 / math.gamma(1 + 2 / pw)
        vol += area * (b - a)
        my += area * (b - a) * y
        mz += area * (b - a) * zc
    mass = 64.0
    return Prop("sack", mb, grips, mass=mass, com=Vector((0, my / vol, mz / vol)), size=(0.488, 0.886, 0.286),
                symmetric_yaw=False), vol


def props(season="summer", height=S.REF_H):
    """Ноша; бревно на плече — выше на толщину свиты или кожуха и в рост человека."""
    sack, vol = prop_sack()
    sack.volume = vol
    coat = SEASON_COAT.get(season)
    return {"log": prop_log(lift=COAT[coat]["d"] if coat else 0.0, height=height), "sack": sack}
