"""Постройки первой волны для игры (выбор владельца 30.11): стройка по кускам, как у избы и амбара (barn.py), — одна
сетка дерева, номер куска во втором UV, колышки разметки по углам главного сруба, цоколь на камнях (vbase), json
стадий того же вида; предметы и вещи двора — отдельный GLB <модель>_props.glb, видны у готовой постройки.

blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/bld_game.py -- --only woodcutters,mill [--seed 1] [--out art/out]

Постройка — вариант CHOSEN из art/blender/bld_<id>.py, то же зерно, что у buildings.py: модель совпадает с превью
страницы выбора (вещи двора — штабели, поленницы, щепа, снопы, кадки — в превью лежат в сетке дерева, здесь — в дереве
предметов; камней цоколя в превью нет). Правило построителя vroof.trim_under_roof — как в buildings.py. Порядок кусков:
разметка → цоколь → окладной венец → венцы снизу вверх (все срубы вместе, по высоте середины бревна, внутри венца
вкруговую) → фронтоны → слеги → кровля от торца, по доске на скат → охлупень → двери → окна → крыльцо → свои стадии
(вымостка, изгородь, вешала, рамы, жерди, козлы, яма, грядка). Доли: до первого куска тёса — брёвна по длине, с него —
дерево по объёму; stakes_until — последний кусок брёвен.
Выход в <out>: bld_<id>_s<зерно>.glb (лист фактуры tex/, как у избы), _props.glb, _stages.json, .json (числа, проверки).
Проверки — «мимо», выход 1; у каждой подсадка, которую она обязана поймать:
- вершин вне кусков 0; рёбра у двух граней; куски с объёмом и подряд; колышков 4; доли не убывают; брёвна стен до тёса;
- сквозь кровлю 0 (vroof.through_roof после правила построителя);
- проходы у дверей (srub_check.door_problems): просвет, ширина, порог и крыльцо или ступени на опоре; перед дверью пусто;
- предмет сквозь бревно 0, след предмета не ближе 5 см к концам брёвен, опора предметов (луч вниз не длиннее 3 см,
  иначе подвес или прислон);
- кучи не ближе 3 см к стройке (vbase.gap_check) и в своей полосе (сбоку и сзади не дальше половины участка + 1,5 м,
  спереди + 3 м; кучи честные — мест по цене постройки, vpiles.site_cost), проход у штабелей и козел не уже 0,8 м,
  кровли срубов не лежат одна на другой (зазор в плане не меньше 5 см), цепы на току не задевают друг друга, изгородь и
  клади;
- у двора с честными штабелями (info["stacks"], плотники 9×9): штабели — vpiles.pile_check с подсадками (на подкладках,
  в ложбинах, на брусках, ничто не входит в другое); к проходу 0,8 м у каждого штабеля и козел — прямой ход от края
  участка, пара с бревном заходит гуськом (подсадка — ход заперт с обоих концов); у бревна на козлах по метру с концов
  свободно (подсадка — вещь у конца).
"""
import argparse
import importlib
import json
import math
import os
import random
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bpy                      # noqa: E402,F401
import numpy as np              # noqa: E402
from mathutils import Vector    # noqa: E402
from mathutils.bvhtree import BVHTree   # noqa: E402

import srub_check               # noqa: E402
import vbase                    # noqa: E402
import vcloth                   # noqa: E402
import vgeo as g                # noqa: E402
import vpiles                   # noqa: E402
import vroof                    # noqa: E402
import woodtex as wt            # noqa: E402

IDS = ["woodcutters", "carpentry", "gumno", "mill", "bakery", "fishery", "hunters", "foragers", "garden", "healer"]
SMOKY = ("woodcutters", "mill", "bakery", "fishery", "hunters", "healer")    # топятся по-чёрному
TEX_DIR = os.path.join(HERE, "..", "out", "tex")
TEX = ("wood_g050_col.png", "wood_g050_nrm.png")
PILES_DIR = os.path.join(HERE, "..", "..", "game", "art", "models")
TITLES = dict(mark="разметка: колышки по углам", stones="цоколь: камни под углы и вдоль стен",
              base="основание: окладной венец", gable="фронтоны", slegi="слеги: прогоны под кровлей",
              ridge="конёк: охлупень", door="двери", window="волоковые окна", porch="крыльцо и ступени",
              floor="пол сеней из плах", vymostka="вымостка у входа", fence="изгородь", veshala="вешала для сетей",
              frames="рамы для шкур", poles="жерди с подвесом", kozly="козлы", yama="яма под крышкой",
              beds="грядка в обвязке")
TAIL = ["gable", "slegi", "roof", "ridge", "door", "window", "porch", "floor", "vymostka", "fence", "veshala", "frames",
        "poles", "kozly", "yama", "beds"]
FOOT_KIND = dict(porch="крыльцо", floor="вымостка", vymostka="вымостка", fence="изгородь", veshala="вешала",
                 frames="рамы для шкур", poles="жерди", kozly="козлы", yama="яма", beds="грядка")
WHAT = {"log": "бревно", "board": "доска", "stake": "колышек", "stone": "камень", "hole": "окошко"}
MATERIAL = ("log", "board")
GAP_SIDE, GAP_FRONT = vpiles.STRIP["-x"], vpiles.STRIP["+z"]   # полоса зазора у края участка (механика 14.9)
ROOF_GAP = 0.05                     # м: кровли срубов врозь (своё)
FENCE_GAP = 0.05                    # м: изгородь не ближе к брёвнам срубов и кладям (своё)
FLAIL_PIN = (2.12, 2.08)            # м: цепы друг от друга — 2,1 (механика §12, гумно: размах 1,05): в порядке, мимо
STAGE_PIN = (0.025, 0.035)          # м: кусок над землёй на стадии — опора до 3 см: в порядке, мимо

GROUND_NAME = dict(stones="камень", wall="нижний венец", post="столб", stulya="стул", mark="колышек разметки")
WALK_KEYS = ("porch", "floor", "vymostka")    # ходовые части контура (walk): крыльцо со ступенями, вымостка, пол сеней
MARK_OVER = 0.235    # колышек разметки вбит в землю: сбоку и сзади не дальше 0,235 м за участком (механика 14.9)


def walls_stage(st):
    return st == "base" or st == "gable" or st.startswith("course")


# ---------------------------------------------------------------- сборка варианта
def frame_pt(info, x, y):
    deg, dx, dy = info.get("frame", (0.0, 0.0, 0.0))
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return (x * c - y * s + dx, x * s + y * c + dy)


def srub_box(info, G, grow=0.0):
    """Рамка сруба G по наружным плоскостям стен в осях модели (с поворотом и сдвигом info["frame"])."""
    pts = [frame_pt(info, G["ox"] + sx * (G["ax"] + G["r"] + grow), G["oy"] + sy * (G["ay"] + G["r"] + grow))
           for sx in (-1, 1) for sy in (-1, 1)]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return vroof.Box(min(xs), max(xs), min(ys), max(ys), 0.0, G["z_top"])


def build(bid, seed):
    mod = importlib.import_module("bld_" + bid)
    i = mod.CHOSEN - 1
    rng = random.Random(seed * 1000 + i * 17 + 5)                 # как buildings.build_variant
    wood, props = g.MB(salt=seed * 100 + i), g.MB(salt=seed * 100 + i + 50)
    props.cloth, props.wood = g.MB(salt=seed * 100 + i + 70), g.MB(salt=seed * 100 + i + 90)
    wood.rec = []
    info = mod.VARIANTS[i]["build"](rng, wood, props)
    # правило построителя — как в buildings.py: бревно и доска не кровли ниже низа кровли над ними на 1,5 см
    faces = vroof.faces_from_pieces([dict(pts=wood.V[pc["v0"]:pc["v1"]], what="доска") for pc in wood.rec
                                     if pc["role"] == "roof" and pc["kind"] == "board"])
    skip = {k for k, pc in enumerate(wood.rec) if pc["role"] in ("roof", "ridge")}
    trim = vroof.trim_under_roof(wood.V, wood.P, skip, faces)
    vroof.trim_under_roof(props.wood.V, [-1] * len(props.wood.V), skip, faces)   # вещи двора в превью — в той же сетке
    return mod, wood, props, info, trim


def add_stakes(wood, info, seed, lot=None):
    """Колышки разметки по углам главного сруба (у постройки без сруба — где сказал вариант), свой поток случайностей.
    Колышек — у угла снаружи, в 0,12 м от наружных плоскостей; если так он выйдет за участок сбоку или сзади дальше
    MARK_OVER (с толщиной 0,04 м), — у того же угла внутри линии стены, в 0,07 м от её внутренней плоскости: мимо
    выпусков и углового камня (02.12)."""
    r2 = random.Random(seed * 31 + 7)
    light, end = g.hexs(g.PAL["wood_light"]), g.hexs(g.PAL["end_grain"])
    G = info.get("geom")
    if G is not None:
        def at(sx, sy, ix=False, iy=False):
            dx = G["ax"] - G["r"] - 0.07 if ix else G["ax"] + G["r"] + 0.12
            dy = G["ay"] - G["r"] - 0.07 if iy else G["ay"] + G["r"] + 0.12
            return frame_pt(info, G["ox"] + sx * dx, G["oy"] + sy * dy)

        def over(p):                                    # выступ колышка за участок сбоку и сзади (зад — +y Blender)
            return max(abs(p[0]) - lot[0] / 2, p[1] - lot[1] / 2) + 0.04
        pts = []
        for sx in (-1, 1):
            for sy in (-1, 1):
                p = at(sx, sy)
                if lot is not None and over(p) > MARK_OVER:
                    p = next((q for q in (at(sx, sy, True), at(sx, sy, False, True), at(sx, sy, True, True))
                              if over(q) <= MARK_OVER), p)
                pts.append(p)
    else:
        pts = list(info["stakes_at"])
    for x, y in pts:
        wood.cur = len(wood.rec)
        n0 = len(wood.V)
        g.add_log(wood, (x, y, -0.08), (x, y, 0.48), 0.04, r2, segs=6, profile=((0.0, 0.6), (0.04, 1.0)),
                  wobble=0.0, lump=0.0, taper=0.25, sag=0.0, col_side=light, col_end=end, col_heart=end,
                  col_ring=end, cap_rings=0, dome=0.01)
        wood.rec.append(dict(role="mark", kind="stake", v0=n0, v1=len(wood.V), L=0.56, r=0.04))


def add_stones(wood, info, seed):
    """Цоколь на камнях (vbase, как izba.py): под окладным венцом каждого сруба на земле — углы и вдоль стен; верх камня —
    под низом ближнего бревна стены, низ на 0,45 м ниже земли. Срубы на стульях (lift) стоят на стульях — без камней."""
    rng_st = random.Random(seed * 7919 + 4243)
    wall_v = np.array([tuple(v) for pc in wood.rec if pc["role"] == "wall" and pc["kind"] == "log"
                       for v in wood.V[pc["v0"]:pc["v1"]]])
    n = 0
    for G in info.get("srubs", []):
        lift = G["z0"] - G["r"] + 0.02
        if lift > 0.05:
            continue
        for x, y, zb, zt in vbase.plinth_specs([srub_box(info, G)], G["r"], G["z0"] - G["r"]):
            m = (np.abs(wall_v[:, 0] - x) < 0.25) & (np.abs(wall_v[:, 1] - y) < 0.25)
            top = float(wall_v[m, 2].min()) if m.any() else zt
            n0 = len(wood.V)
            wood.cur = len(wood.rec)
            vbase.stone(wood, (x, y, zb, top), rng_st, os.path.join(TEX_DIR, TEX[0]))
            wood.rec.append(dict(role="stones", kind="stone", v0=n0, v1=len(wood.V)))
            n += 1
    return n


def coverage(nv, rec):
    """Сколько вершин ни в одном куске и сколько — в двух (номера кусков у вершин стройки)."""
    cov = np.zeros(nv, dtype=np.int32)
    for pc in rec:
        cov[pc["v0"]:pc["v1"]] += 1
    return int((cov == 0).sum()), int((cov > 1).sum())


