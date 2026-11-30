"""Превью амбара-двойни с навесом для владельца (техарт, 30.11.2026; заявка геймдизайнера «размеры по физике», п. 2:
брёвна и тёс 6 м в клеть не входят — лежат штабелями под навесом за амбаром, участок 9×12 м).

Готовый амбар из GLB игры (art/out, barn.py), предметы у входа и запас под навесом — штабели по местам, как в окне:
брёвен открыто --logs из 50, тёса --planks слоёв из 25. Кадры камерой игры, свет «день»: 1 — спереди с 28 м (вид
игры), 2 — сзади с 14 м (навес и штабели), 3 — сбоку с 14 м (проход между штабелями). Лист —
<previews>/barn_shed.png.

blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/barn_shed_preview.py -- [--logs 30] [--planks 15]
"""
import argparse
import json
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import vbuild         # noqa: E402
import vgeo as g      # noqa: E402
import vlook          # noqa: E402

RES = (800, 450)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=os.path.join(HERE, "..", "out"))
    ap.add_argument("--previews", default=os.path.join(HERE, "..", "previews"))
    ap.add_argument("--name", default="bld_barn_s1")
    ap.add_argument("--logs", type=int, default=30)
    ap.add_argument("--planks", type=int, default=15)
    A = ap.parse_args(g.script_args())
    g.fresh_scene()
    tex = os.path.join(A.src, "tex")
    wood = g.make_material_tex("mat_wood_grain", os.path.join(tex, "wood_g050_col.png"),
                               os.path.join(tex, "wood_g050_nrm.png"))
    with open(os.path.join(A.src, A.name + "_stages.json"), encoding="utf-8") as fh:
        st = json.load(fh)
    g.import_model(os.path.join(A.src, A.name + ".glb"), base_mat=wood, finished=True)
    g.import_model(os.path.join(A.src, A.name + "_props.glb"), base_mat=wood, finished=True)
    for key, count in (("logs", A.logs), ("planks", A.planks)):
        sd = st["stock"][key]
        x, _, z = sd["pos"]
        ms = g.import_model(os.path.join(A.src, sd["glb"]), (x, -z, 0.0), sd["yaw_deg"], wood, finished=False)
        m = g.piece_material(wood, "mat_stock_" + key, open_pieces=float(count))
        for o in ms:
            o.data.materials[0] = m
    vbuild.figure((2.2, -3.2, 0.0), rot_deg=-25.0)              # для масштаба: у штабелей и у входа
    vbuild.figure((-3.9, 3.2, 0.0), rot_deg=80.0)
    out = os.path.join(A.out if hasattr(A, "out") else A.src, "barn_shed")
    os.makedirs(out, exist_ok=True)
    g.render_png(os.path.join(out, "_warm.png"), res=(64, 36), engine="eevee", samples=1, ground_col="#9C7C58",
                 game=dict(target=(0.0, 0.0, 1.99), dist=28.0, yaw=-20.0))
    vlook.apply("day")
    views = [dict(target=(0.0, 0.0, 1.99), dist=28.0, yaw=-20.0),
             dict(target=(0.0, 2.8, 1.5), dist=14.0, yaw=160.0),
             dict(target=(0.5, 2.8, 1.2), dist=14.0, yaw=75.0)]
    shots = []
    for i, cam in enumerate(views):
        p = os.path.join(out, "view_%d.png" % i)
        g.render_png(p, res=RES, engine="eevee", samples=32, game=cam)
        shots.append(p)
    os.makedirs(A.previews, exist_ok=True)
    sheet = os.path.join(A.previews, "barn_shed.png")
    g.compose_png(shots, 3, sheet, full=True)
    print("SHEET", os.path.relpath(sheet, os.path.join(HERE, "..", "..")), os.path.getsize(sheet))


if __name__ == "__main__":
    main()
