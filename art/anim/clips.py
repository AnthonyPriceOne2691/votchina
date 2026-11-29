"""Фигурка человека со скелетом и движения: GLB, события шага, проверки числами, ленты кадров.

Запуск из корня проекта, одной командой:
  blender -b --python-exit-code 1 -P art/anim/clips.py -- --out art/anim/out --previews art/anim/previews
Пишет:
  art/anim/out/chr_man.glb   — тело (рубаха, порты, онучи, туфли), волосы и борода на кости Head, скелет 23 кости
                               по профилю гуманоида Godot, клипы anm_walk_field-loop и anm_walk_road-loop (30 к/с,
                               на месте: человека двигает игра);
  art/anim/out/chr_man.json  — числа: кости, треугольники, рост, шаг, каденция, скольжение стоп по сетке из GLB,
                               события «нога коснулась земли» и следы, время сборки, хэш файла;
  art/anim/previews/walk_<клип>_side.png и _game.png — лента кадров сбоку и с камеры игры (55°).
Ключи: --clips field,road; --no-render (без картинок, для проверки повтора побайтно); --frames-side 8.
Одни параметры — побайтно тот же GLB (случайностей нет).
"""
import argparse
import hashlib
import json
import math
import os
import sys
import time

sys.dont_write_bytecode = True        # не писать __pycache__ рядом со скриптами
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "blender"))

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Vector  # noqa: E402

import body as B  # noqa: E402
import gait as G  # noqa: E402
import glbread as R  # noqa: E402
import skel as S  # noqa: E402
import vgeo as g  # noqa: E402

T0 = time.perf_counter()
CONTACT_EPS = 0.0015    # подошва ближе к земле, чем 1,5 мм, — касается (пятка за кадр до удара висит на 1,7 мм)
SLIDE_MAX_MM = 3.0      # проверка: скольжение точки подошвы за одно касание не больше этого
SINK_MAX_MM = 1.5       # проверка: подошва не уходит в землю глубже этого


def args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="art/anim/out")
    ap.add_argument("--previews", default="art/anim/previews")
    ap.add_argument("--clips", default="field,road,log,sack,stand")
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--frames-side", type=int, default=8)
    ap.add_argument("--probe", action="store_true",
                    help="подсадка: стопа в опоре уезжает на 2 см, бедро под подолом толще — проверка обязана сказать «мимо»")
    return ap.parse_args(g.script_args())


# ---------------------------------------------------------------- клипы в Blender
def bake(arm_ob, name, poses):
    """Позы кадров -> действие Blender: повороты всех костей (кватернионы) и место Hips, ключ на каждый кадр."""
    RL = S.rest_local()
    act = bpy.data.actions.new(name)
    act.use_fake_user = True
    if arm_ob.animation_data is None:
        arm_ob.animation_data_create()
    arm_ob.animation_data.action = act
    n = len(poses)
    rot = {b: [] for b in S.NAMES}
    loc = []
    for ps in poses:
        L = ps.locals()
        for b in S.NAMES:
            qr, tr = RL[b]
            q = (qr.inverted() @ L[b][0]).normalized()
            prev = rot[b][-1] if rot[b] else None
            if prev is not None and prev.dot(q) < 0:
                q = -q
            rot[b].append(q)
        qr, tr = RL["Hips"]
        loc.append(qr.inverted() @ (L["Hips"][1] - tr))
    for b in S.NAMES:
        path = 'pose.bones["%s"].rotation_quaternion' % b
        arm_ob.pose.bones[b].rotation_mode = "QUATERNION"
        for i in range(4):
            fc = act.fcurve_ensure_for_datablock(arm_ob, path, index=i, group_name=b)
            fc.keyframe_points.add(n)
            fc.keyframe_points.foreach_set("co", [x for f in range(n) for x in (float(f), rot[b][f][i])])
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"
            fc.update()
    for i in range(3):
        fc = act.fcurve_ensure_for_datablock(arm_ob, 'pose.bones["Hips"].location', index=i, group_name="Hips")
        fc.keyframe_points.add(n)
        fc.keyframe_points.foreach_set("co", [x for f in range(n) for x in (float(f), loc[f][i])])
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
        fc.update()
    return act


