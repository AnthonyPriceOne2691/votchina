"""Трава для игры: пучки с весами ветра (техарт, 30.11.2026; заявка «деревья живые и ветер», стиль §13).

Травинки — как в пробе земли (vground.blades_mesh): гладкие, сужаются к кончику, кончик закруглён (стиль §13:
острые травинки колючие), корень темнее кончика — пучок садится в землю. Цвета — палитра земли (vground.GPAL):
трава #759A52, в тени #5E7F45, светлые кончики #9BBF6A, изредка подсохшая травинка #A39A5E.
Пучки ставит окно массовой отрисовкой (MultiMesh): узел пучка — у корня, корни на 1,2 см в земле. Свой оттенок
пучку даёт цвет экземпляра MultiMesh (он умножает цвет вершин), сезон — tint материала.

Веса ветра — в CUSTOM0 (vgeo.make_object(wind=…)), их читает game/art/shaders/grass_wind.gdshader:
- sway = t² × min(высота травинки / 0,35 м, 1): у корня 0; короткая травинка уходит меньше, угол наклона тот же;
- flutter = t — кончик треплет сильнее;
- phase — своя у каждой травинки.
t — доля длины травинки от корня.

Виды (KINDS): a — низкая у дворов и троп, b — луг, c — высокая у заборов и межи.
Выход: game/art/models/grass_tuft_<вид>.glb (материал mat_grass → game/art/materials/grass_meadow.tres)
и числа art/out/grass/grass.json. Одно зерно — те же байты.
Запуск:
  blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/grass.py -- --out art/out/grass --game game/art/models
"""
import argparse
import hashlib
import json
import math
import os
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bpy                    # noqa: E402
import numpy as np            # noqa: E402
from mathutils import Vector  # noqa: E402

import vgeo as g              # noqa: E402
import vground as vg          # noqa: E402

TAU = 2.0 * math.pi
S = 4                          # граней у травинки: с 14 м травинка 4–6 точек экрана, круглее не видно
RINGS = (0.0, 0.45, 0.8)       # кольца по длине; кончик — одна точка
SWAY_REF_M = 0.35              # травинка этой длины и выше уходит по ветру на весь lean_m шейдера
KINDS = {
    "a": dict(blades=7, h=(0.09, 0.15), lean=(8.0, 26.0), spread=(0.012, 0.040), r0=(0.018, 0.024), seed=501),
    "b": dict(blades=9, h=(0.15, 0.25), lean=(10.0, 30.0), spread=(0.015, 0.050), r0=(0.020, 0.028), seed=502),
    "c": dict(blades=11, h=(0.24, 0.38), lean=(10.0, 34.0), spread=(0.018, 0.060), r0=(0.020, 0.030), seed=503),
}


def args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="art/out/grass")
    ap.add_argument("--game", default="game/art/models")
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    return ap.parse_args(argv)


