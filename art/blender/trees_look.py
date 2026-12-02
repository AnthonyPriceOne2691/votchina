"""Проба «Деревья живые» (техарт, 30.11.2026): породы рядом с фигуркой человека, камера игры, три сезона.

Заявка «деревья живые и ветер» (docs/студия/заявки/2026-11-30-техарт-деревья-живые-и-ветер.md), слово владельца 30.11:
«нужно проработать текстуры деревьев, сделать их более живыми, они должны чувствовать ветер, как и дым из трубы»;
«можно текстуры повыше разрешением взять» — с 14 м без мыла.
В ряд: берёза 24 м, сосна 28 м, ель 26 м, рябина 5,5 м, куст 1,8 м, молодая берёза 7 м (высоты — art/scale.json);
рядом фигурка человека 1,70 м (art/anim/out/chr_man.glb, поза «стоит»). Деревья — art/blender/vtrees.py, лист коры
и листвы — art/blender/vbark.py (собирается здесь же в --tex). Ряд стоит поперёк взгляда камеры игры (она смотрит
с юго-юго-запада, поворот −20°), чтобы деревья были на одном расстоянии от неё.
Лист art/previews/trees_look.png (полный цвет, до 2 МБ):
  строки 1–3 — лето, осень, зима; столбцы — камера игры с 70 м (весь ряд сверху), с 28 м (большие деревья: с этой
  камеры видна их нижняя часть — так и в игре) и с 14 м (рябина, куст, молодая берёза и фигурка);
  строка 4 — лето, камера игры с 14 м, середина кадра, снятого вчетверо крупнее: точка — около 6,5 мм, как в окне
  игры (4,5–7 мм) — проверка «без мыла»: кора берёзы, кора сосны, рябина;
  строка 5 (с 02.12) — дуб 22 м: лето, осень, зима камерой игры с 28 м (дуб стоит в стороне от ряда, в кадрах
  строк 1–4 спрятан).
С 02.12 у берёзы, рябины, куста и дуба листва — карточки с вырезом по альфе (vtrees.card, лист vbark с альфой):
материал — vtrees.leaf_material (альфа листа, изнанка видна, тень пятнистая), нормали карточек — vtrees.set_normals.
Свет — vlook: «день» летом и осенью, «зима» зимой; зимой снег на деревьях кладёт vgeo.snow_material, как в диораме.
Изнанку граней видно, как в игре (tree_wind: cull_disabled): розетки листвы, пряди и лапы — листы.
Кроны крупно (SPECIES, с 30.11): берёза, сосна, ель с 28 и 14 м той же камерой игры, нацеленной на крону, соседи
спрятаны — кадры art/out/trees/trees_look_sp_*.png для листов «образец — наше» (art/reference/trees/, только
локально: образцы чужие); --no-species — без них.
Материал — цвет вершин × лист (vgeo.make_material_tex), цвет вершин заранее делится на vbark.MEAN, как у построек;
фильтр текстур — анизотропия 16× (визуальный стиль §5). --flat — только цвет вершин (так снят лист «до»:
у старых деревьев не было развёртки).
Числа — art/out/trees/trees_look.json: треугольники по породам и сезонам против бюджета, вершины, время сборки,
веса ветра (mb.wind), повтор по зерну (то же зерно — та же сетка; осень меняет только цвет), лист коры (точки, вес
PNG, видеопамять).
Запуск из корня проекта:
  blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/trees_look.py -- --out art/out/trees --previews art/previews
"""
import argparse
import json
import math
import os
import sys
import time

sys.dont_write_bytecode = True   # не писать __pycache__ в art/blender
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402

import vgeo as g  # noqa: E402
import vlook  # noqa: E402
import vbuild  # noqa: E402
import vtrees  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--out", default="art/out/trees")
ap.add_argument("--previews", default="art/previews")
ap.add_argument("--tex", default="art/out/tex", help="куда собрать лист коры и листвы (vbark)")
ap.add_argument("--name", default="trees_look", help="имя листа и чисел (лист «до» — trees_look_before)")
ap.add_argument("--res", default="512x288", help="кадр листа")
ap.add_argument("--samples", type=int, default=32)
ap.add_argument("--crop", type=int, default=4, help="во сколько раз крупнее снимать кадры строки «без мыла»")
ap.add_argument("--flat", action="store_true", help="только цвет вершин, без листа коры")
ap.add_argument("--no-render", action="store_true", help="только числа, без кадров")
ap.add_argument("--no-species", action="store_true", help="без крупных кадров крон для листов «образец — наше»")
A = ap.parse_args(g.script_args())
RES = tuple(int(v) for v in A.res.split("x"))

