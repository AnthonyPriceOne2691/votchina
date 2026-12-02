"""Кучи материала на площадке и бревно-ноша: GLB для игры, проверки и превью (техарт, 30.11.2026; честные — 02.12.2026).

Модели — vpiles.py; где кучи лежат у постройки — json стадий (поле piles; пишут izba.py, barn.py, bld_game.py).
Куча стройки честная (геймдизайнер 30.11): одно место — одна ноша, мест — сколько материала в цене постройки
(balance/buildings.json). GLB — на каждое число мест, что есть в цене построек с моделью стройки (vpiles.SITE_IDS):
bld_pile_logs_<мест>.glb и bld_pile_planks_<мест>.glb. Каждая куча — одна сетка, номер места во втором UV: тот же
шейдер стройки и тот же материал, что у избы.
Проверки (выход 1 — «мимо»), у каждой подсадка, которую она обязана поймать (vpiles.pile_check, pile_plants):
- каждый кусок лежит: бревно — на подкладках или на двух брёвнах ниже по обе стороны оси, доска — на подкладках или
  брусках по обе стороны середины, брусок — на досках; опоры — из мест не позже его, то есть при любом k;
  подсадки — верхний и нижний кусок подняты на 5 см;
- ничто не входит в другое глубже 5 мм; подсадка — верхний кусок опущен на 3 см;
- подкладки на земле; рёбра у двух граней, места с объёмом;
- ноша — как в balance/goods.json (vpiles.load_check, load_plants): бревно и доска длиной goods.length, доска не шире
  бревна, на месте goods.carry нош; подсадки — доска и бревно 4 м, доска 0,30 м, три доски и два бревна на место.
Запуск из корня проекта (после главной команды избы: нужен общий лист фактуры art/out/tex; для превью — изба и её json):
  blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/piles.py -- --seed 1 --out art/out --previews art/previews
Выход: art/out/bld_pile_*.glb, bld_log_carry.glb, piles.json; превью art/previews/piles.png:
1 — изба на стройке (открыто 38 кусков: венцы до пятого) и её кучи: брёвен 3 ноши из 8, тёса 1 из 2, камера игры;
2 — все кучи полные крупно: брёвна на 4, 6, 8, 12 мест и тёс на 2 и 6.
"""
import argparse
import json
import os
import random
import sys
import time

sys.dont_write_bytecode = True       # не писать __pycache__ в art/blender
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402,F401

import vgeo as g  # noqa: E402
import vpiles  # noqa: E402
import woodtex as wt  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--seed", type=int, default=1)
ap.add_argument("--out", default="art/out")
ap.add_argument("--previews", default="art/previews")
ap.add_argument("--preview", default="piles.png")
ap.add_argument("--izba", default="bld_izba_s1", help="изба для превью (GLB и json стадий в --out)")
ap.add_argument("--no-render", action="store_true")
A = ap.parse_args(g.script_args())

TEX = ["tex/wood_g050_col.png", "tex/wood_g050_nrm.png"]


def finish(mbs, ground=True, zref=1.5):
    """Затенение по местам: место s — по куче из мест 0 … s (места выше его не затеняют); цвет вершин — под лист
    фактуры (лист в среднем темнит до wt.MEAN, как у избы). Возвращает одну сетку."""
    for s in range(len(mbs)):
        ao = g.bake_ao(mbs[:s + 1], samples=24, max_dist=0.8, ground=ground)[s]
        g.apply_ao(mbs[s], ao, floor=0.42, grad=0.10, zref=zref)
        mbs[s].C = [tuple(x / wt.MEAN for x in c) for c in mbs[s].C]
    return g.merge_mb(mbs)


def checks(mbs):
    return dict(manifold_bad_edges=sum(g.manifold_errors(m) for m in mbs),
                min_slot_volume_m3=round(min(g.signed_volume(m) for m in mbs), 5),
                triangles_by_slot=[m.tris() for m in mbs])


