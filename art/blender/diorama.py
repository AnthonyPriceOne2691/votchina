"""Мини-диорама «Вотчины»: уголок Руссы XII века с камеры игры (техарт, 29.11.2026).

Проба плана «Мини-диорама» (этап 0в): владелец смотрит и говорит «вид — в эту сторону» или поправляет.
Шесть изб разных зёрен (одна строится — видна стройка по кускам, у неё кучи брёвен и тёса), дворы за тынами с воротами к улице,
мостовая из плах по лагам, бурая земля города со щепой, тропы и следы мягкой обуви, лес в настоящий
рост по правилу «лес у изб» (не ближе 12 м), молодой березняк опушкой, рябины во дворах, кусты у тынов,
река Полисть с низким берегом, за рекой — лес. Свет — утро, день, вечер, зима (vlook.py) с камеры игры
(55°) и крупный план. Людей пока нет: фигурку делает аниматор.

Запуск из корня проекта (сначала шесть изб и кучи — кучи берутся из art/out после главной команды избы и piles.py):
  blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/izba.py -- --seeds 1,2,3,4,5,6 --out art/out/diorama --previews art/out/diorama --no-render --stages ""
  cp art/out/bld_pile_logs_8.glb art/out/bld_pile_planks_2.glb art/out/diorama/   (кучи избы — поле piles в json стадий)
  blender -b --python-exit-code 1 -P art/blender/diorama.py -- --seed 1 --out art/out/diorama --previews art/previews
Превью: art/previews/diorama_4.png (утро, день, вечер, зима) и diorama_closeup.png; числа — <out>/diorama.json.
"""
import argparse
import json
import math
import os
import random
import sys
import time

sys.dont_write_bytecode = True       # не писать __pycache__ в art/blender
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

import vgeo as g  # noqa: E402
import vfence  # noqa: E402
import vlook  # noqa: E402
import vtrees  # noqa: E402
import woodtex as wt  # noqa: E402

try:
    import vtown  # noqa: E402
except ImportError:                  # земли города ещё нет — плоская бурая земля из render_png
    vtown = None
TOWN_EARTH = "#7F6448"               # земля города (vground: earth_dark) — для плоской земли без vtown


def _args():
    argv = sys.argv
    return argv[argv.index("--") + 1:] if "--" in argv else []


ap = argparse.ArgumentParser()
ap.add_argument("--seed", type=int, default=1)
ap.add_argument("--out", default="art/out/diorama")
ap.add_argument("--previews", default="art/previews")
ap.add_argument("--looks", default="morning,day,evening,winter")
ap.add_argument("--building", type=float, default=38.0,
                help="сколько кусков открыто у строящейся избы (38 — венцы до пятого, колышки стоят)")
ap.add_argument("--pile-logs", type=int, default=3, help="нош брёвен в куче у стройки (из 8 мест)")
ap.add_argument("--pile-planks", type=int, default=2, help="нош тёса в куче у стройки (из 6 мест)")
ap.add_argument("--px", type=float, default=24.0, help="пикселей земли на метр (24: на виде 70 м это втрое чаще точек экрана)")
ap.add_argument("--no-render", action="store_true")
A = ap.parse_args(_args())

# ---------------------------------------------------------------- раскладка (метры; x — восток, y — север)
# Камера — как в окне игры (vgeo.game_camera): 30° по вертикали, вид «mid» клиента по умолчанию — 70 м, наклон 55°,
# поворот −20° (с юго-юго-запада). Город посередине кадра, слева луг, опушка с березняком и лес, вдали река и лес за ней.
# Участок земли — под весь кадр (проверка frame_ground_corners: углы кадра лежат на земле); середина кадра на земле —
# в начале координат, поэтому цель камеры сдвинута на юго-запад.
SIZE = (98.0, 78.0)
STREET = dict(pts=[(-19.0, -2.2), (-6.0, -1.7), (6.0, -1.9), (21.0, -2.5)], width=2.2)
YARD_W, YARD_D = 10.6, 12.5
COLS = (-10.0, 2.0, 14.0)
TOWN = [(-17.5, -19.5), (21.5, -19.5), (21.5, 14.5), (-17.5, 14.5)]
RIVER = dict(pts=[(-40.0, 20.5), (-14.0, 19.0), (8.0, 20.0), (40.0, 18.5)], width=8.0, level=-0.45)
FOREST = [[(-48.0, -38.0), (-27.0, -38.0), (-27.0, 15.0), (-48.0, 15.0)],      # за городом на западе
          [(-48.0, 25.0), (48.0, 25.0), (48.0, 38.0), (-48.0, 38.0)]]           # за рекой (до края земли)