YAW = -20.0                                         # поворот камеры игры по умолчанию
EX = (math.cos(math.radians(YAW)), math.sin(math.radians(YAW)))      # вдоль ряда: поперёк взгляда
TOWARD = (math.sin(math.radians(YAW)), -math.cos(math.radians(YAW)))  # к камере

# порода, подпись, место вдоль ряда (м), высота (м), зерно, бюджет треугольников
ROW = [
    ("birch", "берёза", -21.0, 24.0, 11, 4000),
    ("pine", "сосна", -11.5, 28.0, 12, 4000),
    ("spruce", "ель", -2.0, 26.0, 13, 4000),
    ("rowan", "рябина", 7.0, 5.5, 14, 2500),
    ("bush", "куст", 11.0, 1.8, 15, 1200),
    ("birch", "молодая берёза", 14.5, 7.0, 16, 2500),
]
OAK = ("oak", "дуб", -40.0, 22.0, 17, 4000)          # в стороне от ряда: свой ряд кадров (строка 5)
ALL = ROW + [OAK]
FIGURE_AT = (9.0, 1.3)                               # место вдоль ряда и шаг к камере
SEASONS = [("summer", "лето", "day", "#759A52"),
           ("autumn", "осень", "day", "#8C9455"),
           ("winter", "зима", "winter", "#EEF3F7")]


def at(s, toward=0.0, z=0.0):
    return (EX[0] * s + TOWARD[0] * toward, EX[1] * s + TOWARD[1] * toward, z)


VIEWS = [("70", "70 м, весь ряд", dict(target=at(-3.5, 0.0, 10.0), dist=70.0, yaw=YAW)),
         ("28", "28 м, большие деревья", dict(target=at(-11.5, 0.0, 2.0), dist=28.0, yaw=YAW)),
         ("14", "14 м, рябина, куст, молодая берёза", dict(target=at(10.5, 0.0, 2.5), dist=14.0, yaw=YAW))]
CROPS = [("birch", "14 м, кора берёзы, точка как в игре", dict(target=at(-21.0, 0.6, 2.2), dist=14.0, yaw=YAW)),
         ("pine", "14 м, кора сосны, точка как в игре", dict(target=at(-11.5, 0.6, 2.2), dist=14.0, yaw=YAW)),
         ("rowan", "14 м, рябина, точка как в игре", dict(target=at(7.0, 0.8, 3.2), dist=14.0, yaw=YAW))]
# Кроны крупно — для листов «образец — наше» (art/reference/trees/, в git не идут): камера игры с 28 и 14 м
# (тот же наклон и угол зрения), только нацелена на крону, а не на землю; соседние деревья спрятаны.
# номер дерева в ROW, сезон, расстояние, высота цели — доля роста дерева
SPECIES = [(0, "summer", 28.0, 0.66), (0, "summer", 14.0, 0.72), (0, "winter", 28.0, 0.66), (0, "autumn", 28.0, 0.66),
           (1, "summer", 28.0, 0.82), (1, "summer", 14.0, 0.86), (1, "winter", 28.0, 0.82),
           (2, "summer", 28.0, 0.50), (2, "summer", 14.0, 0.62), (2, "winter", 28.0, 0.50),
           (3, "summer", 14.0, 0.55), (6, "summer", 28.0, 0.50), (6, "summer", 14.0, 0.40), (6, "winter", 28.0, 0.50)]
OAK_VIEWS = [("summer", "дуб, лето, 28 м"), ("autumn", "дуб, осень, 28 м"), ("winter", "дуб, зима, 28 м")]
SP_RES = (768, 432)


def wind_stats(mb):
    w = getattr(mb, "wind", None)
    if w is None:
        return dict(есть=False)
    ok = len(w) == len(mb.V) and all(len(t) == 4 and all(0.0 <= c <= 1.0 for c in t) for t in w)
    out = dict(есть=True, по_вершине=len(w) == len(mb.V), в_пределах_0_1=ok,
               карточек_вершин=sum(1 for t in w if t[3] > 0.5))
    for k, name in enumerate(("sway", "flutter", "phase")):
        vals = [t[k] for t in w]
        out[name] = dict(min=round(min(vals), 3), max=round(max(vals), 3), mean=round(sum(vals) / len(vals), 3))
    out["phase"]["разных"] = len({round(t[2], 3) for t in w})
    low = [t[0] for p, t in zip(mb.V, w) if p.z < 0.3]
    out["sway_у_земли_max"] = round(max(low), 3) if low else None
    return out