def clip_poses(P, probe=False):
    W = G.Stand(P) if P.get("kind") == "stand" else G.Walk(P)
    N = P["frames"]
    poses, infos = [], []
    for f in range(N + 1):
        ps, info = W.pose(f / N)
        poses.append(ps)
        infos.append(info)
    poses[N] = poses[0]          # последний кадр — ровно первый: петля без шва
    infos[N] = infos[0]
    if probe:                    # подсадка: левая стопа в середине опоры уезжает вперёд на 2 см (ноги не трогаем)
        for f in range(N + 1):
            u = (f / N) % 1.0
            if 0.12 < u < 0.30 or (P.get("kind") == "stand" and 0.2 < u < 0.5):
                ps = poses[f]
                ps.hips_pos = ps.hips_pos + Vector((0, 0, 0.02 * math.sin(math.pi * (u - 0.12) / 0.18)))
    return W, poses, infos


def events_of(W, P):
    """События шага из модели: удар пятки, вся стопа, отрыв пятки, отрыв носка; следы — на месте удара."""
    T = P["T"]
    ev = []
    names = (("heel_strike", 0.0), ("foot_flat", P["ff"]), ("heel_off", P["ho"]), ("toe_off", P["beta"]))
    for side, f in W.feet.items():
        foot = "L" if side > 0 else "R"
        for kind, u in names:
            ph = (f.offset + u) % 1.0
            e = dict(t=round(ph * T, 4), frame=round(ph * P["frames"], 3), phase=round(ph, 4), foot=foot, type=kind)
            if kind == "heel_strike":
                zfp = f.z0 + math.floor(ph - f.offset) * P["stride"]
                C0 = Vector((f.x_fp, f.Rh, zfp))
                ank = C0 - f.Y @ f.ch
                ctr = ank + f.Y @ Vector((0, -0.075 * f.k, 0.080 * f.k))      # середина подошвы на земле
                e["print"] = dict(x=round(ctr.x, 4), z=round(ctr.z - P["v"] * ph * T, 4), yaw_deg=round(f.psi, 2),
                                  length_m=round(0.27 * f.k, 3), width_m=round(0.104 * f.k, 3))
            ev.append(e)
    ev.sort(key=lambda e: (e["t"], e["foot"]))
    return ev


def diag(W, poses, infos, P):
    """Углы суставов левой ноги по клинической норме и запасы: колено, бедро, голеностоп, таз, просвет носка."""
    rows = []
    for ps, info in zip(poses, infos):
        Wm = ps.world()
        th = Wm["LeftUpperLeg"].to_3x3() @ Vector((0, 1, 0))
        sh = Wm["LeftLowerLeg"].to_3x3() @ Vector((0, 1, 0))
        ft = Wm["LeftFoot"].to_3x3() @ Vector((0, 1, 0))
        Rp = Wm["Hips"].to_3x3()
        knee = math.degrees(math.acos(max(-1.0, min(1.0, th.dot(sh)))))
        hip = math.degrees(math.atan2(th.dot(Rp @ Vector((0, 0, 1))), -th.dot(Rp @ Vector((0, 1, 0)))))
        dors = 90.0 - math.degrees(math.acos(max(-1.0, min(1.0, (-sh).dot(ft)))))
        fl = info["feet"][1]
        rows.append(dict(phi=info["phi"], knee=knee, hip=hip, dorsi=dors, stance=fl["stance"],
                         low=min(p.y for p in fl["sole"]), hipsY=info["hips"].y, margin=fl["margin"]))
    st = [r for r in rows if r["stance"]]
    sw = [r for r in rows if not r["stance"]]
    ys = [r["hipsY"] for r in rows]
    pk = max(sw, key=lambda r: r["knee"])
    mid = [r for r in sw if 0.25 < (r["phi"] - P["beta"]) / (1 - P["beta"]) < 0.85]
    return dict(
        knee_heel_strike_deg=round(rows[0]["knee"], 1),
        knee_loading_peak_deg=round(max(r["knee"] for r in st if r["phi"] < 0.25), 1),
        knee_midstance_min_deg=round(min(r["knee"] for r in st if 0.2 < r["phi"] < 0.45), 1),
        knee_toe_off_deg=round(min(rows, key=lambda r: abs(r["phi"] - P["beta"]))["knee"], 1),
        knee_swing_peak_deg=round(pk["knee"], 1), knee_swing_peak_phase=round(pk["phi"], 3),
        hip_flex_max_deg=round(max(r["hip"] for r in rows), 1), hip_ext_max_deg=round(min(r["hip"] for r in rows), 1),
        ankle_dorsi_max_stance_deg=round(max(r["dorsi"] for r in st), 1),
        ankle_plantar_toe_off_deg=round(-min(rows, key=lambda r: abs(r["phi"] - P["beta"]))["dorsi"], 1),
        pelvis_vertical_mm=round(1000 * (max(ys) - min(ys)), 1),
        toe_clearance_min_mm=round(1000 * min(r["low"] for r in mid), 1) if mid else None,
        leg_margin_min_mm=round(1000 * min(r["margin"] for r in rows), 2),
        norm="колено: удар пятки 0–10, приём веса 10–20, середина опоры 0–10, отрыв носка 30–45, перенос 55–70 "
             "в 0,70–0,78; бедро +20…+35 / −10…−20; таз 30–50 мм; просвет носка 10–25 мм (Perry, Winter)")