def order_pieces(wood, info):
    """Стадия каждого куска и порядок кладки; перенумеровать вершины. Возвращает (куски по порядку, порядок стадий)."""
    G = info.get("geom")
    n = G["n"] if G else 0
    for k, pc in enumerate(wood.rec):
        vs = wood.V[pc["v0"]:pc["v1"]]
        pc["id"] = k
        pc["z"] = [min(v.z for v in vs), max(v.z for v in vs)]
        pc["c"] = [sum(v.x for v in vs) / len(vs), sum(v.y for v in vs) / len(vs), sum(v.z for v in vs) / len(vs)]
        role = pc["role"]
        if role == "wall" and G:
            c = max(0, int(math.floor((pc["c"][2] - (G["z0"] - 0.5 * G["s"])) / G["s"] + 1e-6)))
            pc["stage"] = "base" if c == 0 else ("course%d" % c if c < n else "gable")
        elif role in ("stulya", "post"):
            pc["stage"] = "base"
        elif role == "mark":
            pc["stage"] = "mark"
        else:
            pc["stage"] = role
    gorder = ["mark", "stones", "base"] + ["course%d" % c for c in range(1, n)] + TAIL
    unknown = sorted({pc["stage"] for pc in wood.rec if pc["stage"] not in gorder})
    if unknown:
        raise SystemExit("кусок без стадии: %s" % unknown)
    if G:
        C = frame_pt(info, G["ox"], G["oy"])
        deg = info.get("frame", (0.0,))[0]
        rd = (math.cos(math.radians(deg)), math.sin(math.radians(deg)))
    else:
        C, rd = (0.0, 0.0), (1.0, 0.0)
    corner = math.atan2(-1.0, -1.0)
    v_wall = (G["ay"] + G["r"]) if G else 0.0

    def okey(pc):
        st = gorder.index(pc["stage"])
        cx, cy = pc["c"][0] - C[0], pc["c"][1] - C[1]
        if pc["stage"] == "roof":
            u, v = cx * rd[0] + cy * rd[1], -cx * rd[1] + cy * rd[0]
            if pc.get("area", 1.0) < 0.2:      # дрань: ряд над стеной, ряды вверх к коньку, свес стрехи — последним
                av = abs(v)                    # (каждый ряд ложится на уже лежащий нижний), в ряду — от торца
                over = 1 if av > v_wall else 0
                return (st, over, round((av if over else -av) / 0.2), 0 if v > 0 else 1, round(u, 2), pc["id"])
            return (st, round(u, 2), 0 if v > 0 else 1, pc["id"])   # тёс: доска за доской от торца, по доске на скат
        return (st, round(pc["z"][0] / 0.05), round((math.atan2(cy, cx) - corner) % g.TAU, 3), pc["id"])

    seq = sorted(wood.rec, key=okey)
    final = {pc["id"]: i for i, pc in enumerate(seq)}
    P = [0] * len(wood.V)
    for pc in wood.rec:
        for j in range(pc["v0"], pc["v1"]):
            P[j] = final[pc["id"]]
    wood.P = P
    for i, pc in enumerate(seq):
        pc["n"] = i
    return seq, [s for s in gorder if any(pc["stage"] == s for pc in seq)]


def piece_volumes(mb):
    pvol = {}
    for f in mb.F:
        p0, pn = mb.V[f[0]], mb.P[f[0]]
        for i in range(1, len(f) - 1):
            pvol[pn] = pvol.get(pn, 0.0) + p0.dot(mb.V[f[i]].cross(mb.V[f[i + 1]])) / 6.0
    return pvol


# ---------------------------------------------------------------- геометрия для проверок
def pca(P):
    c = P.mean(axis=0)
    w, v = np.linalg.eigh((P - c).T @ (P - c))
    return c, v[:, ::-1]


def capsule(P):
    """Бревно как капсула: середина, ось, полудлина до торца, радиус (медиана расстояний от оси)."""
    c, ax = pca(P)
    a = ax[:, 0]
    d = (P - c) @ a
    r = float(np.median(np.linalg.norm((P - c) - np.outer(d, a), axis=1)))
    return c, a, float(np.abs(d).max()), r