CAM = dict(target=(-1.5, -4.1, 1.5), dist=70.0, yaw=-20.0)         # вид «mid» клиента: наклон 55° (game_pitch)
CLOSE = dict(target=(14.0, -10.0, 1.8), dist=22.0, yaw=-20.0)      # строящаяся изба с кучами, наклон 45,7°


def yards():
    """Дворы по обе стороны улицы: (x0, x1, y0, y1, сторона улицы, поворот избы)."""
    out = []
    for xc in COLS:
        out.append((xc - YARD_W / 2, xc + YARD_W / 2, 0.2, 0.2 + YARD_D, "south", 0.0))       # дверь к улице (−y)
        out.append((xc - YARD_W / 2, xc + YARD_W / 2, -4.6 - YARD_D, -4.6, "north", 180.0))  # дверь к улице (+y)
    return out


def door_point(meshes):
    """Середина двери избы в мире — по вершинам кусков стадии «door» (номера из json стадий)."""
    pts = []
    for o in meshes:
        me = o.data
        if "Piece" not in me.uv_layers:
            continue
        uv = me.uv_layers["Piece"].data
        mw = o.matrix_world
        for poly in me.polygons:
            u = uv[poly.loop_start].uv[0]
            if DOOR[0] - 0.5 < u < DOOR[1] + 0.5:
                pts += [mw @ me.vertices[i].co for i in poly.vertices]
    c = sum(pts, Vector()) / max(1, len(pts))
    return c


def houses_visible(house_objs, cam, res=(396, 223)):
    """Доля точек изб, видных с камеры: рендер, где всё, кроме изб, — «дыра» (holdout, но заслоняет), против
    рендера одних изб. Изба за деревом, тыном или кучей в счёт не идёт. Летний кадр, как он есть."""
    import numpy as np
    sc = bpy.context.scene
    keep = {o.name for o in house_objs}
    others = [o for o in bpy.data.objects if o.type == "MESH" and o.name not in keep]
    saved = [(o, o.hide_render, o.is_holdout) for o in others]
    old = (sc.render.film_transparent, sc.render.image_settings.color_mode, sc.render.resolution_x,
           sc.render.resolution_y, sc.render.filepath)
    sc.render.film_transparent = True
    sc.render.image_settings.color_mode = "RGBA"
    sc.render.resolution_x, sc.render.resolution_y = res
    g.game_camera(sc, cam["target"], cam["dist"], cam["yaw"])
    cover = []
    for step in ("holdout", "alone"):
        for o in others:
            if step == "holdout":
                o.is_holdout = True
            else:
                o.hide_render = True
        sc.render.filepath = os.path.join(A.out, "houses_visible_%s.png" % step)
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(sc.render.filepath, check_existing=False)
        a = np.empty(im.size[0] * im.size[1] * 4, np.float32)
        im.pixels.foreach_get(a)
        bpy.data.images.remove(im)
        cover.append(float((a[3::4] > 0.5).sum()))
    for o, h, ho in saved:
        o.hide_render, o.is_holdout = h, ho
    (sc.render.film_transparent, sc.render.image_settings.color_mode, sc.render.resolution_x,
     sc.render.resolution_y, sc.render.filepath) = old
    return round(cover[0] / max(1.0, cover[1]), 4)


def tri_count(objs):
    return sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in objs if o.type == "MESH")