def carry_rng(seed):
    """Поток случайностей бревна-ноши — как до 02.12, когда перед ним из того же потока строились кучи 8 × 2 бревна и
    6 слоёв тёса: модель bld_log_carry.glb (её берут аниматор и окно) не меняется."""
    rng = random.Random(seed * 7919 + 3)
    vpiles.pile_logs(rng, seed, skid_over=0.02, radius=(0.10, 0.115))
    vpiles.pile_planks(rng, seed, skid_over=0.02)
    return rng


def main():
    t0 = time.perf_counter()
    os.makedirs(A.out, exist_ok=True)
    g.fresh_scene()
    wood = g.make_material_tex("mat_wood_grain", os.path.join(A.out, TEX[0]), os.path.join(A.out, TEX[1]))
    costs = {bid: vpiles.site_cost(bid) for bid in vpiles.SITE_IDS}
    counts = dict(logs=sorted({c[0] for c in costs.values() if c[0]}),
                  planks=sorted({c[1] for c in costs.values() if c[1]}))
    models = []
    # кучи построек под навесом (амбар) — на двух подкладках ±1,6 м, мимо линий лаг (геймдизайнер 02.12)
    two = {(k, x) for bid in vpiles.UNDER_CANOPY for k, x in zip(("logs", "planks"), vpiles.site_cost(bid)) if x}
    for kind in ("logs", "planks"):
        for n in counts[kind]:
            # своё зерно у каждой кучи: куча на n мест не зависит от того, какие ещё числа есть в цене
            rng = random.Random(A.seed * 7919 + (1000 if kind == "logs" else 2000) + n)
            make = vpiles.site_logs if kind == "logs" else vpiles.site_planks
            mbs, info, parts = make(rng, A.seed, n, skid_ys=vpiles.SKIDS_TWO if (kind, n) in two else None)
            models.append((vpiles.site_glb(kind, n)[:-4], mbs, True, info, parts))
    carry, info_c = vpiles.log_carry(carry_rng(A.seed), A.seed)
    models.append(("bld_log_carry", [carry], False, info_c, None))
    report = dict(seed=A.seed, rule=("Куча стройки честная: место — одна ноша (per_slot), мест — по цене постройки "
                                     "(balance/buildings.json), GLB на каждое число мест. Места открывает тот же шейдер, "
                                     "что куски избы: pieces_open = сколько нош лежит. Бревно-ноша — 6 м, 23 см "
                                     "(механика 13.6: несут двое в ногу)."),
                  per_slot=dict(logs=vpiles.per_slot_text("logs"), planks=vpiles.per_slot_text("planks")),
                  buildings={bid: dict(logs=c[0], planks=c[1],
                                       glb=[vpiles.site_glb(k, x) for k, x in (("logs", c[0]), ("planks", c[1])) if x])
                             for bid, c in costs.items()},
                  models={})
    t1 = time.perf_counter()
    bad = []
    for name, mbs, ground, info, parts in models:
        ck = checks(mbs)
        if parts is not None:
            phys, pbad = vpiles.pile_check(mbs, parts)
            plants = vpiles.pile_plants(mbs, parts)
            loads, lbad = vpiles.load_check(mbs, parts)
            plants.update(vpiles.load_plants(mbs, parts))
            ck.update(physics=phys, physics_bad=pbad, loads=loads, loads_bad=lbad, plants=plants)
            if pbad or lbad:
                bad.append("%s: %s" % (name, "; ".join(pbad + lbad)))
            if not all(plants.values()):
                bad.append("%s: подсадки не пойманы: %s" % (name, [k for k, v in plants.items() if not v]))
        if ck["manifold_bad_edges"] or ck["min_slot_volume_m3"] <= 0:
            bad.append("%s: рёбра не у двух граней или место без объёма" % name)
        mb = finish(mbs, ground=ground)
        root = g.make_root(name)
        ob = g.make_object(name + "_mesh", mb, wood, root, uv=True, piece_uv=True)
        glb = os.path.join(A.out, name + ".glb")
        g.export_glb(glb, [root, ob], tex=True)
        g.glb_textures(glb, TEX)
        hp, hc = g.geom_hashes([mb])
        xs, ys, zs = ([v[i] for v in mb.V] for i in range(3))
        report["models"][name] = dict(info, triangles=mb.tris(), vertices=len(mb.V), **ck,
                                      bbox_m=[round(max(xs) - min(xs), 3), round(max(ys) - min(ys), 3),
                                              round(max(zs) - min(zs), 3)],
                                      glb=g.glb_info(glb), hash_positions_faces=hp, hash_vertex_colors=hc)
        for o in (ob, root):              # в превью не нужны: там кучи из готовых GLB, как в игре
            o.hide_render = True
    report["seconds"] = dict(build=round(t1 - t0, 2), checks_ao_export=round(time.perf_counter() - t1, 2))

    if not A.no_render:
        t2 = time.perf_counter()
        with open(os.path.join(A.out, A.izba + "_stages.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
        iz = g.import_model(os.path.join(A.out, A.izba + ".glb"), (0.0, 0.0, 0.0), 0.0, wood, finished=False)
        pm = g.piece_material(wood, "mat_build", open_pieces=38.0, stakes_on=1.0)
        for o in iz:
            o.data.materials[0] = pm

        def place(glb, count, pos, yaw=0.0):
            ms = g.import_model(os.path.join(A.out, glb), (pos[0], -pos[2], pos[1]), yaw, wood, finished=False)
            m = g.piece_material(wood, "mat_%s_%d" % (glb[:-4], count), open_pieces=float(count))
            for o in ms:
                o.data.materials[0] = m
            return ms

        pl = doc["piles"]
        shown = dict(logs=3, planks=1)
        a = [o for k, v in shown.items() if k in pl for o in place(pl[k]["glb"], v, pl[k]["pos"], pl[k]["yaw_deg"])]
        f1 = os.path.join(A.out, "piles_frame_game.png")
        g.render_png(f1, target=(0.0, -0.5, 1.2), half_width=8.5, az=24.0, el=55.0, res=(792, 446),
                     ground_col="#7F6448")
        for o in iz + a:
            o.hide_render = True
        row = [vpiles.site_glb("logs", n) for n in counts["logs"]] + [vpiles.site_glb("planks", n) for n in counts["planks"]]
        boxes = [report["models"][r[:-4]]["bbox_m"][0] for r in row]
        x, xs_ = 0.0, []
        for w in boxes:
            xs_.append(x + w / 2)
            x += w + 0.35
        for r, cx in zip(row, xs_):
            place(r, report["models"][r[:-4]]["slots"], (cx - x / 2, 0.0, 0.0))
        f2 = os.path.join(A.out, "piles_frame_close.png")
        g.render_png(f2, target=(0.0, 0.0, 0.45), half_width=x / 2 + 0.6, az=28.0, el=32.0, res=(792, 446))
        report["preview"] = g.compose_png([f1, f2], 2, os.path.join(A.previews, A.preview))
        report["seconds"]["render"] = round(time.perf_counter() - t2, 2)
        report["preview_frames"] = ["изба на стройке: открыто 38 кусков, брёвен 3 ноши из %d, тёса 1 из %d; камера игры"
                                    % (pl["logs"]["slots"], pl["planks"]["slots"]),
                                    "все кучи полные, слева направо: " + ", ".join(r[9:-4] for r in row)]
    report["seconds"]["total"] = round(time.perf_counter() - t0, 2)
    report["verdict"] = "мимо: " + " | ".join(bad) if bad else "в порядке"
    with open(os.path.join(A.out, "piles.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    for n, m in report["models"].items():
        print("PILE", n, "tris", m["triangles"], "glb", m["glb"]["bytes"], "bbox", m["bbox_m"],
              "phys", m.get("physics"), "plants", m.get("plants"))
    for n, m in report["models"].items():
        if "loads" in m:
            print("LOADS", n, m["loads"])
    print("PILES", report["verdict"], report["seconds"])
    if bad:
        raise SystemExit(1)


main()