def components(mb):
    """Связные части сетки по граням: списки номеров вершин."""
    par = list(range(len(mb.V)))

    def find(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i
    for f in mb.F:
        r0 = find(f[0])
        for k in f[1:]:
            rk = find(k)
            if rk != r0:
                par[rk] = r0
    out = {}
    for i in range(len(mb.V)):
        out.setdefault(find(i), []).append(i)
    return list(out.values())


def items_of(props):
    """Предметы и вещи двора: связные части props, ткани и дерева предметов — с вершинами, рамкой и OBB."""
    out = []
    for nm, mb in (("предмет", props), ("ткань", props.cloth), ("вещь двора", props.wood)):
        if not mb.V:
            continue
        A = np.array([tuple(v) for v in mb.V])
        for idx in components(mb):
            P = A[idx]
            if len(P) < 4:
                continue
            c, ax = pca(P)
            q = (P - c) @ ax
            lo, hi = q.min(axis=0), q.max(axis=0)
            out.append(dict(kind=nm, mesh=mb, idx=idx, P=P, lo=P.min(axis=0), hi=P.max(axis=0),
                            oc=c + ax @ ((lo + hi) / 2), oax=ax, oh=(hi - lo) / 2))
    return out


def seg_dist(P, c, a, h):
    t = np.clip((P - c) @ a, -h, h)
    return np.linalg.norm(P - (c + np.outer(t, a)), axis=1)


def obb_dist(S, it):
    q = (S - it["oc"]) @ it["oax"]
    return np.linalg.norm(np.maximum(np.abs(q) - it["oh"], 0.0), axis=1)


def through_items(items, logs, tol=0.02):
    """Предмет сквозь бревно: вершины предмета глубже tol внутри бревна (капсула по его вершинам); у плоских
    предметов — и ось бревна внутри их коробки. Возвращает [(предмет, кусок, глубина)]."""
    bad = []
    for k, it in enumerate(items):
        flat = float(it["oh"].min()) < 0.06
        for lg in logs:
            if np.any(it["lo"] > lg["hi"] + tol) or np.any(it["hi"] < lg["lo"] - tol):
                continue
            h = max(lg["h"] - lg["r"], 0.0)
            d = seg_dist(it["P"], lg["c"], lg["a"], h)
            depth = lg["r"] - float(d.min())
            if flat:
                ts = np.linspace(-h, h, max(2, int(2 * h / 0.05) + 1))
                S = lg["c"] + np.outer(ts, lg["a"])
                depth = max(depth, lg["r"] - float(obb_dist(S, it).min()))
            if depth > tol:
                bad.append((k, lg["n"], round(depth, 3)))
    return bad


def near_ends(items, logs, gap=0.05):
    """След предмета на земле не ближе gap к концам брёвен (торцы и выпуски углов): [(предмет, кусок, зазор)]."""
    bad = []
    for k, it in enumerate(items):
        if it["lo"][2] > 0.15:
            continue
        for lg in logs:
            if lg["r"] < 0.08:
                continue
            for e in (lg["c"] - lg["a"] * lg["h"], lg["c"] + lg["a"] * lg["h"]):
                if np.any(it["lo"] > e + lg["r"] + gap) or np.any(it["hi"] < e - lg["r"] - gap):
                    continue
                d = float(np.linalg.norm(it["P"] - e, axis=1).min()) - lg["r"]
                if d < gap:
                    bad.append((k, lg["n"], round(d, 3)))
    return bad


def bvh_of(meshes):
    V, F, owner, off = [], [], [], 0
    for tag, mb in meshes:
        V += [tuple(v) for v in mb.V]
        for f in mb.F:
            F.append(tuple(i + off for i in f))
            owner.append(tag)
        off += len(mb.V)
    return (BVHTree.FromPolygons(V, F, all_triangles=False, epsilon=0.0) if F else None), owner


def support(items, wood_bvh, props_bvh, comp_of_face):
    """Опора предмета: низ на земле (до 3 см), или луч вниз от нижних вершин до опоры не длиннее 3 см, или подвес и
    прислон (до бревна или доски не дальше 3 см). Возвращает (стоят, висят, без опоры [номера])."""
    down = Vector((0.0, 0.0, -1.0))
    stand, hang, bad = 0, 0, []
    for k, it in enumerate(items):
        P = it["P"]
        if P[:, 2].min() <= 0.03:
            stand += 1
            continue
        low = P[P[:, 2] < P[:, 2].min() + 0.02]
        low = low[:: max(1, len(low) // 60)]
        ok = False
        for p in low:
            o = Vector((p[0], p[1], p[2] - 0.002))
            for tree, tag in ((wood_bvh, None), (props_bvh, k)):
                if tree is None:
                    continue
                oo = Vector(o)
                for _ in range(6):
                    loc, nrm, fi, dist = tree.ray_cast(oo, down, 0.032 - (o.z - oo.z))
                    if loc is None:
                        break
                    if tag is None or comp_of_face[fi] != tag:
                        ok = True
                        break
                    oo = loc + down * 0.002
                if ok:
                    break
            if ok or o.z <= 0.032:
                ok = True
                break
        if ok:
            stand += 1
            continue
        sub = P[:: max(1, len(P) // 400)]
        if wood_bvh is not None and any(wood_bvh.find_nearest(Vector(tuple(p)), 0.03)[0] is not None for p in sub):
            hang += 1
            continue
        if props_bvh is not None and any(comp_of_face[h[2]] != k for p in sub
                                         for h in props_bvh.find_nearest_range(Vector(tuple(p)), 0.03)):
            hang += 1
            continue
        bad.append(k)
    return stand, hang, bad


def obb_of(P):
    c, ax = pca(P)
    q = (P - c) @ ax
    lo, hi = q.min(axis=0), q.max(axis=0)
    return dict(oc=c + ax @ ((lo + hi) / 2), oax=ax, oh=(hi - lo) / 2, lo=P.min(axis=0), hi=P.max(axis=0))


def through_boards(items, boards, tol=0.02):
    """Предмет сквозь доску: вершины предмета глубже tol внутри коробки доски (OBB по её вершинам)."""
    bad = []
    for k, it in enumerate(items):
        for b in boards:
            if np.any(it["lo"] > b["hi"] + tol) or np.any(it["hi"] < b["lo"] - tol):
                continue
            q = np.abs((it["P"] - b["oc"]) @ b["oax"])
            ins = np.all(q < b["oh"], axis=1)
            if ins.any():
                depth = float((b["oh"] - q[ins]).min(axis=1).max())
                if depth > tol:
                    bad.append((k, b["n"], round(depth, 3)))
    return bad


def seg_seg(p1, d1, h1, p2, d2, h2):
    """Наименьшее расстояние между отрезками p ± d·h (d — единичные)."""
    r = p1 - p2
    b, c, f = float(d1 @ d2), float(d1 @ r), float(d2 @ r)
    den = 1.0 - b * b
    t = min(h1, max(-h1, (b * f - c) / den)) if den > 1e-9 else 0.0
    s = min(h2, max(-h2, b * t + f))
    t = min(h1, max(-h1, b * s - c))
    return float(np.linalg.norm(p1 + d1 * t - (p2 + d2 * s)))


GROUP = dict(roof="кровля", slegi="кровля", ridge="кровля", door="проём", window="проём")
JOINT = ({"стены", "проём"}, {"стены", "кровля"})     # косяки в прорубе; слеги и тёс на стенах (кровлю чистит правило)


def wood_group(stage):
    return "стены" if walls_stage(stage) else GROUP.get(stage, stage)


def wood_through_wood(caps, obbs, deep=0.05):
    """Дерево сквозь дерево вне задуманных врубок: бревно сквозь бревно и доска сквозь бревно глубже deep. Врубки не
    считаются: пары одной группы стадий (стены со стенами — углы «в обло», лапа, пазы; столбы и жерди одной изгороди),
    проём со стенами (косяки), кровля со стенами, конец бревна, упёртый поперёк в стену (прогон рундука, шегла) —
    до 0,2 м от торца. Возвращает [(кусок, кусок, глубина)]."""
    bad = []
    for i, A in enumerate(caps):
        for B in caps[i + 1:]:
            ga, gb = A["g"], B["g"]
            if ga == gb or {ga, gb} in JOINT:
                continue
            if np.any(A["lo"] > B["hi"]) or np.any(A["hi"] < B["lo"]):
                continue
            d = seg_seg(A["c"], A["a"], max(A["h"] - A["r"], 0.0), B["c"], B["a"], max(B["h"] - B["r"], 0.0))
            pen = A["r"] + B["r"] - d
            if pen <= deep:
                continue
            if "стены" in (ga, gb):                  # торец бревна, упёртый в стену поперёк — врубка
                W, O = (A, B) if ga == "стены" else (B, A)
                if abs(float(W["a"] @ O["a"])) < 0.3:
                    t = (W["c"] - O["c"]) @ O["a"]
                    if abs(abs(float(t)) - O["h"]) < 0.2 + W["r"]:
                        continue
            bad.append((A["n"], B["n"], round(pen, 3)))
    for b in obbs:
        for L in caps:
            if b["g"] == L["g"] or {b["g"], L["g"]} in JOINT:
                continue
            if np.any(b["lo"] > L["hi"]) or np.any(b["hi"] < L["lo"]):
                continue
            h = max(L["h"] - L["r"], 0.0)
            ts = np.linspace(-h, h, max(2, int(2 * h / 0.04) + 1))
            pen = L["r"] - float(obb_dist(L["c"] + np.outer(ts, L["a"]), b).min())
            if pen > deep:
                bad.append((b["n"], L["n"], round(pen, 3)))
    return bad


def probe_points(P, kind):
    """Где искать опору куска: у бревна — точки вдоль оси (опора между кольцами вершин), радиус поиска r + tol; у доски —
    сетка на нижней грани её коробки. Возвращает [(точка, добавка к радиусу)]."""
    if kind == "log":
        c, a, h, r = capsule(P)
        n = max(2, int(2 * h / 0.1) + 1)
        return [(c + a * t, r) for t in np.linspace(-h, h, n)]
    ob = obb_of(P)
    k = int(np.argmin([min(ob["oax"][2, i], -ob["oax"][2, i]) for i in range(3)]))
    sgn = -1.0 if ob["oax"][2, k] > 0 else 1.0
    i, j = [x for x in range(3) if x != k]
    base = ob["oc"] + ob["oax"][:, k] * (sgn * ob["oh"][k])
    return [(base + ob["oax"][:, i] * (u * ob["oh"][i]) + ob["oax"][:, j] * (v * ob["oh"][j]), 0.0)
            for u in (-0.9, -0.45, 0.0, 0.45, 0.9) for v in (-0.9, -0.45, 0.0, 0.45, 0.9)]


def stage_support(seq, by, bvh, face_piece, tol=0.03):
    """Опора на каждой стадии стройки: кусок касается земли (до tol) или кусков, открытых раньше него (номер меньше),
    — окно показывает стройку по кускам, висящий на промежуточной стадии кусок был бы виден. Возвращает номера кусков
    без опоры."""
    bad = []
    for pc in seq:
        P = by[pc["n"]]
        if min(v.z for v in P) <= tol:
            continue
        ok = False
        for v in P[:: max(1, len(P) // 300)]:
            if any(face_piece[h[2]] < pc["n"] for h in bvh.find_nearest_range(v, tol)):
                ok = True
                break
        if not ok and pc["kind"] in ("log", "board"):
            A_ = np.array([tuple(v) for v in P])
            for p, extra in probe_points(A_, pc["kind"]):
                if p[2] - extra <= tol or any(face_piece[h[2]] < pc["n"]
                                               for h in bvh.find_nearest_range(Vector(tuple(p)), extra + tol)):
                    ok = True
                    break
        if not ok:
            bad.append(pc["n"])
    return bad


def plan_gap(A, B):
    """Зазор в плане между выпуклыми многоугольниками [(x, y)] (меньше 0 — входят друг в друга)."""
    best = -1e9
    for Pp, Q in ((A, B), (B, A)):
        for i in range(len(Pp)):
            (ax, ay), (bx, by) = Pp[i - 1], Pp[i]
            nx, ny = by - ay, -(bx - ax)
            L = math.hypot(nx, ny)
            if L < 1e-9:
                continue
            nx, ny = nx / L, ny / L
            pa = [x * nx + y * ny for x, y in Pp]
            pb = [x * nx + y * ny for x, y in Q]
            best = max(best, min(pb) - max(pa), min(pa) - max(pb))
    return best


def roofs_apart(faces, gap=0.05):
    """Кровли разных срубов не лежат одна на другой: грани разных кровель врозь в плане не меньше чем на gap. Грани
    одной кровли — сходятся у одного конька (верх в 15 см и рядом в плане). Возвращает (кровель, наименьший зазор)."""
    plans = [[(p.x, p.y) for p in f.pts] for f in faces]
    tops = [max(p.z for p in f.pts) for f in faces]
    par = list(range(len(faces)))

    def find(i):
        while par[i] != i:
            i = par[i]
        return i
    for i in range(len(faces)):
        for j in range(i + 1, len(faces)):
            if abs(tops[i] - tops[j]) < 0.15 and plan_gap(plans[i], plans[j]) < 0.15:
                par[max(find(i), find(j))] = min(find(i), find(j))
    roof_of = [find(i) for i in range(len(faces))]
    worst = 1e9
    for i in range(len(faces)):
        for j in range(i + 1, len(faces)):
            if roof_of[i] != roof_of[j]:
                worst = min(worst, plan_gap(plans[i], plans[j]))
    return len(set(roof_of)), worst


def passage(rect, along, pts, lot):
    """Свободный проход вдоль длинных сторон штабеля или козел: до ближнего препятствия в полосе вдоль стороны; если
    полоса доходит до края участка — край и полоса зазора (механика 14.9). Возвращает (с одной, с другой стороны)."""
    x0, x1, y0, y1 = rect
    W, D = lot
    if along == "x":
        m = (pts[:, 0] > x0) & (pts[:, 0] < x1)
        lo = pts[m & (pts[:, 1] < y0), 1]
        hi = pts[m & (pts[:, 1] > y1), 1]
        a = y0 - lo.max() if len(lo) else (y0 + D / 2) + GAP_FRONT
        b = hi.min() - y1 if len(hi) else (D / 2 - y1) + GAP_SIDE
    else:
        m = (pts[:, 1] > y0) & (pts[:, 1] < y1)
        lo = pts[m & (pts[:, 0] < x0), 0]
        hi = pts[m & (pts[:, 0] > x1), 0]
        a = x0 - lo.max() if len(lo) else (x0 + W / 2) + GAP_SIDE
        b = hi.min() - x1 if len(hi) else (W / 2 - x1) + GAP_SIDE
    return round(float(a), 3), round(float(b), 3)


def straight_entry(rect, along, pts, lot, ab, w=None):
    """Заход гуськом (решение геймдизайнера 30.11 по плотникам: «пара заходит с бревном вдоль»): вдоль длинной стороны
    штабеля или козел, где проход не уже w, полоса шириной w тянется от их торца до края участка и в полосу зазора без
    препятствий ниже 1,8 м — пара с бревном 6 м входит прямо, не поворачивая его. Возвращает открытые ходы
    («сторона прохода + конец»); пусто — хода нет."""
    w = vpiles.PASS_MIN if w is None else w
    x0, x1, y0, y1 = rect
    W, D = lot
    P = pts[pts[:, 2] < 1.8] if len(pts) else np.zeros((0, 3))
    if along == "x":
        sides = (("-y", 1, (y0 - w, y0), ab[0]), ("+y", 1, (y1, y1 + w), ab[1]))
        ends = (("-x", 0, (-W / 2 - GAP_SIDE, x0)), ("+x", 0, (x1, W / 2 + GAP_SIDE)))
    else:
        sides = (("-x", 0, (x0 - w, x0), ab[0]), ("+x", 0, (x1, x1 + w), ab[1]))
        ends = (("-y", 1, (-D / 2 - GAP_FRONT, y0)), ("+y", 1, (y1, D / 2 + GAP_SIDE)))
    out = []
    for sname, si, (lo, hi), width in sides:
        if width < w:
            continue
        band = P[(P[:, si] > lo) & (P[:, si] < hi)]
        for ename, ei, (a, b) in ends:
            if not ((band[:, ei] > a) & (band[:, ei] < b)).any():
                out.append(sname + ename)
    return out


def entry_plant(rect, along, lot):
    """Подсадка для straight_entry: вещи в 0,3 м за обоими концами по обе стороны — хода нет."""
    x0, x1, y0, y1 = rect
    if along == "x":
        return np.array([(x, y, 0.5) for x in (x0 - 0.3, x1 + 0.3) for y in (y0 - 0.4, y1 + 0.4)])
    return np.array([(x, y, 0.5) for x in (x0 - 0.4, x1 + 0.4) for y in (y0 - 0.3, y1 + 0.3)])


def end_zones(rect, along, ends, pts, margin=0.02):
    """Сколько точек препятствий ниже 1,8 м в метре у каждого конца бревна на козлах (рамка козел — с этими концами)."""
    x0, x1, y0, y1 = rect
    P = pts[pts[:, 2] < 1.8]
    a, b = (0, 1) if along == "x" else (1, 0)
    lo, hi = (x0, x1) if along == "x" else (y0, y1)
    clo, chi = (y0, y1) if along == "x" else (x0, x1)
    m = ((P[:, b] > clo) & (P[:, b] < chi) & (((P[:, a] > lo) & (P[:, a] < lo + ends - margin)) |
                                              ((P[:, a] < hi) & (P[:, a] > hi - ends + margin))))
    return int(m.sum())


def entry_of(info, gd):
    """Поле entry json стадий: где входят на постройку. У охотников — вход в сени (дверь избы внутри); у плотников —
    вход во двор (геймдизайнер 02.12); у остальных нет (None)."""
    if info.get("smoke_from"):
        sf = info["smoke_from"]["at"]
        return dict(at=gd(Vector((sf[0], sf[1], 0.0))), rule="вход в сени: дверь избы — внутри")
    ye = info.get("yard_entry")
    if not ye:
        return None
    return dict(at=gd(Vector((ye["at"][0], ye["at"][1], 0.0))), width_m=round(ye["width"], 3),
                normal=gd(Vector((ye["normal"][0], ye["normal"][1], 0.0))), offset_m=round(ye["at"][0], 3), kind="двор",
                depth_to_z=round(-ye["depth_to"], 3),
                rule=("вход во двор: at — середина на краю участка в осях Godot, normal — наружу (+z — перед); width_m — "
                      "ширина коридора между %s и %s; offset_m — сдвиг от середины участка по x; коридор прямой, от "
                      "края участка вглубь до z = depth_to_z (задний край штабеля брёвен), без препятствий ниже 1,8 м: "
                      "пара с бревном 6 м заходит гуськом, не поворачивая его" % ye["between"]))


def flails_ok(fl, obstacles):
    """Цепы на току: размах reach от каждого молотильщика — не задевает соседа, изгородь и клади. Возвращает список
    «мимо». obstacles — точки (x, y) брёвен изгороди и клети ниже 2 м."""
    bad = []
    at, R = fl["at"], fl["reach"]
    for i in range(len(at)):
        for j in range(i + 1, len(at)):
            d = math.dist(at[i], at[j])
            if d < 2 * R - 1e-6:
                bad.append("цепы %d и %d: %.2f м < %.2f" % (i + 1, j + 1, d, 2 * R))
    for i, p in enumerate(at):
        for x, y, r in fl["klads"]:
            if math.dist(p, (x, y)) < R + r:
                bad.append("цеп %d задевает кладь (%.2f м)" % (i + 1, math.dist(p, (x, y)) - r))
        if len(obstacles):
            d = float(np.min(np.hypot(obstacles[:, 0] - p[0], obstacles[:, 1] - p[1])))
            if d < R + 0.05:
                bad.append("цеп %d задевает изгородь или сруб (%.2f м)" % (i + 1, d))
    return bad


# ---------------------------------------------------------------- двери
def door_groups(seq, wood):
    """Створки дверей кучками (плахи одной двери рядом); порядок — как их клал вариант: первая — главная."""
    groups = []
    for pc in sorted(seq, key=lambda q: q["id"]):
        if pc["stage"] != "door":
            continue
        for gr in groups:
            if math.dist(gr[0]["c"][:2], pc["c"][:2]) < 0.8:
                gr.append(pc)
                break
        else:
            groups.append([pc])
    return groups


def measure_door(gr, wood, wcaps, boxes):
    """Дверь по самой сетке: середина, нормаль наружу; порог — верх бревна стены под серединой проёма, просвет — до низа
    бревна над ним, ширина в свету — между концами брёвен по бокам (брёвна — капсулы по их вершинам: у длинного бревна
    вершины только у колец, в проёме их может не быть)."""
    P = np.array([tuple(v) for pc in gr for v in wood.V[pc["v0"]:pc["v1"]]])
    c, ax = pca(P)
    nvec = ax[:, 2].copy()
    nvec[2] = 0.0
    nvec /= np.linalg.norm(nvec)
    box = min(boxes, key=lambda b: b.outside(c[0], c[1]) - 0.01 * b.depth(c[0], c[1]))
    bc = np.array(((box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2))
    if np.dot(c[:2] - bc, nvec[:2]) < 0:
        nvec = -nvec
    t = np.array((-nvec[1], nvec[0], 0.0))
    z_lo, z_hi = float(P[:, 2].min()), float(P[:, 2].max())
    zmid = (z_lo + z_hi) / 2
    lt = (P - c) @ t
    w_leaf = float(lt.max() - lt.min())
    sill, lint, left, right = None, None, None, None
    for lg in wcaps:
        if abs(float(np.dot(lg["a"], t))) < 0.9 or abs(float(np.dot(lg["c"] - c, nvec))) > 0.35:
            continue
        tc = float(np.dot(lg["c"] - c, t))
        t0, t1 = tc - lg["h"], tc + lg["h"]
        zc = float(lg["c"][2])
        if t0 < 0.0 < t1:
            if zc < zmid:
                sill = zc + lg["r"] if sill is None else max(sill, zc + lg["r"])
            else:
                lint = zc - lg["r"] if lint is None else min(lint, zc - lg["r"])
        elif abs(zc - zmid) < (z_hi - z_lo) / 2:
            if t1 <= 0.0:
                left = t1 if left is None else max(left, t1)
            elif t0 >= 0.0:
                right = t0 if right is None else min(right, t0)
    sill = z_lo if sill is None else sill
    clear = 9.9 if lint is None else lint - sill
    width = w_leaf if left is None or right is None else right - left
    dbg = None
    return dict(c=c, n=nvec, t=t, z_lo=z_lo, z_hi=z_hi, sill=sill, clear=clear, width=min(width, w_leaf + 0.12),
                w_leaf=w_leaf, dbg=dbg)


def door_access(d, porch_pcs, wood_bvh, face_piece):
    """Площадка и ступени к двери по кускам крыльца: от порога вниз по соседним (в плане до 0,35 м) кускам, каждый
    шаг не выше 0,26 м, до куска не выше 0,25 м над землёй. Шегла (наклонное бревно от земли к порогу) — зарубки."""
    sill = d["sill"]
    F = d["c"][:2] + d["n"][:2] * 0.4

    def gap_pt(b, p):
        return math.hypot(max(b[0] - p[0], 0.0, p[0] - b[1]), max(b[2] - p[1], 0.0, p[1] - b[3]))

    def gap_bb(a, b):
        return math.hypot(max(a[0] - b[1], 0.0, b[0] - a[1]), max(a[2] - b[3], 0.0, b[2] - a[3]))
    deck = [p for p in porch_pcs if p["kind"] == "board" and abs(p["top"] - sill) <= 0.06 and gap_pt(p["box"], F) <= 0.45]
    deck_m = max(p["top"] for p in deck) if deck else None
    def under_deck(p):                         # прогоны и срубец под площадкой — не ступени
        cx, cy = (p["box"][0] + p["box"][1]) / 2, (p["box"][2] + p["box"][3]) / 2
        return any(q["box"][0] - 0.05 < cx < q["box"][1] + 0.05 and q["box"][2] - 0.05 < cy < q["box"][3] + 0.05
                   for q in deck)
    flat = [p for p in porch_pcs if not p["incl"] and all(p is not q for q in deck) and not under_deck(p)]
    cur = deck if deck else [dict(top=sill, box=(F[0] - 0.3, F[0] + 0.3, F[1] - 0.3, F[1] + 0.3))]
    level = deck_m if deck else sill
    steps, used = [], []
    while level > 0.25:
        nxt = [p for p in flat if 0.02 < level - p["top"] <= 0.26 and min(gap_bb(p["box"], q["box"]) for q in cur) <= 0.35]
        if not nxt:
            break
        top = max(p["top"] for p in nxt)
        cur = [p for p in nxt if p["top"] >= top - 0.03]
        used += cur
        steps.append(round(top, 3))
        level = top
    if level > 0.25:
        for p in porch_pcs:
            if p["incl"] and p["z1"] >= sill - 0.25 and p["z0"] <= 0.15 and gap_pt(p["box"], F) <= 0.7:
                steps = [round(sill * k / 6, 3) for k in range(5, 0, -1)]      # шегла: зарубки по кольцам
                used = [p]
                level = 0.0
                break
    ok = True
    down = Vector((0.0, 0.0, -1.0))
    for p in used:
        low = p["P"][np.argsort(p["P"][:, 2])[:10]]
        hit = False
        for q in low:
            if q[2] <= 0.03:
                hit = True
                break
            loc = wood_bvh.ray_cast(Vector((q[0], q[1], q[2] - 0.003)), down, 0.03)[0]
            if loc is not None:
                hit = True
                break
        if not hit:                            # ступень в пазу косоура или на прогоне: касается другого куска снизу
            for q in p["P"][:: max(1, len(p["P"]) // 200)]:
                if any(face_piece[h[2]] != p["n"] and h[0].z <= q[2] + 0.02
                       for h in wood_bvh.find_nearest_range(Vector(tuple(q)), 0.03)):
                    hit = True
                    break
        ok = ok and hit
    return deck_m, steps, ok


# ---------------------------------------------------------------- главное
def make_one(bid, seed, out, ao_samples):
    t0 = time.perf_counter()
    g.fresh_scene()
    mod, wood, props, info, trim = build(bid, seed)
    bad = []
    nv_var = len(wood.V)
    plant_cov = coverage(nv_var + 12, wood.rec)[0]              # подсадка: 12 вершин без куска
    add_stakes(wood, info, seed, mod.LOT)
    n_stones = add_stones(wood, info, seed)
    outside, twice = coverage(len(wood.V), wood.rec)
    if outside or twice:
        bad.append("вершин вне кусков %d, в двух кусках %d" % (outside, twice))
    if plant_cov != 12:
        bad.append("подсадка «вершины без куска» не поймана (%d)" % plant_cov)
    seq, gorder = order_pieces(wood, info)
    G = info.get("geom")
    name = "bld_%s_s%d" % (bid, seed)
    errs = [g.manifold_errors(wood), g.manifold_errors(props), g.manifold_errors(props.cloth),
            g.manifold_errors(props.wood)]
    if any(errs):
        bad.append("рёбра не у двух граней: %s" % errs)
    pvol = piece_volumes(wood)
    if sorted(pvol) != list(range(len(seq))):
        bad.append("номера кусков не подряд")
    if min(pvol.values()) <= 0:
        bad.append("кусок без объёма: %s" % min(pvol, key=pvol.get))
    stake_ids = [pc["n"] for pc in seq if pc["stage"] == "mark"]
    if len(stake_ids) != 4:
        bad.append("колышков %d, а не 4" % len(stake_ids))
    first_board = next((i for i, pc in enumerate(seq) if pc["kind"] == "board"), len(seq))
    late = [pc["n"] for pc in seq[first_board:] if pc["kind"] == "log" and (walls_stage(pc["stage"]) or
                                                                            pc["stage"] == "slegi")]
    if late:
        bad.append("брёвна стен после первого куска тёса: %s" % late[:5])
    # сквозь кровлю — по граням кровли после правила построителя; подсадка — верхнее бревно, поднятое в кровлю
    by = {}
    for v, pn in zip(wood.V, wood.P):
        by.setdefault(pn, []).append(v)
    roof_faces = vroof.faces_from_pieces([dict(pts=by[pc["n"]], what="доска") for pc in seq
                                          if pc["stage"] == "roof" and pc["kind"] == "board"])
    skip = {pc["n"] for pc in seq if pc["stage"] in vroof.ROOF_STAGES}
    left = vroof.through_roof(wood.V, wood.P, skip, roof_faces)
    if left:
        bad.append("сквозь кровлю куски %s" % sorted(left)[:8])
    walls_pc = [pc for pc in seq if pc["kind"] == "log" and walls_stage(pc["stage"])]
    if roof_faces and walls_pc:
        top_log = max(walls_pc, key=lambda pc: pc["z"][1])
        raised = [Vector((v.x, v.y, v.z + 0.4)) for v in by[top_log["n"]]]
        if not vroof.through_roof(raised, [top_log["n"]] * len(raised), skip, roof_faces):
            bad.append("подсадка «сквозь кровлю» не поймана")
    # доли материала — как у избы и амбара
    log_m = lambda pc: pc.get("L", 0.0) if pc["kind"] == "log" else 0.0       # noqa: E731
    tot_lm = sum(log_m(pc) for pc in seq[:first_board]) or 1.0
    tot_bv = sum(pvol[i] for i, pc in enumerate(seq) if i >= first_board and pc["kind"] in MATERIAL) or 1.0
    cl = cb = 0.0
    plist, prev = [], (0.0, 0.0)
    for i, pc in enumerate(seq):
        if i < first_board:
            cl += log_m(pc)
        elif pc["kind"] in MATERIAL:
            cb += pvol[i]
        sh = (round(cl / tot_lm, 4), round(cb / tot_bv, 4) if first_board < len(seq) else 0.0)
        if sh[0] < prev[0] or sh[1] < prev[1]:
            bad.append("доли убывают у куска %d" % i)
        prev = sh
        plist.append(dict(n=i, stage=pc["stage"], what=WHAT[pc["kind"]], logs=int(pc["kind"] == "log"),
                          log_m=round(log_m(pc), 2), boards=int(pc["kind"] == "board"),
                          board_m2=round(pc.get("area", 0.0), 2) if pc["kind"] == "board" else 0.0,
                          wood_m3=round(pvol[i], 4), z_m=[round(pc["z"][0], 3), round(pc["z"][1], 3)],
                          logs_share_after=sh[0], boards_share_after=sh[1]))
    dran = any(pc["stage"] == "roof" and pc.get("area", 1.0) < 0.2 for pc in seq)
    titles = dict(TITLES, roof="дрань по скатам, ряд за рядом от торца" if dran else
                  "тёс по скатам, доска за доской от торца")
    st_list = []
    for key in gorder:
        ps = [x for x in plist if x["stage"] == key]
        title = titles.get(key) or ("венец %s" % key[6:])
        tris = sum(len(f) - 2 for f in wood.F if seq[wood.P[f[0]]]["stage"] == key)
        st_list.append(dict(key=key, title=title, pieces=[ps[0]["n"], ps[-1]["n"]], logs=sum(x["logs"] for x in ps),
                            log_m=round(sum(x["log_m"] for x in ps), 2), boards=sum(x["boards"] for x in ps),
                            board_m2=round(sum(x["board_m2"] for x in ps), 2),
                            stakes=sum(1 for x in ps if x["what"] == "колышек"),
                            stones=sum(1 for x in ps if x["what"] == "камень"), triangles=tris))
    t1 = time.perf_counter()

    # ---- проверки физики по готовой постройке (без колышков)
    A = np.array([tuple(v) for v in wood.V])
    Pn = np.array(wood.P)
    stage_of = np.array([seq[p]["stage"] for p in range(len(seq))])
    fin_v = A[stage_of[Pn] != "mark"]
    fin_F = [f for f in wood.F if seq[wood.P[f[0]]]["stage"] != "mark"]
    wood_bvh = BVHTree.FromPolygons([tuple(v) for v in wood.V], fin_F, all_triangles=False, epsilon=0.0)
    face_piece = [wood.P[f[0]] for f in fin_F]
    boxes_sr = [srub_box(info, Gs) for Gs in info.get("srubs", [])] or [vroof.Box(-0.1, 0.1, -0.1, 0.1, 0, 0)]
    wall_mask = np.array([walls_stage(s) for s in stage_of])[Pn] & (np.array([seq[p]["kind"] for p in range(len(seq))])[Pn] == "log")
    wcaps = []
    for pc in seq:
        if pc["kind"] == "log" and walls_stage(pc["stage"]):
            c_, a_, h_, r_ = capsule(np.array([tuple(v) for v in by[pc["n"]]]))
            wcaps.append(dict(c=c_, a=a_, h=h_, r=r_))
    doors, door_bad, porch_pcs = [], [], []
    for pc in seq:
        if pc["stage"] == "porch":
            P = np.array([tuple(v) for v in by[pc["n"]]])
            ax_ = pca(P)[1][:, 0] if len(P) > 3 else np.array((1.0, 0.0, 0.0))
            porch_pcs.append(dict(kind=pc["kind"], top=float(P[:, 2].max()), z0=float(P[:, 2].min()),
                                  z1=float(P[:, 2].max()), P=P, incl=abs(float(ax_[2])) > 0.15, n=pc["n"],
                                  box=(P[:, 0].min(), P[:, 0].max(), P[:, 1].min(), P[:, 1].max())))
    for k, gr in enumerate(door_groups(seq, wood)):
        d = measure_door(gr, wood, wcaps, boxes_sr)
        deck, steps, ok = door_access(d, porch_pcs, wood_bvh, face_piece)
        dd = dict(name="%s: дверь %d" % (bid, k + 1), sill_m=round(d["sill"], 3), clear_m=round(d["clear"], 3),
                  dbg=d.get("dbg"),
                  width_m=round(d["width"], 3), deck_m=None if deck is None else round(deck, 3), steps=steps,
                  steps_ok=ok)
        door_bad += srub_check.door_problems(dd)
        d["doc"] = dd
        doors.append(d)
    if not doors and info.get("entry"):
        e = info["entry"]
        c = np.array((e["at"][0], e["at"][1], 0.0))
        nvec = np.array((e["normal"][0], e["normal"][1], 0.0))
        dd = dict(name="%s: проход" % bid, sill_m=0.0, clear_m=9.9, width_m=e["width"], deck_m=None, steps=[],
                  steps_ok=True)
        door_bad += srub_check.door_problems(dd)
        doors.append(dict(c=c, n=nvec, t=np.array((-nvec[1], nvec[0], 0.0)), z_lo=0.0, z_hi=2.0, sill=0.0,
                          clear=9.9, width=e["width"], w_leaf=e["width"], doc=dd, open=True))
    if srub_check.door_plants():
        bad.append("подсадки проходов не пойманы")
    bad += door_bad
    items = items_of(props)
    logs = []
    for pc in seq:
        if pc["kind"] != "log" or pc["stage"] in ("mark", "stones"):
            continue
        P = np.array([tuple(v) for v in by[pc["n"]]])
        c, a, h, r = capsule(P)
        if h < 1.2 * r:
            continue
        logs.append(dict(n=pc["n"], c=c, a=a, h=h, r=r, lo=P.min(axis=0), hi=P.max(axis=0)))
    # ---- дерево сквозь дерево, опора на стадиях, предмет сквозь доску (заявка ведущего 30.11, вторая волна)
    caps_all, obbs_all = [], []
    for pc in seq:
        if pc["stage"] in ("mark", "stones") or pc["kind"] == "hole":
            continue
        P = np.array([tuple(v) for v in by[pc["n"]]])
        if pc["kind"] == "log":
            c_, a_, h_, r_ = capsule(P)
            if h_ >= 1.2 * r_:
                caps_all.append(dict(n=pc["n"], g=wood_group(pc["stage"]), c=c_, a=a_, h=h_, r=r_,
                                     lo=P.min(axis=0) - 0.01, hi=P.max(axis=0) + 0.01))
        elif pc["kind"] == "board":
            ob = obb_of(P)
            ob.update(n=pc["n"], g=wood_group(pc["stage"]))
            obbs_all.append(ob)
    wtw = wood_through_wood(caps_all, obbs_all)
    if wtw:
        bad.append("дерево сквозь дерево вне врубок: %d, глубже всех %.3f м (куски %d и %d)" % (
            len(wtw), max(x[2] for x in wtw), *max(wtw, key=lambda x: x[2])[:2]))
    walls_caps = [q for q in caps_all if q["g"] == "стены" and abs(q["a"][2]) < 0.2]
    if walls_caps:                                   # подсадка: доска, вдвинутая в стену на 0,2 м
        W = max(walls_caps, key=lambda q: q["h"])
        C0 = np.array(frame_pt(info, G["ox"], G["oy"]) + (0.0,)) if G else np.zeros(3)
        out_ = np.array((W["c"][0] - C0[0], W["c"][1] - C0[1], 0.0))
        out_ -= W["a"] * (out_ @ W["a"])
        out_ /= max(np.linalg.norm(out_), 1e-9)
        fb = dict(n=-1, g="крыльцо-подсадка", oc=W["c"] + out_ * W["r"], oax=np.column_stack((out_, W["a"], np.cross(out_, W["a"]))),
                  oh=np.array((0.2, 0.15, 0.03)))
        fb["lo"], fb["hi"] = fb["oc"] - 0.3, fb["oc"] + 0.3
        if not wood_through_wood([W], [fb]):
            bad.append("подсадка «доска в стене на 0,2 м» не поймана")
    unsup_st = stage_support(seq, by, wood_bvh, face_piece)
    if unsup_st:
        bad.append("кусков без опоры на своей стадии: %d (первые %s)" % (len(unsup_st), unsup_st[:6]))
    C1 = frame_pt(info, G["ox"], G["oy"]) if G else (0.0, 0.0)
    log_fake = [(C1[0] + t, C1[1] + 0.12 * math.cos(u), 0.32 + 0.12 * math.sin(u)) for t in (-0.5, 0.0, 0.5)
                for u in np.linspace(0, 2 * math.pi, 12, endpoint=False)]
    pole_fake = [(C1[0] + t, C1[1] + 0.3, 1.45) for t in np.linspace(-1.0, 1.0, 21)]
    # подсадки идут через саму stage_support (досмотр ведущего 06.12: раньше их судила floating): кусок-подсадка с
    # номером больше всех — на опоре может лежать на любом
    nf = len(seq) + 10
    fakes = {nf: [Vector(p) for p in log_fake], nf + 1: [Vector(p) for p in pole_fake]}
    if len(stage_support([dict(n=nf, kind="log"), dict(n=nf + 1, kind="log")], fakes, wood_bvh, face_piece)) != 2:
        bad.append("подсадка «бревно на 0,2 м выше опоры» или «висящая жердь» не поймана")
    fx_ = mod.LOT[0] / 2 + 1.0                       # пара у допуска опоры: камень за участком, над землёй
    for hz_, caught in zip(STAGE_PIN, (False, True)):
        cube = [Vector((fx_ + dx, dy, hz_ + dz)) for dx in (-0.1, 0.1) for dy in (-0.1, 0.1) for dz in (0.0, 0.2)]
        if bool(stage_support([dict(n=nf + 2, kind="stone")], {nf + 2: cube}, wood_bvh, face_piece)) != caught:
            bad.append("подсадка «камень на %s см над землёй» повела себя не так" % vpiles._num(round(hz_ * 100, 3)))
    cover = [it for it in items if it["hi"][2] - it["lo"][2] < 0.05 and it["hi"][2] < 0.07]   # пятна на земле
    solid = [it for it in items if not any(it is c_ for c_ in cover)]
    thr = [(items.index(solid[k]), n_, dv) for k, n_, dv in through_items(solid, logs)]
    thb = [(items.index(solid[k]), n_, dv) for k, n_, dv in through_boards(solid, obbs_all)]
    if thb:
        bad.append("предмет сквозь доску: %d, глубже всех %.3f м (кусок %d)" % (
            len(thb), max(x[2] for x in thb), max(thb, key=lambda x: x[2])[1]))
    if obbs_all:                                     # подсадка: предмет, вдвинутый в доску
        b0 = max(obbs_all, key=lambda b: float(b["oh"].min()))
        ia, ib = np.argsort(b0["oh"])[1:]
        Sb = b0["oc"] + np.array([b0["oax"][:, ia] * x + b0["oax"][:, ib] * y for x in (-0.03, 0.03) for y in (-0.03, 0.03)])
        if not through_boards([dict(P=Sb, lo=Sb.min(axis=0), hi=Sb.max(axis=0))], [b0], tol=min(0.02, float(b0["oh"].min()) * 0.5)):
            bad.append("подсадка «предмет в доске» не поймана")
    # «всё в участке строго» у 9×6 и 9×9 снято 02.12: его заменил выступ за участок по частям контура (vpiles.lot_over:
    # сбоку и сзади до 0,6 м, спереди до 2,1 м с 06.12) — концы брёвен 6 м штабеля лесорубов выходят до 7 см (механика 14.4)
    ends = [(items.index(solid[k]), n_, dv) for k, n_, dv in near_ends(solid, logs)]
    # подсадки: предмет посреди бревна стены и у торца бревна обязаны попасться
    if logs:
        wset = {pc["n"] for pc in walls_pc}
        lg = max(logs, key=lambda q: (q["n"] in wset, abs(q["a"][2]) < 0.2, q["r"] >= 0.08, q["h"]))
        S = lg["c"] + np.outer(np.linspace(-0.1, 0.1, 5), lg["a"]) + np.array((0.0, 0.0, 0.003))
        fake = dict(P=S, lo=S.min(axis=0), hi=S.max(axis=0), oc=lg["c"], oax=np.eye(3), oh=np.array((0.1, 0.1, 0.1)))
        if not through_items([fake], [lg]):
            bad.append("подсадка «предмет сквозь бревно» не поймана")
        a2 = np.array((lg["a"][0], lg["a"][1], 0.0)) / max(1e-9, float(np.hypot(lg["a"][0], lg["a"][1])))
        lg2 = dict(lg, c=np.array((lg["c"][0], lg["c"][1], 0.2)), a=a2, r=max(lg["r"], 0.1))
        e = lg2["c"] + a2 * (lg2["h"] + lg2["r"] + 0.02)
        e[2] = 0.05
        S2 = e + np.array([(x, y, z) for x in (-0.05, 0.05) for y in (-0.05, 0.05) for z in (0.0, 0.15, 0.3)])
        fake2 = dict(P=S2, lo=S2.min(axis=0), hi=S2.max(axis=0))
        if not near_ends([fake2], [lg2]):
            bad.append("подсадка «у торца бревна» не поймана")
    if thr:
        bad.append("предмет сквозь бревно: %d, глубже всех %.3f м (кусок %d)" % (len(thr), max(x[2] for x in thr),
                                                                           max(thr, key=lambda x: x[2])[1]))
    if ends:
        bad.append("след предмета ближе 5 см к концу бревна: %d (кусок %d, %.3f м)" % (
            len(ends), min(ends, key=lambda x: x[2])[1], min(x[2] for x in ends)))
    comp_of_face = []
    face_owner = {}
    for k, it in enumerate(items):
        face_owner.setdefault(id(it["mesh"]), {})
        for vi in it["idx"]:
            face_owner[id(it["mesh"])][vi] = k
    PV, PF = [], []
    for mb in (props, props.cloth, props.wood):
        off = len(PV)
        PV += [tuple(v) for v in mb.V]
        fo = face_owner.get(id(mb), {})
        for f in mb.F:
            PF.append(tuple(i + off for i in f))
            comp_of_face.append(fo.get(f[0], -1))
    props_bvh = BVHTree.FromPolygons(PV, PF, all_triangles=False, epsilon=0.0) if PF else None
    stand, hang, unsup = support(items, wood_bvh, props_bvh, comp_of_face)
    lift = np.array([(0.0, 0.0, 0.0), (0.2, 0.0, 0.0), (0.0, 0.2, 0.0), (0.0, 0.0, 0.2)]) + np.array((0.0, 0.0, 30.0))
    if support([dict(P=lift)], wood_bvh, None, [])[2] != [0]:
        bad.append("подсадка «предмет в воздухе» не поймана")
    if unsup:
        lo = items[unsup[0]]["lo"]
        bad.append("предметов без опоры: %d (первый у %.2f, %.2f на %.2f м)" % (len(unsup), lo[0], lo[1], lo[2]))
    # перед дверью пусто: предметы не в проходе (ширина двери × 0,8 м наружу, от площадки до 1,5 м над ней)
    IA = np.vstack([it["P"] for it in items if it["hi"][2] - it["lo"][2] > 0.05]) if items else np.zeros((0, 3))
    for d in doors:
        base = d["doc"]["deck_m"] if d["doc"]["deck_m"] is not None else d["sill"]
        rel = IA - d["c"]
        m = ((np.abs(rel @ d["t"]) < d["width"] / 2 - 0.05) & (rel @ d["n"] > 0.3) & (rel @ d["n"] < 1.1) &
             (IA[:, 2] > base + 0.08) & (IA[:, 2] < base + 1.5))
        if m.any():
            bad.append("%s: перед дверью предмет (%d вершин)" % (d["doc"]["name"], int(m.sum())))
    # проходы у штабелей и козел
    yard_doc = []
    obst = np.vstack([fin_v[fin_v[:, 2] < 1.8]] + [it["P"][it["P"][:, 2] < 1.8] for it in items
                                                    if it["hi"][2] - it["lo"][2] > 0.05])
    for y in info.get("yard", []):
        x0, x1, y0, y1 = y["rect"]
        m = ~((obst[:, 0] > x0 - 0.06) & (obst[:, 0] < x1 + 0.06) & (obst[:, 1] > y0 - 0.06) & (obst[:, 1] < y1 + 0.06))
        a, b = passage(y["rect"], y["along"], obst[m], mod.LOT)
        yard_doc.append(dict(kind=y["kind"], rect_m=[round(v, 2) for v in y["rect"]], passage_m=[a, b]))
        bad += ["%s: %s (другой — %.2f)" % (y["kind"], x, min(a, b)) for x in vpiles.pass_problems(max(a, b))]
        fake_pts = np.array([((x0 + x1) / 2, y0 - 0.3, 0.5), ((x0 + x1) / 2, y1 + 0.3, 0.5),
                             (x0 - 0.3, (y0 + y1) / 2, 0.5), (x1 + 0.3, (y0 + y1) / 2, 0.5)])
        if not vpiles.pass_problems(max(passage(y["rect"], y["along"], fake_pts, mod.LOT))):
            bad.append("подсадка «тесный проход» не поймана")
        if info.get("stacks") is None:               # заход гуськом и концы козел — у дворов с честными штабелями
            continue
        ent = straight_entry(y["rect"], y["along"], obst[m], mod.LOT, (a, b))
        yard_doc[-1]["entry"] = ent
        if not ent:
            bad.append("%s: к проходу не зайти с бревном вдоль — нет прямого хода 0,8 м от края участка" % y["kind"])
        if straight_entry(y["rect"], y["along"], entry_plant(y["rect"], y["along"], mod.LOT), mod.LOT, (a, b)):
            bad.append("подсадка «проход заперт с обоих концов» не поймана")
        for wd, caught in zip(vpiles.PASS_PIN, (False, True)):     # пара у порога ширины: та же straight_entry
            if bool(straight_entry(y["rect"], y["along"], np.zeros((0, 3)), mod.LOT, (wd, wd))) == caught:
                bad.append("подсадка «заход гуськом, проход %s м» повела себя не так" % vpiles._num(wd))
        if y.get("ends"):
            busy = end_zones(y["rect"], y["along"], y["ends"], obst)
            yard_doc[-1]["ends_m"] = y["ends"]
            if busy:
                bad.append("%s: у конца бревна меньше %.1f м свободно (%d точек)" % (y["kind"], y["ends"], busy))
            e0 = (x0 + y["ends"] / 2, (y0 + y1) / 2) if y["along"] == "x" else ((x0 + x1) / 2, y0 + y["ends"] / 2)
            if not end_zones(y["rect"], y["along"], y["ends"], np.array([(e0[0], e0[1], 0.5)])):
                bad.append("подсадка «вещь у конца бревна на козлах» не поймана")
    # вход во двор (плотники, геймдизайнер 02.12): коридор от края участка и полосы перед ним вглубь до заднего края
    # штабеля — без препятствий ниже 1,8 м и не уже 0,8 м (пара с бревном идёт гуськом); подсадка — чурбак в коридоре
    entry_chk = None
    ye = info.get("yard_entry")
    if ye:
        ex0, ex1 = ye["at"][0] - ye["width"] / 2 + 0.02, ye["at"][0] + ye["width"] / 2 - 0.02
        ey0, ey1 = -mod.LOT[1] / 2 - GAP_FRONT, ye["depth_to"]

        def in_corridor(P):
            return int(((P[:, 0] > ex0) & (P[:, 0] < ex1) & (P[:, 1] > ey0) & (P[:, 1] < ey1) & (P[:, 2] < 1.8)).sum())
        busy = in_corridor(obst)
        caught = in_corridor(np.array([(ye["at"][0], (ye["at"][1] + ye["depth_to"]) / 2, 0.4)])) > 0
        entry_chk = dict(width_m=round(ye["width"], 3), depth_to_m=round(ye["depth_to"], 3), busy_points=busy,
                         plant_caught=caught)
        if busy or vpiles.pass_problems(ye["width"]):
            bad.append("вход во двор: коридор %.2f м, препятствий в нём %d" % (ye["width"], busy))
        if not caught:
            bad.append("подсадка «чурбак во входе во двор» не поймана")
    # штабели двора честные (как кучи стройки, vpiles.pile_check): бревно на подкладках или на двух брёвнах ниже, доска
    # на подкладках и брусках, ничто не входит в другое; подсадки — кусок выше на 5 см, ниже на 3 см
    stacks_doc = []
    for st in info.get("stacks", []):
        phys, pbad = vpiles.pile_check([props.wood], st["parts"])
        plants = vpiles.pile_plants([props.wood], st["parts"])
        loads, lbad = vpiles.load_check([props.wood], st["parts"], slotted=False)   # ноша — как в balance/goods.json
        plants.update(vpiles.load_plants([props.wood], st["parts"], slotted=False))
        stacks_doc.append(dict(kind=st["kind"], pieces=phys["pieces"], unsupported=phys["unsupported"],
                               pairs_pen=phys["pairs_pen"], worst_support_gap_m=phys["worst_support_gap_m"],
                               loads=loads, plants_caught=sum(plants.values()), plants=len(plants)))
        bad += ["%s: %s" % (st["kind"], x) for x in pbad + lbad]
        if not all(plants.values()):
            bad.append("%s: подсадки не пойманы: %s" % (st["kind"], [k for k, v in plants.items() if not v]))
    for st in info.get("loads", []):                 # штабели без кусков физики (лесорубы): ноша по balance/goods.json
        loads, lbad = vpiles.load_check([props.wood], st["parts"], slotted=False)
        plants = vpiles.load_plants([props.wood], st["parts"], slotted=False)
        stacks_doc.append(dict(kind=st["kind"], loads=loads, plants_caught=sum(plants.values()), plants=len(plants)))
        bad += ["%s: %s" % (st["kind"], x) for x in lbad]
        if not all(plants.values()):
            bad.append("%s: подсадки не пойманы: %s" % (st["kind"], [k for k, v in plants.items() if not v]))
    # кровли срубов не лежат одна на другой
    n_roofs, roof_gap = roofs_apart(roof_faces)
    def roofs_touch(gap_):                           # одна мера и для постройки, и для подсадок
        return gap_ < ROOF_GAP - 1e-9
    if n_roofs > 1 and roofs_touch(roof_gap):
        bad.append("кровли срубов лежат одна на другой: зазор %.3f м" % roof_gap)
    if roof_faces:
        f0 = roof_faces[0]
        twin = vroof.Face([p + Vector((0.1, 0.0, 0.6)) for p in f0.pts], f0.n, f0.d + f0.n.z * 0.6, f0.t)
        if not roofs_touch(roofs_apart([f0, twin])[1]):
            bad.append("подсадка «кровля на кровле» не поймана")
    for gg, caught in ((0.055, False), (0.045, True)):
        if roofs_touch(gg) != caught:
            bad.append("подсадка «кровли врозь на %s см» повела себя не так" % vpiles._num(gg * 100))
    # изгородь не ближе 5 см к брёвнам срубов (с концами и выпусками) и к кладям (сводка дыр физики, гумно)
    fence_doc = None
    fv = A[stage_of[Pn] == "fence"]
    if len(fv) and wcaps:
        def fence_gaps(pts):
            dw = min(float((seg_dist(pts, q["c"], q["a"], max(q["h"] - q["r"], 0.0)) - q["r"]).min()) for q in wcaps)
            kl = (info.get("flails") or {}).get("klads", [])
            dk = min((float(np.hypot(pts[:, 0] - x, pts[:, 1] - y).min()) - r * 1.06 for x, y, r in kl), default=9.9)
            return dw, dk
        dw, dk = fence_gaps(fv)
        fence_doc = dict(to_walls_m=round(dw, 3), to_klads_m=round(dk, 3))
        def fence_near(dw_, dk_):                    # одна мера и для изгороди, и для подсадок
            return min(dw_, dk_) < FENCE_GAP - 1e-9
        if fence_near(dw, dk):
            bad.append("изгородь ближе 5 см: к срубу %.3f м, к кладям %.3f м" % (dw, dk))
        q0 = wcaps[0]
        tip = q0["c"] + q0["a"] * (q0["h"] + 0.01)
        if not fence_near(*fence_gaps(np.vstack([fv, tip[None, :]]))):
            bad.append("подсадка «изгородь у конца бревна» не поймана")
        for gg, caught in ((0.055, False), (0.045, True)):
            if fence_near(gg, 9.9) != caught or fence_near(9.9, gg) != caught:
                bad.append("подсадка «изгородь в %s см» повела себя не так" % vpiles._num(gg * 100))
    fl_doc = None
    if info.get("flails"):
        fl = info["flails"]
        ob = fin_v[(fin_v[:, 2] < 2.0) & (fin_v[:, 2] > 0.05)][:, :2]
        fbad = flails_ok(fl, ob)
        bad += fbad
        if not flails_ok(dict(fl, at=[fl["at"][0], (fl["at"][0][0] + 1.0, fl["at"][0][1])]), ob):
            bad.append("подсадка «цепы рядом» не поймана")
        p0 = fl["at"][0]
        for dd, caught in zip(FLAIL_PIN, (False, True)):          # пара у порога 2,1 м — та же flails_ok
            if bool(flails_ok(dict(fl, at=[p0, (p0[0] + dd, p0[1])], klads=[]), np.zeros((0, 2)))) != caught:
                bad.append("подсадка «цепы в %s м» повела себя не так" % vpiles._num(dd))
        fl_doc = dict(center=list(fl["center"]), tok_d_m=2 * fl["tok_r"], reach_m=fl["reach"], at=fl["at"],
                      rule="четверо с цепами: размах reach_m не задевает соседа, изгородь и клади")
    t2 = time.perf_counter()

    # ---- затенение, цвет, выгрузка
    cloth, pwood = props.cloth, props.wood
    groups = [m for m in (wood, props, cloth, pwood) if m.V]
    ao = dict(zip([id(m) for m in groups], g.bake_ao(groups, samples=ao_samples, max_dist=1.1)))
    g.apply_ao(wood, ao[id(wood)], floor=0.42, grad=0.10, zref=5.0)
    for m in (props, cloth, pwood):
        if m.V:
            g.apply_ao(m, ao[id(m)], floor=0.50, grad=0.0, zref=2.0)
    wood.C = [tuple(x / wt.MEAN for x in c) for c in wood.C]
    pwood.C = [tuple(x / wt.MEAN for x in c) for c in pwood.C]
    cloth.C = [tuple(x / vcloth.MEAN for x in c) for c in cloth.C]
    csheet = vcloth.build_sheet(os.path.join(out, "tex"), "bast")
    mat = g.make_material_tex("mat_wood_grain", os.path.join(TEX_DIR, TEX[0]), os.path.join(TEX_DIR, TEX[1]))
    root = g.make_root(name)
    objs = [root, g.make_object(name + "_mesh", wood, mat, root, uv=True, piece_uv=True, stakes=stake_ids)]
    glb = os.path.join(out, name + ".glb")
    g.export_glb(glb, objs, tex=True)
    uris = ["tex/" + t for t in TEX]
    g.glb_textures(glb, uris)
    proot = g.make_root(name + "_props")
    pobjs = [proot]
    if props.V:
        pobjs.append(g.make_object(name + "_props_mesh", props, g.make_material("mat_props"), proot))
    if cloth.V:
        pobjs.append(g.make_object(name + "_props_cloth", cloth,
                                   g.make_material_tex("mat_cloth_bast", csheet["col"], csheet["nrm"]), proot, uv=True))
    if pwood.V:
        pobjs.append(g.make_object(name + "_props_wood", pwood, mat, proot, uv=True))
    pglb = os.path.join(out, name + "_props.glb")
    g.export_glb(pglb, pobjs, tex=True)
    g.glb_textures(pglb, None, by_material={"mat_wood_grain": tuple(uris),
                                            "mat_cloth_bast": ("tex/cloth_bast_col.png", "tex/cloth_bast_nrm.png")})

    # ---- json стадий: кучи, дверь, тело для дыма, дым, основание
    wall_logs = [by[pc["n"]] for pc in seq if pc["kind"] == "log" and walls_stage(pc["stage"])]
    body = vroof.Body(roof_faces, vroof.boxes_from_logs(wall_logs))
    fin_list = [Vector(tuple(p)) for p in fin_v]
    roof_doc, walls_doc = vroof.to_json(body, max(v.z for v in fin_list))
    cy = frame_pt(info, G["ox"], G["oy"])[1] if G else 0.0
    # Кучи стройки честные (геймдизайнер 30.11): мест — по цене постройки (balance/buildings.json), GLB на это число
    # мест, тёса нет в цене — кучи тёса нет. Брёвна — слева (−x), тёс — справа; от края участка 0,3 м, от сруба своей
    # стороны — vbase.PILE_GAP; вдоль z — у середины сруба, но в своей полосе (механика 14.9): сбоку и сзади не дальше
    # половины участка + 1,5 м, спереди + 3 м.
    half, half_z = mod.LOT[0] / 2, mod.LOT[1] / 2
    lim = {"-x": half + GAP_SIDE, "+x": half + GAP_SIDE, "-z": half_z + GAP_SIDE, "+z": half_z + GAP_FRONT}
    low_x = [float(v.x) for v in fin_list if v.z < vbase.FOOT_H]     # ниже 1,8 м — стена, и свес тоже (02.12)
    piles = dict(rule=vpiles.SITE_RULE + " Место — по рамке GLB кучи (vbase.pile_box), не ближе 3 см к концам брёвен, "
                                         "крыльцу и изгородям, в своей полосе.")
    pboxes, spans = {}, []
    for kind, slots, side in zip(("logs", "planks"), vpiles.site_cost(bid), (-1.0, 1.0)):
        if not slots:
            continue
        pb = vbase.pile_box(os.path.join(PILES_DIR, vpiles.site_glb(kind, slots)))
        hw = max(-pb[0][0], pb[1][0])
        x = max(half + 0.3 + hw, max(side * v for v in low_x) + vbase.PILE_GAP + hw)
        zc = min(max(-cy, -lim["-z"] - pb[0][2]), lim["+z"] - pb[1][2])
        piles[kind] = vpiles.site_doc(kind, slots, (side * x, 0.0, zc), 0.0)
        pboxes[kind] = pb
        spans.append((x - hw - half, x + hw - half))
    piles["clear_from_cells_m"] = [round(min(a for a, _ in spans), 3), round(max(b for _, b in spans), 3)]
    pb_l = pboxes["logs"]

    def pile_part(kind, pos, pb):
        return (kind, vbase.box_corners(pos[0] + pb[0][0], pos[0] + pb[1][0], -(pos[2] + pb[1][2]),
                                        -(pos[2] + pb[0][2])))
    fparts = [("сруб", [Vector(tuple(p)) for p in A[np.isin(stage_of[Pn], [s for s in gorder if walls_stage(s)] +
                                                              ["door", "window", "stones"])]])]
    for key, kind in FOOT_KIND.items():
        pts = [Vector(tuple(p)) for p in A[stage_of[Pn] == key]]
        if pts:
            fparts.append((kind, pts, key in WALK_KEYS))      # по крыльцу и вымостке ходят (walk)
    fparts = [p for p in fparts if p[1]]
    # всё, что ниже 1,8 м и не вошло в стены, крыльцо и свои стадии (свесы кровли, концы слег), — стена (механика §12,
    # геймдизайнер 02.12): часть на стреху — проекция той части кровли, что ниже 1,8 м
    used = {s for s in gorder if walls_stage(s)} | {"door", "window", "stones", "mark"} | set(FOOT_KIND)
    fparts += vpiles.low_parts([np.array([tuple(v) for v in by[pc["n"]]]) for pc in seq if pc["stage"] not in used])
    # предметы двора — кучками (части ближе 0,3 м в плане — одна кучка)
    cl_par = list(range(len(items)))
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a_, b_ = items[i], items[j]
            if (a_["lo"][0] - 0.3 <= b_["hi"][0] and b_["lo"][0] - 0.3 <= a_["hi"][0] and
                    a_["lo"][1] - 0.3 <= b_["hi"][1] and b_["lo"][1] - 0.3 <= a_["hi"][1]):
                ri, rj = i, j
                while cl_par[ri] != ri:
                    ri = cl_par[ri]
                while cl_par[rj] != rj:
                    rj = cl_par[rj]
                cl_par[max(ri, rj)] = min(ri, rj)
    clusters = {}
    for i in range(len(items)):
        r_ = i
        while cl_par[r_] != r_:
            r_ = cl_par[r_]
        clusters.setdefault(r_, []).append(i)
    iparts = [("предметы двора", [Vector(tuple(p)) for i in ids for p in items[i]["P"]]) for ids in clusters.values()]
    pparts = [pile_part({"logs": "куча брёвен", "planks": "куча тёса"}[k], piles[k]["pos"], pboxes[k]) for k in pboxes]
    foot = vbase.footprint(fparts + iparts + pparts)
    nb_ = len([p for p in fparts if len([q for q in p[1] if q.z < vbase.FOOT_H]) >= 3])
    nm = len(foot["parts"]) - len(pparts)
    gap = vbase.gap_check(foot["parts"][:nb_], foot["parts"][nm:])
    sx_ = [q[0] for q in foot["parts"][0]["poly"]]                 # подсадка: куча брёвен вдвинута к срубу по x
    px_ = [q[0] for q in foot["parts"][nm]["poly"]]
    moved = list(piles["logs"]["pos"])
    moved[0] += (min(sx_) - max(px_)) + 0.1
    fp_plant = vbase.footprint(fparts + [pile_part("куча подсадка", moved, pb_l)])
    gap_plant = vbase.gap_check(fp_plant["parts"][:nb_], fp_plant["parts"][nb_:])
    bad += vpiles.gap_problems(gap)
    if not vpiles.gap_problems(gap_plant):
        bad.append("подсадка «куча у сруба» не поймана (%.3f)" % gap_plant)
    # кучи в своей полосе (механика 14.9): мера и пары подсадок — общие, vpiles.strip_over и vpiles.pin_plants
    strip_over = vpiles.strip_over(foot["parts"], mod.LOT)
    if strip_over > 1e-6:
        bad.append("куча за своей полосой на %.3f м" % strip_over)
    pins = vpiles.pin_plants(mod.LOT)
    if not all(pins.values()):
        bad.append("подсадки порогов стройки повели себя не так: %s" % [k for k, v in pins.items() if not v])
    # готовая постройка за участком (механика §12 «Проходы», геймдизайнер 02.12 и 06.12): сбоку и сзади не дальше 0,6 м,
    # спереди — 2,1 м, по box_built_m; подсадки — постройка сдвинута назад, вперёд и вбок на 0,1 м за предел
    lot_over_m, lbad = vpiles.lot_over(foot, mod.LOT)
    lot_plants = vpiles.lot_over_plants(foot, mod.LOT, fparts + iparts)
    # подсадка «ходовые как стена»: те же части, все walk = false, — выступ обязан вырасти там, где крыльцо или
    # вымостка выходят дальше остального (у лечца — прежние 1,212 спереди): lot_over видит walk
    wp_ = [q for p_ in foot["parts"] if p_.get("walk") for q in p_["poly"]]
    if wp_:
        hx_, hz_ = mod.LOT[0] / 2, mod.LOT[1] / 2
        w_over = {"-x": -min(q[0] for q in wp_) - hx_, "+x": max(q[0] for q in wp_) - hx_,
                  "-z": -min(q[1] for q in wp_) - hz_, "+z": max(q[1] for q in wp_) - hz_}
        sides_ = [s for s in w_over if w_over[s] > lot_over_m[s] + 5e-4]
        if sides_:
            lw_ = vpiles.lot_over(vbase.footprint([p_[:2] for p_ in fparts] + iparts), mod.LOT)[0]
            lot_plants["ходовые как стена"] = all(lw_[s] > lot_over_m[s] + 5e-4 for s in sides_)
            foot_walk_plant = dict(sides=sides_, lot_over_all_solid_m=lw_)
    bad += lbad
    if not all(lot_plants.values()):
        bad.append("подсадки «выступ за участок» не пойманы: %s" % [k for k, v in lot_plants.items() if not v])
    foot["lot_over_m"] = lot_over_m
    vpiles.foot_rule(foot)
    # опора в участке (механика 14.9, геймдизайнер 02.12): сбоку и сзади ось стены и середины камней (у сруба на
    # стульях — стульев) — внутри участка или на границе, всё на земле (ниже 0,1 м) — не дальше vpiles.GROUND_OVER_M,
    # спереди — до 2,1 м; концы брёвен за наружной плоскостью стен висят; кучи не в счёт, колышки разметки — в счёт
    srubs_ = info.get("srubs") or ([G] if G else [])
    obox = [srub_box(info, G2) for G2 in srubs_]
    axes_ = [("сруб %d" % (k + 1), b.x0 + G2["r"], b.x1 - G2["r"], b.y0 + G2["r"], b.y1 - G2["r"])
             for k, (b, G2) in enumerate(zip(obox, srubs_))]
    stones_ = [("камень", x, y) for G2 in info.get("srubs", []) if G2["z0"] - G2["r"] + 0.02 <= 0.05
               for x, y, _, _ in vbase.plinth_specs([srub_box(info, G2)], G2["r"], G2["z0"] - G2["r"])]
    stones_ += [("стул", pc["c"][0], pc["c"][1]) for pc in seq if pc["role"] == "stulya"]
    gpieces = [(GROUND_NAME.get(pc["role"], FOOT_KIND.get(pc["stage"], pc["stage"])), [tuple(v) for v in by[pc["n"]]],
                pc["role"] == "wall" and pc["kind"] == "log") for pc in seq]
    gpieces += [("предмет двора", [tuple(v) for v in mb.V], False) for mb in (props, cloth, pwood) if mb.V]
    on_, hang_ = vpiles.ground_parts(gpieces, [(b.x0, b.x1, b.y0, b.y1) for b in obox])
    ground_doc, gbad = vpiles.ground_check(mod.LOT, on_, axes_, stones_, hang_)
    ground_doc["plants"] = vpiles.ground_plants(mod.LOT, on_, axes_, stones_)
    bad += gbad
    if not all(ground_doc["plants"].values()):
        bad.append("подсадки «опора в участке» не пойманы: %s" % [k for k, v in ground_doc["plants"].items() if not v])
    # куча стройки не входит ни в один кусок постройки (геймдизайнер 02.12): все куски готовой, без разбора стадий;
    # подсадка — куча брёвен серединой у ближайшей вершины постройки
    pmesh = {k: vpiles.pile_mesh(os.path.join(PILES_DIR, piles[k]["glb"]), piles[k]["pos"], piles[k]["yaw_deg"])
             for k in pboxes}
    into, ibad = vpiles.into_check(wood.V, wood.F, pmesh)
    into_plants = vpiles.into_plants(wood.V, wood.F, pmesh)
    bad += ibad
    if not all(into_plants.values()):
        bad.append("подсадки «куча в постройке» не пойманы: %s" % [k for k, v in into_plants.items() if not v])
    allv = fin_list + [v for mb in (props, cloth, pwood) for v in mb.V]
    foot["box_any_height_m"] = {"-x": round(-min(v.x for v in allv), 3), "+x": round(max(v.x for v in allv), 3),
                                "-z": round(max(v.y for v in allv), 3), "+z": round(-min(v.y for v in allv), 3)}
    foot["rule"] += (" box_any_height_m — вынос всей постройки на любой высоте (свесы кровли, концы верхних брёвен, "
                     "предметы): для зазора между соседними постройками.")
    gd = lambda v: [round(float(v[0]), 3), round(float(v[2]), 3), round(float(-v[1]), 3)]   # noqa: E731
    main = doors[0] if doors else None
    door_doc = None
    if main is not None:
        door_doc = dict(center=[round(float(main["c"][0]), 3), round(float(main["sill"]), 3), round(float(-main["c"][1]), 3)],
                        offset_m=round(float(main["c"][0] - (frame_pt(info, G["ox"], G["oy"])[0] if G else 0.0)), 3),
                        width_m=round(float(main["w_leaf"]), 3), normal=gd(main["n"]), hinge=gd(main["c"] - main["t"] * main["w_leaf"] / 2),
                        sill_m=main["doc"]["sill_m"], clear_m=main["doc"]["clear_m"],
                        rule=("главная дверь: середина на пороге в осях Godot; normal — наружу (у избы и большинства — +z; у "
                              "охотников дверь избы смотрит в сени, +x); hinge — петля слева, если смотреть снаружи; "
                              "sill_m — порог над землёй, clear_m — просвет; все двери — doors"))
        if main.get("open"):
            door_doc["rule"] = "прохода без створки: середина на земле; створки нет — стадии door нет"
    doors_doc = [dict(d["doc"], center=[round(float(d["c"][0]), 3), round(float(d["sill"]), 3), round(float(-d["c"][1]), 3)],
                      normal=gd(d["n"])) for d in doors]
    smoke = []
    if bid in SMOKY:
        for pc in seq:
            if pc["kind"] != "hole":
                continue
            P = np.array([tuple(v) for v in by[pc["n"]]])
            c, ax = pca(P)
            nvec = ax[:, 2].copy()
            nvec[2] = 0.0
            nvec /= np.linalg.norm(nvec)
            box = min(boxes_sr, key=lambda b: b.outside(c[0], c[1]) - 0.01 * b.depth(c[0], c[1]))
            if np.dot(c[:2] - np.array(((box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2)), nvec[:2]) < 0:
                nvec = -nvec
            nx, ny = (float(np.sign(nvec[0])), 0.0) if abs(nvec[0]) > abs(nvec[1]) else (0.0, float(np.sign(nvec[1])))
            s_ = vroof.source_point(body, Vector(tuple(c)), (nx, ny))
            along = P[:, 0] * -ny + P[:, 1] * nx                   # ширина проёма вдоль стены, м (клиент 06.12)
            smoke.append(dict(center=[round(s_.x, 3), round(s_.z, 3), round(-s_.y, 3)], kind="волоковое окно",
                              normal=[nx, 0.0, -ny], width=round(float(along.max() - along.min()), 3)))
        sf = info.get("smoke_from")
        if main is not None:
            if sf:
                p = Vector((sf["at"][0], sf["at"][1], main["z_hi"] - 0.25))
                nx, ny = sf["normal"]
            else:
                p = Vector((float(main["c"][0]), float(main["c"][1]), main["z_hi"] - 0.25))
                nx, ny = (float(np.sign(main["n"][0])), 0.0) if abs(main["n"][0]) > abs(main["n"][1]) else \
                    (0.0, float(np.sign(main["n"][1])))
            s_ = vroof.source_point(body, p, (nx, ny))
            wd = sf.get("width", main["width"]) if sf else main["width"]     # как width_m в doors; у охотников — сени
            smoke.append(dict(center=[round(s_.x, 3), round(s_.z, 3), round(-s_.y, 3)], kind="дверь",
                              normal=[nx, 0.0, -ny], width=round(float(wd), 3)))
    params = None
    if G:
        mdc = round((main["z_hi"] - main["z_lo"] + 0.01) / G["s"]) if main is not None and not main.get("open") else 0
        params = dict(height=round(G["z_top"], 3), courses=G["n"], door_courses=mdc, wall_top_m=round(G["z_top"], 3),
                      rule="как у избы: height — стена до верха верхнего венца главного сруба, м; door_courses — "
                           "венцов в проёме главной двери; для лупы окна (вырез выше верха стен)")
    else:
        params = dict(height=1.0, wall_top_m=1.0, rule="сруба нет: высота ограды; венцов нет")
    var = mod.VARIANTS[mod.CHOSEN - 1]
    win_st = [s for s in st_list if s["key"] == "window"]
    doc = dict(
        model=name, glb=name + ".glb", mesh=name + "_mesh", props_glb=name + "_props.glb", seed=seed,
        variant=dict(n=mod.CHOSEN, title=var["title"], src=var["src"]), lot_m=list(mod.LOT), piles=piles,
        door=door_doc, doors=doors_doc, entry=entry_of(info, gd),
        params=params, smoke=smoke, roof=roof_doc, walls=walls_doc, footprint=foot,
        rule=("Как у избы и амбара: одна сетка, у вершины номер куска во втором UV (u = n, Godot UV2.x), куски по "
              "порядку n. Кусок n открыт, когда сработано не меньше logs_share_after брёвен и boards_share_after тёса; "
              "доля брёвен — по длине брёвен кусков до первого куска тёса (logs_until — последний из них), доля тёса — "
              "по объёму дерева с первого куска тёса. Колышки (UV2.y = 0) убирают, когда открыт кусок stakes_until; "
              "камни цоколя (что «камень») — не материал, видны с начала стройки. Окна — стадия window (тёмные проёмы и "
              "заслонки), дверь — стадия door. Предметы и вещи двора — отдельный GLB props_glb, видны у готового."),
        drop_m=0.6, stakes_until=first_board - 1, logs_until=first_board - 1,
        plot=dict(half_m=[round(mod.LOT[0] / 2 + 0.3, 2), round(mod.LOT[1] / 2 + 0.3, 2)], center=[0.0, 0.0, 0.0],
                  shape="прямоугольник участка со скруглёнными углами"),
        props_materials=dict(mat_props="цвет вершин (sRGB)", mat_cloth_bast="лист рогожи tex/cloth_bast_*.png",
                             mat_wood_grain="лист дерева: вещи двора, без стройки"),
        yard=yard_doc, flails=fl_doc,
        totals=dict(pieces=len(plist), logs=sum(x["logs"] for x in plist), log_m=round(tot_lm, 2),
                    boards=sum(x["boards"] for x in plist), board_m2=round(sum(x["board_m2"] for x in plist), 2),
                    stones=n_stones, wood_m3=round(sum(pvol.values()), 3), wood_m3_board_stage=round(tot_bv, 3),
                    triangles=wood.tris(), triangles_props=props.tris() + cloth.tris() + pwood.tris()),
        stages=st_list, pieces=plist)
    with open(os.path.join(out, name + "_stages.json"), "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
    rep = dict(name=name, pieces=len(plist), stages=len(st_list), first_board=first_board, stones=n_stones,
               tris=wood.tris(), tris_props=props.tris() + cloth.tris() + pwood.tris(),
               glb=g.glb_info(glb)["bytes"], props_glb=g.glb_info(pglb)["bytes"], under_roof=dict(
                   trimmed=trim[0], deepest_m=round(trim[1], 3), left=len(left)),
               doors=[d["doc"] for d in doors], smoke=[(s["kind"], s["center"]) for s in smoke],
               window_pieces=win_st[0]["pieces"] if win_st else None,
               items=dict(count=len(items), stand=stand, hang=hang, unsupported=len(unsup), through=len(thr),
                          near_ends=len(ends), through_boards=len(thb)),
               wood_through_wood=dict(count=len(wtw), worst=sorted(wtw, key=lambda x: -x[2])[:4],
                                      stages=sorted({(seq[a]["stage"], seq[b]["stage"]) for a, b, _ in wtw})[:6]),
               stage_support=dict(pieces=len(seq), unsupported=len(unsup_st),
                                  first=[(n_, seq[n_]["stage"], round(seq[n_]["z"][0], 3)) for n_ in unsup_st[:6]]),
               piles_into=dict(inside=into, plants=into_plants),
               stacks=stacks_doc,
               worst=[dict(what=w, item=items[k]["kind"], at=[round(float(x), 2) for x in
                                                              (items[k]["lo"] + items[k]["hi"]) / 2],
                           piece=n_, stage=seq[n_]["stage"], m=dv)
                      for w, lst in (("сквозь", sorted(thr, key=lambda x: -x[2])[:3]),
                                     ("у торца", sorted(ends, key=lambda x: x[2])[:3])) for k, n_, dv in lst] +
                     [dict(what="без опоры", item=items[k]["kind"], at=[round(float(x), 2) for x in items[k]["lo"]])
                      for k in unsup[:3]],
               piles_gap_m=round(gap, 3), plant_gap_m=round(gap_plant, 3), piles_strip_over_m=round(strip_over, 3),
               pins=pins, yard=yard_doc, roofs=n_roofs, fence=fence_doc,
               roof_gap_m=round(roof_gap, 3) if n_roofs > 1 else None, footprint=dict(
                   box_m=foot["box_m"], box_built_m=foot["box_built_m"], box_any_height_m=foot["box_any_height_m"],
                   lot_over_m=foot["lot_over_m"], lot_over_plants=lot_plants), ground=ground_doc, yard_entry=entry_chk,
               seconds=dict(geometry=round(t1 - t0, 2), checks=round(t2 - t1, 2), total=round(time.perf_counter() - t0, 2)),
               verdict="в порядке" if not bad else "мимо: " + "; ".join(bad))
    with open(os.path.join(out, name + ".json"), "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=1, ensure_ascii=False)
    print("GAME", json.dumps(rep, ensure_ascii=False))
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", default=os.path.join(HERE, "..", "out"))
    ap.add_argument("--ao-samples", dest="ao_samples", type=int, default=32)
    A = ap.parse_args(g.script_args())
    for t in TEX:
        if not os.path.exists(os.path.join(TEX_DIR, t)):
            raise SystemExit("нет листа фактуры %s — собрать главной командой избы (art/README.md)" % t)
    os.makedirs(A.out, exist_ok=True)
    ids = [x for x in A.only.split(",") if x] or IDS
    verdict = []
    for bid in ids:
        bad = make_one(bid, A.seed, A.out, A.ao_samples)
        if bad:
            verdict.append("%s: %s" % (bid, "; ".join(bad)))
    print("VERDICT", "в порядке" if not verdict else "мимо: " + " | ".join(verdict))
    if verdict:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
