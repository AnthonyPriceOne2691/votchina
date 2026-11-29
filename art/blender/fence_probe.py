import sys; sys.dont_write_bytecode = True  # noqa: E401,E702  первой строкой: не писать __pycache__ в art/blender
# Проба тына и мостовой (art/blender/vfence.py): угол двора — тын буквой Г (8 и 12 м) с воротами 2,6 м,
# вдоль него мостовая 16 м по пологой дуге (радиус 45 м). Затенение лучами (земля участвует), GLB,
# json чисел и проверок, превью: 1 — камера игры, 2 — крупно и ниже.
# Запуск из корня проекта, одной командой:
#   blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/fence_probe.py -- --seed 1 --out art/out/fence --previews art/previews
# Пишет: <out>/fence_probe.glb, <out>/fence_probe.json, кадры <out>/frame_game.png и frame_close.png;
# <previews>/fence_probe.png (лёгкий PNG без метаданных). Одно зерно — побайтно те же GLB и превью.
# Проверка не прошла (открытые рёбра, вывернутый кусок, развёртка мимо полос листа, бюджет, высота
# настила) — json всё равно пишется, а скрипт падает с кодом 1.
import argparse
import json
import math
import os
import random
import time

T_START = time.perf_counter()
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vgeo as g  # noqa: E402
import vfence as vf  # noqa: E402

BUDGET = dict(tyn=600, mostovaya=700)     # треугольников на метр, потолок из задания техарта
DECK = (0.15, 0.20)                       # верх настила над землёй, м (разведка 4 — 01)


def piece_volumes(mb):
    """Объём каждого куска (номер куска — mb.P), от его первой вершины, двойной точностью."""
    org, vol = {}, {}
    for i, pid in enumerate(mb.P):
        if pid not in org:
            org[pid] = (mb.V[i].x, mb.V[i].y, mb.V[i].z)
    for f in mb.F:
        pid = mb.P[f[0]]
        ox, oy, oz = org[pid]
        P = [(mb.V[i].x - ox, mb.V[i].y - oy, mb.V[i].z - oz) for i in f]
        a, acc = P[0], 0.0
        for k in range(1, len(P) - 1):
            b, c = P[k], P[k + 1]
            acc += (a[0] * (b[1] * c[2] - b[2] * c[1]) + a[1] * (b[2] * c[0] - b[0] * c[2])
                    + a[2] * (b[0] * c[1] - b[1] * c[0]))
        vol[pid] = vol.get(pid, 0.0) + acc / 6.0
    return vol