# ---------------------------------------------------------------- проверки по готовому GLB
def check_glb(path, clips):
    gl = R.GLB(path)
    names = gl.names()
    anims = gl.animations()
    mesh_node = names.index("chr_body")
    out = {}
    # скелет: имена, оси исходной позы — как в профиле Godot
    W0 = R.world_mats(gl)
    worst = 0.0
    for b in S.NAMES:
        i = names.index(b)
        worst = max(worst, float(np.abs(W0[i][:3, :3] - np.array(S.REST_AXES[b])).max()))
    skin = gl.js["skins"][gl.js["nodes"][mesh_node]["skin"]]
    out["skeleton"] = dict(bones=len(skin["joints"]), names_match_godot_profile=all(names[j] in S.NAMES for j in skin["joints"]),
                           rest_axes_vs_profile_max_err=float("%.2e" % worst))
    _, P0, J0, Wt0 = R.skinned_positions(gl, mesh_node, W0)
    out["weights"] = dict(sum_max_err=float("%.2e" % float(np.abs(Wt0.sum(1) - 1).max())), max_influences=4)
    sole = np.where(P0[:, 1] < B.SOLE_Y)[0]
    out["sole_vertices"] = int(len(sole))
    # подол: какие вершины — порты, какие — наружная сторона рубахи ниже пояса (по цвету и нормали в исходной позе)
    md = R.mesh_data(gl, mesh_node)
    lin = lambda h: np.array(B.lin(B.COL[h]))                                       # noqa: E731
    is_c = lambda h: np.abs(md["C"] - lin(h)).max(1) < 0.01                         # noqa: E731
    pants = np.where(is_c("pants"))[0]
    shirt = is_c("shirt") | is_c("trim")
    rad = md["P"].copy()
    rad[:, 1] = 0.0
    rad /= np.maximum(1e-9, np.linalg.norm(rad, axis=1))[:, None]
    outer = shirt & (md["P"][:, 1] < 0.93 * S.REF_H / 1.70) & ((md["N"] * rad).sum(1) > 0.25)
    skirt_tri = md["tri"][outer[md["tri"]].all(1)]
    hips_i = names.index("Hips")
    out["clips"] = {}
    for name, P in clips.items():
        an = anims[name + "-loop"]
        times = sorted(set(float(t) for ch in an.values() for v in ch.values() for t in v[0]))
        v = P["v"]
        track = []
        poke_max, poke_frames = 0, []
        for fi, t in enumerate(times):
            W = R.world_mats(gl, an, t)
            allp = R.skinned_positions(gl, mesh_node, W)[0]
            pos = allp[sole].copy()
            pos[:, 2] += v * t                       # клип на месте -> мир: человек идёт вперёд со скоростью v
            track.append(pos)
            n_poke = pokes(allp, skirt_tri, pants, W[hips_i][:3, 3])
            if n_poke:
                poke_frames.append(fi)
            poke_max = max(poke_max, n_poke)
        track = np.stack(track)                      # (кадры, вершины, 3)
        nfr = len(times)
        slides, touches = [], 0
        for k in range(track.shape[1]):
            inside = track[:, k, 1] <= CONTACT_EPS
            f = 0
            while f < nfr:
                if inside[f]:
                    g0 = f
                    while f + 1 < nfr and inside[f + 1]:
                        f += 1
                    seg = track[g0:f + 1, k][:, [0, 2]]
                    slides.append(float(np.linalg.norm(seg - seg[0], axis=1).max()))
                    touches += 1
                f += 1
        # петля: первый и последний кадр каждой дорожки
        loop_err = 0.0
        for ch in an.values():
            for tm, vals, _ in ch.values():
                d = vals[-1] - vals[0]
                if len(d) == 4 and np.dot(vals[-1], vals[0]) < 0:
                    d = vals[-1] + vals[0]
                loop_err = max(loop_err, float(np.abs(d).max()))
        # шаг по сетке: где стоит носок левой и правой при полной опоре
        out["clips"][name] = dict(
            frames=nfr - 1, duration_s=round(times[-1], 4),
            slide_max_mm=round(1000 * max(slides), 2), slide_mean_mm=round(1000 * float(np.mean(slides)), 2),
            contacts_checked=touches, sink_max_mm=round(-1000 * float(min(0.0, track[:, :, 1].min())), 2),
            loop_first_last_max_diff=float("%.2e" % loop_err),
            skirt_poke_vertices_max=int(poke_max), skirt_poke_frames=poke_frames,
            verdict="в норме" if (1000 * max(slides) <= SLIDE_MAX_MM and -1000 * min(0.0, track[:, :, 1].min()) <= SINK_MAX_MM
                                  and poke_max == 0) else "мимо")
    return out