def crop_frame(big, path, res):
    a = g.load_png(big)
    h, w = a.shape[:2]
    y0, x0 = (h - res[1]) // 2, (w - res[0]) // 2
    g.save_png_full(a[y0:y0 + res[1], x0:x0 + res[0]], path)
    os.remove(big)


def main():
    t_all = time.perf_counter()
    os.makedirs(A.out, exist_ok=True)
    os.makedirs(A.previews, exist_ok=True)
    g.fresh_scene()
    try:                                            # анизотропия 16× и в превью (визуальный стиль §5)
        bpy.context.preferences.system.anisotropic_filter = "FILTER_16"
    except Exception:
        pass
    num = dict(about="Проба «Деревья живые»: art/blender/trees_look.py, деревья — art/blender/vtrees.py",
               name=A.name, trees=[], frames=[], budget_ok=True)
    if A.flat:
        mat = g.make_material("mat_vcol_tree", rough=0.95)
        mean = 1.0
    else:
        import vbark
        sheet = vbark.build_sheet(A.tex)
        num["bark_sheet"] = {k: v for k, v in sheet.items() if k not in ("col", "nrm")}
        num["bark_sheet"]["files"] = [os.path.basename(sheet["col"]), os.path.basename(sheet["nrm"])]
        mat = vtrees.leaf_material("mat_tree_bark", sheet["col"], sheet["nrm"], rough=0.92)
        mean = vbark.MEAN
        num["bark_sheet"]["support_self_test"] = vtrees.self_test() or "ловит"
    snow = g.snow_material(mat, mat.name + "_snow")
    for m in (mat, snow):                           # как в игре (tree_wind: cull_disabled): листья — листы,
        m.use_backface_culling = False              # их изнанку видно
    sets = {}
    t_build = 0.0
    for season, s_title, _, _ in SEASONS:
        objs = []
        for i, (kind, label, s, H, seed, budget) in enumerate(ALL):
            x, y, _ = at(s)
            t0 = time.perf_counter()
            mb = vtrees.build(kind, x, y, H, seed, season=season)
            dt = time.perf_counter() - t0
            t_build += dt
            tris = mb.tris()
            ok = tris <= budget
            num["budget_ok"] &= ok
            sup = vtrees.support_problems(mb)
            num["budget_ok"] &= not sup
            num["trees"].append(dict(kind=kind, label=label, season=season, H=H, seed=seed, triangles=tris,
                                     vertices=len(mb.V), budget=budget, budget_ok=ok, build_ms=round(dt * 1000, 1),
                                     cards=len(mb.cards), support=sup or "в порядке", wind=wind_stats(mb)))
            print("TREE %-15s %-7s tris=%5d / %d  verts=%5d  %.0f ms" % (label, season, tris, budget, len(mb.V), dt * 1000))
            if mean != 1.0:                         # лист в среднем темнит до MEAN: цвет вершин заранее светлее
                mb.C = [tuple(c / mean for c in col) for col in mb.C]
            ob = g.make_object("tree_%s_%d" % (season, i), mb, snow if season == "winter" else mat, uv=not A.flat)
            if not A.flat:
                vtrees.set_normals(ob, mb)
            objs.append(ob)
        sets[season] = objs
    num["build_seconds_all"] = round(t_build, 3)

    # повтор: то же зерно — та же сетка; осень — та же форма, другой цвет
    rep = []
    for kind, label, s, H, seed, _ in ALL:
        x, y, _ = at(s)
        a = g.geom_hashes([vtrees.build(kind, x, y, H, seed, season="summer")])
        b = g.geom_hashes([vtrees.build(kind, x, y, H, seed, season="summer")])
        c = g.geom_hashes([vtrees.build(kind, x, y, H, seed, season="autumn")])
        rep.append(dict(label=label, same_seed_same_mesh=a == b, autumn_same_shape=a[0] == c[0],
                        autumn_other_color=a[1] != c[1]))
    num["repeat"] = rep

    if not A.no_render:
        fx, fy, _ = at(FIGURE_AT[0], FIGURE_AT[1])
        vbuild.figure(location=(fx, fy, 0.0), rot_deg=YAW, pose="anm_stand-loop")
        init = os.path.join(A.out, "_init.png")      # земля, небо и солнце — малым кадром render_png
        g.render_png(init, res=(64, 36), engine="eevee", samples=1, game=VIEWS[0][2])
        os.remove(init)
        ground = bpy.data.materials["mat_ground"].node_tree.nodes["Principled BSDF"]
        t_r = time.perf_counter()
        paths = []

        def show(season, look, gcol):
            for s2, objs in sets.items():
                for o in objs:
                    o.hide_render = (s2 != season) or o is objs[-1]          # дуб — только в своём ряду
            gc = g.lin(g.hexs(gcol))
            ground.inputs["Base Color"].default_value = (gc[0], gc[1], gc[2], 1.0)
            vlook.apply(look)

        for season, s_title, look, gcol in SEASONS:
            show(season, look, gcol)
            for vk, vtitle, vp in VIEWS:
                path = os.path.join(A.out, "%s_%s_%s.png" % (A.name, season, vk))
                g.render_png(path, res=RES, engine="eevee", samples=A.samples, game=vp)
                paths.append(path)
                num["frames"].append(dict(n=len(paths), season=s_title, view=vtitle, file=os.path.basename(path)))
        if not A.flat:
            show(*[(s, lk, gc) for s, _, lk, gc in SEASONS if s == "summer"][0])
            big_res = (RES[0] * A.crop, RES[1] * A.crop)
            for ck, ctitle, vp in CROPS:
                big = os.path.join(A.out, "%s_crop_%s_big.png" % (A.name, ck))
                path = os.path.join(A.out, "%s_crop_%s.png" % (A.name, ck))
                g.render_png(big, res=big_res, engine="eevee", samples=A.samples, game=vp)
                crop_frame(big, path, RES)
                paths.append(path)
                mm = 1000.0 * 2.0 * vp["dist"] * math.tan(math.radians(15.0)) / big_res[1]
                num["frames"].append(dict(n=len(paths), season="лето", view=ctitle, mm_per_px=round(mm, 1),
                                          file=os.path.basename(path)))
        for season, vtitle in OAK_VIEWS:                    # строка 5: дуб
            show(*[(s2, lk, gc) for s2, _, lk, gc in SEASONS if s2 == season][0])
            for o in sets[season]:
                o.hide_render = o is not sets[season][-1]
            path = os.path.join(A.out, "%s_oak_%s.png" % (A.name, season))
            g.render_png(path, res=RES, engine="eevee", samples=A.samples,
                         game=dict(target=at(OAK[2], 0.0, 0.42 * OAK[3]), dist=28.0, yaw=YAW))
            paths.append(path)
            num["frames"].append(dict(n=len(paths), season=season, view=vtitle, file=os.path.basename(path)))
        if not A.no_species:
            num["species_frames"] = []
            for idx, season, dist, zf in SPECIES:
                kind, label, s, H = ALL[idx][:4]
                show(*[(s2, lk, gc) for s2, _, lk, gc in SEASONS if s2 == season][0])
                for o in sets[season]:
                    o.hide_render = o is not sets[season][idx]
                vp = dict(target=at(s, 0.0, zf * H), dist=dist, yaw=YAW)
                path = os.path.join(A.out, "%s_sp_%s_%s_%d.png" % (A.name, kind, season, dist))
                g.render_png(path, res=SP_RES, engine="eevee", samples=A.samples, game=vp)
                num["species_frames"].append(dict(kind=kind, label=label, season=season, dist=dist,
                                                  file=os.path.basename(path)))
        sheet_png = os.path.join(A.previews, A.name + ".png")
        info = g.compose_png(paths, len(VIEWS), sheet_png, full=True)
        num["sheet"] = dict(path=sheet_png, bytes=info["bytes"], under_2mb=info["bytes"] <= 2 * 1024 * 1024,
                            cols=len(VIEWS), frame=list(RES))
        num["render_seconds"] = round(time.perf_counter() - t_r, 1)
        print("SHEET", sheet_png, info["bytes"], "bytes")
    num["seconds"] = round(time.perf_counter() - t_all, 1)
    jp = os.path.join(A.out, A.name + ".json")
    with open(jp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(num, fh, ensure_ascii=False, indent=1)
    print("JSON", jp, "budget_ok" if num["budget_ok"] else "BUDGET OVER")


main()