def uv_band_errors(mb):
    """Грани, у которых развёртка вылезла из своей полосы листа фактуры (брёвна / доски / торцы)."""
    bad = 0
    for uv in mb.UV:
        bands = set()
        for _, v in uv:
            top = 1.0 - v
            bands.add(-1 if not 0.0 <= top <= 1.0 else (0 if top < 0.5 else (1 if top < 0.75 else 2)))
        bad += len(bands) != 1 or -1 in bands
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", default="art/out/fence")
    ap.add_argument("--previews", default="art/previews")
    ap.add_argument("--preview", default="fence_probe.png")
    ap.add_argument("--ao-samples", dest="ao_samples", type=int, default=32)
    ap.add_argument("--no-render", dest="no_render", action="store_true")
    A = ap.parse_args(g.script_args())
    os.makedirs(A.out, exist_ok=True)
    os.makedirs(A.previews, exist_ok=True)
    g.fresh_scene()
    sec = {}

    t = time.perf_counter()
    mt, mm = g.MB(A.seed * 101 + 1), g.MB(A.seed * 101 + 2)
    tyn_pts = [(0.0, 8.0), (0.0, 0.0), (12.0, 0.0)]      # двор — слева по ходу линии (север и восток)
    tyn = vf.add_tyn(mt, tyn_pts, random.Random(A.seed * 1000003 + 11), height=2.2, gate=(1, 0.4, 2.6))
    Rr, Ls = 45.0, 16.0                                  # дуга: середина в 2,4 м от тына, концы ближе
    most_pts = []
    for k in range(9):
        th = (k / 8 - 0.5) * Ls / Rr
        most_pts.append((round(5.0 + Rr * math.sin(th), 4), round(-2.4 + Rr * (1 - math.cos(th)), 4)))
    most = vf.add_mostovaya(mm, most_pts, random.Random(A.seed * 1000003 + 22), width=2.2)
    sec["geometry"] = round(time.perf_counter() - t, 2)

    groups = [mt, mm]
    bad = [g.manifold_errors(m) for m in groups]
    vols = [piece_volumes(m) for m in groups]
    mixed = sum(sum(1 for f in m.F if len({m.P[i] for i in f}) > 1) for m in groups)
    uvbad = sum(uv_band_errors(m) for m in groups)
    vmin = min(min(v.values()) for v in vols)

    t = time.perf_counter()
    ao = g.bake_ao(groups, samples=A.ao_samples, max_dist=1.1)
    for m, k in zip(groups, ao):
        g.apply_ao(m, k, floor=0.42, grad=0.10, zref=2.5)
    sec["ao"] = round(time.perf_counter() - t, 2)
    hpos, hcol = g.geom_hashes(groups)

    t = time.perf_counter()
    mat = g.make_material("mat_vcol_wood")
    root = g.make_root("fence_probe")
    objs = [root, g.make_object("fence_probe_tyn", mt, mat, root, uv=True),
            g.make_object("fence_probe_mostovaya", mm, mat, root, uv=True)]
    glb = os.path.join(A.out, "fence_probe.glb")
    g.export_glb(glb, objs, tex=True)
    info = g.glb_info(glb)
    sec["export"] = round(time.perf_counter() - t, 2)

    pinfo = None
    if not A.no_render:
        t = time.perf_counter()
        f1, f2 = os.path.join(A.out, "frame_game.png"), os.path.join(A.out, "frame_close.png")
        g.render_png(f1, target=(5.8, 1.1, 0.4), half_width=9.0, az=24.0, el=55.0, res=(792, 446),
                     ground_col="#7F6448")       # земля города — бурая (vground: earth_dark), не трава
        g.render_png(f2, target=(3.0, -0.6, 0.9), half_width=4.6, az=30.0, el=22.0, res=(792, 446))
        pinfo = g.compose_png([f1, f2], 2, os.path.join(A.previews, A.preview))
        sec["render"] = round(time.perf_counter() - t, 2)
    sec["total"] = round(time.perf_counter() - T_START, 2)

    tt, tm = mt.tris(), mm.tris()
    tyn_pm = tt / tyn["length_m"]
    most_pm = tm / most["length_m"]
    checks = dict(
        manifold_bad_edges_0=sum(bad) == 0,
        min_piece_volume_positive=vmin > 0,
        faces_in_one_piece=mixed == 0,
        uv_in_sheet_bands=uvbad == 0,
        tyn_tris_per_m_in_budget=tyn_pm <= BUDGET["tyn"],
        mostovaya_tris_per_m_in_budget=most_pm <= BUDGET["mostovaya"],
        deck_top_in_15_20_cm=most["deck_top_m"] is not None and DECK[0] <= most["deck_top_m"][0]
        and most["deck_top_m"][1] <= DECK[1],
        glb_triangles_match=info["triangles"] == tt + tm,
        glb_vertex_colors=info["vertex_colors_in_every_primitive"],
    )
    doc = dict(
        seed=A.seed,
        scene="угол двора: тын буквой Г 8 + 12 м, ворота 2,6 м на отрезке 12 м; мостовая 16 м по дуге R 45 м",
        tyn=dict(tyn, points=tyn_pts, triangles=tt, vertices=len(mt.V), tris_per_m=round(tyn_pm, 1),
                 tris_per_m_without_gate=round(tt / (tyn["length_m"] - tyn["gate_m"]), 1)),
        mostovaya=dict(most, points=most_pts, triangles=tm, vertices=len(mm.V), tris_per_m=round(most_pm, 1)),
        triangles_total=tt + tm,
        budget_tris_per_m=BUDGET,
        glb=info,
        manifold_bad_edges=sum(bad),
        min_piece_volume_m3=round(vmin, 6),
        pieces=[len(v) for v in vols],
        faces_mixing_pieces=mixed,
        uv_band_errors=uvbad,
        ao_min=round(min(min(k) for k in ao), 3),
        ao_mean=dict(tyn=round(sum(ao[0]) / len(ao[0]), 3), mostovaya=round(sum(ao[1]) / len(ao[1]), 3)),
        cameras=dict(game=dict(target=[5.8, 1.1, 0.4], half_width=9.0, az=24.0, el=55.0),
                     close=dict(target=[3.0, -0.6, 0.9], half_width=4.6, az=30.0, el=22.0)),
        hash_positions_faces=hpos, hash_vertex_colors=hcol,
        preview=pinfo,
        seconds=sec,
        checks=checks,
    )
    with open(os.path.join(A.out, "fence_probe.json"), "w") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
    print("FENCE tyn", {k: doc["tyn"][k] for k in ("stakes", "posts", "rails", "length_m", "triangles", "tris_per_m",
                                                   "tops_m")})
    print("FENCE mostovaya", {k: doc["mostovaya"][k] for k in ("lags", "plahi", "length_m", "triangles", "tris_per_m",
                                                               "deck_top_m")})
    print("FENCE glb", info["bytes"], "bytes, tris", info["triangles"], "uv", info["uv_in_every_primitive"],
          "bad_edges", sum(bad), "minvol", round(vmin, 6), "uvbad", uvbad, "sec", sec)
    failed = [k for k, ok in checks.items() if not ok]
    if failed:
        raise RuntimeError("проверки пробы тына не прошли: " + ", ".join(failed))
    print("FENCE checks ok")


main()
