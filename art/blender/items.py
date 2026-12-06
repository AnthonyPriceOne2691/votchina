"""Предметы на клетках для игры: GLB, json, .import и материал, лист фактуры камня, самопроверки с подсадками, превью
(техарт, 06.12.2026; визуальный стиль §13 «Предметы на клетках»; задание ведущего 06.12).

Сейчас — камень для ломки (Item.StoneDeposit, модели — vitems.rock). Дальше тем же путём: глина, болотная руда,
ягодник, грибы, старое пепелище.
Выход:
- game/art/models/item_stone_<n>.glb — четыре варианта (зерно и верх пластов — vitems.ROCKS); .import — материал
  res://art/materials/item_stone.tres, уровни детализации и сетка тени от Godot (камень не двигается);
- game/art/models/item_stone.json — варианты, контур у земли (оси Godot), правило для окна;
- game/art/models/tex/stone_col.jpg и stone_nrm.jpg (+ .import), game/art/materials/item_stone.tres;
- art/out/items/items.json — числа, самопроверки, подсадки, повтор побайтно, время;
- art/previews/item_stone.png: 1 — четыре варианта с фигуркой 1,7 м, камера игры с 28 м; 2 — скалы 3×3 и изба через
  клетку (на клетку скалы не заходит ничто от постройки, геймдизайнер 06.12), сетка клеток на земле; 3 — крупно с 14 м.
Проверки (выход 1 — «мимо»): vitems.rock_check по каждому варианту; подсадки vitems.rock_plants обязаны дать «мимо»
своей проверки; повтор — первый вариант собирается дважды, байты GLB те же.
Запуск из корня проекта (для превью — фигурка аниматора art/anim/out/chr_man.glb):
  blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/items.py
"""
import argparse
import json
import math
import os
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)

import bpy                    # noqa: E402

import far_lod                # noqa: E402
import vgeo as g              # noqa: E402
import vitems as vi           # noqa: E402

GAME = os.path.join(ROOT, "game", "art", "models")
MATS = os.path.join(ROOT, "game", "art", "materials")
TEX = ("tex/stone_col.jpg", "tex/stone_nrm.jpg")
MAT_RES = "res://art/materials/item_stone.tres"
TEMPLATE = "bld_woodcutters_s1_props"       # образец .import (far_lod.write_import)
STONE_TRES = """[gd_resource type="StandardMaterial3D" load_steps=3 format=3]

[ext_resource type="Texture2D" path="res://art/models/tex/stone_col.jpg" id="1_col"]
[ext_resource type="Texture2D" path="res://art/models/tex/stone_nrm.jpg" id="2_nrm"]

[resource]
resource_name = "item_stone"
vertex_color_use_as_albedo = true
vertex_color_is_srgb = true
albedo_texture = ExtResource("1_col")
normal_enabled = true
normal_texture = ExtResource("2_nrm")
roughness = 0.9
metallic_specular = 0.27
texture_filter = 5
"""

ap = argparse.ArgumentParser()
ap.add_argument("--out", default=os.path.join(ROOT, "art", "out", "items"))
ap.add_argument("--previews", default=os.path.join(ROOT, "art", "previews"))
ap.add_argument("--preview", default="item_stone.png")
ap.add_argument("--no-render", action="store_true")
A = ap.parse_args(g.script_args())


def write_if_new(path, text):
    """Пишет текст, если он другой. Возвращает «новый», «поправлен» или None."""
    old = open(path, encoding="utf-8").read() if os.path.exists(path) else None
    if old == text:
        return None
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return "новый" if old is None else "поправлен"


