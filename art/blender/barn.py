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
доли материала убывают; доска раньше последнего бревна стен.
"""
import argparse
import json
import math
import os
import random
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bpy            # noqa: E402,F401

import bld_barn       # noqa: E402
import vcloth         # noqa: E402
import vgeo as g      # noqa: E402
import vpiles         # noqa: E402
import woodtex as wt  # noqa: E402

TITLES = {"mark": "разметка: колышки по углам", "base": "основание: столбы сеней и окладной венец",
          "gable": "фронтоны", "slegi": "слеги: прогоны под тёсом", "roof": "тёс по скатам",
          "ridge": "конёк: охлупень", "door": "двери клетей", "floor": "пол сеней из плах",
          "vymostka": "вымостка у входа", "porch": "крыльцо"}
WHAT = {"log": "бревно", "board": "доска", "stake": "колышек"}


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
    gorder = (["mark", "base"] + ["course%d" % c for c in range(1, n)] +
              ["gable", "slegi", "roof", "ridge", "door", "floor", "vymostka", "porch"])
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
    mat = g.make_material_tex("mat_wood_grain", sheet["col"], sheet["nrm"])
    name = "bld_barn_s%d" % A.seed
    wood, props, info = build(A.seed)
    seq, gorder = order_pieces(wood, info)
    bad = []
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
    last_wall_log = max(i for i, pc in enumerate(seq) if pc["kind"] == "log" and pc["stage"] not in ("ridge", "porch"))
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
    # кучи материала (механика 14.4): у торцов, брёвна слева от входа, тёс справа, если стоять лицом ко входу
    half = bld_barn.LOT[0] / 2
    ext = max(abs(v.x) for v, p in zip(wood.V, wood.P) if v.z < 1.5 and seq[p]["stage"] != "mark")
    inner = max(half + 0.3, ext + 0.05)
    piles = dict(
        rule=("Как у избы: две кучи, видно столько нош, сколько лежит (привезено минус начато), места 0 … k−1; pos — "
              "середина низа кучи в осях амбара Godot, yaw_deg — поворот вокруг вертикали; куча лежит вдоль z, у торца."),
        clear_from_cells_m=[round(inner - half, 3), round(inner + max(vpiles.LOGS_WIDTH, vpiles.PLANKS_WIDTH) - half, 3)],
        logs=dict(glb="bld_pile_logs.glb", slots=8, per_slot="2 бревна по 6 м",
                  pos=[round(-(inner + vpiles.LOGS_WIDTH / 2), 3), 0.0, round(-oy, 3)], yaw_deg=0.0),
        planks=dict(glb="bld_pile_planks.glb", slots=6, per_slot="слой из 3 досок тёса",
                    pos=[round(inner + vpiles.PLANKS_WIDTH / 2, 3), 0.0, round(-oy, 3)], yaw_deg=0.0))
    door = dict(center=[0.0, 0.0, round(hy - oy, 3)], offset_m=0.0, width_m=info["seni_clear_m"],
                rule="вход — проём сеней посередине передней стены, на земле; оси Godot, перед — +z")
    doc = dict(
        model=name, glb=name + ".glb", mesh=name + "_mesh", props_glb=name + "_props.glb", seed=A.seed,
        variant=dict(n=bld_barn.CHOSEN, title=bld_barn.VARIANTS[bld_barn.CHOSEN - 1]["title"],
                     src=bld_barn.VARIANTS[bld_barn.CHOSEN - 1]["src"]),
        lot_m=list(bld_barn.LOT), piles=piles, door=door,
        rule=("Как у избы: одна сетка, у вершины номер куска во втором UV (u = n, Godot UV2.x), куски по порядку n. "
              "Кусок n открыт, когда сработано не меньше logs_share_after брёвен и boards_share_after тёса; доля "
              "брёвен — по длине брёвен кусков до первого куска тёса (logs_until — последний из них), доля тёса — по "
              "объёму дерева с первого куска тёса (тёс, охлупень, двери, пол сеней, вымостка). Колышки (UV2.y = 0) "
              "убирают, когда открыт кусок stakes_until. Предметы у входа — отдельный GLB props_glb, видны у готового."),
        drop_m=0.6, stakes_until=first_board - 1, logs_until=first_board - 1,
        plot=dict(half_m=[round(L / 2 + 1.18, 2), round(hy + 1.18, 2)], center=[0.0, 0.0, round(-oy, 3)],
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
              pieces=len(plist), stages=len(st_list), first_board=first_board,
              seconds=dict(geometry=round(t1 - t0, 2), ao=round(t2 - t1, 2), total=round(time.perf_counter() - t0, 2)))
    with open(os.path.join(A.out, name + ".json"), "w", encoding="utf-8") as fh:
        json.dump(st, fh, indent=1, ensure_ascii=False)
    print("BARN", name, json.dumps(dict(pieces=len(plist), stages=[(s_["key"], s_["pieces"]) for s_ in st_list],
                                        first_board=first_board, tris=wood.tris(),
                                        props_tris=props.tris() + cloth.tris() + pwood.tris(),
                                        glb=st["glb"]["bytes"], props=st["props_glb"]["bytes"]), ensure_ascii=False))
    print("VERDICT", "в порядке" if not bad else "мимо: " + "; ".join(bad))
    if bad:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
