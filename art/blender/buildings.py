"""Облик построек: три варианта по истории на постройку и превью для страницы выбора (заявка «облик построек
и выбор», 30.11.2026). Стройку по кускам и GLB делают потом — только для выбранного варианта.

blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/buildings.py -- --only barn
    [--seed 1] [--no-render] [--out art/out/buildings] [--page art/previews/buildings]

Постройка — файл bld_<id>.py рядом: NAME, LOT = (W, D) м участка, VARIANTS — список из трёх словарей:
title, src (откуда по истории, с пометкой), build(rng, wood, props) -> info. build кладёт дерево в wood
(фактура дерева, как у избы), предметы — в props (цвет вершин) и возвращает числа; info["facts"] — строка
размеров для страницы, info["figure"] = (x, y, поворот°) — где встанет фигурка 1,70 м. Середина участка —
(0, 0), вход — к камере (−Y), конёк вдоль X, если вариант не повернул его сам.
Сборка варианта: затенение (земля и все сетки вместе), двор — бурая земля под участком, фигурка аниматора,
два кадра камерой игры: <id>_vN.png с 28 м и <id>_vN_close.png с 14 м (vbuild.preview_pair). Числа —
<out>/<id>.json, строки страницы — <page>/data/<id>.js (страница читает их сама).
Проверки — «мимо», выход 1: у сеток есть рёбра не у двух граней; объём дерева не 0,75…1,05 от оценки по брёвнам
и доскам; стены и площадки (ниже 1,2 м) выходят за участок больше чем на 0,8 м; кадр тяжелее 220 КБ; бревно или
доска не кровли выше низа кровли над ними (физика, «ничто не проходит сквозь другое»): правило построителя
vroof.trim_under_roof стёсывает их по скату на 1,5 см ниже, проверка vroof.through_roof после него — ноль.
"""
import argparse
import importlib
import json
import os
import random
import re
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bpy            # noqa: E402

import vbuild         # noqa: E402
import vcloth         # noqa: E402
import vgeo as g      # noqa: E402
import vroof          # noqa: E402
import woodtex as wt  # noqa: E402

ORDER = ["barn", "woodcutters", "carpentry", "gumno", "mill", "bakery", "fishery", "hunters", "foragers", "garden",
         "healer"]
TEX_DIR = os.path.join(HERE, "..", "out", "tex")
TEX = ("wood_g050_col.png", "wood_g050_nrm.png")
YARD = "#9C7C58"                           # земля и дорога (визуальный стиль): двор — бурая земля
MAX_PNG = 220_000
LOT_TOL, LOW_Z = 0.8, 1.2
CLOTH = {}