def tex_import(name, normal):
    """.import листа по образцу листа дерева (wood_g050_*.png.import): сжатие в видеокарте, мипмапы; у нормалей —
    normal_map = 1 (сразу, без «нашёл нормали — переимпорт»), у цвета — 2 (выключено). uid и пути пишет Godot."""
    with open(os.path.join(GAME, "tex", "wood_g050_col.png.import"), encoding="utf-8") as fh:
        src = fh.read()
    params = src[src.index("[params]"):]
    a = params.index("compress/normal_map=")
    params = params[:a] + "compress/normal_map=%d" % (1 if normal else 2) + params[params.index("\n", a):]
    text = ('[remap]\n\nimporter="texture"\ntype="CompressedTexture2D"\n\n[deps]\n\nsource_file="res://art/models/%s"\n\n'
            % name) + params
    path = os.path.join(GAME, name + ".import")
    if os.path.exists(path):          # Godot уже дописал uid и пути — свой [params] сверяем, остальное его
        cur = open(path, encoding="utf-8").read()
        if cur[cur.index("[params]"):] == params:
            return None
        cur = cur[:cur.index("[params]")] + params
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(cur)
        return "поправлен"
    return write_if_new(path, text)


def clear_objects(objs):
    for o in objs:
        me = o.data if o.type == "MESH" else None
        bpy.data.objects.remove(o, do_unlink=True)
        if me is not None and me.users == 0:
            bpy.data.meshes.remove(me)
    bpy.context.view_layer.update()         # иначе в слое вида остаются пустые ссылки (export_glb на них падает)


def build_variant(seed, top, mat, path, name):
    """Скала зерна seed: модель, проверки, подсадки, цвет, GLB по пути path (объекты — name и name_mesh: повтор
    в другой файл даёт те же байты). Возвращает (модель, числа, ошибки, подсадки, сетка, объекты)."""
    t0 = time.perf_counter()
    model = vi.rock(seed, top)
    nums, bad = vi.rock_check(model)
    plants = vi.rock_plants(model)
    t1 = time.perf_counter()
    vi.paint(model)
    mb = vi.merged(model)
    root = g.make_root(name)
    ob = g.make_object(name + "_mesh", mb, mat, root, uv=True)
    ob.data.set_sharp_from_angle(angle=math.radians(vi.SHARP_DEG))
    ob.data.update()
    g.export_glb(path, [root, ob], tex=True)
    g.glb_textures(path, list(TEX))
    nums.update(seconds=dict(build_checks=round(t1 - t0, 2), paint_export=round(time.perf_counter() - t1, 2)))
    return model, nums, bad, plants, mb, [ob, root]


