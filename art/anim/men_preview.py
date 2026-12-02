"""Превью мужчин из people.json: трое в позе «стоит», каждый своим ростом.

Запуск из корня проекта:
  blender -b --python-exit-code 1 -P art/anim/men_preview.py -- [--out art/anim/previews] [--tmp art/anim/out/men/frames]
Пишет art/anim/previews/men_front.png и men_side.png (с 2 м, по одному в кадре, в ряд), men_game.png (камера игры,
10 м, все трое) и men_sheet.png (спереди и сбоку одним листом); --season autumn|winter — с суффиксом сезона.
Каждый человек — своя сборка в свой рост (people.json height_m), как в игре.
"""
import argparse
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "blender"))

import bpy  # noqa: E402

import body as B  # noqa: E402
import clips as CP  # noqa: E402
import gait as G  # noqa: E402
import skel as S  # noqa: E402
import vgeo as g  # noqa: E402

GAP = 0.9            # между людьми в ряду, м
DIST = 2.0           # камера спереди и сбоку — с 2 м


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="art/anim/previews")
    ap.add_argument("--tmp", default="art/anim/out/men/frames")
    ap.add_argument("--season", default="summer", choices=("summer", "autumn", "winter"))
    A = ap.parse_args(g.script_args())
    os.makedirs(A.out, exist_ok=True)
    os.makedirs(A.tmp, exist_ok=True)
    g.fresh_scene()
    bpy.context.scene.render.fps = 30
    mat = g.make_material("mat_chr_vcol", rough=0.85)
    men = []
    for i, m in enumerate(B.MEN_ORDER):
        H = B.MEN[m]["height"]                          # каждый — своя сборка в свой рост (скелет и поза тоже)
        _, poses, _ = CP.loop_poses(G.stand_params(H))
        arm, _ = S.build_armature("rig_" + m, H)
        parts = B.build(man=m, names=("body_" + m, "hair_" + m, "beard_" + m, "hat_" + m), season=A.season)
        obs = [B.make_object(mb, arm, mat) for mb in parts.values()]
        act = CP.bake(arm, "stand_" + m, poses[:2])
        arm.animation_data.action = act
        if hasattr(arm.animation_data, "action_slot") and len(act.slots):
            arm.animation_data.action_slot = act.slots[0]
        s = H / S.REF_H
        arm.location = ((i - (len(B.MEN_ORDER) - 1) / 2) * GAP, 0.0, 0.0)
        men.append((m, arm, obs, s))
    bpy.context.scene.frame_set(0)
    half = DIST * 0.2679                    # tan 15°: горизонталь кадра при угле 30° с 2 м
    shots = {"front": [], "side": []}
    for m, arm, obs, s in men:
        for _, _, oo, _ in men:
            for o in oo:
                o.hide_render = o not in obs
        for view, az in (("front", 0.0), ("side", 90.0)):
            p = os.path.join(A.tmp, "men_%s_%s.png" % (view, m))
            g.render_png(p, target=(arm.location.x, 0.0, 0.88 * s), half_width=half, az=az, el=3.0, fov=30.0,
                         res=(360, 720), engine="eevee", samples=24, sun_dir=(-0.35, -0.6, 0.72))
            shots[view].append(p)
    for _, _, oo, _ in men:
        for o in oo:
            o.hide_render = False
    pg = os.path.join(A.tmp, "men_game.png")
    g.render_png(pg, game=dict(target=(0.0, 0.0, 0.85), dist=10.0, yaw=-20.0), res=(900, 600), engine="eevee",
                 samples=24)
    sfx = "" if A.season == "summer" else "_" + A.season
    g.compose_png(shots["front"], 3, os.path.join(A.out, "men_front%s.png" % sfx))
    g.compose_png(shots["side"], 3, os.path.join(A.out, "men_side%s.png" % sfx))
    g.compose_png([pg], 1, os.path.join(A.out, "men_game%s.png" % sfx), labels=False)
    g.compose_png(shots["front"] + shots["side"], 3, os.path.join(A.out, "men_sheet%s.png" % sfx))
    print("PREVIEWS", [m for m, _, _, _ in men])


if __name__ == "__main__":
    main()