def tuft(kind):
    """Пучок вида kind: сетка (MB, цвет линейный) и веса ветра по вершинам."""
    k = KINDS[kind]
    rng = np.random.default_rng(k["seed"])
    nb = k["blades"]
    r = rng.random((nb, 7))
    ang = (np.arange(nb) + r[:, 0] * 0.8) * (TAU / nb)               # травинки вкруг, без пустого бока
    rad = k["spread"][0] + (k["spread"][1] - k["spread"][0]) * r[:, 1]
    base = np.stack([np.cos(ang) * rad, np.sin(ang) * rad, np.full(nb, -0.012)], -1).astype(np.float32)
    h = (k["h"][0] + (k["h"][1] - k["h"][0]) * r[:, 2]).astype(np.float32)
    lean = np.radians(k["lean"][0] + (k["lean"][1] - k["lean"][0]) * r[:, 3]).astype(np.float32)
    r0 = (k["r0"][0] + (k["r0"][1] - k["r0"][0]) * r[:, 4]).astype(np.float32)
    grass, shade, light, dry = (vg.col(n) for n in ("grass", "grass_shade", "grass_light", "grass_dry"))
    tone = r[:, 5]
    alb = np.where(tone[:, None] < 0.5, grass + (shade - grass) * (0.5 - tone[:, None]) * 0.8,
                   grass + (light - grass) * (tone[:, None] - 0.5) * 0.5)
    alb = np.where((r[:, 6] < 0.12)[:, None], alb + (dry - alb) * 0.45, alb)   # изредка подсохшая травинка
    c_root = alb * 0.8
    c_tip = np.minimum(alb * 1.3, 1.0) * 0.6 + light[None, :] * 0.4
    V, F, C = vg.blades_mesh(base, np.stack([np.cos(ang), np.sin(ang)], -1).astype(np.float32), h, lean, r0,
                             c_root.astype(np.float32), c_tip.astype(np.float32), S=S, rings=RINGS, round_tip=True)
    nv = len(RINGS) * S + 1
    t = np.concatenate([np.repeat(np.array(RINGS, np.float32), S), [1.0]]).astype(np.float32)
    sway = (t[None, :] ** 2) * np.minimum(h / SWAY_REF_M, 1.0)[:, None]
    flutter = np.broadcast_to(t[None, :], (nb, nv))
    phase = np.broadcast_to(rng.random(nb)[:, None], (nb, nv))
    wind = [(float(a), float(b), float(c), 0.0) for a, b, c in
            zip(sway.reshape(-1), flutter.reshape(-1), phase.reshape(-1))]
    mb = g.MB()
    mb.V = [Vector((float(x), float(y), float(z))) for x, y, z in V]
    mb.C = [tuple(float(x) for x in c) for c in C]
    mb.P = [0] * len(mb.V)
    for f in F:
        mb.f(*(int(i) for i in f))
    return mb, wind, dict(blades=nb, height_m=round(float(V[:, 2].max()), 3))


def main():
    A = args()
    t0 = time.perf_counter()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    os.makedirs(A.out, exist_ok=True)
    os.makedirs(A.game, exist_ok=True)
    mat = g.make_material("mat_grass", rough=0.85)
    rep = dict(kinds={}, sway_ref_m=SWAY_REF_M, sides=S, rings=list(RINGS))
    bad = []
    for kind in KINDS:                                 # каждый пучок выгружается сам (use_selection)
        mb, wind, info = tuft(kind)
        ob = g.make_object("grass_tuft_" + kind, mb, mat, wind=wind)
        path = os.path.join(A.game, "grass_tuft_%s.glb" % kind)
        g.export_glb(path, [ob])
        gi = g.glb_info(path)
        with open(path, "rb") as fh:
            sha = hashlib.sha1(fh.read()).hexdigest()[:10]
        open_edges = g.manifold_errors(mb)
        want = info["blades"] * S                      # открыт только корень травинки — он на 1,2 см в земле
        if open_edges != want:
            bad.append("%s: открытых рёбер %s, ждём %d (корни)" % (kind, open_edges, want))
        rep["kinds"][kind] = dict(info, triangles=gi["triangles"], vertices=gi["vertices"], bytes=gi["bytes"],
                                  sha1=sha, open_root_edges=open_edges)
        print("ТРАВА", kind, json.dumps(rep["kinds"][kind], ensure_ascii=False))
    rep["seconds"] = round(time.perf_counter() - t0, 2)
    rep["per_1000_tufts_tris"] = {k: v["triangles"] * 1000 for k, v in rep["kinds"].items()}
    rep["verdict"] = "в порядке" if not bad else "мимо: " + "; ".join(bad)
    with open(os.path.join(A.out, "grass.json"), "w", encoding="utf-8") as fh:
        json.dump(rep, fh, ensure_ascii=False, indent=1)
    print("ТРАВА итог", rep["verdict"], json.dumps(rep["per_1000_tufts_tris"]))
    if bad:
        sys.exit(1)


main()
