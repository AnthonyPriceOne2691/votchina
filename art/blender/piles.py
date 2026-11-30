"""Кучи материала на площадке и бревно-ноша: GLB для игры, проверки и превью (техарт, 30.11.2026).

Модели — vpiles.py; где кучи лежат у избы — json стадий избы (поле piles, его пишет izba.py).
Каждая куча — одна сетка, номер места во втором UV: тот же шейдер стройки и тот же материал, что у избы.
Запуск из корня проекта (после главной команды избы: нужен общий лист фактуры art/out/tex и изба для превью):
  blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/piles.py -- --seed 1 --out art/out --previews art/previews
Выход: art/out/bld_pile_logs.glb, bld_pile_planks.glb, bld_log_carry.glb, piles.json; превью art/previews/piles.png:
1 — изба на стройке (открыто 38 кусков: венцы до пятого) и кучи: брёвен 3 ноши, тёса 2, камера игры; 2 — полные кучи крупно.
"""
import argparse
import json
import os
import random
import sys
import time

sys.dont_write_bytecode = True       # не писать __pycache__ в art/blender
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402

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


def main():
    t0 = time.perf_counter()
    os.makedirs(A.out, exist_ok=True)
    g.fresh_scene()
    wood = g.make_material_tex("mat_wood_grain", os.path.join(A.out, TEX[0]), os.path.join(A.out, TEX[1]))
    rng = random.Random(A.seed * 7919 + 3)
    # кучи у стройки — в своей полосе зазора (геймдизайнер 30.11: у избы куча брёвен уходила на 7 см в полосу
    # соседа): подкладки на 2 см за штабель, брёвна 20–23 см
    logs, info_l = vpiles.pile_logs(rng, A.seed, skid_over=0.02, radius=(0.10, 0.115))
    planks, info_p = vpiles.pile_planks(rng, A.seed, skid_over=0.02)
    carry, info_c = vpiles.log_carry(rng, A.seed)
    models = [("bld_pile_logs", logs, True, info_l), ("bld_pile_planks", planks, True, info_p),
              ("bld_log_carry", [carry], False, info_c)]
    report = dict(seed=A.seed, rule=("Места кучи открывает тот же шейдер, что куски избы: pieces_open = сколько нош "
                                     "лежит. Бревно-ноша — 6 м, 23 см (механика 13.6: несут двое в ногу)."), models={})
    t1 = time.perf_counter()
    for name, mbs, ground, info in models:
        ck = checks(mbs)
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
    report["seconds"] = dict(build=round(t1 - t0, 2), ao_export=round(time.perf_counter() - t1, 2))
    bad = [n for n, m in report["models"].items() if m["manifold_bad_edges"] or m["min_slot_volume_m3"] <= 0]

    if not A.no_render:
        t2 = time.perf_counter()
        with open(os.path.join(A.out, A.izba + "_stages.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
        iz = g.import_model(os.path.join(A.out, A.izba + ".glb"), (0.0, 0.0, 0.0), 0.0, wood, finished=False)
        pm = g.piece_material(wood, "mat_build", open_pieces=38.0, stakes_on=1.0)
        for o in iz:
            o.data.materials[0] = pm

        def place(name, count, pos):
            ms = g.import_model(os.path.join(A.out, name + ".glb"), (pos[0], -pos[2], pos[1]), 0.0, wood, finished=False)
            m = g.piece_material(wood, "mat_" + name + "_%d" % count, open_pieces=float(count))
            for o in ms:
                o.data.materials[0] = m
            return ms

        pl = doc["piles"]
        a = place("bld_pile_logs", 3, pl["logs"]["pos"])
        b = place("bld_pile_planks", 2, pl["planks"]["pos"])
        f1 = os.path.join(A.out, "piles_frame_game.png")
        g.render_png(f1, target=(0.0, -0.5, 1.2), half_width=8.5, az=24.0, el=55.0, res=(792, 446),
                     ground_col="#7F6448")
        for o in iz + a + b:
            o.hide_render = True
        a2 = place("bld_pile_logs", 8, (-0.75, 0.0, 0.0))
        b2 = place("bld_pile_planks", 6, (0.75, 0.0, 0.0))
        f2 = os.path.join(A.out, "piles_frame_close.png")
        g.render_png(f2, target=(0.0, 0.0, 0.5), half_width=3.6, az=30.0, el=30.0, res=(792, 446))
        report["preview"] = g.compose_png([f1, f2], 2, os.path.join(A.previews, A.preview))
        report["seconds"]["render"] = round(time.perf_counter() - t2, 2)
        report["preview_frames"] = ["изба на стройке: открыто 38 кусков, брёвен 3 ноши, тёса 2; камера игры",
                                    "полные кучи крупно: брёвна 8 нош (16 брёвен), тёс 6 слоёв"]
    report["seconds"]["total"] = round(time.perf_counter() - t0, 2)
    report["verdict"] = "мимо: " + ", ".join(bad) if bad else "в порядке"
    with open(os.path.join(A.out, "piles.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    for n, m in report["models"].items():
        print("PILE", n, "tris", m["triangles"], "glb", m["glb"]["bytes"], "bbox", m["bbox_m"], "bad", m["manifold_bad_edges"],
              "minvol", m["min_slot_volume_m3"])
    print("PILES", report["verdict"], report["seconds"])
    if bad:
        raise SystemExit(1)


main()