def pokes(allp, skirt_tri, pants, hips):
    """Сколько вершин порток вылезло сквозь подол: луч от оси таза к вершине на её высоте раньше упирается в подол."""
    from mathutils.bvhtree import BVHTree
    if len(skirt_tri) == 0:
        return 0
    used = np.unique(skirt_tri)
    remap = {int(i): k for k, i in enumerate(used)}
    bvh = BVHTree.FromPolygons([tuple(p) for p in allp[used]], [tuple(remap[int(i)] for i in f) for f in skirt_tri])
    n = 0
    for i in pants:
        p = allp[i]
        c = Vector((hips[0], p[1], hips[2]))
        d = Vector((p[0], p[1], p[2])) - c
        L = d.length
        if L < 1e-6:
            continue
        hit = bvh.ray_cast(c, d / L, L + 0.05)
        if hit[0] is not None and hit[3] < L - 0.003:
            n += 1
    return n


# ---------------------------------------------------------------- превью
def ground_marks(v_dummy=None):
    """Полоски на земле через 0,25 м — по ним видно, стоит ли стопа (клип на месте, земля уезжает назад)."""
    mb = g.MB()
    dark = g.hexs("#5E7F45")
    for i in range(-24, 25):
        y0 = i * 0.25
        for (x0, x1) in ((-1.2, 1.2),):
            a = mb.v((x0, y0 - 0.012, 0.0015), dark)
            b = mb.v((x1, y0 - 0.012, 0.0015), dark)
            c = mb.v((x1, y0 + 0.012, 0.0015), dark)
            d = mb.v((x0, y0 + 0.012, 0.0015), dark)
            mb.f(a, b, c, d, smooth=False)
    m = g.make_material("mat_marks", rough=1.0)
    return g.make_object("marks", mb, m)


