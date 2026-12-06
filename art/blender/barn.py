"""Амбар-двойня для игры (выбран владельцем 30.11: «амбар выбираю второй вариант»): стройка по кускам, как у
избы, — одна сетка, номер куска во втором UV, json стадий того же вида (art/README.md, «Стадии стройки»).

blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/barn.py -- --seed 1 --out art/out

Геометрия — та же, что у варианта страницы выбора (bld_barn, вариант CHOSEN, то же зерно, что у buildings.py),
поэтому модель в игре совпадает с превью. Добавлены колышки разметки по углам. Куски идут по порядку кладки:
разметка → столбы сеней и окладной венец → венцы снизу вверх (клети и сени вместе) → фронтоны → слеги → тёс от
торца вдоль конька, по доске на скат → охлупень → двери клетей → пол сеней → вымостка у входа. Предметы у входа
(кули, кадь) — отдельный GLB <модель>_props.glb: это вид склада, а не стройка.
Выход в <out>: bld_barn_s<зерно>.glb (ссылки на лист фактуры tex/, как у избы), _props.glb, _stages.json, .json.
Ось и начало, как у избы: перед — −Y Blender (+Z glTF), начало — середина участка 9×6 на земле; сруб сдвинут
назад, место перед входом — двор.
Проверки — «мимо», выход 1: рёбра не у двух граней; кусок без объёма; номера кусков не подряд; колышков не 4;
доли материала убывают; доска раньше последнего бревна стен; бревно или доска не кровли выше низа кровли над ними
(физика: «ничто не проходит сквозь другое»; у сеней концы брёвен выходили под свес — их стёсывает правило
построителя vroof.trim_under_roof), подсадка — бревно, поднятое в кровлю, обязано попасться.
В json — тело постройки для дыма и лупы (roof, walls, vroof) и params для выреза лупы, как у избы.
"""
import argparse
import json
import math
import os
import random
import sys
import time

import numpy as np
from mathutils import Vector

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bpy            # noqa: E402,F401

import bld_barn       # noqa: E402
import vcloth         # noqa: E402
import vgeo as g      # noqa: E402
import vbase          # noqa: E402
import vpiles         # noqa: E402
import vroof          # noqa: E402
import woodtex as wt  # noqa: E402

SHEET_COL = [None]                # лист фактуры: камни цоколя — в ровную точку листа
STOCK_LOGS, STOCK_PLANKS = 46, 150   # запас длинного: 46 брёвен и 150 досок тёса — 196 нош (02.12: ноша тёса — доска)
TITLES = {"mark": "разметка: колышки по углам", "stones": "цоколь: камни под углы и середины стен клетей",
          "canopy": "навес за амбаром: столбы, прогоны, лаги под штабели", "canopy_roof": "тёс навеса",
          "base": "основание: столбы сеней и окладной венец",
          "gable": "фронтоны", "slegi": "слеги: прогоны под тёсом", "roof": "тёс по скатам",
          "ridge": "конёк: охлупень", "door": "двери клетей", "floor": "пол сеней из плах",
          "vymostka": "вымостка у входа", "porch": "крыльцо"}
WHAT = {"log": "бревно", "board": "доска", "stake": "колышек", "stone": "камень"}


def build(seed):
    """Вариант CHOSEN с записью кусков: (сетка дерева, сетка предметов, сведения)."""
    i = bld_barn.CHOSEN - 1
    rng = random.Random(seed * 1000 + i * 17 + 5)                 # как buildings.build_variant
    wood, props = g.MB(salt=seed * 100 + i), g.MB(salt=seed * 100 + i + 50)
    props.cloth, props.wood = g.MB(salt=seed * 100 + i + 70), g.MB(salt=seed * 100 + i + 90)   # ткань, кадь
    wood.rec = []
    info = bld_barn.VARIANTS[i]["build"](rng, wood, props)
    G = info["geom"]
    # колышки разметки по углам срубов — своим потоком случайностей: сам амбар не меняется
    r2 = random.Random(seed * 31 + 7)
    light, end = g.hexs(g.PAL["wood_light"]), g.hexs(g.PAL["end_grain"])
    L = info["length_m"]
    oy = G["oy"]
    hy = G["ay"] + G["r"]
    for sx in (-1, 1):
        for sy in (-1, 1):
            wood.cur = len(wood.rec)
            n0 = len(wood.V)
            x, y = sx * (L / 2 + 0.12), oy + sy * (hy + 0.12)
            g.add_log(wood, (x, y, -0.08), (x, y, 0.48), 0.04, r2, segs=6, profile=((0.0, 0.6), (0.04, 1.0)),
                      wobble=0.0, lump=0.0, taper=0.25, sag=0.0, col_side=light, col_end=end, col_heart=end,
                      col_ring=end, cap_rings=0, dome=0.01)
            wood.rec.append(dict(role="mark", kind="stake", v0=n0, v1=len(wood.V), L=0.56, r=0.04))
    # цоколь на камнях под клетями (физика, слово владельца 30.11: «всё стоит на опоре, на склоне тоже»): верх камня —
    # под нижним бревном, низ — на 0,45 м ниже земли; свой поток случайностей, остальной амбар не меняется
    walls = [wood.V[pc["v0"]:pc["v1"]] for pc in wood.rec if pc["role"] == "wall" and pc["kind"] == "log"]
    wall_v = [v for pts in walls for v in pts if v.z < 0.6]
    r3 = random.Random(seed * 7919 + 4243)
    boxes = vroof.boxes_from_logs(walls)
    wood.ground_ref = dict(boxes=[(b.x0, b.x1, b.y0, b.y1) for b in boxes], r=G["r"], stones=[])   # опора в участке
    for x, y, zb, zt in vbase.plinth_specs(boxes, G["r"], G["z0"] - G["r"]):
        wood.ground_ref["stones"].append((x, y))
        near = [v.z for v in wall_v if abs(v.x - x) < 0.25 and abs(v.y - y) < 0.25]
        wood.cur = len(wood.rec)
        n0 = len(wood.V)
        vbase.stone(wood, (x, y, zb, min(near) if near else zt), r3, SHEET_COL[0])
        wood.rec.append(dict(role="stones", kind="stone", v0=n0, v1=len(wood.V)))
    return wood, props, info