def main():
    t0 = time.perf_counter()
    if not A.no_render:                 # превью ставит фигурку аниматора: её нет в git — сказать сразу, до записи моделей
        import vbuild
        if not os.path.exists(vbuild.FIGURE_GLB):
            raise SystemExit("нет фигурки аниматора %s — собрать командой аниматора (art/anim) или запустить с --no-render"
                             % os.path.relpath(vbuild.FIGURE_GLB, ROOT))
    os.makedirs(A.out, exist_ok=True)
    g.fresh_scene()
    col, nrm = (os.path.join(GAME, t) for t in TEX)
    sheet = vi.stone_sheet(col, nrm)
    files = {"game/art/models/" + t + ".import": tex_import(t, "nrm" in t) for t in TEX}
    files["game/art/materials/item_stone.tres"] = write_if_new(os.path.join(MATS, "item_stone.tres"), STONE_TRES)
    mat = g.make_material_tex("mat_stone", col, nrm, rough=0.9)
    report = dict(item="StoneDeposit", rule=vi.__doc__.split("Самопроверки")[0].strip(), sheet=sheet, variants={},
                  files=files)
    bad_all, variants = [], []
    for n, (seed, top) in enumerate(vi.ROCKS, 1):
        name = "item_stone_%d" % n
        path = os.path.join(GAME, name + ".glb")
        model, nums, bad, plants, mb, objs = build_variant(seed, top, mat, path, name)
        imp = far_lod.write_import(path, TEMPLATE, [("mat_stone", MAT_RES)], lods=True, tangents=True)
        hp, hc = g.geom_hashes([mb])
        nums.update(glb=g.glb_info(path), triangles=mb.tris(), vertices=len(mb.V), plants=plants,
                    hash_positions_faces=hp, hash_vertex_colors=hc, import_file=imp)
        report["variants"][name] = nums
        if bad:
            bad_all += ["%s: %s" % (name, t) for _, t in bad]
        if not all(plants.values()):
            bad_all.append("%s: подсадки не пойманы: %s" % (name, [k for k, v in plants.items() if not v]))
        variants.append(dict(glb=name + ".glb", seed=seed, top_m=nums["top_m"], span_m=nums["span_m"],
                             skirt_m=nums["skirt_m"], boulders=nums["boulders"], triangles=nums["triangles"],
                             footprint=dict(parts=[dict(kind="скала", walk=False, poly=vi.outline_godot(model))])))
        if n == 1:                         # повтор: тот же вариант ещё раз — те же байты GLB
            first = open(path, "rb").read()
            clear_objects(objs)
            tmp = os.path.join(A.out, "repeat_" + name + ".glb")
            _m, _n, _b, _p, _mb, objs = build_variant(seed, top, mat, tmp, name)
            same = open(tmp, "rb").read() == first
            report["repeat"] = dict(variant=name, same_bytes=same)
            os.remove(tmp)
            if not same:
                bad_all.append("%s: повтор дал другие байты GLB" % name)
        clear_objects(objs)
    doc = dict(item="StoneDeposit", title="камень для ломки", cell_m=vi.CELL, edge_gap_m=vi.EDGE_GAP,
               rule=("Скала во всю клетку (визуальный стиль §13; механика 3.11, 13.5, 14.9): клетка закрыта, на неё не "
                     "заходит ничто от постройки; модель — в середине клетки, низ — земля в середине клетки, поворот "
                     "только на 0, 90, 180 или 270° вокруг вертикали (контур остаётся в клетке); вариант — по клетке "
                     "(любой из списка). Контур у земли — в осях Godot (x, z), м; низ уходит в землю на %s м, верх "
                     "%s–%s м; ни одна вершина не ближе %s м к краю клетки. Камень не кончается: скала от ломки не "
                     "меняется." % tuple(("%g" % v).replace(".", ",") for v in (vi.SKIRT, *vi.TOP_RANGE, vi.EDGE_GAP))),
               variants=variants)
    report["files"]["game/art/models/item_stone.json"] = write_if_new(
        os.path.join(GAME, "item_stone.json"), json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
    report["seconds"] = dict(models=round(time.perf_counter() - t0, 2))
    if not A.no_render:
        t2 = time.perf_counter()
        report["preview"] = previews(mat)
        report["seconds"]["render"] = round(time.perf_counter() - t2, 2)
    report["seconds"]["total"] = round(time.perf_counter() - t0, 2)
    report["verdict"] = "мимо: " + " | ".join(bad_all) if bad_all else "в порядке"
    with open(os.path.join(A.out, "items.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    for k, v in report["variants"].items():
        print("ITEM", k, "top", v["top_m"], "span", v["span_m"], "reach", v["reach_m"], "skirt", v["skirt_m"],
              "blocks", v["blocks"], "boulders", v["boulders"], "tris", v["triangles"], "glb", v["glb"]["bytes"],
              "support", v["support_min"], v["boulder_support_min"], "plants", sum(v["plants"].values()),
              "/", len(v["plants"]))
    print("ITEMS", report["verdict"], report.get("repeat"), report["seconds"], report["files"])
    if bad_all:
        raise SystemExit(1)


def previews(mat):
    """Три кадра камерой игры, свет «день» (vlook), как у построек (vbuild.preview_pair)."""
    import vbuild
    import vlook
    tmp = os.path.join(A.out, "prev")
    os.makedirs(tmp, exist_ok=True)
    f1, f2, f3 = (os.path.join(tmp, "f%d.png" % i) for i in (1, 2, 3))
    g.render_png(f1, res=(64, 36), engine="eevee", samples=1, game=dict(target=(0.0, 0.0, 1.0), dist=28.0, yaw=-20.0))
    vlook.apply("day")
    objs = []
    for i, x in enumerate((-4.5, -1.5, 1.5, 4.5)):
        objs += g.import_model(os.path.join(GAME, "item_stone_%d.glb" % (i + 1)), (x, 0.0, 0.0), 0.0, mat)
    objs += vbuild.figure((-3.0, -2.3, 0.0), 15.0) + vbuild.figure((6.4, -1.9, 0.0), -30.0)
    g.render_png(f1, res=(800, 450), samples=32, small=True, game=dict(target=(0.0, 0.0, 1.0), dist=28.0, yaw=-20.0))
    g.render_png(f3, res=(800, 450), samples=32, small=True, game=dict(target=(4.8, -0.6, 0.9), dist=14.0, yaw=-20.0))
    for o in objs:
        o.hide_render = True
    # скалы 3×3 (варианты и повороты по клетке), свободный столбец, изба 2×2 через клетку; сетка клеток
    objs = []
    for ix, x in enumerate((-6.0, -3.0, 0.0)):
        for iy, y in enumerate((-3.0, 0.0, 3.0)):
            k = (ix * 3 + iy * 2) % 4 + 1
            objs += g.import_model(os.path.join(GAME, "item_stone_%d.glb" % k), (x, y, 0.0), 90.0 * ((ix + 2 * iy) % 4), mat)
    wood = g.make_material_tex("mat_wood_grain", os.path.join(GAME, "tex", "wood_g050_col.png"),
                               os.path.join(GAME, "tex", "wood_g050_nrm.png"))
    objs += g.import_model(os.path.join(GAME, "bld_izba_s1.glb"), (7.5, -1.5, 0.0), 0.0, wood, finished=True)
    objs += vbuild.figure((3.0, -3.2, 0.0), 20.0)
    lines = g.MB()
    for x in [-7.5 + 3.0 * i for i in range(7)]:
        _strip(lines, (x - 0.015, -4.5), (x + 0.015, 4.5))
    for y in [-4.5 + 3.0 * i for i in range(4)]:
        _strip(lines, (-7.5, y - 0.015), (10.5, y + 0.015))
    objs.append(g.make_object("cell_lines", lines, g.make_material("mat_lines", 0.9)))
    g.render_png(f2, res=(800, 450), samples=32, small=True, game=dict(target=(1.5, -0.8, 1.0), dist=28.0, yaw=-20.0))
    out = os.path.join(A.previews, A.preview)
    # полный цвет: одна палитра на 256 цветов для травы, камня, дерева избы и фигурки красила мох в тени на обрыве
    # ржавым — (83, 76, 57) в кадре становился (90, 68, 49) на листе (06.12)
    g.compose_png([f1, f2, f3], 3, out, full=True)
    return dict(path=os.path.relpath(out, ROOT), bytes=os.path.getsize(out),
                frames=["четыре варианта (верх пластов 0,75 / 1,0 / 1,2 / 1,4 м) и фигурка 1,7 м; камера игры с 28 м",
                        "скалы 3×3 (варианты и повороты по клетке), свободный столбец, изба 2×2 через клетку; линии — "
                        "края клеток 3 м; 28 м", "крупно с 14 м: четвёртый вариант и фигурка"])


def _strip(mb, a, b, z=0.004, col="#4A4038"):
    """Тонкая полоса на земле (край клетки) — плоский прямоугольник от a до b."""
    i = [mb.v((x, y, z), g.hexs(col)) for x, y in ((a[0], a[1]), (b[0], a[1]), (b[0], b[1]), (a[0], b[1]))]
    mb.f(*i)


main()
