"""Деревья для игры: GLB с весами ветра и листом коры (техарт, 30.11.2026; заявка «деревья живые и ветер»;
с 02.12 — листовые карточки и дуб).

Деревья — art/blender/vtrees.py (агент техарта, 30.11): у берёзы, рябины, куста и дуба листва — карточки «ветка с
листьями» с вырезом по альфе (с 02.12), у сосны и ели — лапы; кора по породам, веса ветра mb.wind. Каждое дерево —
одна сетка, узел у корня (0, 0, 0), рост настоящий.
- Цвет вершин делится на vbark.MEAN: лист коры и листвы — множитель со средним 0,80, как у построек.
- Развёртка — полосы листа коры и плитки блока карточек (uv), касательные — для карты нормалей; нормали карточек —
  свои (vtrees.set_normals: от середины пучка и от кроны).
- Веса ветра — CUSTOM0 (vgeo.make_object(wind=…)): sway с ростом дерева внутри, flutter, phase, card (1 у карточек:
  шейдер режет по альфе только их).
Материал в GLB — mat_tree_<порода>; в Godot его подменяет .import на game/art/materials/tree_<порода>.tres:
шейдер tree_wind.gdshader (у сосны и ели — tree_wind_solid.gdshader, без выреза) и лист bark_col.png (с альфой)
и bark_nrm.png. Поправку покрытия вдали k (vbark.tune_k) скрипт сам пишет в tree_<порода>.tres
(shader_parameter/alpha_mip_k).
Проверки (ошибка — код 1, числа всё равно пишутся):
- лист: vbark.check_sheet и подсадки vbark.self_test (дыра в коре, пустая плитка, k с обратным знаком);
- опора каждого дерева: vtrees.support_problems (карточка не дальше 0,15 м от ветви, ком касается ветви, комель в
  земле) и подсадки vtrees.self_test (карточка в 1 м, ком в воздухе, дерево поднято на 0,5 м);
- повтор: первый дуб собирается дважды — те же байты.
Выход:
- game/art/models/tree_<вид>_<n>.glb;
- лист коры game/art/models/tex/bark_col.png и bark_nrm.png;
- числа art/out/trees/trees_game.json: треугольники, карточки, перекрытие и доля закрытого вблизи и вдали (по
  первому дереву вида), числа кроны для геймдизайнера (голый ствол до, радиус у земли, у свеса, наибольший, до стены).
Одно зерно — те же байты. Пока лето: игра этапа 0в летняя. Осень, зима и весна пойдут тем же путём (сезон в имени
файла), когда понадобятся; зимой у хвойных снег кладёт материал (snow = 1).
Запуск:
  blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/trees.py -- --out art/out/trees --game game/art/models
"""
import argparse
import hashlib
import json
import os
import re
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
    ("oak", "oak", 22.0, (17, 27)),
]


def args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="art/out/trees")
    ap.add_argument("--game", default="game/art/models")
    ap.add_argument("--season", default="summer")
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    return ap.parse_args(argv)


def export(tag, mb, mat, path):
    wind = list(mb.wind)
    mb.C = [tuple(c / vbark.MEAN for c in col) for col in mb.C]
    ob = g.make_object(tag, mb, mat, uv=True, wind=wind)
    vtrees.set_normals(ob, mb)
    g.export_glb(path, [ob], tex=True)
    bpy.context.scene.collection.objects.unlink(ob)     # из сцены — и имена свободны: повтор пишет те же байты
    ob.name = ob.data.name = "_done_" + tag
    with open(path, "rb") as fh:
        return hashlib.sha1(fh.read()).hexdigest()[:10]


def set_k(mat_dir, k):
    """Поправка покрытия вдали k — в материалы пород (строка shader_parameter/alpha_mip_k)."""
    out = {}
    for f in sorted(os.listdir(mat_dir)):
        if not (f.startswith("tree_") and f.endswith(".tres")):
            continue
        kind = f[5:-5]
        path = os.path.join(mat_dir, f)
        with open(path, encoding="utf-8") as fh:
            txt = fh.read()
        line = "shader_parameter/alpha_mip_k = %.3f" % k.get(kind, 0.0)
        new = re.sub(r"(?m)^shader_parameter/alpha_mip_k = .*$", line, txt)
        if new == txt and line not in txt:
            new = txt.rstrip("\n") + "\n" + line + "\n"
        if new != txt:
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(new)
        out[kind] = k.get(kind, 0.0)
    return out