def order_pieces(wood, info):
    """Стадия каждого куска и порядок кладки; перенумеровать вершины. Возвращает список кусков по порядку."""
    G = info["geom"]
    z0, s, n = G["z0"], G["s"], G["n"]
    rec = wood.rec
    for k, pc in enumerate(rec):
        vs = wood.V[pc["v0"]:pc["v1"]]
        pc["id"] = k
        pc["z"] = [min(v.z for v in vs), max(v.z for v in vs)]
        pc["c"] = [sum(v.x for v in vs) / len(vs), sum(v.y for v in vs) / len(vs), sum(v.z for v in vs) / len(vs)]
        role = pc["role"]
        if role == "wall":
            c = max(0, int(math.floor((pc["c"][2] - (z0 - 0.5 * s)) / s + 1e-6)))
            pc["stage"] = "base" if c == 0 else ("course%d" % c if c < n else "gable")
        elif role in ("post", "stulya"):
            pc["stage"] = "base"
        else:
            pc["stage"] = role
    gorder = (["mark", "stones", "base"] + ["course%d" % c for c in range(1, n)] +
              ["gable", "slegi", "roof", "ridge", "door", "floor", "vymostka", "porch", "canopy", "canopy_roof"])
    unknown = sorted({pc["stage"] for pc in rec if pc["stage"] not in gorder})
    assert not unknown, "кусок без стадии: %s" % unknown
    cy0 = G["oy"]
    corner = math.atan2(-1.0, -1.0)

    def okey(pc):
        st = gorder.index(pc["stage"])
        cx, cy = pc["c"][0], pc["c"][1] - cy0
        if pc["stage"] == "roof":                  # тёс — от торца вдоль конька, по доске на скат
            return (st, round(cx, 2), 0 if cy > 0 else 1, pc["id"])
        return (st, round(pc["z"][0] / 0.05), round((math.atan2(cy, cx) - corner) % g.TAU, 3), pc["id"])

    seq = sorted(rec, key=okey)
    final = {pc["id"]: i for i, pc in enumerate(seq)}
    wood.P = [final[p] for p in wood.P]
    for i, pc in enumerate(seq):
        pc["n"] = i
    return seq, gorder