def render_strip(arm_ob, act, P, path_prefix, nframes, view):
    sc = bpy.context.scene
    arm_ob.animation_data.action = act
    if hasattr(arm_ob.animation_data, "action_slot") and len(act.slots):
        arm_ob.animation_data.action_slot = act.slots[0]
    marks = bpy.data.objects.get("marks") or ground_marks()
    N = P["frames"]
    paths = []
    for i in range(nframes):
        f = round(i * N / nframes)
        sc.frame_set(f)
        t = f / P["fps"]
        marks.location.y = (P["v"] * t) % 0.25           # земля уезжает назад (в Blender назад — +Y)
        p = "%s_%02d.png" % (path_prefix, i)
        if view == "side":
            g.render_png(p, target=(0, 0, 0.86), half_width=0.78, az=90.0, el=3.0, fov=30.0, res=(300, 560),
                         engine="eevee", samples=16, sun_dir=(0.35, -0.6, 0.72))
        else:
            g.render_png(p, target=(0, 0, 0.75), half_width=0.95, az=35.0, el=55.0, fov=30.0, res=(380, 420),
                         engine="eevee", samples=16)
        paths.append(p)
    return paths


def main():
    A = args()
    os.makedirs(A.out, exist_ok=True)
    g.fresh_scene()
    sc = bpy.context.scene
    sc.render.fps = 30
    sc.render.fps_base = 1.0
    t0 = time.perf_counter()
    arm_ob, rig_err = S.build_armature("chr_rig")
    parts = B.build(thigh=1.75 if A.probe else 1.0)      # подсадка: толстое бедро обязано проткнуть подол
    mat = g.make_material("mat_chr_vcol", rough=0.85)
    objs = [B.make_object(mb, arm_ob, mat) for mb in parts.values()]
    props = B.props()
    prop_obs = {}
    for key, (mb, bone, grips) in props.items():
        prop_obs[key] = B.make_object(mb, arm_ob, mat)
        objs.append(prop_obs[key])
    t1 = time.perf_counter()
    clips, acts, evs, diags, diag_reach = {}, {}, {}, {}, {}
    for key in A.clips.split(","):
        P = G.stand_params() if key == "stand" else G.walk_params(key)
        if P.get("load"):
            _, P["prop_bone"], P["grips"] = props[P["load"]]
        W, poses, infos = clip_poses(P, probe=A.probe)
        if P.get("load"):
            diag_reach[P["name"]] = round(1000 * getattr(W, "reach", 0.0), 1)
        acts[P["name"]] = bake(arm_ob, P["name"] + "-loop", poses)
        clips[P["name"]] = P
        if P.get("kind") == "stand":
            evs[P["name"]] = []
            kn = [f["knee"] for i in infos for f in i["feet"].values()]
            diags[P["name"]] = dict(knee_min_deg=round(min(kn), 1), knee_max_deg=round(max(kn), 1),
                                    leg_margin_min_mm=round(1000 * min(f["margin"] for i in infos for f in i["feet"].values()), 2))
        else:
            evs[P["name"]] = events_of(W, P)
            diags[P["name"]] = diag(W, poses, infos, P)
    t2 = time.perf_counter()
    arm_ob.animation_data.action = None
    for pb in arm_ob.pose.bones:
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.location = (0, 0, 0)
    glb = os.path.join(A.out, "chr_man.glb")
    bpy.context.view_layer.update()          # слой узнаёт о новых сетках только после обновления (Blender 5.2)
    keep = {o.name for o in objs} | {arm_ob.name}
    for o in list(bpy.context.view_layer.objects):
        o.select_set(o.name in keep)
    bpy.context.view_layer.objects.active = arm_ob
    bpy.ops.export_scene.gltf(filepath=glb, export_format="GLB", use_selection=True, export_yup=True,
                              export_cameras=False, export_lights=False, export_normals=True,
                              export_vertex_color="ACTIVE", export_all_vertex_colors=False,
                              export_active_vertex_color_when_no_material=True,
                              export_materials="EXPORT", export_skins=True, export_influence_nb=4,
                              export_animations=True, export_animation_mode="ACTIONS", export_force_sampling=True,
                              export_frame_step=1, export_optimize_animation_size=False, export_def_bones=False,
                              export_extras=False, export_morph=False)
    t3 = time.perf_counter()
    chk = check_glb(glb, clips)
    t4 = time.perf_counter()
    with open(glb, "rb") as fh:
        sha = hashlib.sha256(fh.read()).hexdigest()
    info = g.glb_info(glb)
    tri = {k: mb.tris() for k, mb in parts.items()}
    stats = dict(
        figure=dict(height_m=S.REF_H, bones=len(S.NAMES), bone_names=S.NAMES, triangles=tri,
                    triangles_total=sum(tri.values()), vertices_total=sum(len(mb.V) for mb in parts.values()),
                    bbox_m=dict(y_max=round(max(p.y for mb in parts.values() for p in mb.V), 3),
                                x_halfspan_tpose=round(max(abs(p.x) for mb in parts.values() for p in mb.V), 3)),
                    closed_parts_bad_edges=sum(B.edge_errors(mb) for mb in parts.values()),
                    rig_build_axes_err=float("%.2e" % rig_err)),
        clips={n: dict(name=n + "-loop", frames=P["frames"], fps=P["fps"], duration_s=round(P["T"], 4),
                       speed_mps=P["v"], step_m=round(P.get("step", 0.0), 4), stride_m=round(P.get("stride", 0.0), 4),
                       cadence_steps_per_min=round(120.0 / P["T"], 1) if P["v"] else 0.0,
                       stance_fraction=P.get("beta", 1.0),
                       phase_convention="фаза 0 — удар левой пятки, 0,5 — удар правой; клип на месте, вперёд — +Z glTF",
                       playback_rule="скорость клипа = v / (%.2f · рост/1,70) — тогда стопа не скользит" % P["v"],
                       events=evs[n], gait=diags[n], load=P.get("load"),
                       arm_reach_margin_mm=diag_reach.get(n)) for n, P in clips.items()},
        checks=chk, glb=dict(bytes=info["bytes"], sha256=sha, nodes=len(info["nodes"])),
        seconds=dict(figure=round(t1 - t0, 2), clips=round(t2 - t1, 2), export=round(t3 - t2, 2),
                     check=round(t4 - t3, 2)))
    if not A.no_render:
        os.makedirs(A.previews, exist_ok=True)
        tmp = os.path.join(A.out, "frames")
        os.makedirs(tmp, exist_ok=True)
        t5 = time.perf_counter()
        for n, P in clips.items():
            for key, ob in prop_obs.items():
                ob.hide_render = key != P.get("load")
            short = n.replace("anm_walk_", "walk_").replace("anm_", "")
            ps = render_strip(arm_ob, acts[n], P, os.path.join(tmp, short + "_side"), A.frames_side, "side")
            stats.setdefault("previews", {})[short + "_side"] = g.compose_png(
                ps, A.frames_side, os.path.join(A.previews, short + "_side.png"))
            pg = render_strip(arm_ob, acts[n], P, os.path.join(tmp, short + "_game"), 6, "game")
            stats["previews"][short + "_game"] = g.compose_png(pg, 6, os.path.join(A.previews, short + "_game.png"))
        stats["seconds"]["render"] = round(time.perf_counter() - t5, 2)
    stats["seconds"]["total_in_blender"] = round(time.perf_counter() - T0, 2)
    with open(os.path.join(A.out, "chr_man.json"), "w") as fh:
        json.dump(stats, fh, indent=1, ensure_ascii=False)
    print("CLIPS", json.dumps(dict(checks=chk, gait={n: d for n, d in diags.items()}, seconds=stats["seconds"],
                                   tris=stats["figure"]["triangles_total"], sha=sha[:16]), ensure_ascii=False))
    bad = [n for n, c in chk["clips"].items() if c["verdict"] != "в норме"]
    if A.probe:
        if len(bad) != len(chk["clips"]):
            raise SystemExit("подсадка не поймана: проверка не сказала «мимо» — " + json.dumps(chk["clips"], ensure_ascii=False))
        print("PROBE поймана:", {n: (c["slide_max_mm"], c["skirt_poke_vertices_max"]) for n, c in chk["clips"].items()})
    elif bad:
        raise SystemExit("проверка стоп и подола: мимо — " + ", ".join(bad))


main()