def yard(lot, margin=0.5):
    """Двор — плоская бурая земля под участком, чуть выше травы."""
    W, D = lot[0] + 2 * margin, lot[1] + 2 * margin
    me = bpy.data.meshes.new("yard")
    me.from_pydata([(-W / 2, -D / 2, 0.004), (W / 2, -D / 2, 0.004), (W / 2, D / 2, 0.004), (-W / 2, D / 2, 0.004)],
                   [], [(0, 1, 2, 3)])
    m = bpy.data.materials.new("mat_yard")
    try:
        m.use_nodes = True
    except Exception:
        pass
    b = m.node_tree.nodes["Principled BSDF"]
    c = g.lin(g.hexs(YARD))
    b.inputs["Base Color"].default_value = (c[0], c[1], c[2], 1.0)
    b.inputs["Roughness"].default_value = 1.0
    me.materials.append(m)
    ob = bpy.data.objects.new("yard", me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def bbox(mb, zmax=None):
    pts = [v for v in mb.V if zmax is None or v.z < zmax]
    if not pts:
        return None
    return [min(v.x for v in pts), max(v.x for v in pts), min(v.y for v in pts), max(v.y for v in pts),
            min(v.z for v in pts), max(v.z for v in pts)]


def build_variant(bid, mod, i, var, seed, page_dir, render):
    g.fresh_scene()
    rng = random.Random(seed * 1000 + i * 17 + 5)
    wood, props = g.MB(salt=seed * 100 + i), g.MB(salt=seed * 100 + i + 50)
    props.cloth, props.wood = g.MB(salt=seed * 100 + i + 70), wood      # ткань и деревянные предметы (vprops)
    cloth = props.cloth
    wood.rec = []                        # куски с ролями (vsrub): кровлю отличить от стен для правила построителя
    t0 = time.perf_counter()
    info = var["build"](rng, wood, props)
    # Правило построителя (физика, слово владельца 30.11): бревно и доска не кровли — ниже низа кровли над ними на
    # 1,5 см; концы брёвен под свесом стёсаны по скату. Грани — по доскам с ролью «кровля» (vroof).
    faces = vroof.faces_from_pieces([dict(pts=wood.V[pc["v0"]:pc["v1"]], what="доска") for pc in wood.rec
                                     if pc["role"] in vroof.ROOF_STAGES and pc["kind"] == "board"])
    skip = {k for k, pc in enumerate(wood.rec) if pc["role"] in vroof.ROOF_STAGES}
    trim_n, trim_deep = vroof.trim_under_roof(wood.V, wood.P, skip, faces)
    left = vroof.through_roof(wood.V, wood.P, skip, faces)
    name = "%s_v%d" % (bid, i + 1)
    facts = re.sub(r"(\d)\.(\d)", r"\1,\2", info.get("facts", ""))     # дроби по-русски, с запятой
    rep = dict(title=var["title"], src=var["src"], facts=facts,
               under_roof=dict(trimmed_vertices=trim_n, deepest_m=round(trim_deep, 3), left=len(left),
                               roof_faces=len(faces)),
               tris_wood=wood.tris(), tris_props=props.tris() + cloth.tris(),
               bad_edges=[g.manifold_errors(wood), (g.manifold_errors(props) if props.V else 0)
                          + (g.manifold_errors(cloth) if cloth.V else 0)])
    if info.get("vol_est"):
        rep["vol_ratio"] = round(g.signed_volume(wood) / info["vol_est"], 3)
    bw, bp = bbox(wood, LOW_Z), bbox(props) or bbox(cloth)
    rep["low_bbox_m"] = [round(x, 2) for x in bw] if bw else None
    rep["props_bbox_m"] = [round(x, 2) for x in bp] if bp else None
    rep["top_m"] = round(max(v.z for v in wood.V), 2)
    if isinstance(info.get("log_m"), float):
        info["log_m"] = round(info["log_m"], 2)
    for k in ("logs", "boards", "log_m", "ridge_m", "wall_top_m", "stulya", "posts", "length_m", "seni_clear_m",
              "seni_open_h_m", "deck_m", "steps", "porch", "shegla_m", "vymostka_planks"):
        if info.get(k) is not None:
            rep[k] = info[k]
    groups = [m for m in (wood, props, cloth) if m.V]
    ao = dict(zip([id(m) for m in groups], g.bake_ao(groups, samples=24, max_dist=1.1)))
    g.apply_ao(wood, ao[id(wood)], floor=0.42, grad=0.10, zref=5.0)
    for m in (props, cloth):
        if m.V:
            g.apply_ao(m, ao[id(m)], floor=0.50, grad=0.0, zref=2.0)
    wood.C = [tuple(x / wt.MEAN for x in c) for c in wood.C]       # лист фактуры в среднем — MEAN
    cloth.C = [tuple(x / vcloth.MEAN for x in c) for c in cloth.C]
    mat = g.make_material_tex("mat_wood_grain", os.path.join(TEX_DIR, TEX[0]), os.path.join(TEX_DIR, TEX[1]))
    g.make_object(name + "_wood", wood, mat, uv=True)
    if props.V:
        g.make_object(name + "_props", props, g.make_material("mat_props"))
    if cloth.V:
        sh = CLOTH["bast"]
        g.make_object(name + "_cloth", cloth, g.make_material_tex("mat_cloth_bast", sh["col"], sh["nrm"]), uv=True)
    yard(mod.LOT)
    fx, fy, frot = info.get("figure", (-mod.LOT[0] / 2 + 0.8, -mod.LOT[1] / 2 - 0.6, -25.0))
    vbuild.figure((fx, fy, 0.0), rot_deg=frot)
    rep["build_s"] = round(time.perf_counter() - t0, 2)
    if render:
        t1 = time.perf_counter()
        pr = vbuild.preview_pair(name, (0.0, 0.0), page_dir, close_target=(0.0, -1.0))
        rep["png_bytes"] = pr["bytes"]
        rep["render_s"] = round(time.perf_counter() - t1, 2)
    return name, rep


def checks(bid, mod, rep):
    bad = []
    if any(rep["bad_edges"]):
        bad.append("рёбра не у двух граней: %s" % rep["bad_edges"])
    if rep["under_roof"]["left"]:
        bad.append("сквозь кровлю кусков: %d" % rep["under_roof"]["left"])
    if "vol_ratio" in rep and not 0.75 <= rep["vol_ratio"] <= 1.05:
        bad.append("объём дерева %.3f от оценки" % rep["vol_ratio"])
    W, D = mod.LOT
    b = rep["low_bbox_m"]
    if b and (b[0] < -W / 2 - LOT_TOL or b[1] > W / 2 + LOT_TOL or b[2] < -D / 2 - LOT_TOL or b[3] > D / 2 + LOT_TOL):
        bad.append("стены и площадки за участком %s×%s м: %s" % (W, D, b[:4]))
    for nb in rep.get("png_bytes", []):
        if nb > MAX_PNG:
            bad.append("кадр %d байт > %d" % (nb, MAX_PNG))
    return bad


def write_page_data(page_dir, bid, entries):
    os.makedirs(os.path.join(page_dir, "data"), exist_ok=True)
    path = os.path.join(page_dir, "data", bid + ".js")
    with open(path, "w", encoding="utf-8") as f:
        f.write("// Пишет art/blender/buildings.py — руками не править.\n")
        f.write("window.BUILDING_VARIANTS = window.BUILDING_VARIANTS || {};\n")
        f.write("window.BUILDING_VARIANTS[%s] = %s;\n" % (json.dumps(bid), json.dumps(entries, ensure_ascii=False,
                                                                                         indent=1)))
    return path


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--no-render", dest="render", action="store_false")
    ap.add_argument("--out", default=os.path.join(HERE, "..", "out", "buildings"))
    ap.add_argument("--page", default=os.path.join(HERE, "..", "previews", "buildings"))
    A = ap.parse_args(argv)
    for t in TEX:
        if not os.path.exists(os.path.join(TEX_DIR, t)):
            raise SystemExit("нет листа фактуры %s — собрать главной командой избы (art/README.md)" % t)
    CLOTH["bast"] = vcloth.build_sheet(TEX_DIR, "bast")                # лист рогожи для кулей
    ids = [x for x in A.only.split(",") if x] or ORDER
    os.makedirs(A.out, exist_ok=True)
    verdict = []
    for bid in ids:
        try:
            mod = importlib.import_module("bld_" + bid)
        except ModuleNotFoundError:
            print("BUILD", bid, "нет файла bld_%s.py — пропуск" % bid)
            continue
        assert len(mod.VARIANTS) == 3, "у постройки должно быть три варианта"
        entries, reps = [], {}
        for i, var in enumerate(mod.VARIANTS):
            name, rep = build_variant(bid, mod, i, var, A.seed, A.page, A.render)
            bad = checks(bid, mod, rep)
            rep["verdict"] = "в порядке" if not bad else "мимо: " + "; ".join(bad)
            if bad:
                verdict.append("%s: %s" % (name, "; ".join(bad)))
            reps[name] = rep
            print("VARIANT", name, json.dumps(rep, ensure_ascii=False))
            entries.append(dict(title=var["title"], src=var["src"], facts=rep["facts"], img=name + ".png",
                                close=name + "_close.png"))
            if getattr(mod, "CHOSEN", None) == i + 1:
                entries[-1]["chosen"] = True              # выбран владельцем — метка на странице
        with open(os.path.join(A.out, bid + ".json"), "w", encoding="utf-8") as f:
            json.dump(dict(id=bid, name=mod.NAME, lot_m=list(mod.LOT), seed=A.seed, variants=reps), f,
                      ensure_ascii=False, indent=1)
        if A.render:
            print("PAGE", write_page_data(A.page, bid, entries))
    print("VERDICT", "в порядке" if not verdict else "мимо: " + " | ".join(verdict))
    if verdict:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