def piece_volumes(mb):
    pvol = {}
    for f in mb.F:
        p0, pn = mb.V[f[0]], mb.P[f[0]]
        for i in range(1, len(f) - 1):
            pvol[pn] = pvol.get(pn, 0.0) + p0.dot(mb.V[f[i]].cross(mb.V[f[i + 1]])) / 6.0
    return pvol


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", default=os.path.join(HERE, "..", "out"))
    ap.add_argument("--ao-samples", dest="ao_samples", type=int, default=32)
    A = ap.parse_args(g.script_args())
    t0 = time.perf_counter()
    os.makedirs(A.out, exist_ok=True)
    g.fresh_scene()
    sheet = wt.build_sheet(os.path.join(A.out, "tex"), 1024, wt.LEVELS["medium"])   # тот же лист, что у избы
    SHEET_COL[0] = sheet["col"]
    mat = g.make_material_tex("mat_wood_grain", sheet["col"], sheet["nrm"])
    name = "bld_barn_s%d" % A.seed
    wood, props, info = build(A.seed)
    seq, gorder = order_pieces(wood, info)
    bad = []
    # Правило построителя (физика, слово владельца 30.11): бревно и доска не кровли ниже низа кровли над ними на
    # 1,5 см. Грани кровли — по доскам самой сетки (vroof); у сеней торцы брёвен клетей стёсываются по скату.
    by = {}
    for v, pn in zip(wood.V, wood.P):
        by.setdefault(pn, []).append(v)
    faces = vroof.faces_from_pieces([dict(pts=pts, what=WHAT[seq[pn]["kind"]]) for pn, pts in by.items()])
    skip = {pc["n"] for pc in seq if pc["stage"] in vroof.ROOF_STAGES}
    trim_n, trim_deep = vroof.trim_under_roof(wood.V, wood.P, skip, faces)
    left = vroof.through_roof(wood.V, wood.P, skip, faces)
    if left:
        bad.append("сквозь кровлю куски %s" % sorted(left)[:8])
    top_log = max((pc for pc in seq if pc["kind"] == "log" and pc["stage"].startswith("course")),
                  key=lambda pc: pc["z"][1])
    raised = [Vector((v.x, v.y, v.z + 0.4)) for v, pn in zip(wood.V, wood.P) if pn == top_log["n"]]
    if not vroof.through_roof(raised, [top_log["n"]] * len(raised), skip, faces):
        bad.append("подсадка «сквозь кровлю» не поймана")
    errs = [g.manifold_errors(wood), g.manifold_errors(props)]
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
    first_board = next(i for i, pc in enumerate(seq) if pc["kind"] == "board")
    last_wall_log = max(i for i, pc in enumerate(seq) if pc["kind"] == "log"
                        and pc["stage"] not in ("ridge", "porch", "canopy"))
    if first_board < last_wall_log:
        bad.append("доска %d раньше последнего бревна стен %d" % (first_board, last_wall_log))
    # доли материала — как у избы (механика 14.3, соглашение с геймдизайнером 29.11): до первого куска тёса — доля
    # брёвен по длине, с первого куска тёса — доля тёса по объёму дерева самой сетки
    log_m = lambda pc: pc.get("L", 0.0) if pc["kind"] == "log" else 0.0
    tot_lm = sum(log_m(pc) for pc in seq[:first_board]) or 1.0
    tot_bv = sum(pvol[i] for i, pc in enumerate(seq) if i >= first_board and pc["kind"] in ("log", "board")) or 1.0
    cl = cb = 0.0
    plist, prev = [], (0.0, 0.0)
    for i, pc in enumerate(seq):
        if i < first_board:
            cl += log_m(pc)
        elif pc["kind"] in ("log", "board"):
            cb += pvol[i]
        sh = (round(cl / tot_lm, 4), round(cb / tot_bv, 4))
        if sh[0] < prev[0] or sh[1] < prev[1]:
            bad.append("доли убывают у куска %d" % i)
        prev = sh
        plist.append(dict(n=i, stage=pc["stage"], what=WHAT[pc["kind"]], logs=int(pc["kind"] == "log"),
                          log_m=round(log_m(pc), 2), boards=int(pc["kind"] == "board"),
                          board_m2=round(pc.get("area", 0.0), 2) if pc["kind"] == "board" else 0.0,
                          wood_m3=round(pvol[i], 4), z_m=[round(pc["z"][0], 3), round(pc["z"][1], 3)],
                          logs_share_after=sh[0], boards_share_after=sh[1]))
    st_list = []
    for key in gorder:
        ps = [x for x in plist if x["stage"] == key]
        if not ps:
            continue
        title = TITLES.get(key) or ("венец %s" % key[6:])
        tris = sum(len(f) - 2 for f in wood.F if seq[wood.P[f[0]]]["stage"] == key)
        st_list.append(dict(key=key, title=title, pieces=[ps[0]["n"], ps[-1]["n"]], logs=sum(x["logs"] for x in ps),
                            log_m=round(sum(x["log_m"] for x in ps), 2), boards=sum(x["boards"] for x in ps),
                            board_m2=round(sum(x["board_m2"] for x in ps), 2),
                            stakes=sum(1 for x in ps if x["what"] == "колышек"), triangles=tris))
    t1 = time.perf_counter()
    cloth, pwood = props.cloth, props.wood
    groups = [m for m in (wood, props, cloth, pwood) if m.V]
    ao = dict(zip([id(m) for m in groups], g.bake_ao(groups, samples=A.ao_samples, max_dist=1.1)))
    g.apply_ao(wood, ao[id(wood)], floor=0.42, grad=0.10, zref=5.0)
    for m in (props, cloth, pwood):
        if m.V:
            g.apply_ao(m, ao[id(m)], floor=0.50, grad=0.0, zref=2.0)
    wood.C = [tuple(x / wt.MEAN for x in c) for c in wood.C]
    pwood.C = [tuple(x / wt.MEAN for x in c) for c in pwood.C]
    cloth.C = [tuple(x / vcloth.MEAN for x in c) for c in cloth.C]
    csheet = vcloth.build_sheet(os.path.join(A.out, "tex"), "bast")
    t2 = time.perf_counter()
    root = g.make_root(name)
    objs = [root, g.make_object(name + "_mesh", wood, mat, root, uv=True, piece_uv=True, stakes=stake_ids)]
    glb = os.path.join(A.out, name + ".glb")
    g.export_glb(glb, objs, tex=True)
    uris = ["tex/" + os.path.basename(sheet[k]) for k in ("col", "nrm")]
    g.glb_textures(glb, uris)
    proot = g.make_root(name + "_props")                 # предметы у входа: цвет вершин, ткань, дерево
    pobjs = [proot, g.make_object(name + "_props_mesh", props, g.make_material("mat_props"), proot)]
    if cloth.V:
        pobjs.append(g.make_object(name + "_props_cloth", cloth,
                                   g.make_material_tex("mat_cloth_bast", csheet["col"], csheet["nrm"]), proot, uv=True))
    if pwood.V:
        pobjs.append(g.make_object(name + "_props_wood", pwood, mat, proot, uv=True))
    pglb = os.path.join(A.out, name + "_props.glb")
    g.export_glb(pglb, pobjs, tex=True)
    g.glb_textures(pglb, None, by_material={"mat_wood_grain": tuple(uris),
                                            "mat_cloth_bast": ("tex/cloth_bast_col.png", "tex/cloth_bast_nrm.png")})
    G = info["geom"]
    oy, hy = G["oy"], G["ay"] + G["r"]
    L = info["length_m"]
    # Кучи стройки (механика 14.4) — под будущим навесом, на местах штабелей (участок 9×12, решение геймдизайнера
    # 30.11): у торцов места нет — двойня с выпусками 9,4 м на участке 9 м. Навес ставят последним, к тому времени
    # кучи почти выбраны. Рамка кучи — по её GLB (подкладки шире штабеля); yaw 90 — куча лежит вдоль x.
    sh = info["shed"]
    (ya0, ya1), (yb0, yb1) = sh["stacks_y"]
    # С 02.12 кучи честные (геймдизайнер 30.11): мест — по цене амбара (balance/buildings.json), GLB на это число мест.
    pdir = os.path.join(HERE, "..", "..", "game", "art", "models")
    cost = dict(zip(("logs", "planks"), vpiles.site_cost("barn")))
    pboxes = {k: vbase.pile_box(os.path.join(pdir, vpiles.site_glb(k, n_))) for k, n_ in cost.items() if n_}
    stack_z = dict(logs=-(ya0 + ya1) / 2, planks=-(yb0 + yb1) / 2)
    piles = dict(rule=vpiles.SITE_RULE + " У амбара кучи — под будущим навесом, на местах штабелей запаса.",
                 **{k: vpiles.site_doc(k, cost[k], (0.0, 0.0, stack_z[k]), 90.0) for k in pboxes})
    pb_l = pboxes["logs"]
    door = dict(center=[0.0, 0.0, round(hy - oy, 3)], offset_m=0.0, width_m=info["seni_clear_m"],
                rule="вход — проём сеней посередине передней стены, на земле; оси Godot, перед — +z")
    wall_logs = [pts for pn, pts in by.items() if seq[pn]["kind"] == "log"
                 and (seq[pn]["stage"] in ("base", "gable") or seq[pn]["stage"].startswith("course"))]
    body = vroof.Body(faces, vroof.boxes_from_logs(wall_logs))
    roof_doc, walls_doc = vroof.to_json(body, max(v.z for v in wood.V))
    params = dict(height=info["wall_top_m"], courses=G["n"], door_courses=round(info["seni_open_h_m"] / G["s"]),
                  wall_top_m=info["wall_top_m"],
                  rule="как у избы: height — стена до верха верхнего венца, м; для лупы окна (вырез выше верха стен)")
    # Запас амбара (геймдизайнер 30.11): штабели под навесом по местам, как кучи стройки — тот же шейдер, pieces_open =
    # сколько мест занято; место — одна ноша из balance/goods.json (02.12: ноша тёса — доска). До плеча (1,6 м):
    # брёвна — 46 по 6 м рядами по 7 и 6 «в замок» на лагах навеса, крайние держат колья (геймдизайнер 02.12); тёс —
    # 150 досок 6 м × 0,22 × 0,05, 25 слоёв по 6, бруски через 5 слоёв, на лагах. Своих подкладок нет: лаги — те, что
    # в сетке амбара. Видны у готового амбара.
    t3 = time.perf_counter()
    lag_pts = [np.array([tuple(v) for v in pts]) for pn, pts in by.items()
               if seq[pn]["stage"].split("#")[0] == "canopy" and max(v.z for v in pts) < 0.2]

    def lags_of(y0_, y1_):
        """Лаги навеса под штабелем в осях штабеля (лежит вдоль y, середина в 0): места по длине, верх, вершины."""
        yc_ = (y0_ + y1_) / 2
        loc = [np.column_stack((P[:, 1] - yc_, -P[:, 0], P[:, 2])) for P in lag_pts
               if y0_ - 0.1 < P[:, 1].mean() < y1_ + 0.1]
        return sorted(round(float(L_[:, 1].mean()), 3) for L_ in loc), max(float(L_[:, 2].max()) for L_ in loc), loc
    rs = random.Random(A.seed * 7919 + 77)
    vpiles.pile_logs(rs, A.seed, slots=STOCK_LOGS, per_slot=1, per_row=7, nest=True, skid_over=0.02,
                     radius=(0.105, 0.12))                # поток случайностей — как до 02.12: запас тёса прежний
    ys_p, top_p, lag_p = lags_of(yb0, yb1)
    ys_l, top_l, lag_l = lags_of(ya0, ya1)
    stock_p, info_sp, parts_p = vpiles.site_planks(rs, A.seed, STOCK_PLANKS, per_layer=6, bat_every=5,
                                                   lags=(ys_p, top_p))
    stock_l, info_sl, parts_l = vpiles.stock_logs(random.Random(A.seed * 7919 + 78), A.seed, STOCK_LOGS,
                                                  lags=(ys_l, top_l, lag_l))
    # ноша — как в balance/goods.json (vpiles.load_check): длина, доска не шире бревна, на месте одна ноша; тёс на
    # лагах — физика кучи (vpiles.pile_check с лагами как опорами); у каждой проверки подсадки
    stock_chk = {}
    for key, mbs_, prt_, fx_ in (("logs", stock_l, parts_l, lag_l), ("planks", stock_p, parts_p, lag_p)):
        fixed_ = [("skid", L_) for L_ in fx_]
        loads_, lbad_ = vpiles.load_check(mbs_, prt_)
        phys_, pbad_ = vpiles.pile_check(mbs_, prt_, fixed=fixed_)
        plants_ = vpiles.load_plants(mbs_, prt_)
        plants_.update(vpiles.pile_plants(mbs_, prt_, fixed=fixed_))
        bad.extend("запас %s: %s" % ({"logs": "брёвен", "planks": "тёса"}[key], x) for x in pbad_ + lbad_)
        if not all(plants_.values()):
            bad.append("запас %s: подсадки не пойманы: %s" % (key, [k for k, v in plants_.items() if v is False]))
        stock_chk[key] = dict(loads=loads_, physics=phys_, physics_bad=pbad_, plants=plants_)
    stock_chk["logs"]["info"] = info_sl
    stock_glbs, stock_box = {}, {}
    for key, nm, mbs in (("logs", name + "_stock_logs", stock_l), ("planks", name + "_stock_planks", stock_p)):
        if any(g.manifold_errors(m_) for m_ in mbs) or min(g.signed_volume(m_) for m_ in mbs) <= 0:
            bad.append("%s: рёбра не у двух граней или место без объёма" % nm)
        for s_ in range(len(mbs)):                                       # затенение по местам, как piles.py
            ao_ = g.bake_ao(mbs[:s_ + 1], samples=16, max_dist=0.8, ground=True)[s_]
            g.apply_ao(mbs[s_], ao_, floor=0.42, grad=0.10, zref=1.5)
            mbs[s_].C = [tuple(x / wt.MEAN for x in c) for c in mbs[s_].C]
        mb_ = g.merge_mb(mbs)
        r_ = g.make_root(nm)
        o_ = g.make_object(nm + "_mesh", mb_, mat, r_, uv=True, piece_uv=True)
        p_ = os.path.join(A.out, nm + ".glb")
        g.export_glb(p_, [r_, o_], tex=True)
        g.glb_textures(p_, uris)
        stock_glbs[nm] = g.glb_info(p_)
        stock_box[key] = vbase.pile_box(p_)
        for o in (o_, r_):
            o.hide_render = True
    stock_s = round(time.perf_counter() - t3, 2)

    # ---- Контур основания, запас и физика (слово владельца 30.11; сводка дыр физики; заявка геймдизайнера «размеры
    # по физике»): сруб с концами брёвен и цоколем, ходовые части (пол сеней, вымостка, проход под навесом), столбы
    # навеса, штабели запаса и кучи стройки по рамкам их GLB, предметы двора.
    def by_stage(*keys):
        return [v for pn, pts in by.items() if seq[pn]["stage"] in keys or any(seq[pn]["stage"].startswith(k + "#")
                                                                                 for k in keys) for v in pts]

    def pile_part(kind, pos, pb, yaw):
        (lx, _, lz), (hx, _, hz) = pb[0], pb[1]
        xs, zs = ((lz, hz), (-hx, -lx)) if abs(yaw - 90.0) < 1e-6 else ((lx, hx), (lz, hz))
        return (kind, vbase.box_corners(pos[0] + xs[0], pos[0] + xs[1], -(pos[2] + zs[1]), -(pos[2] + zs[0])))
    wall_keys = ["base", "gable", "door", "stones"] + ["course%d" % c for c in range(1, G["n"])]
    fparts = [("сруб", by_stage(*wall_keys)), ("пол сеней и вымостка", by_stage("floor", "vymostka"), True)]
    posts = [pts for pn, pts in by.items() if seq[pn]["stage"] == "canopy"
             and max(v.z for v in pts) - min(v.z for v in pts) > 1.0]
    fparts += [("столб навеса", pts) for pts in posts]
    fparts.append(("проход под навесом", vbase.box_corners(-bld_barn.SHED["W"] / 2, bld_barn.SHED["W"] / 2, ya1, yb0),
                   True))
    pv = props.V + props.cloth.V + props.wood.V
    fparts += [("кули", [v for v in pv if v.x < 0]), ("кадь", [v for v in pv if v.x > 0])]
    # всё, что ниже 1,8 м и не вошло в части выше (свесы кровли, концы слег), — стена (механика §12, 02.12); лаги
    # навеса лежат под штабелями, столбы — свои части
    used = set(wall_keys) | {"floor", "vymostka", "mark"}
    fparts += vpiles.low_parts([np.array([tuple(v) for v in pts]) for pn, pts in by.items()
                                if seq[pn]["stage"].split("#")[0] not in used and not (
                                    seq[pn]["stage"].split("#")[0] == "canopy" and (
                                        max(v.z for v in pts) < 0.2 or
                                        max(v.z for v in pts) - min(v.z for v in pts) > 1.0))])
    sparts = [pile_part("штабель брёвен", [0.0, 0.0, -(ya0 + ya1) / 2], stock_box["logs"], 90.0),
              pile_part("штабель тёса", [0.0, 0.0, -(yb0 + yb1) / 2], stock_box["planks"], 90.0)]
    pparts = [pile_part({"logs": "куча брёвен", "planks": "куча тёса"}[k], piles[k]["pos"], pboxes[k], 90.0)
              for k in pboxes]
    foot = vbase.footprint(fparts + sparts + pparts)
    nb_ = len(foot["parts"]) - len(sparts) - len(pparts)
    solid = [p_ for p_ in foot["parts"][:nb_] if not p_["walk"]]
    gap_piles = vbase.gap_check(solid, foot["parts"][-len(pparts):])
    gap_stock = vbase.gap_check(solid, foot["parts"][nb_:nb_ + len(sparts)])
    passage = -vbase.gap_check([foot["parts"][nb_]], [foot["parts"][nb_ + 1]]) * -1.0   # между штабелями по рамкам
    stock_h = max(stock_box["logs"][1][1], stock_box["planks"][1][1])
    lot_y = bld_barn.LOT[1] / 2
    roof_back = bld_barn.SHED["y_back"] + bld_barn.SHED["overhang"]
    # подсадки: куча, сдвинутая к столбу навеса; штабель, раздвинутый в проход; навес за краем участка
    fp_bad = vbase.footprint(fparts + [pile_part("подсадка", [piles["logs"]["pos"][0], 0.0,
                                                               -(sh["y"][0] + 0.05)], pb_l, 90.0)])
    plant_gap = vbase.gap_check([p_ for p_ in fp_bad["parts"][:-1] if not p_["walk"]], fp_bad["parts"][-1:])
    # подсадка: штабель тёса придвинут к брёвнам — проход 0,7 м; та же мера по рамкам, обязана дать «мимо»
    fp_pass = vbase.footprint([sparts[0], pile_part("штабель тёса", [0.0, 0.0, -(yb0 + yb1) / 2 + passage - 0.7],
                                                    stock_box["planks"], 90.0)])
    plant_pass = vbase.gap_check([fp_pass["parts"][0]], [fp_pass["parts"][1]])
    if gap_piles < 0.03 or gap_stock < 0.03 or passage < 0.8 or roof_back > lot_y + 1e-6 or stock_h > 1.65:
        bad.append("физика: зазор куч %.3f, штабелей %.3f, проход %.2f, кровля навеса до %.2f при участке %.1f, "
                   "штабель %.2f м (до плеча 1,6)" % (gap_piles, gap_stock, passage, roof_back, lot_y, stock_h))
    if plant_gap >= 0.03 or plant_pass >= 0.8:
        bad.append("подсадки физики не пойманы: куча у столба %.3f, проход %.2f" % (plant_gap, plant_pass))
    # кучи — в своей полосе (механика 14.9, геймдизайнер 30.11): сбоку и сзади не дальше половины участка + 1,5 м,
    # спереди (+z) + 3 м; подсадка — куча брёвен, вынесенная вбок на 0,1 м за край полосы
    lim = {"-x": bld_barn.LOT[0] / 2 + 1.5, "+x": bld_barn.LOT[0] / 2 + 1.5, "-z": lot_y + 1.5, "+z": lot_y + 3.0}

    def pile_over(parts):
        pts = [q for p_ in parts if p_["kind"].startswith(vbase.SITE_ONLY) for q in p_["poly"]]
        return max(e - lim[k] for k, e in (("-x", -min(q[0] for q in pts)), ("+x", max(q[0] for q in pts)),
                                           ("-z", -min(q[1] for q in pts)), ("+z", max(q[1] for q in pts))))
    strip_over = pile_over(foot["parts"])
    hx_l = (pb_l[1][2] - pb_l[0][2]) / 2                      # yaw 90: длина кучи — по x
    plant_strip = pile_over(vbase.footprint([pile_part("куча-подсадка", [lim["+x"] + hx_l + 0.1, 0.0,
                                                                          piles["logs"]["pos"][2]], pb_l, 90.0)])["parts"])
    if strip_over > 1e-6:
        bad.append("физика: куча за своей полосой на %.3f м" % strip_over)
    if plant_strip <= 0:
        bad.append("подсадка «куча за полосой» не поймана (%.3f)" % plant_strip)
    # готовая постройка за участком (механика §12 «Проходы», геймдизайнер 02.12 и 06.12): сбоку и сзади не дальше 0,6 м,
    # спереди — 2,1 м, по box_built_m; подсадки — амбар сдвинут назад, вперёд и вбок на 0,1 м за предел
    lot_over_m, lbad = vpiles.lot_over(foot, bld_barn.LOT)
    lot_plants = vpiles.lot_over_plants(foot, bld_barn.LOT, fparts)
    bad += ["физика: " + x for x in lbad]
    if not all(lot_plants.values()):
        bad.append("подсадки «выступ за участок» не пойманы: %s" % [k for k, v in lot_plants.items() if not v])
    foot["lot_over_m"] = lot_over_m
    vpiles.foot_rule(foot)
    # опора в участке (механика 14.9, геймдизайнер 02.12) — как bld_game.py; лаги навеса на земле — в счёт, запас — нет
    gr = wood.ground_ref
    rr = gr["r"]
    axes_ = [("клеть %d" % (k + 1), x0 + rr, x1 - rr, y0 + rr, y1 - rr)
             for k, (x0, x1, y0, y1) in enumerate(gr["boxes"])]
    stones_ = [("камень", x, y) for x, y in gr["stones"]]
    gnm = {"stones": "камень", "base": "нижний венец", "canopy": "навес: столб или лага", "floor": "пол сеней",
           "vymostka": "вымостка", "mark": "колышек разметки"}
    on_, hang_ = vpiles.ground_parts(
        [(gnm.get(seq[pn]["stage"].split("#")[0], seq[pn]["stage"]), [tuple(v) for v in pts],
          seq[pn].get("role") == "wall" and seq[pn].get("kind") == "log")
         for pn, pts in by.items()] + [("предмет двора", [tuple(v) for v in pv], False)],
        gr["boxes"])
    ground_doc, gbad = vpiles.ground_check(bld_barn.LOT, on_, axes_, stones_, hang_)
    ground_doc["plants"] = vpiles.ground_plants(bld_barn.LOT, on_, axes_, stones_)
    bad += ["опора: " + x for x in gbad]
    if not all(ground_doc["plants"].values()):
        bad.append("подсадки «опора в участке» не пойманы: %s" % [k for k, v in ground_doc["plants"].items() if not v])
    # куча стройки не входит ни в один кусок постройки (геймдизайнер 02.12): все куски готового амбара, без разбора
    # стадий; подсадки — куча на стене и подкладка кучи тёса в лаге навеса
    pmesh = {k: vpiles.pile_mesh(os.path.join(pdir, vpiles.site_glb(k, cost[k])), piles[k]["pos"], 90.0)
             for k in pboxes}
    into, ibad = vpiles.into_check(wood.V, wood.F, pmesh)
    into_plants = vpiles.into_plants(wood.V, wood.F, pmesh, {"подкладка в лаге": ("planks", (1.0, 0.0, 0.0))})
    bad += ibad
    if not all(into_plants.values()):
        bad.append("подсадки «куча в постройке» не пойманы: %s" % [k for k, v in into_plants.items() if not v])
    av = [v for pn, pts in by.items() if seq[pn]["stage"] != "mark" for v in pts]
    foot["box_any_height_m"] = {"-x": round(-min(v.x for v in av), 3), "+x": round(max(v.x for v in av), 3),
                                "-z": round(max(v.y for v in av), 3), "+z": round(-min(v.y for v in av), 3)}
    foot["rule"] += (" box_any_height_m — вынос всей постройки на любой высоте (свесы кровли, концы верхних брёвен): "
                     "для зазора между соседними постройками.")
    front_y = oy - hy
    plot_cy, plot_half_y = (front_y - 1.18 + lot_y) / 2, (lot_y - (front_y - 1.18)) / 2
    stock_doc = dict(
        rule=("Запас длинного в амбаре: штабели под навесом, места 0 … k−1 открывает шейдер стройки (pieces_open = k); "
              "pos — середина низа штабеля в осях амбара Godot, yaw_deg 90 — штабель лежит вдоль x. Место — одна ноша "
              "(balance/goods.json): брёвна «в замок» — бревно 6 м; тёс — доска 6 м × 0,22 × 0,05, слой из 6 досок, "
              "бруски через 5 слоёв, лежит на лагах навеса. long_loads — нош длинного всего. Высота — до плеча, около "
              "1,6 м. Видны у готового амбара."),
        long_loads=STOCK_LOGS + STOCK_PLANKS,
        logs=dict(glb=name + "_stock_logs.glb", slots=STOCK_LOGS, per_slot=vpiles.per_slot_text("logs"),
                  pos=[0.0, 0.0, round(-(ya0 + ya1) / 2, 3)], yaw_deg=90.0),
        planks=dict(glb=name + "_stock_planks.glb", slots=STOCK_PLANKS, per_slot=vpiles.per_slot_text("planks"),
                    layers=info_sp["layers"], per_layer=info_sp["per_layer"], on_lags=True,
                    pos=[0.0, 0.0, round(-(yb0 + yb1) / 2, 3)], yaw_deg=90.0),
        passage_m=round(passage, 2), stacks_m=[[round(ya0, 2), round(ya1, 2)], [round(yb0, 2), round(yb1, 2)]])
    doc = dict(
        model=name, glb=name + ".glb", mesh=name + "_mesh", props_glb=name + "_props.glb", seed=A.seed,
        roof=roof_doc, walls=walls_doc, params=params,
        variant=dict(n=bld_barn.CHOSEN, title=bld_barn.VARIANTS[bld_barn.CHOSEN - 1]["title"],
                     src=bld_barn.VARIANTS[bld_barn.CHOSEN - 1]["src"]),
        lot_m=list(bld_barn.LOT), piles=piles, door=door,
        rule=("Как у избы: одна сетка, у вершины номер куска во втором UV (u = n, Godot UV2.x), куски по порядку n. "
              "Кусок n открыт, когда сработано не меньше logs_share_after брёвен и boards_share_after тёса; доля "
              "брёвен — по длине брёвен кусков до первого куска тёса (logs_until — последний из них), доля тёса — по "
              "объёму дерева с первого куска тёса (тёс, охлупень, двери, пол сеней, вымостка). Колышки (UV2.y = 0) "
              "убирают, когда открыт кусок stakes_until. Предметы у входа — отдельный GLB props_glb, видны у готового."),
        drop_m=0.6, stakes_until=first_board - 1, logs_until=first_board - 1,
        footprint=foot, stock=stock_doc,
        plot=dict(half_m=[round(max(L / 2, bld_barn.SHED["W"] / 2) + 1.18, 2), round(plot_half_y, 2)],
                  center=[0.0, 0.0, round(-plot_cy, 3)],
                  shape="прямоугольник со скруглёнными углами вокруг колышков"),
        props_materials=dict(mat_props="цвет вершин (sRGB) — зерно", mat_cloth_bast="лист рогожи tex/cloth_bast_*.png",
                             mat_wood_grain="лист дерева, без стройки: всё видно, колышков нет"),
        totals=dict(pieces=len(plist), logs=sum(x["logs"] for x in plist), log_m=round(tot_lm, 2),
                    boards=sum(x["boards"] for x in plist), board_m2=round(sum(x["board_m2"] for x in plist), 2),
                    wood_m3=round(sum(pvol.values()), 3), wood_m3_board_stage=round(tot_bv, 3),
                    triangles=wood.tris(), triangles_props=props.tris() + cloth.tris() + pwood.tris()),
        stages=st_list, pieces=plist)
    with open(os.path.join(A.out, name + "_stages.json"), "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
    st = dict(name=name, glb=g.glb_info(glb), props_glb=g.glb_info(pglb), bad_edges=errs,
              under_roof=dict(trimmed_vertices=trim_n, deepest_m=round(trim_deep, 3), left=len(left)),
              footprint=dict(box_m=foot["box_m"], box_built_m=foot["box_built_m"],
                             box_any_height_m=foot["box_any_height_m"], gap_piles_m=round(gap_piles, 3),
                             gap_stock_m=round(gap_stock, 3), passage_m=round(passage, 2),
                             stock_h_m=round(stock_h, 2), pile_strip_over_m=round(strip_over, 3),
                             plants=dict(pile_at_post_m=round(plant_gap, 3), passage_m=round(plant_pass, 2),
                                         pile_strip_over_m=round(plant_strip, 3))),
              stock=dict(glb={k: v["bytes"] for k, v in stock_glbs.items()},
                         triangles={k: v["triangles"] for k, v in stock_glbs.items()}, seconds=stock_s,
                         planks=dict(info_sp), checks=stock_chk, height_m=round(stock_h, 3)),
              lot_over=dict(over_m=lot_over_m, plants=lot_plants), piles_into=dict(inside=into, plants=into_plants),
              ground=ground_doc,
              pieces=len(plist), stages=len(st_list), first_board=first_board,
              seconds=dict(geometry=round(t1 - t0, 2), ao=round(t2 - t1, 2), total=round(time.perf_counter() - t0, 2)))
    with open(os.path.join(A.out, name + ".json"), "w", encoding="utf-8") as fh:
        json.dump(st, fh, indent=1, ensure_ascii=False)
    print("BARN", name, json.dumps(dict(pieces=len(plist), stages=[(s_["key"], s_["pieces"]) for s_ in st_list],
                                        first_board=first_board, tris=wood.tris(),
                                        props_tris=props.tris() + cloth.tris() + pwood.tris(),
                                        glb=st["glb"]["bytes"], props=st["props_glb"]["bytes"],
                                        under_roof=st["under_roof"], roof_faces=len(faces),
                                        footprint=st["footprint"], stock=st["stock"],
                                        walls=len(body.boxes)), ensure_ascii=False))
    print("VERDICT", "в порядке" if not bad else "мимо: " + "; ".join(bad))
    if bad:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
