"""Общий вид — кусок деревни камерой игры (слово владельца 30.11: «жду проработанную землю, грунт, тропинки и
остальную траву вместе с избой или чем-то, чтобы понять общий вид»; заявка «общий вид»).

blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/village.py -- --out art/out/village --previews art/previews

Нужны: GLB изб s1…s3 и лист фактуры (главная команда izba.py), амбар-двойня (barn.py) — всё в art/out.
Раскладка по правилу плотности (ведущий и геймдизайнер 30.11, механика 14.9): перед входом 4,5 м до соседней
стены, с боков и сзади 3 м, между дверями — улица 6 м. Северный ряд передом на юг, к камере: изба, двойня, изба
с зазорами 3 м; через улицу — изба задом к камере. Улица — грунтовая дорога (колея — ключ roads у vtown, если
он есть), посередине кусок мостовой из плах; тропы от дверей к улице и тропинки в лес и к огороду; огород за
улицей (ключ fields у vtown, если есть); луг с травой, опушка и лес за деревней; рябина во дворе, берёза у стены.
Ветер один на сцену (WIND, м/с): избы топятся по-чёрному — дым из волоковых окон и двери
(vsmoke.izba_smoke по json стадий; слово владельца 30.11), если модуль есть. Люди — фигурки
аниматора: идёт по улице, несёт куль к амбару, стоит у крыльца.
Кадры: <previews>/village_28.png и village_14.png — камера игры с 28 и 14 м, свет «день», полный цвет.
Числа — <out>/village.json. Проверка: углы кадров на земле участка, иначе «мимо» и выход 1.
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

import bpy                    # noqa: E402
import numpy as np            # noqa: E402
from mathutils import Matrix, Vector   # noqa: E402

import vcloth                 # noqa: E402
import vfence                 # noqa: E402
import vground                # noqa: E402
import vgeo as g              # noqa: E402
import vprops                 # noqa: E402
import vlook                  # noqa: E402
import vtown                  # noqa: E402
import vtrees                 # noqa: E402
import woodtex as wt          # noqa: E402

try:
    import vsmoke             # дым по ветру (агент техарта, 30.11) — если готов
except ImportError:
    vsmoke = None

SIZE = (64.0, 56.0)
WIND = (0.6, 3.0)                                   # м/с, с юга, чуть с запада: дым из окон и двери переваливает
                                                    # через свою кровлю на север, от камеры, и не ложится на соседей
STREET = dict(pts=[(-32.0, -0.4), (-12.0, 0.3), (0.0, 0.0), (12.0, -0.3), (32.0, 0.4)], width=2.6)
PAVE = [(-7.0, 0.08), (0.0, 0.0), (7.0, -0.12)]     # кусок мостовой посередине улицы
FRONT_N, FRONT_S = 3.0, -3.0                        # передние стены рядов: между дверями 6 м
HOUSES = [  # (файл, x середины, y середины, поворот°) — изба 6×6: середина в 3 м за передней стеной
    ("bld_izba_s1.glb", -10.4, FRONT_N + 3.0, 0.0),
    ("bld_barn_s1.glb", 0.0, FRONT_N + 1.6, 0.0),  # начало амбара — середина участка 9×6, передняя стена в 1,6 м
    ("bld_izba_s2.glb", 10.4, FRONT_N + 3.0, 0.0),
    ("bld_izba_s3.glb", -7.0, FRONT_S - 3.0, 180.0),
]
DOOR_IZBA = (-0.9, -2.86)                           # середина двери избы в её осях (json стадий, поле door)
# Утоптанная земля — у дворов и улицы, дальше луг: тропы идут по траве (отзыв владельца 30.11 «тропинки
# реалистичнее»). Прежняя зона во весь кадр (54×22 м) с мелким слоем давала «щебёнку» во дворах.
TOWN = [(-16.0, -10.8), (-2.2, -10.8), (-1.6, -2.6), (15.8, -2.4), (15.8, 10.4), (-16.0, 10.4)]
SMOKE_OFF = {"bld_izba_s3.glb"}  # изба за улицей не топит: её шлейф по ветру шёл через двор амбара к камере
# Мелкий слой земли (vtown.FINE): щепа и камешки втрое тише — светлые крапины по всей земле читались щебёнкой;
# тон почвы и комья — как есть. Щепа гуще — только у стройки (ключ sites), у готовых изб — своя щепа земли города.
REAL = dict(chips=False)
TOWN_CHIP = 0.45                 # щепа земли города мягче (vtown.TOWN_CHIP): серые крапины старой щепы — не гравий
PHOTO_K = 1.0                    # фотофактуры CC0 земли (vtown.PHOTO; слово владельца 30.11 «ещё выше разрешением»)
FINE_SUMMER = dict(chip=0.35, peb=0.3)
GARDEN = [(2.0, -9.5), (12.5, -9.5), (12.5, -3.8), (2.0, -3.8)]
BOULDER = (6.2, 11.6, 0.55)                           # на тропке в лес: тропа его огибает (obstacles у vtown); r — как у сетки камня
FOREST = [[(-32.0, 20.0), (32.0, 20.0), (32.0, 25.0), (-32.0, 25.0)]]
CAM28 = dict(target=(0.0, 2.5, 1.99), dist=28.0, yaw=-20.0)
CAM14 = dict(target=(-3.0, 2.2, 2.5), dist=14.0, yaw=-20.0)
FIGURES = [  # (x, y, поворот°, поза, ноша, кадр) — 0° лицом к камере (−Y), 90° — на восток, 180° — на север
    (-3.6, -0.35, 90.0, "anm_walk_road-loop", None, 6),
    (1.3, 1.5, 180.0, "anm_walk_sack-loop", "prop_sack", 8),
    (-12.9, 1.2, -30.0, "anm_stand-loop", None, 20),
]


def args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.path.join(HERE, "..", "out"))
    ap.add_argument("--out", default=os.path.join(HERE, "..", "out", "village"))
    ap.add_argument("--previews", default=os.path.join(HERE, "..", "previews"))
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--px", type=float, default=32.0, help="точек земли на метр")
    ap.add_argument("--no-render", action="store_true")
    return ap.parse_args(g.script_args())


def place_xy(x, y, rot):
    a = math.radians(rot)
    return lambda lx, ly: (x + lx * math.cos(a) - ly * math.sin(a), y + lx * math.sin(a) + ly * math.cos(a))


def figure(x, y, rot, pose, prop, frame):
    """Фигурка аниматора в позе клипа на кадре frame; ноша (prop_sack, prop_log) — по желанию."""
    before_o, before_a = set(bpy.data.objects), set(bpy.data.actions)
    bpy.ops.import_scene.gltf(filepath=os.path.abspath(os.path.join(HERE, "..", "anim", "out", "chr_man.glb")))
    new = [o for o in bpy.data.objects if o not in before_o]
    acts = {a.name.split(".")[0]: a for a in bpy.data.actions if a not in before_a}
    for o in new:
        if o.parent is None:
            o.location = (x, y, 0.0)
            o.rotation_mode = "XYZ"
            o.rotation_euler = (0.0, 0.0, math.radians(rot))
        if o.type == "ARMATURE" and pose in acts:
            o.animation_data_create()
            o.animation_data.action = acts[pose]
        if o.type == "MESH" and not o.name.startswith("chr_") and not (prop and o.name.startswith(prop)):
            o.hide_render = True
    return new, frame


def main():
    A = args()
    t0 = time.perf_counter()
    os.makedirs(A.out, exist_ok=True)
    os.makedirs(A.previews, exist_ok=True)
    g.fresh_scene()
    rng = random.Random(A.seed * 7919 + 3)
    num = dict(seed=A.seed, wind_ms=list(WIND), seconds={}, features={})
    tex = os.path.join(A.src, "tex")
    wood = g.make_material_tex("mat_wood_grain", os.path.join(tex, "wood_g050_col.png"),
                               os.path.join(tex, "wood_g050_nrm.png"))
    props_mat = g.make_material("mat_props")
    csheet = vcloth.build_sheet(tex, "bast")
    cloth_mat = g.make_material_tex("mat_cloth_bast", csheet["col"], csheet["nrm"])

    # ---- постройки
    houses, doors, plots, smoke_from = [], [], [], []
    for fn, x, y, rot in HOUSES:
        ms = g.import_model(os.path.join(A.src, fn), (x, y, 0.0), rot, wood, finished=True)
        bpy.context.view_layer.update()               # мировые матрицы — до поиска дымника
        houses.append(ms)
        P = place_xy(x, y, rot)
        if fn.startswith("bld_izba"):
            doors.append(P(*DOOR_IZBA))
            plots.append((x, y, 4.3, 4.3, rot))
            if fn not in SMOKE_OFF:                   # изба топится по-чёрному: дым из окон и двери (json стадий)
                with open(os.path.join(A.src, fn.replace(".glb", "_stages.json")), encoding="utf-8") as fh:
                    smoke_from.append((ms, json.load(fh)))
        else:
            doors.append(P(0.0, -1.6))
            plots.append((x, y + 0.6, 5.0, 2.9, rot))
            pr = os.path.join(A.src, fn.replace(".glb", "_props.glb"))
            if os.path.exists(pr):
                pms = g.import_model(pr, (x, y, 0.0), rot, props_mat, finished=True)
                for o in pms:                         # предметы: ткань, дерево, цвет вершин — по имени сетки
                    if o.name.endswith("_props_cloth"):
                        o.data.materials[0] = cloth_mat
                    elif o.name.endswith("_props_wood"):
                        o.data.materials[0] = wood
                houses.append(pms)
    bpy.context.view_layer.update()
    num["houses"] = dict(count=len(HOUSES), triangles=sum(sum(len(p.vertices) - 2 for p in o.data.polygons)
                                                         for ms in houses for o in ms if o.type == "MESH"))

    # ---- двор видом, в метре от стен (вопрос 12): поленницы под свесом со стороны камеры и проулков
    piles = g.MB(salt=A.seed * 13 + 5)
    n_logs = 0
    for start, along, ln in (((-7.38, 4.4), (0.0, 1.0), 2.6),     # изба слева — у восточной стены, в проулке
                             ((7.38, 7.2), (0.0, -1.0), 2.4),     # изба справа — у западной стены
                             ((-9.2, -9.38), (1.0, 0.0), 2.8)):   # изба за улицей — у задней стены, к камере
        n_logs += vprops.polennitsa(piles, rng, start, along, length=ln, height=1.25)
    ao = g.bake_ao([piles], samples=16, max_dist=1.1)
    g.apply_ao(piles, ao[0], floor=0.42, grad=0.10, zref=2.0)
    piles.C = [tuple(x / wt.MEAN for x in c) for c in piles.C]
    g.make_object("polennitsy", piles, wood, uv=True)
    num["polennitsy"] = dict(logs=n_logs, triangles=piles.tris(), bad_edges=g.manifold_errors(piles))

    # ---- мостовая — кусок посередине улицы
    pave = g.MB()
    pave_info = vfence.add_mostovaya(pave, PAVE, rng, width=2.2)
    ao = g.bake_ao([pave], samples=16, max_dist=1.1)
    g.apply_ao(pave, ao[0], floor=0.42, grad=0.10, zref=2.5)
    pave.C = [tuple(x / wt.MEAN for x in c) for c in pave.C]
    g.make_object("mostovaya", pave, wood, uv=True)
    num["mostovaya"] = dict(pave_info, triangles=pave.tris())

    # ---- деревья: лес за деревней (не ближе 12 м к избам), рябина во дворе, берёза у стены, кусты
    trees = []
    trng = random.Random(A.seed * 104729 + 11)
    for poly in FOREST:
        x0, x1 = min(p[0] for p in poly), max(p[0] for p in poly)
        y0, y1 = min(p[1] for p in poly), max(p[1] for p in poly)
        for _ in range(3000):
            x, y = trng.uniform(x0, x1), trng.uniform(y0, y1)
            if any((x - a) ** 2 + (y - b) ** 2 < 4.4 ** 2 for _, a, b, _ in trees):
                continue
            r = trng.random()
            kind, H = ("spruce", trng.uniform(23, 29)) if r < 0.45 else (
                ("pine", trng.uniform(24, 32)) if r < 0.7 else ("birch", trng.uniform(20, 27)))
            trees.append((kind, x, y, H))
    trees += [("birch", -15.6, 10.4, 13.0),          # рябины-«леденцы» с 28 м смотрятся игрушечно — до живых деревьев без них
              ("bush", -9.6, -10.2, 1.6), ("bush", -8.6, -10.6, 1.9), ("bush", -4.4, -9.8, 1.4),
              ("birch", 16.5, -6.5, 9.0), ("bush", 13.4, -3.4, 1.5)]
    tree_mat = vtrees.leaf_material("mat_vcol_tree")   # лист игры: кора, листва, карточки с вырезом по альфе;
    #                                                     изнанку видно, как в игре (cull_disabled), тень пятнистая
    for ti, (kind, x, y, H) in enumerate(trees):
        vtrees.make_preview("tree_%03d" % ti, vtrees.build(kind, x, y, H, A.seed * 1000 + ti, season="summer"), tree_mat)
    num["trees"] = dict(count=len(trees))

    # ---- земля: город, улица-дорога, тропы, огород, луг, опушка
    paths = [[(dx, dy + 0.1 * (1 if dy > 0 else -1)), (dx, (1.1 if dy > 0 else -1.1))] for dx, dy in doors]
    paths += [[(5.9, 1.3), (5.9, 9.0), (6.6, 15.0), (7.2, 20.5)],            # тропинка в лес между дворами
              [(-1.6, -1.3), (-1.2, -4.0), (1.6, -6.5)]]                      # к огороду
    layout = dict(size=SIZE, town=TOWN, plots=plots, street=STREET, paths=paths, forest=FOREST,
                  roads=[dict(pts=STREET["pts"], width=3.2, passes=36, gauge=1.30)],
                  fields=[dict(poly=GARDEN, rows_deg=0.0, kind="garden")], scraps=0,
                  real=REAL, obstacles=[BOULDER])           # тропы «как в жизни» (отзыв владельца 30.11), валун на тропке
    e = bpy.data.objects.new("ground", None)          # render_png не ставит свою плоскую землю
    bpy.context.scene.collection.objects.link(e)
    t = time.perf_counter()
    vtown.FINE["summer"] = dict(vtown.FINE["summer"], **FINE_SUMMER)
    vtown.TOWN_CHIP["alpha"] = TOWN_CHIP
    vtown.PHOTO["k"] = PHOTO_K
    ginfo = vtown.build_ground(layout, season="summer", seed=A.seed, px_per_m=A.px, keep=True)
    kp = ginfo.pop("_keep")
    bx, by, _ = BOULDER                               # валун, который тропка огибает (как в road_probe)
    V, Fc, C = vtown.stone_mesh(kp["F"].G, kp["Hm"], bx, by, 0.55, 0.42, 0.40, 0.4, np.random.default_rng(7),
                                sink=0.42, col_hex="#8E897F")    # темнее и глубже в землю: светлый — «яйцо»
    vground.np_object("boulder", V, Fc, C, mat=vground.vcol_material("mat_vcol_boulder", 0.8))
    del kp
    vtown.give_back()
    num["ground"] = dict(ginfo, seconds=round(time.perf_counter() - t, 2))
    num["features"]["roads"] = "roads" in vtown.__doc__
    num["features"]["fields"] = "fields" in vtown.__doc__

    # ---- дым по ветру: избы топятся по-чёрному, дым из волоковых окон и двери (слово владельца 30.11)
    num["features"]["smoke"] = bool(vsmoke and hasattr(vsmoke, "plume"))
    if num["features"]["smoke"]:
        vsmoke.set_wind(*WIND)                        # ветер один на сцену (свойство сцены wind_ms)
        num["smoke"] = []
        for i, (ms_, st_) in enumerate(smoke_from):   # волоковые окна и дверь — клубами, как струя (vsmoke.izba_smoke)
            for kind, at, objs in vsmoke.izba_smoke("smoke_%d" % i, ms_, st_, seed=A.seed * 10 + i):
                num["smoke"].append(dict(kind=kind, at=[round(c, 2) for c in at],
                                         **({k: objs[0][k] for k in ("height_m", "length_m", "lean_deg") if k in objs[0]}
                                            if objs else {})))
    num["smoke_houses"] = len(smoke_from)

    # ---- люди
    frames = []
    for (x, y, rot, pose, prop, fr) in FIGURES:
        figure(x, y, rot, pose, prop, fr)
        frames.append(fr)
    bpy.context.scene.frame_set(frames[0])            # общий кадр сцены; позы разные — клипы разные
    num["figures"] = len(FIGURES)
    num["seconds"]["build"] = round(time.perf_counter() - t0, 2)

    # ---- кадры
    corners, ok = {}, True
    for tag, cam in (("28", CAM28), ("14", CAM14)):
        g.game_camera(bpy.context.scene, cam["target"], cam["dist"], cam["yaw"])
        cs = g.frame_ground_corners(bpy.context.scene)
        inside = all(c is not None and abs(c[0]) <= SIZE[0] / 2 - 0.5 and abs(c[1]) <= SIZE[1] / 2 - 0.5 for c in cs)
        corners[tag] = dict(corners=cs, inside=inside, pitch_deg=round(g.game_pitch(cam["dist"]), 1))
        ok &= inside
    num["frame"] = corners
    vlook.apply("day")
    out = {}
    if not A.no_render:
        tr = time.perf_counter()
        for tag, cam in (("28", CAM28), ("14", CAM14)):
            if num["features"]["smoke"]:
                vsmoke.eevee_volumes(bpy.context.scene, cam["dist"])     # сетка объёма дыма — под камеру
            raw = os.path.join(A.out, "village_%s_raw.png" % tag)
            g.render_png(raw, res=(1280, 720), engine="eevee", samples=32, game=cam)
            pth = os.path.join(A.previews, "village_%s.png" % tag)
            out[tag] = g.save_png_full(g.load_png(raw), pth)
        num["seconds"]["render"] = round(time.perf_counter() - tr, 2)
    num["previews"] = out
    num["seconds"]["total"] = round(time.perf_counter() - t0, 2)
    ko = num["ground"].get("keep_out", {})       # физика: на ходовой полосе тропы и на дороге нет рассева
    ko_bad = ko.get("checked") and (ko.get("tufts_on_walk") or ko.get("props_on_walk") or not ko.get("plant_caught"))
    num["verdict"] = ("в порядке" if ok else "мимо: углы кадра за краем земли") if not ko_bad else \
        "мимо: рассев на тропе %s" % ko
    with open(os.path.join(A.out, "village.json"), "w", encoding="utf-8") as fh:
        json.dump(num, fh, ensure_ascii=False, indent=1, default=float)
    print("VILLAGE", json.dumps({k: num[k] for k in ("verdict", "features", "seconds", "previews", "houses")},
                                ensure_ascii=False, default=float))
    if not ok or ko_bad:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