def main():
    t0 = time.perf_counter()
    os.makedirs(A.out, exist_ok=True)
    g.fresh_scene()
    rng = random.Random(A.seed * 7717 + 5)
    numbers = dict(seed=A.seed, seconds={})

    # ---- избы: шесть готовых и одна строится; лист фактуры — общий
    tex = os.path.join(A.out, "tex")
    wood = g.make_material_tex("mat_wood_grain", os.path.join(tex, "wood_g050_col.png"),
                               os.path.join(tex, "wood_g050_nrm.png"))
    global DOOR
    with open(os.path.join(A.out, "bld_izba_s1_stages.json"), encoding="utf-8") as fh:
        st = json.load(fh)
    door_n = [x["n"] for x in st["pieces"] if x["stage"] == "door"]
    DOOR = (min(door_n), max(door_n))
    houses, yard_list, gates, spots = [], yards(), [], []
    building = len(yard_list) - 1                       # последняя изба — строится
    for i, (x0, x1, y0, y1, side, rot) in enumerate(yard_list):
        seed = i + 1
        xc = (x0 + x1) / 2 + rng.uniform(-0.6, 0.6)
        yc = (y0 + 5.4) if side == "south" else (y1 - 5.4)
        r_i = rot + rng.uniform(-3.0, 3.0)
        ms = g.import_model(os.path.join(A.out, "bld_izba_s%d.glb" % seed), (xc, yc, 0.0), r_i, wood,
                            finished=(i != building))
        if i == building:
            pm = g.piece_material(wood, "mat_wood_building", open_pieces=A.building - 0.5, stakes_on=1.0)
            for o in ms:
                o.data.materials[0] = pm
            with open(os.path.join(A.out, "bld_izba_s%d_stages.json" % seed), encoding="utf-8") as fh:
                piles = json.load(fh)["piles"]
            ca, sa = math.cos(math.radians(r_i)), math.sin(math.radians(r_i))
            for key, count in (("logs", A.pile_logs), ("planks", A.pile_planks)):
                p = piles[key]
                lx, ly = p["pos"][0], -p["pos"][2]          # оси Godot -> Blender, в осях избы
                pos = (xc + lx * ca - ly * sa, yc + lx * sa + ly * ca, 0.0)
                pms = g.import_model(os.path.join(A.out, p["glb"]), pos, r_i + p["yaw_deg"], wood, finished=False)
                mp = g.piece_material(wood, "mat_pile_" + key, open_pieces=float(count))
                for o in pms:
                    o.data.materials[0] = mp
                ms += pms                                   # снег и затенение — как у избы
        bpy.context.view_layer.update()
        houses.append(ms)
        spots.append((xc, yc, rot))
        gates.append(door_point(ms))
    numbers["houses"] = dict(count=len(houses), building=dict(index=building, pieces_open=A.building,
                                                              pile_logs=A.pile_logs, pile_planks=A.pile_planks),
                             triangles=sum(tri_count(ms) for ms in houses))

    # ---- тыны с воротами против двери, мостовая по улице
    fence = g.MB()
    tyn_info, fence_lines = [], []
    for (x0, x1, y0, y1, side, rot), gp in zip(yard_list, gates):
        street_y = y0 if side == "south" else y1
        if side == "south":       # обход: улица (с воротами) -> восток -> север -> запад
            pts = [(x0, street_y), (x1, street_y), (x1, y1), (x0, y1)]
        else:
            pts = [(x1, street_y), (x0, street_y), (x0, y0), (x1, y0)]
        a, b = pts[0], pts[1]
        frac = min(0.85, max(0.15, (gp.x - a[0]) / (b[0] - a[0])))
        tyn_info.append(vfence.add_tyn(fence, pts, rng, closed=True, height=2.2, gate=(0, frac, 2.6)))
        fence_lines.append(pts + [pts[0]])          # земле: пучки травы у основания тына
    pave = g.MB()
    pave_info = vfence.add_mostovaya(pave, STREET["pts"], rng, width=STREET["width"])
    ao = g.bake_ao([fence, pave], samples=16, max_dist=1.1)          # как в fence_probe.py
    for m, k in zip((fence, pave), ao):
        g.apply_ao(m, k, floor=0.42, grad=0.10, zref=2.5)
        m.C = [tuple(x / wt.MEAN for x in c) for c in m.C]           # лист фактуры темнит до MEAN, как у избы
    fence_ob = g.make_object("tyn", fence, wood, uv=True)            # развёртка vfence — под общий лист дерева
    pave_ob = g.make_object("mostovaya", pave, wood, uv=True)
    numbers["tyn"] = dict(yards=len(tyn_info), stakes=sum(t.get("stakes", 0) for t in tyn_info),
                          length_m=round(sum(t.get("length_m", 0.0) for t in tyn_info), 1), triangles=fence.tris())
    numbers["mostovaya"] = dict(pave_info, triangles=pave.tris())
    numbers["seconds"]["build_wood"] = round(time.perf_counter() - t0, 2)

    # ---- деревья: лес за городом и за рекой в настоящий рост, березняк опушкой, рябины, кусты
    def far_from_houses(x, y, d):
        for (x0, x1, y0, y1, _, _) in yard_list:
            dx = max(0.0, x0 - x, x - x1)
            dy = max(0.0, y0 - y, y - y1)
            if math.hypot(dx, dy) < d:
                return False
        return True

    def inside(poly, x, y):
        xs, ys = [p[0] for p in poly], [p[1] for p in poly]
        return min(xs) <= x <= max(xs) and min(ys) <= y <= max(ys)

    trees = []
    trng = random.Random(A.seed * 104729 + 7)
    for poly in FOREST:
        for _ in range(4000):
            x = trng.uniform(min(p[0] for p in poly), max(p[0] for p in poly))
            y = trng.uniform(min(p[1] for p in poly), max(p[1] for p in poly))
            if not far_from_houses(x, y, 12.0) or any((x - a) ** 2 + (y - b) ** 2 < 4.6 ** 2 for _, a, b, _ in trees):
                continue
            r = trng.random()
            kind, H = ("spruce", trng.uniform(24, 30)) if r < 0.45 else (
                ("pine", trng.uniform(25, 35)) if r < 0.7 else ("birch", trng.uniform(22, 30)))
            trees.append((kind, x, y, H))
    for _ in range(400):                                 # молодой березняк по опушке (берёза первой на вырубке)
        x, y = trng.uniform(-26.5, -20.5), trng.uniform(-22.0, 15.0)
        if far_from_houses(x, y, 4.5) and not any((x - a) ** 2 + (y - b) ** 2 < 3.0 ** 2 for _, a, b, _ in trees):
            trees.append(("birch", x, y, trng.uniform(5.0, 8.0)))
        if sum(1 for t in trees if t[3] < 9) >= 12:
            break
    for i in (0, 3):                                     # рябина в глубине двух дворов (у домов — по разведке 09)
        x0, x1, y0, y1, side, _ = yard_list[i]
        yy = y1 - 1.6 if side == "south" else y0 + 1.6
        trees.append(("rowan", x0 + 1.8, yy, trng.uniform(4.5, 6.0)))
    for (x0, x1, y0, y1, side, _) in yard_list:          # кусты у тынов, кучками
        for _ in range(2):
            x = trng.choice((x0 + 0.9, x1 - 0.9))
            y = (y1 - 0.9) if side == "south" else (y0 + 0.9)
            for _ in range(trng.randint(2, 3)):
                trees.append(("bush", x + trng.uniform(-0.8, 0.8), y + trng.uniform(-0.6, 0.6), trng.uniform(1.2, 2.2)))
    tree_mat = vtrees.leaf_material("mat_vcol_tree")   # лист игры: кора, листва, карточки с вырезом по альфе;
    #                                                     изнанку видно, как в игре (cull_disabled), тень пятнистая
    tree_sets = {}
    for season in ("summer", "winter"):
        objs = []
        for ti, (kind, x, y, H) in enumerate(trees):
            mb = vtrees.build(kind, x, y, H, A.seed * 1000 + ti, season=season)
            objs.append(vtrees.make_preview("tree_%s_%03d" % (season, ti), mb, tree_mat))   # цвет ÷ MEAN, развёртка, нормали карточек
        tree_sets[season] = objs
    counts = {}
    for kind, _, _, H in trees:
        counts[kind if H >= 9 or kind in ("rowan", "bush") else kind + "_young"] = counts.get(
            kind if H >= 9 or kind in ("rowan", "bush") else kind + "_young", 0) + 1
    numbers["trees"] = dict(count=len(trees), kinds=counts, triangles=tri_count(tree_sets["summer"]))
    numbers["seconds"]["build_trees"] = round(time.perf_counter() - t0, 2)

    # ---- земля: город, луг, лесная подстилка, река
    layout = dict(size=SIZE, town=TOWN,
                  plots=[(x, y, 4.3, 4.3, r) for x, y, r in spots],
                  street=STREET, paths=[[(p.x, p.y), (p.x, (-1.0 if p.y > -2 else -3.4))] for p in gates]
                  + [[(-4.0, -1.0), (-4.0, 15.5), (-3.0, 17.0)], [(-17.5, -2.2), (-24.0, -1.0), (-30.0, 0.5)]],
                  forest=FOREST, river=RIVER, fences=fence_lines)
    numbers["layout"] = dict(size=SIZE, yards=len(yard_list), street_width=STREET["width"], river_width=RIVER["width"])
    if vtown is not None and "ground" not in bpy.data.objects:   # render_png не ставит свою землю
        e = bpy.data.objects.new("ground", None)
        bpy.context.scene.collection.objects.link(e)

    winter_mats = {}

    def set_season(season):
        for s, objs in tree_sets.items():
            for o in objs:
                o.hide_render = (s != season)
        for o in [o for ms in houses for o in ms] + [fence_ob, pave_ob] + tree_sets["winter"]:
            base = o.data.materials[0]
            if season == "winter" and not base.name.endswith("_snow"):
                if base.name not in winter_mats:
                    winter_mats[base.name] = (base, g.snow_material(base, base.name + "_snow"))
                o.data.materials[0] = winter_mats[base.name][1]
            elif season != "winter" and base.name.endswith("_snow"):
                o.data.materials[0] = winter_mats[base.name[:-5]][0]

    ground_info = {}

    def ground(season):
        if vtown is None:
            ground_info[season] = dict(flat=TOWN_EARTH)
            return
        for o in [o for o in bpy.data.objects if o.get("vtown")]:
            bpy.data.objects.remove(o, do_unlink=True)
        t = time.perf_counter()
        info = vtown.build_ground(layout, season=season, seed=A.seed, px_per_m=A.px)
        for o in bpy.data.objects:
            if o.type == "MESH" and o.name not in KEEP:
                o["vtown"] = 1
        ground_info[season] = dict(info, seconds=round(time.perf_counter() - t, 2))

    global KEEP
    KEEP = {o.name for o in bpy.data.objects}
    frames = {}
    looks = [x for x in A.looks.split(",") if x]
    order = [x for x in looks if x != "winter"] + [x for x in looks if x == "winter"]   # лето подряд, зима в конце
    tr = time.perf_counter()
    cur, closeup = None, None
    corners = {}

    def check_frame(tag, cam):
        """Углы кадра должны лежать на земле участка (иначе в кадре край земли и пустота)."""
        g.game_camera(bpy.context.scene, cam["target"], cam["dist"], cam["yaw"])
        cs = g.frame_ground_corners(bpy.context.scene)
        hw, hh = SIZE[0] / 2 - 0.5, SIZE[1] / 2 - 0.5
        ok = all(c is not None and abs(c[0]) <= hw and abs(c[1]) <= hh for c in cs)
        corners[tag] = dict(corners=cs, inside=ok, pitch_deg=round(g.game_pitch(cam["dist"]), 1))
        return ok

    inside = check_frame("game", CAM) & check_frame("closeup", CLOSE)
    for name in order:
        season = "winter" if name == "winter" else "summer"
        if season != cur:
            ground(season)
            set_season(season)
            cur = season
        vlook.apply(name)
        if A.no_render:
            continue
        pth = os.path.join(A.out, "diorama_%s.png" % name)
        g.render_png(pth, res=(792, 446), engine="eevee", samples=32, game=CAM)
        frames[name] = pth
        if name == "day":                                 # крупный план и видимость изб — летом, днём
            raw = os.path.join(A.out, "diorama_closeup_raw.png")
            g.render_png(raw, res=(1280, 720), engine="eevee", samples=32, game=CLOSE)
            closeup = os.path.join(A.previews, "diorama_closeup.png")
            g.save_png_full(g.load_png(raw), closeup)        # без палитры: ступеньки на снегу и воде не нужны
            hobj = [o for ms in houses for o in ms]
            numbers["houses_visible"] = dict(game_camera=houses_visible(hobj, CAM), closeup=houses_visible(hobj, CLOSE))
    if not A.no_render:
        info4 = g.compose_png([frames[x] for x in looks if x in frames], 2, os.path.join(A.previews, "diorama_4.png"),
                              full=True)       # одна палитра на четыре настроения давала ступеньки (до 10 % точек > 6)
        numbers["previews"] = dict(diorama_4=dict(info4, order=" | ".join(vlook.LOOKS[x]["title"] for x in looks)),
                                   diorama_closeup=os.path.getsize(closeup) if closeup else None)
    numbers["frame"] = corners
    numbers["seconds"]["render_and_ground"] = round(time.perf_counter() - tr, 2)
    numbers["ground"] = ground_info
    numbers["triangles_scene_summer"] = (numbers["houses"]["triangles"] + fence.tris() + pave.tris()
                                         + numbers["trees"]["triangles"]
                                         + ground_info.get("summer", {}).get("tris", {}).get("total", 0))
    numbers["seconds"]["total"] = round(time.perf_counter() - t0, 2)
    numbers["verdict"] = "в порядке" if inside else "мимо: углы кадра за краем земли"
    with open(os.path.join(A.out, "diorama.json"), "w", encoding="utf-8") as fh:
        json.dump(numbers, fh, ensure_ascii=False, indent=1, default=float)
    print("DIORAMA", json.dumps({k: numbers[k] for k in ("verdict", "frame", "houses_visible", "seconds",
                                                         "triangles_scene_summer", "previews") if k in numbers},
                                ensure_ascii=False, default=float))
    if not inside:
        raise SystemExit(1)


DOOR = (77, 79)
KEEP = set()
main()
