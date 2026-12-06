"""Проверки фигуры по готовому GLB во всех клипах — «физика сразу» (производство §16): ничто не проходит сквозь другое.

- layers — внутренний слой не выходит наружу внешнего: бедро под подолом, рубаха под поясом, шея под воротом
  (у свиты и кожуха — рубаха и порты под полой). Вершина внутреннего слоя снаружи ближайшей грани внешнего дальше
  LAYER_MM — «мимо» (обобщение clips.pokes).
- head_parts — борода и волосы (жёсткие на Head) не входят в туловище глубже INTO_MM: голова опущена, корпус наклонён.
- hands_body — кисти не входят в своё тело (туловище, бёдра, голени, голова) глубже HAND_MM.
- fabric — одна ткань на грань (cloth.py п. 7): у всех вершин треугольника тела, волос и бороды один номер ткани.
- hat — шапка не в голове и не в волосах: наружная оболочка шапки (роль hat_shell_v) не глубже HAT_MM. Шапка, голова и
  верх волос жёсткие на Head — их взаимное место в любом кадре то же, что в исходной позе; меряем по ней.
Части узнаём не по цвету, а по ролям сетки-источника (body.MeshW.role): вершина GLB -> вершина MeshW по месту в
исходной позе. Сидя — с ключом формы подола (вес из клипа). Подсадка — body.build(probe=True): рубаха под поясом и
шея под воротом толще, кисти толще, борода и волосы ниже — каждая проверка обязана сказать «мимо».
Договор с clips.py: check(glb_path, parts) -> {имя клипа: числа и checks}; parts — словарь body.build().
"""
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

import cloth as CL
import glbread as R
import poses_build as PB

LAYER_MM = 3.0     # как у подола: вершина вышла наружу внешнего слоя дальше 3 мм
INTO_MM = 3.0      # борода и волосы вошли в туловище глубже 3 мм
HAND_MM = 5.0      # кисть вошла в тело глубже 5 мм (касание мягкое: ладонь на колене)
HAT_MM = 3.0       # шапка вошла в голову или волосы глубже 3 мм

# бедро под подолом рубахи — уже проверка подола в clips.py (pokes, тот же способ); здесь — остальные слои
PAIRS = (("belt", "waist_v", "belt_f"), ("collar", "neck_v", "collar_f"), ("over_skirt", "under_v", "over_skirt_f"),
         ("coat", "shirt_under_v", "coat_outer_f"))      # свита и кожух: порты под полой, рубаха под станом
INTO = (("head_parts", "chr_hair", "hair_v", ("torso_f",), INTO_MM),
        ("head_parts", "chr_beard", "beard_v", ("torso_f",), INTO_MM),
        ("head_parts", "chr_hat", "hat_v", ("torso_f",), INTO_MM),
        ("hands_body", "chr_body", "hand_v", ("torso_f", "thigh_f", "shin_f", "head_f"), HAND_MM))


def _map(mb, P):
    """Вершины MeshW -> индексы вершин GLB (то же место в исходной позе)."""
    kd = KDTree(len(P))
    for i, p in enumerate(P):
        kd.insert(Vector(p), i)
    kd.balance()
    out, worst = np.zeros(len(mb.V), int), 0.0                       # noqa: E501
    for i, v in enumerate(mb.V):
        _, j, d = kd.find(v)
        out[i] = j
        worst = max(worst, d)
    return out, worst


def _bvh(P, faces):
    used = sorted({i for f in faces for i in f})
    rm = {i: k for k, i in enumerate(used)}
    return BVHTree.FromPolygons([tuple(P[i]) for i in used], [tuple(rm[i] for i in f) for f in faces])


def _outside(bvh, pts, tol, reach=0.06):
    """Сколько точек снаружи поверхности дальше tol, как далеко (м) и какая дальше всех (номер в pts)."""
    n, worst, iw = 0, 0.0, None
    for j, p in enumerate(pts):
        loc, nor, _, dist = bvh.find_nearest(Vector(p), reach)
        if loc is not None:
            d = (Vector(p) - loc).dot(nor)
            if d > tol:
                n += 1
            if d > worst:
                worst, iw = d, j
    return n, worst, iw


RAY = Vector((0.21, 0.93, 0.30)).normalized()      # луч чётности: косо, чтобы не скользить по граням


def _parity(bvh, p, reach=3.0):
    """Точка внутри замкнутой поверхности, если луч из неё пересёк поверхность нечётное число раз."""
    o, hits = Vector(p), 0
    for _ in range(64):
        loc, _, _, dist = bvh.ray_cast(o, RAY, reach)
        if loc is None:
            break
        hits += 1
        o = loc + RAY * 1e-6
    return hits % 2 == 1


def _inside(bvh, pts, reach=0.08):
    """Как глубоко точки внутри замкнутой поверхности (м). Знак ближайшей грани у острой складки (верх ворота,
    кромка подола) врёт, поэтому «внутри» подтверждаем лучом чётности."""
    worst = 0.0
    for p in pts:
        loc, nor, _, dist = bvh.find_nearest(Vector(p), reach)
        if loc is not None and dist > worst and (Vector(p) - loc).dot(nor) < 0 and _parity(bvh, p):
            worst = dist
    return worst


def fabric_mixed(gl, node):
    """Граней, где у вершин разные номера ткани (альфа цвета): договор cloth.py п. 7 — одна ткань на грань."""
    pr = gl.js["meshes"][gl.js["nodes"][node]["mesh"]]["primitives"][0]
    a = np.round(gl.acc(pr["attributes"]["COLOR_0"])[:, 3].astype(float) * CL.STEPS).astype(int)
    tri = gl.acc(pr["indices"]).reshape(-1, 3).astype(int)
    return int(np.count_nonzero((a[tri[:, 0]] != a[tri[:, 1]]) | (a[tri[:, 0]] != a[tri[:, 2]])))