def main():
    A = args()
    t0 = time.perf_counter()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    os.makedirs(A.out, exist_ok=True)
    sheet = vbark.build_sheet(os.path.join(A.game, "tex"))
    fails = []
    if sheet["check"] != "в порядке":
        fails.append("лист: %s" % sheet["check"])
    if sheet["self_test"] != "ловит":
        fails.append("проверка листа ослепла: %s" % sheet["self_test"])
    blind = vtrees.self_test()
    if blind:
        fails.append("проверка опоры ослепла: %s" % blind)
    mats = {}
    rep = dict(season=A.season, sheet={k: v for k, v in sheet.items() if k not in ("col", "nrm")}, trees={},
               support_self_test="ловит" if not blind else blind,
               materials_k=set_k(os.path.normpath(os.path.join(A.game, "..", "materials")), sheet["k"]))
    for name, kind, H, seeds in TREES:
        if kind not in mats:
            mats[kind] = g.make_material("mat_tree_" + kind, rough=0.9)
        for n, seed in enumerate(seeds, 1):
            mb = vtrees.build(kind, 0.0, 0.0, H, seed, season=A.season)
            wind = list(mb.wind)
            support = vtrees.support_problems(mb)
            crown = vtrees.crown_numbers(mb)
            stats = vtrees.crown_stats(mb) if n == 1 else None
            tag = "tree_%s_%d" % (name, n) if A.season == "summer" else "tree_%s_%s_%d" % (name, A.season, n)
            path = os.path.join(A.game, tag + ".glb")
            open_edges = g.manifold_errors(mb)
            sha = export(tag, mb, mats[kind], path)
            gi = g.glb_info(path)
            sway = [w[0] for w in wind]
            flut = [w[1] for w in wind]
            rep["trees"][tag] = dict(kind=kind, H=H, seed=seed, triangles=gi["triangles"], vertices=gi["vertices"],
                                     bytes=gi["bytes"], sha1=sha, open_edges=open_edges,
                                     sway_max=round(max(sway), 3), flutter_max=round(max(flut), 3),
                                     phases=len({round(w[2], 3) for w in wind}), cards=len(mb.cards),
                                     tangents=gi["tangents_in_every_primitive"],
                                     support="в порядке" if not support else support, crown=crown)
            if stats:
                rep["trees"][tag]["crown_side"] = stats
            if support:
                fails.append("%s: %s" % (tag, support))
            print("ДЕРЕВО", tag, json.dumps(rep["trees"][tag], ensure_ascii=False))
    # повтор: то же зерно — те же байты (первый дуб)
    name, kind, H, seeds = TREES[-1]
    again = os.path.join(A.out, "_repeat.glb")
    sha2 = export("tree_%s_1" % name, vtrees.build(kind, 0.0, 0.0, H, seeds[0], season=A.season), mats[kind], again)
    os.remove(again)
    rep["repeat"] = dict(tree="tree_%s_1" % name, same_bytes=sha2 == rep["trees"]["tree_%s_1" % name]["sha1"])
    if not rep["repeat"]["same_bytes"]:
        fails.append("повтор: то же зерно — другие байты")
    rep["seconds"] = round(time.perf_counter() - t0, 2)
    rep["bytes_all"] = sum(t["bytes"] for t in rep["trees"].values())
    rep["verdict"] = "в порядке" if not fails else fails
    with open(os.path.join(A.out, "trees_game.json"), "w", encoding="utf-8") as fh:
        json.dump(rep, fh, ensure_ascii=False, indent=1)
    print("ДЕРЕВЬЯ итог", len(rep["trees"]), "файлов", rep["bytes_all"], "байт", rep["seconds"], "с",
          "повтор", rep["repeat"]["same_bytes"], "вердикт", rep["verdict"])
    if fails:
        raise SystemExit("деревья не в порядке: %s" % fails)


main()
