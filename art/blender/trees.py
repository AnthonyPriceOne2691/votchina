"""Деревья для игры: GLB с весами ветра и листом коры (техарт, 30.11.2026; заявка «деревья живые и ветер»).

Деревья — art/blender/vtrees.py (агент техарта, 30.11): комья на концах ветвей с просветами, кора по породам,
веса ветра mb.wind. Каждое дерево — одна сетка, узел у корня (0, 0, 0), рост настоящий.
- Цвет вершин делится на vbark.MEAN: лист коры и листвы — множитель со средним 0,80, как у построек.
- Развёртка — полосы листа коры (uv), касательные — для карты нормалей.
- Веса ветра — CUSTOM0 (vgeo.make_object(wind=…)): sway с ростом дерева внутри, flutter, phase.
Материал в GLB — mat_tree_<порода>; в Godot его подменяет .import на game/art/materials/tree_<порода>.tres:
шейдер tree_wind.gdshader и лист bark_col.png и bark_nrm.png.
Выход:
- game/art/models/tree_<вид>_<n>.glb;
- лист коры game/art/models/tex/bark_col.png и bark_nrm.png;
- числа art/out/trees/trees_game.json.
Одно зерно — те же байты. Пока лето: игра этапа 0в летняя. Осень, зима и весна пойдут тем же путём (сезон в имени
файла), когда понадобятся; зимой у хвойных снег кладёт материал (snow = 1).
Запуск:
  blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/trees.py -- --out art/out/trees --game game/art/models
"""
import argparse
import hashlib
import json
import os
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bpy                    # noqa: E402

import vbark                  # noqa: E402
import vgeo as g              # noqa: E402
import vtrees                 # noqa: E402

TREES = [  # (вид, порода, рост м, зёрна) — рост как в пробе деревьев (art/blender/trees_look.py)
    ("birch", "birch", 24.0, (11, 21, 31)),
    ("birch_young", "birch", 7.0, (16, 26)),
    ("pine", "pine", 28.0, (12, 22, 32)),
    ("spruce", "spruce", 26.0, (13, 23, 33)),
    ("rowan", "rowan", 5.5, (14, 24)),
    ("bush", "bush", 1.8, (15, 25, 35)),
]


def args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="art/out/trees")
    ap.add_argument("--game", default="game/art/models")
    ap.add_argument("--season", default="summer")
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    return ap.parse_args(argv)


def main():
    A = args()
    t0 = time.perf_counter()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    os.makedirs(A.out, exist_ok=True)
    sheet = vbark.build_sheet(os.path.join(A.game, "tex"))
    mats = {}
    rep = dict(season=A.season, sheet={k: v for k, v in sheet.items() if k not in ("col", "nrm")}, trees={})
    for name, kind, H, seeds in TREES:
        if kind not in mats:
            mats[kind] = g.make_material("mat_tree_" + kind, rough=0.9)
        for n, seed in enumerate(seeds, 1):
            mb = vtrees.build(kind, 0.0, 0.0, H, seed, season=A.season)
            wind = list(mb.wind)
            mb.C = [tuple(c / vbark.MEAN for c in col) for col in mb.C]
            tag = "tree_%s_%d" % (name, n) if A.season == "summer" else "tree_%s_%s_%d" % (name, A.season, n)
            ob = g.make_object(tag, mb, mats[kind], uv=True, wind=wind)
            path = os.path.join(A.game, tag + ".glb")
            g.export_glb(path, [ob], tex=True)
            gi = g.glb_info(path)
            with open(path, "rb") as fh:
                sha = hashlib.sha1(fh.read()).hexdigest()[:10]
            sway = [w[0] for w in wind]
            flut = [w[1] for w in wind]
            rep["trees"][tag] = dict(kind=kind, H=H, seed=seed, triangles=gi["triangles"], vertices=gi["vertices"],
                                     bytes=gi["bytes"], sha1=sha, open_edges=g.manifold_errors(mb),
                                     sway_max=round(max(sway), 3), flutter_max=round(max(flut), 3),
                                     phases=len({round(w[2], 3) for w in wind}),
                                     tangents=gi["tangents_in_every_primitive"])
            print("ДЕРЕВО", tag, json.dumps(rep["trees"][tag], ensure_ascii=False))
    rep["seconds"] = round(time.perf_counter() - t0, 2)
    rep["bytes_all"] = sum(t["bytes"] for t in rep["trees"].values())
    with open(os.path.join(A.out, "trees_game.json"), "w", encoding="utf-8") as fh:
        json.dump(rep, fh, ensure_ascii=False, indent=1)
    print("ДЕРЕВЬЯ итог", len(rep["trees"]), "файлов", rep["bytes_all"], "байт", rep["seconds"], "с")


main()