def check(glb_path, parts, clip_names=None):
    gl = R.GLB(glb_path)
    names = gl.names()
    anims = gl.animations()
    nodes = {k: names.index(k) for k in ("chr_body", "chr_hair", "chr_beard", "chr_hat") if k in names and k in parts}
    mixed = sum(fabric_mixed(gl, nd) for nd in nodes.values())
    skins = {k: PB.Skin(gl, nd) for k, nd in nodes.items()}
    maps, map_err = {}, 0.0
    for k in nodes:
        maps[k], e = _map(parts[k], skins[k].P)
        map_err = max(map_err, e)
    body = parts["chr_body"]
    pairs = [(nm, [int(i) for i in body._rv.get(iv, [])], [body.F[i] for i in body._rf.get(of, [])])
             for nm, iv, of in PAIRS if body._rv.get(iv) and body._rf.get(of)]
    # цели «внутрь»: каждая замкнутая часть своим деревом (бёдра и голени — по ноге), иначе знак грани врёт
    into = []
    for chk, mesh, iv, targets, tol in INTO:
        if mesh not in nodes:
            continue
        pts = [int(i) for i in parts[mesh]._rv.get(iv, [])]
        tg = []
        for t in targets:
            faces = [body.F[i] for i in body._rf.get(t, [])]
            groups = ([[f for f in faces if body.V[f[0]].x > 0], [f for f in faces if body.V[f[0]].x <= 0]]
                      if t in ("thigh_f", "shin_f") else [faces])
            tg += [(t, fs, sorted({i for f in fs for i in f})) for fs in groups if fs]
        into.append((chk, mesh, pts, tg, tol))
    hat_mm = None
    if "chr_hat" in nodes and "chr_hair" in nodes and parts["chr_hat"]._rv.get("hat_shell_v"):
        rest = {k: skins[k].P[maps[k]] for k in ("chr_body", "chr_hair", "chr_hat")}     # по вершинам MeshW
        pts = rest["chr_hat"][[int(i) for i in parts["chr_hat"]._rv["hat_shell_v"]]]
        head_bvh = _bvh(rest["chr_body"], [body.F[i] for i in body._rf.get("head_f", [])])
        hair_bvh = _bvh(rest["chr_hair"], parts["chr_hair"].F)
        hat_mm = round(1000 * max(_inside(head_bvh, pts), _inside(hair_bvh, pts)), 1)
    out = {}
    for an_name, an in sorted(anims.items()):
        clip = an_name[:-5] if an_name.endswith("-loop") else an_name
        if clip_names is not None and clip not in clip_names:
            continue
        times = sorted(set(float(t) for ch in an.values() for v in ch.values() for t in v[0]))
        lay = {nm: [0, 0.0, None] for nm, _, _ in pairs}
        deep = {"head_parts": [0.0, None], "hands_body": [0.0, None]}
        for t in times:
            W = R.world_mats(gl, an, t)
            wm = PB.morph_weight(an, nodes["chr_body"], t)
            P = {k: skins[k](W, wm if k == "chr_body" else 0.0)[maps[k]] for k in nodes}
            Pb = P["chr_body"]
            for nm, iv, faces in pairs:
                bv = _bvh(Pb, faces)
                cnt, w, iw = _outside(bv, Pb[iv], LAYER_MM / 1000.0)
                lay[nm][0] = max(lay[nm][0], cnt)
                if w > lay[nm][1]:                 # где слой вышел дальше всего: часть, кость, высота в исходной позе, миг
                    vi = iv[iw]
                    lay[nm][1], lay[nm][2] = w, "%s, %s, y=%.2f, t=%.2f" % (body._pk[vi], body.W[vi][0][0], body.V[vi].y, t)
            for chk, mesh, iv, tg, tol in into:
                pts = P[mesh][iv]
                for tname, fs, ids in tg:
                    lo, hi = Pb[ids].min(0) - 0.01, Pb[ids].max(0) + 0.01
                    near = pts[np.all((pts > lo) & (pts < hi), axis=1)]
                    if not len(near):
                        continue
                    d = _inside(_bvh(Pb, fs), near)
                    if d > deep[chk][0]:
                        deep[chk] = [d, "%s в %s, t=%.2f" % (mesh.replace("chr_", ""), tname[:-2], t)]
        r = {"layer_poke_vertices_max": {nm: v[0] for nm, v in lay.items()},
             "layer_out_max_mm": {nm: round(1000 * v[1], 1) for nm, v in lay.items()},
             "layer_out_where": {nm: v[2] for nm, v in lay.items() if v[0]},
             "head_parts_into_body_mm": round(1000 * deep["head_parts"][0], 1), "head_parts_where": deep["head_parts"][1],
             "hands_into_body_mm": round(1000 * deep["hands_body"][0], 1), "hands_where": deep["hands_body"][1]}
        r["fabric_faces_mixed"] = mixed
        r["checks"] = dict(fabric=mixed == 0, layers=all(v[0] == 0 for v in lay.values()),
                           head_parts=deep["head_parts"][0] * 1000 <= INTO_MM,
                           hands_body=deep["hands_body"][0] * 1000 <= HAND_MM)
        if hat_mm is not None:
            r["hat_into_head_or_hair_mm"] = hat_mm
            r["checks"]["hat"] = hat_mm <= HAT_MM
        out[clip] = r
        out[an_name] = r              # свои сборки (бревно, встречные) зовут клип и с «-loop»
    return out, dict(map_max_err_m=float("%.1e" % map_err), pairs=[nm for nm, _, _ in pairs])
