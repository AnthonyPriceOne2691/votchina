"""Проба «Blender без окна»: гладкое бревно -> затенение в вершинах -> GLB + PNG + числа.

Запуск из корня проекта, одной командой:
  blender -b --python-exit-code 1 -P art/blender/log_probe.py -- --seed 1 --out art/out --previews art/previews
Пишет в --out: log_probe_s<зерно>.glb и .json (числа и хэши для проверки повтора); в --previews — превью
log_probe_s<зерно>.png и _cap.png лёгким PNG без метаданных.
Ключи: --no-render (без картинки), --engine eevee|workbench|cycles.
"""
import argparse
import json
import os
import random
import sys
import time

sys.dont_write_bytecode = True       # не писать __pycache__ в art/blender
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vgeo as g  # noqa: E402

T0 = time.perf_counter()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", default="art/out")
    ap.add_argument("--previews", default="art/previews")
    ap.add_argument("--length", type=float, default=3.2)
    ap.add_argument("--radius", type=float, default=0.17)
    ap.add_argument("--segs", type=int, default=20)
    ap.add_argument("--engine", default="eevee")
    ap.add_argument("--no-render", action="store_true")
    A = ap.parse_args(g.script_args())
    os.makedirs(A.out, exist_ok=True)
    tag = "log_probe_s%d" % A.seed

    g.fresh_scene()
    mat = g.make_material("mat_vcol_wood")
    rng = random.Random(A.seed * 1000003 + 7)
    L, r = A.length, A.radius
    light, dark, end = g.hexs(g.PAL["wood_light"]), g.hexs(g.PAL["wood_dark"]), g.hexs(g.PAL["end_grain"])
    side = g.mixs(light, dark, rng.uniform(0.0, 0.3))

    mb = g.MB()
    # бревно лежит вдоль X, низ касается земли (z=0), начало координат — под центром
    g.add_log(mb, (-L / 2, 0, r), (L / 2, 0, r), r, rng, segs=A.segs,
              profile=((0.0, 0.70), (0.02, 0.88), (0.05, 0.97), (0.09, 1.0)),
              mids=[L * k / 8 for k in range(1, 8)], taper=0.05, wobble=0.010, sag=0.012, lump=0.03,
              col_side=side, col_end=end, col_heart=g.mixs(dark, end, 0.25),
              col_ring=g.mixs(dark, end, 0.35), cap_rings=3, dome=0.012)
    checks = dict(manifold_bad_edges=g.manifold_errors(mb), signed_volume_m3=round(g.signed_volume(mb), 5))
    hp, _ = g.geom_hashes([mb])
    t1 = time.perf_counter()
    ao = g.bake_ao([mb], samples=48, max_dist=0.9)[0]
    g.apply_ao(mb, ao, floor=0.40, zref=0.4, grad=0.10)
    t2 = time.perf_counter()
    hp, hc = g.geom_hashes([mb])
    root = g.make_root("prop_log_probe")
    ob = g.make_object("prop_log_probe_mesh", mb, mat, root)
    glb = os.path.join(A.out, tag + ".glb")
    g.export_glb(glb, [root, ob])
    t3 = time.perf_counter()
    info = g.glb_info(glb)
    xs, ys, zs = ([p[i] for p in mb.V] for i in range(3))
    stats = dict(
        seed=A.seed, vertices=len(mb.V), faces=len(mb.F), triangles=mb.tris(),
        bbox_m=[round(max(xs) - min(xs), 3), round(max(ys) - min(ys), 3), round(max(zs) - min(zs), 3)],
        hash_positions_faces=hp, hash_vertex_colors=hc,
        ao_min=round(min(ao), 3), ao_max=round(max(ao), 3),
        color_min=round(min(min(c) for c in mb.C), 4), color_max=round(max(max(c) for c in mb.C), 4),
        checks=checks, glb=info,
        seconds=dict(geometry=round(t1 - T0, 2), ao=round(t2 - t1, 2), export=round(t3 - t2, 2)))
    if not A.no_render:
        os.makedirs(A.previews, exist_ok=True)
        png = os.path.join(A.previews, tag + ".png")
        g.render_png(png, target=(0.3, 0, 0.12), half_width=2.5, az=72.0, el=55.0, res=(900, 560),
                     engine=A.engine, samples=32, small=True)
        # крупный план торца: годичные кольца и скругление
        g.render_png(os.path.join(A.previews, tag + "_cap.png"), target=(L / 2, 0, r), half_width=0.5, az=72.0,
                     el=40.0, res=(640, 400), engine=A.engine, samples=32, small=True)
        stats["seconds"]["render"] = round(time.perf_counter() - t3, 2)
        stats["png_bytes"] = os.path.getsize(png)
    stats["seconds"]["total_in_blender"] = round(time.perf_counter() - T0, 2)
    with open(os.path.join(A.out, tag + ".json"), "w") as fh:
        json.dump(stats, fh, indent=1, ensure_ascii=False)
    print("LOG_PROBE", json.dumps(stats, ensure_ascii=False))


main()
