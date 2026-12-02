"""Три женщины из art/people/people.json — Гостята 1,58, Милуша 1,55, Нежка 1,62: тот же скелет (24 кости, имена и оси
профиля Godot) и те же клипы, что у мужчины, — пересчитанные под тело каждой (суставы skel.JOINTS_158 в её рост): стоит,
ходьба по полю и по дороге, с бревном и с мешком, поднимает и кладёт мешок, позы дома (сидит, ест, прядёт, спит под
покрывалом). Мешок, бревно, лавка 0,45 м, стол — те же размеры.

Запуск из корня проекта:
  blender -b --python-exit-code 1 -P art/anim/woman_build.py -- --out art/anim/out --previews art/anim/previews
  … --person gostyata|milusha|nezhka|all (по умолчанию all; default — прежняя женщина 1,58, chr_woman.glb)
  … --no-render (без картинок), --probe (подсадка: каждая проверка обязана сказать «мимо» в своей семье клипов)
На каждую пишет art/anim/out/chr_woman_<id>.glb, chr_woman_<id>.json (числа, проверки — от сборки к сборке тот же),
chr_woman_<id>_build.json (время), превью woman_<id>_<клип>_{side,game}.png. Рост — своим файлом, масштаба узла нет.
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
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "blender"))

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

import anchors as AN  # noqa: E402
import body as B  # noqa: E402
import body_woman as BW  # noqa: E402
import clips as CL  # noqa: E402
import gait as G  # noqa: E402
import glbread as R  # noqa: E402
import lift as L  # noqa: E402
import meshkit as MK  # noqa: E402
import poses as PO  # noqa: E402
import poses_build as PB  # noqa: E402
import skel as S  # noqa: E402
import vgeo as g  # noqa: E402

T0 = time.perf_counter()
H, K = BW.H, BW.K
NAME = "chr_woman"
LOG_GAP = 0.003          # бревно на плече: зазор до сетки плеча
HEM_SINK_MM = 5.0        # подол не уходит в землю глубже этого (ткань ложится на землю — немного можно)
ALL = "field,road,log,sack,stand,pickup,putdown,sit,eat,spin,sleep"


# позы дома под её тело: ладони на коленях — над тканью понёвы; веретено — над коленом, а не в нём; левая рука лёжа —
# под грудью, выше напуска рубахи над поясом
WOMAN_POSE = {"sit": dict(palm_lift=0.014), "spin": dict(spindle=(-0.125, -0.060, 0.315), spindle_knee=(-0.140, 0.300, -0.020), draft_hold=(-0.110, -0.100, 0.100),
                      left_fing=(0.15, 0.45, 0.88), left_pole=(-0.30, -0.90, 0.30)),
              "sleep": dict(left_belly=(-0.020, 1.175, 0.0), right_chest=(0.030, 1.235, 0.0), belly_lift=0.016)}


def args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="art/anim/out")
    ap.add_argument("--previews", default="art/anim/previews")
    ap.add_argument("--clips", default=ALL)
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--frames-side", type=int, default=8)
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--person", default="all", help="gostyata, milusha, nezhka, all или default (женщина 1,58)")
    ap.add_argument("--preview-clips", default="", help="ленты только этих клипов (пусто — все)")
    return ap.parse_args(g.script_args())


KEYS = (PB.KEY_NAME, "skirt_lie")      # ключи формы тела: подол сидя, подол лёжа


def bake(arm_ob, name, poses, key_db=None, key_val=0.0):
    """Как clips.bake, но исходная поза — тела этого роста (места Hips и Prop — от её суставов)."""
    RL = S.rest_local(poses[0].h)
    act = bpy.data.actions.new(name)
    act.use_fake_user = True
    if arm_ob.animation_data is None:
        arm_ob.animation_data_create()
    arm_ob.animation_data.action = act
    n = len(poses)
    rot = {b: [] for b in S.NAMES}
    loc = {b: [] for b in S.Pose.FREE}
    for ps in poses:
        Lc = ps.locals()
        for b in S.NAMES:
            qr, tr = RL[b]
            q = (qr.inverted() @ Lc[b][0]).normalized()
            prev = rot[b][-1] if rot[b] else None
            if prev is not None and prev.dot(q) < 0:
                q = -q
            rot[b].append(q)
        for b in S.Pose.FREE:
            qr, tr = RL[b]
            loc[b].append(qr.inverted() @ (Lc[b][1] - tr))

    def curve(path, idx, grp, vals, owner=None):
        fc = act.fcurve_ensure_for_datablock(arm_ob if owner is None else owner, path, index=idx, group_name=grp)
        fc.keyframe_points.add(n)
        fc.keyframe_points.foreach_set("co", [x for f in range(n) for x in (float(f), vals[f])])
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
        fc.update()

    for b in S.NAMES:
        arm_ob.pose.bones[b].rotation_mode = "QUATERNION"
        for i in range(4):
            curve('pose.bones["%s"].rotation_quaternion' % b, i, b, [q[i] for q in rot[b]])
    for b in S.Pose.FREE:
        for i in range(3):
            curve('pose.bones["%s"].location' % b, i, b, [v[i] for v in loc[b]])
    if key_db is not None:
        if key_db.animation_data is None:
            key_db.animation_data_create()
        key_db.animation_data.action = act
        vals = key_val if isinstance(key_val, dict) else {PB.KEY_NAME: key_val}
        for kn in KEYS:                                   # вес каждого ключа — явно в каждом клипе
            curve('key_blocks["%s"].value' % kn, 0, kn, [float(vals.get(kn, 0.0))] * n, owner=key_db)
    return act


def log_carry(log, body_mb):
    """Бревно на её правом плече: ось вперёд и на 8° вверх над плечевым суставом, опущено до касания сетки плеча
    с зазором 3 мм (у мужчины — так же, по его плечу). -> (кость, Matrix ноши в осях кости в исходной позе)"""
    J = S.joints(H)
    RW = S.rest_world(H)
    r = log.size[0] / 2
    a = math.radians(8.0)
    dw = Vector((0.0, math.sin(a), math.cos(a)))
    up = Vector((0.0, math.cos(a), -math.sin(a)))
    cx, cz = J["RightUpperArm"].x + 0.004, -0.02 * K
    near = np.array([tuple(p) for p, w in zip(body_mb.V, body_mb.W)
                     if max(w, key=lambda t: t[1])[0] in ("RightShoulder", "RightUpperArm", "UpperChest", "Neck", "Chest")])
    dwn = np.array(dw)

    def gap(y):
        c = np.array((cx, y, cz))
        d = near - c
        perp = d - np.outer(d @ dwn, dwn)
        return float(np.linalg.norm(perp, axis=1).min()) - r

    lo, hi = J["RightUpperArm"].y, J["RightUpperArm"].y + 0.30
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        if gap(mid) < LOG_GAP:
            lo = mid
        else:
            hi = mid
    c = Vector((cx, 0.5 * (lo + hi), cz))
    M = Matrix((up.cross(dw), up, dw)).transposed().to_4x4()
    M.translation = c + dw * (0.03 * log.size[2]) - up * r
    return ("RightShoulder", RW["RightShoulder"].inverted() @ M), c


def walk_com_offset(poses, infos, prop=None):
    """Как clips.walk_com_offset, но масса тела — её (68 кг × k³ = 54,6 кг)."""
    vals = []
    for ps, info in zip(poses[:-1], infos[:-1]):
        c = L.total_com(ps, prop, ps.prop_world() if prop is not None else None, K)
        st = [f for f in info["feet"].values() if f["stance"]]
        sz = sum(sum(p.z for p in f["sole"]) / len(f["sole"]) for f in st) / len(st)
        vals.append(c.z - sz)
    return sum(vals) / len(vals)


SC, PON_, PAL_ = 1.0, BW.PON, MK.PAL          # рост к 1,58, край понёвы, цвета — у человека свои (ставит build)


def color_mask(C, keys, tol=0.01):
    m = np.zeros(len(C), bool)
    for key in keys:
        if key in PAL_:
            m |= np.abs(C[:, :3] - np.array(B.lin(PAL_[key]))).max(1) < tol
    return m


def check_glb(path, clips, props):
    """Проверки по готовому GLB, как clips.check_glb, со своим подолом: вершины ног (бедро, голень, верх туфли), что в
    исходной позе под рубахой, не выходят наружу ближайшей грани рубахи и понёвы. Плюс подол в земле."""
    gl = R.GLB(path)
    names = gl.names()
    anims = gl.animations()
    mesh_node, hair_node = names.index("chr_body"), names.index("chr_hair")
    out = {}
    W0 = R.world_mats(gl)
    worst = 0.0
    for b in S.NAMES:
        worst = max(worst, float(np.abs(W0[names.index(b)][:3, :3] - np.array(S.REST_AXES[b])).max()))
    skin = gl.js["skins"][gl.js["nodes"][mesh_node]["skin"]]
    jn = [names[j] for j in skin["joints"]]
    prof = {b["name"] for b in S.PROFILE["bones"]}
    out["skeleton"] = dict(bones=len(jn), names_match_godot_profile=all(b in prof for b in jn if b not in S.EXTRA),
                           extra_bones=[b for b in jn if b not in prof], rest_axes_vs_profile_max_err=float("%.2e" % worst))
    _, P0, J0, Wt0 = R.skinned_positions(gl, mesh_node, W0)
    out["weights"] = dict(sum_max_err=float("%.2e" % float(np.abs(Wt0.sum(1) - 1).max())), max_influences=4)
    md = R.mesh_data(gl, mesh_node)
    sole = np.where(P0[:, 1] < B.SOLE_Y)[0]
    sole_l, sole_r = sole[P0[sole, 0] > 0], sole[P0[sole, 0] < 0]
    out["sole_vertices"] = int(len(sole))
    legm = color_mask(md["C"], BW.LEG_KEYS)
    covered = np.where(legm & (md["P"][:, 1] > (BW.HEM + BW.RIM) * SC))[0]
    feet = np.where((legm & (md["P"][:, 1] <= (BW.HEM + BW.RIM) * SC)) | color_mask(md["C"], ("shoe",)))[0]
    dressm = color_mask(md["C"], BW.DRESS_KEYS)
    rad = md["P"].copy()
    rad[:, 1] = 0.0
    rad /= np.maximum(1e-9, np.linalg.norm(rad, axis=1))[:, None]
    outer = dressm & (md["P"][:, 1] < BW.BELT[0] * SC) & ((md["N"] * rad).sum(1) > 0.25)
    skirt_tri = md["tri"][outer[md["tri"]].all(1)]
    rim_tri = (md["P"][skirt_tri][:, :, 1] < (BW.HEM + BW.RIM) * SC).any(1)
    hem_v = np.where(dressm & (md["P"][:, 1] < PON_ * SC))[0]
    dom = np.array([jn[J0[i, int(np.argmax(Wt0[i]))]] for i in range(len(J0))])
    not_hand = ~np.isin(dom, ["LeftHand", "RightHand"])
    dom_all = list(dom[not_hand]) + ["Head(убор)"] * len(R.mesh_data(gl, hair_node)["P"])
    out["hem"] = dict(covered_leg_vertices=int(len(covered)), feet_vertices=int(len(feet)), skirt_faces=int(len(skirt_tri)),
                      rule="вершина ноги выше нижней полосы подола (4,5 см) не выходит наружу ближайшей грани рубахи или "
                           "понёвы больше чем на 3 мм; стопа и низ голени — тоже, если ближайшая грань выше нижней полосы "
                           "(из-под края подола стопа выглядывает — это не прокол); купол под подолом не берём")
    out["clips"] = {}
    for name, C in clips.items():
        P = C["P"]
        an = anims[C["anim"]]
        times = sorted(set(float(t) for ch in an.values() for v in ch.values() for t in v[0]))
        v = P.get("v", 0.0)
        load = C.get("load")
        prop = props.get(load) if load else None
        prop_node = names.index("prop_" + load) if load else None
        prop_tri = R.mesh_data(gl, prop_node)["tri"] if load else None
        track, prop_track, Wf = [], [], []
        hem_low, support_min = 9.0, 2
        pen_max, pen_frame, hand_err, pen_where = 0.0, None, 0.0, None
        for fi, t in enumerate(times):
            W = R.world_mats(gl, an, t)
            Wf.append(W)
            allp = R.skinned_positions(gl, mesh_node, W)[0]
            pos = allp[sole].copy()
            pos[:, 2] += v * t
            track.append(pos)
            hem_low = min(hem_low, float(allp[hem_v, 1].min()))
            lo_l, lo_r = float(allp[sole_l, 1].min()), float(allp[sole_r, 1].min())
            on = int(lo_l <= CL.CONTACT_EPS) + int(lo_r <= CL.CONTACT_EPS)
            support_min = min(support_min, on)
            if load:
                pp = R.skinned_positions(gl, prop_node, W)[0]
                prop_track.append(pp)
                body_pts = np.concatenate([allp[not_hand], R.skinned_positions(gl, hair_node, W)[0]])
                pen, pen_i = CL.prop_penetration(pp, prop_tri, body_pts)
                if pen > pen_max:
                    pen_max, pen_frame = pen, fi
                    pen_where = (dom_all[pen_i] if pen_i is not None else None)
                if C["holding"][fi]:
                    Mp = W[names.index("Prop")]
                    for hand in prop.grips:
                        wm = CL.grip_wrist(prop, hand, K)
                        want = Mp[:3, :3] @ wm + Mp[:3, 3]
                        hand_err = max(hand_err, float(np.linalg.norm(W[names.index(hand)][:3, 3] - want)))
        track = np.stack(track)
        nfr = len(times)
        slides, touches = [], 0
        for kk in range(track.shape[1]):
            inside = track[:, kk, 1] <= CL.CONTACT_EPS
            f = 0
            while f < nfr:
                if inside[f]:
                    g0 = f
                    while f + 1 < nfr and inside[f + 1]:
                        f += 1
                    seg = track[g0:f + 1, kk][:, [0, 2]]
                    slides.append(float(np.linalg.norm(seg - seg[0], axis=1).max()))
                    touches += 1
                f += 1
        loop_err = None
        if C["loop"]:
            loop_err = 0.0
            for ch in an.values():
                for tm, vals, _ in ch.values():
                    if len(vals) != len(tm):      # веса ключей формы: строка на кадр
                        vals = vals.reshape(len(tm), -1)
                    d = vals[-1] - vals[0]
                    if len(d) == 4 and np.dot(vals[-1], vals[0]) < 0:
                        d = vals[-1] + vals[0]
                    loop_err = max(loop_err, float(np.abs(d).max()))
        flip, flip_bone = 0.0, None
        bone_idx = [names.index(b) for b in S.NAMES]
        for a, b in zip(Wf[:-1], Wf[1:]):
            for bi, i in zip(S.NAMES, bone_idx):
                Ra = a[i][:3, :3] / np.linalg.norm(a[i][:3, :3], axis=0)
                Rb = b[i][:3, :3] / np.linalg.norm(b[i][:3, :3], axis=0)
                c = max(-1.0, min(1.0, (float(np.trace(Ra.T @ Rb)) - 1) / 2))
                sp = math.degrees(math.acos(c)) * P["fps"]
                if sp > flip:
                    flip, flip_bone = sp, bi
        r = dict(frames=nfr - 1, duration_s=round(times[-1], 4),
                 slide_max_mm=round(1000 * max(slides), 2), slide_mean_mm=round(1000 * float(np.mean(slides)), 2),
                 contacts_checked=touches, sink_max_mm=round(-1000 * float(min(0.0, track[:, :, 1].min())), 2),
                 soles_on_ground_min=support_min, hem_low_mm=round(1000 * hem_low, 1),
                 bone_speed_max_deg_s=round(flip, 1), bone_speed_max_bone=flip_bone)
        if loop_err is not None:
            r["loop_first_last_max_diff"] = float("%.2e" % loop_err)
        need = 1 if P.get("v") else 2                    # ходьба — хоть одна подошва на земле, стоя и в подъёме — обе
        ok = dict(slide=r["slide_max_mm"] <= CL.SLIDE_MAX_MM, sink=r["sink_max_mm"] <= CL.SINK_MAX_MM,
                  support=support_min >= need, hem_ground=hem_low * 1000 >= -HEM_SINK_MM, flips=flip <= CL.FLIP_DEG_S)
        if loop_err is not None:
            ok["loop"] = loop_err <= CL.LOOP_SEAM
        if load:
            pt = np.stack(prop_track)
            r.update(prop=load, prop_body_penetration_max_mm=round(1000 * pen_max, 1), prop_body_penetration_frame=pen_frame,
                     prop_body_penetration_bone=pen_where,
                     prop_sink_max_mm=round(-1000 * float(min(0.0, pt[:, :, 1].min())), 2),
                     hand_to_grip_max_mm=round(1000 * hand_err, 2))
            ok.update(prop_pen=pen_max * 1000 <= CL.PROP_PEN_MAX_MM, prop_sink=r["prop_sink_max_mm"] <= CL.PROP_SINK_MAX_MM,
                      hands=hand_err * 1000 <= CL.HAND_MM)
            if "event" in C:
                fe = int(round(C["event"]["t"] * P["fps"]))
                Mp = Wf[fe][names.index("Prop")]
                low = float(pt[fe][:, 1].min())
                upv = Mp[:3, 1] / np.linalg.norm(Mp[:3, 1])
                tilt = math.degrees(math.acos(max(-1.0, min(1.0, float(upv[1])))))
                side = range(0, fe + 1) if C["event"]["type"] == "grab" else range(fe, nfr)
                still = max(float(np.linalg.norm(pt[f] - pt[fe], axis=1).max()) for f in side)
                pj = np.array(C["event"]["prop_from_root"]["pos"])
                r.update(swap_frame=fe, swap_prop_low_mm=round(1000 * low, 2), swap_prop_tilt_deg=round(tilt, 3),
                         swap_static_mm=round(1000 * still, 3),
                         swap_json_vs_glb_mm=round(1000 * float(np.linalg.norm(Mp[:3, 3] - pj)), 3))
                ok["prop_swap"] = (abs(low) * 1000 <= CL.SWAP_MM and tilt <= CL.SWAP_DEG and still * 1000 <= CL.STATIC_MM
                                   and r["swap_json_vs_glb_mm"] <= 0.5)
        if "balance" in C:
            r["balance"] = C["balance"]
            ok["balance"] = C["balance_ok"]
        r["checks"] = ok
        r["verdict"] = "в норме" if all(ok.values()) else "мимо"
        out["clips"][name] = r
    return out


HAND_IN_MM = 5.0         # кисть в своём теле (бёдра, живот, голова) не глубже этого
HEADWEAR_IN_MM = 3.0     # убор в теле (плечи, спина, грудь, руки) не глубже этого
LAYER_IN_MM = 2.0        # пояс, нож и концы пояса в рубахе и понёве не глубже этого


def inside(allp, tri, pts, thr, reach=0.04):
    """Сколько точек вошли внутрь поверхности (ближайшая грань смотрит наружу, точка за ней) глубже thr; и наибольшая."""
    from mathutils.bvhtree import BVHTree
    used = np.unique(tri)
    remap = np.zeros(len(allp), int)
    remap[used] = np.arange(len(used))
    bvh = BVHTree.FromPolygons([tuple(p) for p in allp[used]], [tuple(int(x) for x in remap[f]) for f in tri])
    n, worst = 0, 0.0
    for p_ in pts:
        p = Vector(p_)
        loc, nor, _, dist = bvh.find_nearest(p, reach)
        if loc is not None and (p - loc).dot(nor) < 0:
            worst = max(worst, dist)
            if dist > thr:
                n += 1
    return n, worst


def intrusions(path, clips, head_c, head_r):
    """«Ничто не проходит сквозь другое» (производство §16) по готовому GLB, во всех клипах, с весом ключа подола:
    hem — ноги сквозь рубаху и понёву; hands_body — кисти в своём теле; headwear — убор в теле; layers — пояс и нож
    в рубахе. Ходьба и подъём — каждый кадр, «стоит» и позы дома — каждый третий (и последний)."""
    gl = R.GLB(path)
    names = gl.names()
    anims = gl.animations()
    nb, nh = names.index("chr_body"), names.index("chr_hair")
    body, hair = PB.Skin(gl, nb), PB.Skin(gl, nh)
    md = R.mesh_data(gl, nb)
    P, Cc, tri = md["P"], md["C"], md["tri"]
    dom = body.dominant(names)
    arm = np.array([d.endswith(("UpperArm", "LowerArm", "Hand")) for d in dom])
    headn = np.isin(dom, ["Head", "Neck"])
    hand_v = np.where(np.isin(dom, ["LeftHand", "RightHand"]))[0]
    legm = color_mask(Cc, BW.LEG_KEYS)
    crotch = (P[:, 1] > 0.60) & (np.abs(P[:, 0]) < 0.065)      # пах и верх бёдер изнутри: между ног под подолом
    covered = np.where(legm & (P[:, 1] > (BW.HEM + BW.RIM) * SC) & ~crotch)[0]
    feet = np.where((legm & (P[:, 1] <= (BW.HEM + BW.RIM) * SC)) | color_mask(Cc, ("shoe",)))[0]
    dressm = color_mask(Cc, BW.DRESS_KEYS)
    rad = P.copy()
    rad[:, 1] = 0.0
    rad /= np.maximum(1e-9, np.linalg.norm(rad, axis=1))[:, None]
    outer = dressm & (P[:, 1] < BW.BELT[0] * SC) & ((md["N"] * rad).sum(1) > 0.25)
    skirt_tri = tri[outer[tri].all(1)]
    rim_tri = (P[skirt_tri][:, :, 1] < (BW.HEM + BW.RIM) * SC).any(1)
    beltm = color_mask(Cc, ("belt", "knife", "knife_wood")) | (color_mask(Cc, ("ochre",)) & (P[:, 1] > 0.80 * SC))
    belt_v = np.where(beltm)[0]
    # подогнутый внутрь ворот и полюс под ним — внутри горловины: с ними ближняя грань врёт о «внутри» (знак)
    fold = (P[:, 1] > 1.24 * SC) & (np.hypot(P[:, 0], P[:, 2] + 0.015) < 0.068 * SC) & dressm
    keep = ~fold[tri].any(1)
    dress_tri = tri[(dressm & ~arm & ~beltm)[tri].all(1) & keep]
    t_hand = tri[(~arm)[tri].all(1) & keep]
    t_head = tri[(~headn)[tri].all(1) & keep]
    hc, hr = np.array(head_c), np.array(head_r)
    hw_out = np.where((((hair.P - hc) / hr) ** 2).sum(1) > 1.0)[0]      # убор снаружи головы (подогнутый край — внутри)
    out = {}
    for name, C in clips.items():
        an = anims[C["anim"]]
        times = sorted(set(float(t) for ch in an.values() for v in ch.values() for t in v[0]))
        step = 3 if (C.get("home") or name == "anm_stand") else 1
        frames = sorted(set(list(range(0, len(times), step)) + [len(times) - 1]))
        rec = dict(hem=(0, []), hands=(0, 0.0, None), head=(0, 0.0, None), layers=(0, 0.0))
        for fi in frames:
            t = times[fi]
            W = R.world_mats(gl, an, t)
            pb = body(W, PB.morph_weights(an, nb, t))
            ph = hair(W)
            n = pokes(pb, skirt_tri, rim_tri, covered, feet) if C.get("home") != "sleep" else 0
            if n:
                rec["hem"] = (max(rec["hem"][0], n), rec["hem"][1] + [fi])
            nh_, dh = inside(pb, t_hand, pb[hand_v], HAND_IN_MM / 1000)
            if dh > rec["hands"][1]:
                rec["hands"] = (max(rec["hands"][0], nh_), dh, fi)
            nw, dw = inside(pb, t_head, ph[hw_out], HEADWEAR_IN_MM / 1000)
            if dw > rec["head"][1]:
                rec["head"] = (max(rec["head"][0], nw), dw, fi)
            nl, dl = inside(pb, dress_tri, pb[belt_v], LAYER_IN_MM / 1000, reach=0.05)
            if dl > rec["layers"][1]:
                rec["layers"] = (max(rec["layers"][0], nl), dl, fi)
        r = dict(frames_checked=len(frames), skirt_poke_vertices_max=rec["hem"][0], skirt_poke_frames=rec["hem"][1][:12],
                 hands_in_body_max_mm=round(1000 * rec["hands"][1], 1), hands_in_body_frame=rec["hands"][2],
                 headwear_in_body_max_mm=round(1000 * rec["head"][1], 1), headwear_in_body_frame=rec["head"][2],
                 belt_in_dress_max_mm=round(1000 * rec["layers"][1], 1),
                 belt_in_dress_frame=rec["layers"][2] if len(rec["layers"]) > 2 else None)
        ok = dict(hem=rec["hem"][0] == 0, hands_body=rec["hands"][1] * 1000 <= HAND_IN_MM,
                  headwear=rec["head"][1] * 1000 <= HEADWEAR_IN_MM, layers=rec["layers"][1] * 1000 <= LAYER_IN_MM)
        out[name] = (r, ok)
    return out, dict(covered_leg_vertices=int(len(covered)), feet_vertices=int(len(feet)), skirt_faces=int(len(skirt_tri)),
                     hand_vertices=int(len(hand_v)), belt_vertices=int(len(belt_v)))


def probe_more(key, poses):
    """Подсадки новых проверок: кисть в бедро, голова запрокинута (убор в спину), таз вверх (стопы над землёй)."""
    N = len(poses) - 1
    for f, ps in enumerate(poses):
        u = f / N
        if key in ("field", "sit"):
            b = "LeftUpperArm" if key == "field" else "RightUpperArm"
            if 0.40 < u < 0.45:
                ps.G[b] = G.Rz(-30.0) @ ps.G[b]
            elif 0.45 <= u < 0.50:
                ps.G[b] = G.Rz(30.0) @ ps.G[b]
        if key in ("sack", "eat"):
            if 0.30 < u < 0.35:
                ps.G["Head"] = G.Rx(-75.0) @ ps.G["Head"]
            elif 0.35 <= u < 0.40:
                ps.G["Head"] = G.Rx(75.0) @ ps.G["Head"]
        if key == "field" and 0.60 < u < 0.66:
            ps.hips_pos = ps.hips_pos + Vector((0, 0.04, 0))


def pokes(allp, skirt_tri, rim_tri, covered, feet):
    """Сколько вершин ног вылезло сквозь рубаху и понёву (как clips.pokes); стопы — только сквозь стенку выше полосы."""
    from mathutils.bvhtree import BVHTree
    used = np.unique(skirt_tri)
    remap = {int(i): k for k, i in enumerate(used)}
    bvh = BVHTree.FromPolygons([tuple(p) for p in allp[used]], [tuple(remap[int(i)] for i in f) for f in skirt_tri])
    n = 0
    for grp, any_face in ((covered, True), (feet, False)):
        for i in grp:
            p = Vector(allp[i])
            loc, nor, fi, dist = bvh.find_nearest(p, 0.06)
            if loc is not None and (p - loc).dot(nor) > 0.003 and (any_face or not rim_tri[fi]):
                n += 1
    return n


LAP_Y = (0.50, 0.56, 0.80, 0.85)    # перед подола от колен до паха (высоты в покое, рост 1,58): сидя лежит на бёдрах
LAP_IN_MM = 5.0                      # сидя перед подола ниже верха бёдер не глубже этого (бёдер сеткой нет — провал)


def lap_top(legs, x, z, k, sag=0.020):
    """Верх бёдер сидя в точке (x, z), как poses.lap_top, но по суставам кадра: legs — {сторона: (таз, колено)}."""
    best = None
    for Hp, Kn in legs.values():
        t = (z - Hp[2]) / (Kn[2] - Hp[2])
        if t < 0.0 or t > 1.12:
            return None
        ax = Hp[0] + (Kn[0] - Hp[0]) * min(t, 1.0)
        ay = Hp[1] + (Kn[1] - Hp[1]) * min(t, 1.0)
        r = (0.046 + 0.012 * G.smoothstep(0.30, 0.75, t)) * k
        dx = abs(x - ax)
        if dx < r:
            h = ay + math.sqrt(r * r - dx * dx)
        elif abs(x) < abs(ax):
            h = ay + r - sag * k
        else:
            h = None
        if h is not None:
            best = h if best is None else max(best, h)
    return best


def lap_mask(P, Cc):
    """Перед подола от колен до паха: (вершины, доля подъёма по высоте)."""
    y = P[:, 1] / SC
    m = color_mask(Cc, BW.DRESS_KEYS) & (y > LAP_Y[0]) & (y < LAP_Y[3]) & (P[:, 2] > 0.03 * SC)
    idx = np.where(m)[0]
    return idx, np.array([B.smooth(LAP_Y[0], LAP_Y[1], y[i]) * B.smooth(LAP_Y[3], LAP_Y[2], y[i]) for i in idx])


def lap_rise(sk, ps, delta, seat, lap=0.010, probe=False):
    """Ключ подола сидя, вторая половина: poses.skirt_key опускает перед, что встал над коленями подносом, а тот, что
    ушёл ниже верха бёдер (у паха бедру он отдаётся мало — body_woman.FRONT_LEG), поднимает на них с тем же зазором
    lap. Бёдер сеткой нет: без этого ткань сидя проваливалась бы в бедро у живота. probe — подсадка: левая половина
    переда ложится на 3 см ниже верха бёдер. -> (ключ, сколько вершин подняли, наибольший подъём, м)"""
    M = sk.mats(ps)
    legs = {s_: (np.array(seat.legs[s_]["Hp"]), np.array(seat.legs[s_]["K"])) for s_ in seat.legs}
    out = delta.copy()
    idx, wr = lap_mask(sk.V, sk.C)
    n, worst = 0, 0.0
    for i, w_ in zip(idx, wr):
        Mi = np.zeros((4, 4))
        for b, m in M.items():
            w = sk.Wt[i, sk.idx[b]]
            if w > 0:
                Mi += w * m
        X = Mi[:3, :3] @ (sk.V[i] + delta[i]) + Mi[:3, 3]
        top = lap_top(legs, X[0], X[2], seat.k)
        if top is None:
            continue
        want = top + lap * seat.k
        if probe and sk.V[i][0] > 0:
            want = top - 0.03 * seat.k
        elif X[1] >= want:
            continue
        Xt = X.copy()
        Xt[1] = X[1] + (want - X[1]) * (1.0 if probe and sk.V[i][0] > 0 else w_)
        out[i] = np.linalg.solve(Mi[:3, :3], Xt - Mi[:3, 3]) - sk.V[i]
        n += 1
        worst = max(worst, abs(float(Xt[1] - X[1])))
    return out, n, worst


def lap_check(path, clips):
    """Сидя (сидит, ест, прядёт) перед подола над бёдрами не ниже их верха больше LAP_IN_MM: верх бёдер — по суставам
    кадра, как ключ (lap_top). Каждый третий кадр и последний."""
    gl = R.GLB(path)
    names = gl.names()
    anims = gl.animations()
    nb = names.index("chr_body")
    body = PB.Skin(gl, nb)
    md = R.mesh_data(gl, nb)
    idx, _ = lap_mask(md["P"], md["C"])
    out = {}
    for name, C in clips.items():
        an = anims[C["anim"]]
        times = sorted(set(float(t) for ch in an.values() for v in ch.values() for t in v[0]))
        worst, wf, n_over = 0.0, None, 0
        for fi in sorted(set(list(range(0, len(times), 3)) + [len(times) - 1])):
            W = R.world_mats(gl, an, times[fi])
            pb = body(W, PB.morph_weights(an, nb, times[fi]))
            legs = {s_: (W[names.index(s_ + "UpperLeg")][:3, 3], W[names.index(s_ + "LowerLeg")][:3, 3])
                    for s_ in ("Left", "Right")}
            for i in idx:
                top = lap_top(legs, pb[i, 0], pb[i, 2], K)
                if top is None:
                    continue
                n_over += 1
                if top - pb[i, 1] > worst:
                    worst, wf = float(top - pb[i, 1]), fi
        out[name] = (dict(skirt_below_lap_max_mm=round(1000 * worst, 1), skirt_below_lap_frame=wf, lap_samples=n_over),
                     dict(lap=worst * 1000 <= LAP_IN_MM and n_over > 0))
    return out


def cover_feet(path, clip):
    """Сон: все туфли под покрывалом — по цвету её обуви. poses_build.check_glb ищет туфли по цвету мужской обуви
    (body.COL), а у Милуши обувь своего цвета (people.json): туфель не находилось, и cover_feet молчала всегда (нашла
    подсадка). Тот же poses_build.cover_check, каждый третий кадр и последний; нет туфель — «мимо», а не «в норме»."""
    gl = R.GLB(path)
    names = gl.names()
    an = gl.animations()[clip["anim"]]
    nb, nbl = names.index("chr_body"), names.index("prop_blanket")
    body, bl = PB.Skin(gl, nb), PB.Skin(gl, nbl)
    tri = R.mesh_data(gl, nbl)["tri"]
    shoe = np.where(color_mask(R.mesh_data(gl, nb)["C"], ("shoe",)))[0]
    times = sorted(set(float(t) for ch in an.values() for v in ch.values() for t in v[0]))
    worst = 0
    for fi in sorted(set(list(range(0, len(times), 3)) + [len(times) - 1])):
        W = R.world_mats(gl, an, times[fi])
        worst = max(worst, PB.cover_check(bl(W), tri, body(W, PB.morph_weights(an, nb, times[fi])), shoe)[2])
    ok = worst == 0 and len(shoe) > 0
    return dict(feet_uncovered_max=int(worst), shoe_vertices=int(len(shoe))), dict(cover_feet=ok)


def probe_hem(key, poses):
    """Подсадка подола в землю: таз на 9 см ниже в середине клипа «стоит» — подол ложится в землю."""
    if key != "stand":
        return
    N = len(poses) - 1
    for f, ps in enumerate(poses):
        if 0.85 < f / N < 0.92:
            ps.hips_pos = ps.hips_pos - Vector((0, 0.09, 0))


def scale_errors():
    """Рост внутри пола — масштабом фигуры: насколько разойдутся лавка, стол и мешок у 1,53 и 1,63."""
    out = {}
    for h in (1.53, 1.63):
        s = h / H
        out["%.2f" % h] = dict(scale=round(s, 4), seat_buttocks_mm=round(1000 * (s - 1) * PO.SEAT_Y, 1),
                               table_top_vs_bowl_mm=round(1000 * (s - 1) * PO.TABLE_Y, 1),
                               sack_height_mm=round(1000 * (s - 1) * 0.886, 1),
                               log_diameter_mm=round(1000 * (s - 1) * 0.144, 1))
    return out


PEOPLE = os.path.join(os.path.dirname(HERE), "people", "people.json")
WOMEN = ("gostyata", "milusha", "nezhka")
BLANKETS = {"gostyata": "светлая овчина", "milusha": "бурая", "nezhka": "серая"}


def build(out_dir, previews_dir, no_render=False, probe=False, clip_keys=ALL, frames_side=8, person_id=None,
          preview_clips=""):
    """Одна женщина: по people.json (person_id) — свой рост, свои суставы, свои клипы, свой файл chr_woman_<id>.glb;
    без person_id — прежняя женщина 1,58 (chr_woman.glb)."""
    global H, K, NAME, SC, PON_, PAL_
    people = json.load(open(PEOPLE)) if person_id else None
    person = BW.person_of(people, person_id) if person_id else None
    H = float(person["height_m"]) if person else BW.H
    K = H / S.REF_H
    S.add_figure("woman_" + (person_id or "158"), H)
    NAME = "chr_woman_" + person_id if person_id else "chr_woman"
    SC = H / BW.H
    os.makedirs(out_dir, exist_ok=True)
    g.fresh_scene()
    sc = bpy.context.scene
    sc.render.fps = 30
    sc.render.fps_base = 1.0
    t0 = time.perf_counter()
    arm_ob, rig_err = S.build_armature("chr_rig", H)
    allp = BW.build_person(person, people, H, thigh=4.0 if probe else 1.0, belt_shrink=0.02 if probe else 0.0)
    parts = {k_: v_ for k_, v_ in allp.items() if not k_.startswith("_")}
    who = parts["chr_body"].who
    PON_, PAL_ = who.get("pon", BW.PON), parts["chr_body"].pal
    braid = allp.get("_braid")
    contact = parts["chr_body"]                       # тело для касаний мешка: у девушки — вместе с косой
    if braid is not None:
        contact = MK.MeshT("contact", PAL_)
        contact.extend(parts["chr_body"])
        contact.extend(braid)
    sect = BW.section_norm_for(H, who.get("pon"), who.get("poneva", True))
    WOMAN_POSE["spin"]["draft_hold"] = (-0.110 - max(0.0, BW.H - H) * 0.6, -0.100, 0.100)   # ниже ростом — дальше от лопасти
    mat = g.make_material("mat_chr_vcol", rough=0.85)
    part_obs = {name: MK.make_object_t(mb, arm_ob, mat, probe_mix=probe) for name, mb in parts.items()}
    objs = list(part_obs.values())
    props = B.props()
    sack = props["sack"]
    sack.carry = ("UpperChest", L.carry_relation(sack, contact, H))
    props["log"].carry, log_axis = log_carry(props["log"], parts["chr_body"])
    prop_obs = {}
    for key, pr in props.items():
        prop_obs[key] = B.make_object(pr.mb, arm_ob, mat)
        objs.append(prop_obs[key])
    spoon_mb = PO.spoon_mesh(H)
    spindle_mb, grip_rest = PO.spindle_mesh(H, offset=0.06 if probe else 0.0)
    hand_obs = {"spoon": B.make_object(spoon_mb, arm_ob, mat), "spindle": B.make_object(spindle_mb, arm_ob, mat)}
    objs += list(hand_obs.values())
    for o in list(prop_obs.values()) + list(hand_obs.values()):
        PO.add_cyl_uv(o, H)                       # ноше — прежняя развёртка (договор о ткани её пока не касается)
    seat = PO.Seat(H)
    sk = PO.Skinner(parts["chr_body"], H, PAL_)
    cloth = sk.mask(*BW.DRESS_KEYS) & (sk.V[:, 1] < BW.BELT[0] * SC)
    bench = [b for b in PO.furniture("sit") if b[0] == "bench"][0]
    delta, moved, worst = PO.skirt_key(sk, seat.reference(), bench[1:], cloth, seat=seat, section=sect)
    delta, lap_n, lap_up = lap_rise(sk, seat.reference(), delta, seat, probe=probe)   # перед, что ниже бёдер, — на них
    body_ob = part_obs["chr_body"]
    body_ob.shape_key_add(name="Basis", from_mix=False)
    kb = body_ob.shape_key_add(name=PB.KEY_NAME, from_mix=False)
    kb.data.foreach_set("co", [x for i, p in enumerate(sk.V) for x in S.to_b(Vector(p + delta[i]))])
    kb.value = 0.0
    # подол лёжа: ключ по позе сна (ноги согнуты), подол ложится на ноги и на лежанку
    P_sl = PO.sleep_params(H)
    P_sl.update(WOMAN_POSE["sleep"])
    sl_parts = dict(parts, chr_hair=allp.get("_cap", parts["chr_hair"]))
    sleep_obj = PO.Sleep(P_sl, sl_parts, cols=dict(torso=BW.TORSO_KEYS, pal=PAL_), section=sect, back_extra=braid)
    d_lie, moved_lie, worst_lie = sleep_obj.lie_key(keys=BW.DRESS_KEYS + ("lining",), probe=probe)
    kl = body_ob.shape_key_add(name="skirt_lie", from_mix=False)
    kl.data.foreach_set("co", [x for i, p in enumerate(sk.V) for x in S.to_b(Vector(p + d_lie[i]))])
    kl.value = 0.0
    key_db = body_ob.data.shape_keys
    t1 = time.perf_counter()
    clips, acts, info_out = {}, {}, {}
    keys = clip_keys.split(",")
    walk_ref = {}
    blanket = None
    for key in keys:
        if key in CL.HOME:
            pf, cls_ = PO.CLASSES[key]
            P = pf(H)
            P.update(WOMAN_POSE.get(key, {}))
            if key == "sleep":
                obj, P = sleep_obj, sleep_obj.P
                bpal = dict(PAL_)
                if person is not None:
                    bc = people["blanket"]["variants"][BLANKETS[person_id]]
                    bpal.update(blanket=bc, blanket_edge=BW.darken(bc, 0.68))
                bl_mb, bl_info = PO.blanket_mesh(obj, probe=probe, pal=bpal,
                                                 fab=(lambda key: MK.CLO.blanket_fabric(people)) if people else None)
                blanket = (MK.make_object_t(bl_mb, arm_ob, mat), bl_mb, bl_info)
                objs.append(blanket[0])
            else:
                obj = cls_(P, seat)
            N = int(round(P["T"] * PO.FPS))
            poses = [obj.pose(f / N) for f in range(N)]
            poses.append(poses[0])
            if probe:
                PB.probe(key, poses, N, obj, P)
                probe_more(key, poses)
            P["frames"], P["fps"] = N, PO.FPS
            name, wkey = P["name"], (0.0 if key == "sleep" else 1.0)
            acts[name] = bake(arm_ob, name + "-loop", poses, key_db, {PB.KEY_NAME: wkey, "skirt_lie": 1.0 - wkey})
            hp = AN.HAND_PROPS.get(key)
            info_out[name] = dict(
                events=[], load=None, loop=True, pose=key,
                anchor=AN.anchor_name(key, P["place"], 1) + " (и любая " + key + "_" + P["place"] + "_N)",
                hand_prop=dict(mesh="prop_" + hp[1], bone=hp[0]) if hp else None, skirt_key_weight=wkey,
                pose_numbers={k_: round(v_, 3 if k_.endswith("_m") else 1) for k_, v_ in obj.stats.items()},
                playback_rule="играть ×1; Root — в точке места (anchors.py), лицом по +Z точки")
            if key == "sleep":
                info_out[name].update(contact=obj.contact, also_for="sleep_polati_N — тот же клип",
                                      cover=dict(mesh="prop_blanket", rule="видно только в этом клипе", **bl_info))
            clips[name] = dict(P=P, anim=name + "-loop", loop=True, load=None, home=key)
            continue
        if key in CL.LIFTS:
            lf = L.Lift(CL.LIFTS[key], sack, contact, H)
            lf.setup(sack.carry[1])
            poses, infos = lf.poses()
            if probe:
                CL.probe(key, None, poses, lf)
            P = dict(lf.P, frames=lf.N, fps=L.FPS, v=0.0)
            bal = CL.lift_balance(lf, poses)
            bal_ok = all(v is None or v >= CL.BAL_MM for k_, v in bal.items() if k_ != "leaning")
            name = P["name"]
            ev = CL.lift_events(lf)
            kn = [x for i in infos for x in i["knee"]]
            dz = [x for i in infos for x in i["dorsi"]]
            info_out[name] = dict(
                events=ev, load="sack", loop=False,
                stance={("L" if s > 0 else "R"): dict(ankle=[round(c, 4) for c in A_], toe_out_deg=L.STANCE[s][2])
                        for s, (A_, _, _) in lf.feet.items()},
                lift=dict(knee_max_deg=round(max(kn), 1), ankle_dorsi_max_deg=round(max(dz), 1),
                          leg_margin_min_mm=round(1000 * min(x for i in infos for x in i["margin"]), 2),
                          arm_reach_margin_min_mm=round(1000 * lf.reach_min, 1), elbow_flex_max_deg=round(lf.elbow_max, 1),
                          balance_margin_mm=bal, sack_ground_z_m=round(lf.z_ground, 4)),
                next_clip="anm_walk_sack-loop" if lf.kind == "pickup" else "anm_stand-loop",
                playback_rule="играть ×1; игра ставит человека так, чтобы Root + prop_from_root пришёлся на мешок на земле, "
                              "и подменяет мешок на событии")
            acts[name] = bake(arm_ob, name, poses, key_db, 0.0)
            clips[name] = dict(P=P, anim=name, loop=False, load="sack", holding=[lf.holding(f / L.FPS) for f in range(lf.N + 1)],
                               event=ev[0], balance=bal, balance_ok=bal_ok)
            continue
        P = G.stand_params(H) if key == "stand" else G.walk_params(key, H)
        if P.get("load"):
            P["prop"] = props[P["load"]]
        W, poses, infos = CL.loop_poses(P)
        if probe:
            CL.probe(key, P, poses)
            probe_hem(key, poses)
            probe_more(key, poses)
            if key == "road":
                last, _ = W.pose(0.0)
                last.G["Head"] = G.Rx(5.0) @ last.G["Head"]
                poses[-1] = last
        name = P["name"]
        ent = dict(P=P, anim=name + "-loop", loop=True, load=P.get("load"), holding=[True] * (P["frames"] + 1))
        if key in ("field", "sack"):
            walk_ref[key] = walk_com_offset(poses, infos, P.get("prop"))
        if key == "stand":
            kn = [f["knee"] for i in infos for f in i["feet"].values()]
            gd = dict(knee_min_deg=round(min(kn), 1), knee_max_deg=round(max(kn), 1),
                      leg_margin_min_mm=round(1000 * min(f["margin"] for i in infos for f in i["feet"].values()), 2))
            ev = []
        else:
            gd = CL.diag(W, poses, infos, P)
            ev = CL.events_of(W, P)
        info_out[name] = dict(events=ev, gait=gd, load=P.get("load"), loop=True,
                              arm_reach_margin_mm=round(1000 * getattr(W, "reach", 0.0), 1) if P.get("load") else None)
        acts[name] = bake(arm_ob, name + "-loop", poses, key_db, 0.0)
        clips[name] = ent
    if "field" in walk_ref and "sack" in walk_ref:
        d = 1000 * (walk_ref["sack"] - walk_ref["field"])
        bal = dict(com_ahead_of_support_field_mm=round(1000 * walk_ref["field"], 1),
                   com_ahead_of_support_sack_mm=round(1000 * walk_ref["sack"], 1), diff_mm=round(d, 1))
        clips["anm_walk_sack"].update(balance=bal, balance_ok=abs(d) <= CL.WALK_COM_MM)
    t2 = time.perf_counter()
    arm_ob.animation_data.action = None
    if key_db.animation_data is not None:
        key_db.animation_data.action = None
        for act in acts.values():
            tr = key_db.animation_data.nla_tracks.new()
            tr.name = act.name
            st = tr.strips.new(act.name, 0, act)
            st.action_slot = next(sl for sl in act.slots if sl.target_id_type == "KEY")
    for pb in arm_ob.pose.bones:
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.location = (0, 0, 0)
    glb = os.path.join(out_dir, NAME + ".glb")
    bpy.context.view_layer.update()
    keep = {o.name for o in objs} | {arm_ob.name}
    for o in list(bpy.context.view_layer.objects):
        o.select_set(o.name in keep)
    bpy.context.view_layer.objects.active = arm_ob
    kw = dict(filepath=glb, export_format="GLB", use_selection=True, export_yup=True,
              export_cameras=False, export_lights=False, export_normals=True,
              export_vertex_color="ACTIVE", export_all_vertex_colors=False,
              export_active_vertex_color_when_no_material=True,
              export_materials="EXPORT", export_skins=True, export_influence_nb=4,
              export_animations=True, export_animation_mode="ACTIONS", export_force_sampling=True,
              export_frame_step=1, export_optimize_animation_size=False, export_def_bones=False,
              export_extras=False, export_morph=True, export_tangents=True)
    have = bpy.ops.export_scene.gltf.get_rna_type().properties.keys()
    for kk, vv in (("export_morph_normal", True), ("export_morph_tangent", False), ("export_morph_animation", True),
                   ("export_try_sparse_sk", False), ("export_merge_animation", "ACTION")):
        if kk in have:
            kw[kk] = vv
    bpy.ops.export_scene.gltf(**kw)
    t3 = time.perf_counter()
    chk = check_glb(glb, {n: C for n, C in clips.items() if "home" not in C}, props)
    home = {C["home"]: dict(P=C["P"], anim=C["anim"], pose=C["home"]) for C in clips.values() if "home" in C}
    if home:
        meta = dict(spindle_grip_rest=list(grip_rest), k=K, head_nodes=("chr_hair",),
                    torso_cols=[PAL_[x] for x in BW.TORSO_KEYS if x in PAL_], pants_col=PAL_["pants"])
        hk = PB.check_glb(glb, home, meta)
        for n, C in clips.items():
            if "home" in C:
                chk["clips"][n] = hk["clips"][C["home"]]
        chk["morph"] = dict(targets=hk["morph_targets"], names=hk["morph_names"])
        for n, C in clips.items():
            if C.get("home") == "sleep" and blanket is not None:   # туфли под покрывалом — по её цвету обуви
                r_, ok_ = cover_feet(glb, C)
                chk["clips"][n].setdefault("cover", {}).update(r_)
                chk["clips"][n]["checks"].update(ok_)
    intr, intr_info = intrusions(glb, clips, parts["chr_body"].head["center"], parts["chr_body"].head["radii"])
    for n, (r_, ok_) in intr.items():
        chk["clips"][n].update(r_)
        chk["clips"][n]["checks"].update(ok_)
        chk["clips"][n]["verdict"] = "в норме" if all(chk["clips"][n]["checks"].values()) else "мимо"
    chk["intrusions"] = intr_info
    sitting = {n: C for n, C in clips.items() if C.get("home") in ("sit", "eat", "spin")}
    for n, (r_, ok_) in lap_check(glb, sitting).items():                 # сидя перед подола не в бёдрах
        chk["clips"][n].update(r_)
        chk["clips"][n]["checks"].update(ok_)
    import men_check as MC                                # одна ткань на грань (cloth.py п. 7) — проверка мужчин
    gl_ = R.GLB(glb)
    mixed = sum(MC.fabric_mixed(gl_, gl_.names().index(nm)) for nm in ("chr_body", "chr_hair", "prop_blanket")
                if nm in gl_.names())
    chk["fabric_faces_mixed"] = mixed
    for n in chk["clips"]:
        chk["clips"][n]["checks"]["fabric"] = mixed == 0
        chk["clips"][n]["verdict"] = "в норме" if all(chk["clips"][n]["checks"].values()) else "мимо"
    t4 = time.perf_counter()
    with open(glb, "rb") as fh:
        sha = hashlib.sha256(fh.read()).hexdigest()
    info = g.glb_info(glb)
    gl = R.GLB(glb)
    col_acc = gl.js["meshes"][gl.js["nodes"][gl.names().index("chr_body")]["mesh"]]["primitives"][0]["attributes"]
    alph = gl.acc(col_acc["COLOR_0"])
    fabrics = sorted({MK.CLO.fabric_of_alpha(a) for a in alph[:, 3]}) if alph.shape[1] == 4 else None
    tri = {k_: mb.tris() for k_, mb in parts.items()}
    J = S.joints(H)
    stats = dict(
        person=(dict(id=person_id, name=person["name"], face_column=person["face"]["column"],
                     poneva_colorway=(person["clothes"].get("poneva") or {}).get("colorway", 0),
                     blanket=BLANKETS[person_id], married=person.get("married"),
                     rule="окно: face_id = столбец лица, poneva = раскраска; рост — свой файл, масштаба узла нет")
                if person else None),
        figure=dict(name="woman", height_m=H, bones=len(S.NAMES), bone_names=S.NAMES, extra_bones=list(S.EXTRA),
                    joints_m={b: [round(x, 4) for x in J[b]] for b in S.NAMES if not b.startswith("Right")},
                    triangles=tri, triangles_total=sum(tri.values()),
                    vertices_total=sum(len(mb.V) for mb in parts.values()),
                    bbox_m=dict(y_max=round(max(p.y for mb in parts.values() for p in mb.V), 3),
                                x_halfspan_tpose=round(max(abs(p.x) for mb in parts.values() for p in mb.V), 3)),
                    closed_parts_bad_edges=sum(B.edge_errors(mb) for mb in parts.values()),
                    component_volume_min_m3=float("%.2e" % min(min(B.component_volumes(mb)) for mb in parts.values())),
                    rig_build_axes_err=float("%.2e" % rig_err), body_mass_kg=round(L.BODY_MASS * K ** 3, 1),
                    head=parts["chr_body"].head, heads={"chr_hair": "убор замужней: повойник и убрус"},
                    eye_uv_v=round(MK.CLO.face_uv((BW.EYE[0] * K, BW.EYE[1] * K, BW.EYE[2] * K),
                                                  parts["chr_body"].head["center"], parts["chr_body"].head["radii"])[1], 3),
                    eye_uv_u=round(MK.CLO.face_uv((BW.EYE[0] * K, BW.EYE[1] * K, BW.EYE[2] * K),
                                                  parts["chr_body"].head["center"], parts["chr_body"].head["radii"])[0], 3),
                    fabric_numbers_in_body=fabrics, colors={k_: PAL_[k_] for k_ in sorted(set(parts["chr_body"].K) |
                                                                                           set(parts["chr_hair"].K)) if k_ != MK.FACE},
                    scale_in_game=dict(rule="рост 1,53…1,63 — масштаб всей фигуры; скорость клипа ÷ (рост / 1,58)",
                                       errors=scale_errors())),
        props={k_: dict(mesh="prop_" + k_, bone="Prop", triangles=pr.mb.tris(), mass_kg=pr.mass,
                        size_m=[round(x, 3) for x in pr.size], carry=dict(bone=pr.carry[0], prop_in_bone=CL.mat_json(pr.carry[1])))
               for k_, pr in props.items()},
        log_axis_on_shoulder_m=[round(x, 4) for x in log_axis],
        skirt_key=dict(name=PB.KEY_NAME, vertices_moved=int(moved), max_shift_in_pose_mm=round(1000 * worst, 1),
                       lap=dict(raised_vertices=int(lap_n), max_raise_mm=round(1000 * lap_up, 1),
                                rule="сидя перед подола, что ушёл ниже верха бёдер, поднят на них (lap_rise)"),
                       morph=chk.get("morph"), lie=dict(name="skirt_lie", vertices_moved=int(moved_lie),
                                                        max_shift_in_pose_mm=round(1000 * worst_lie, 1),
                                                        rule="подол лёжа — на ногах и на лежанке; вес 1 во сне, 0 в остальных"),
                       weights="в каждом клипе оба: skirt_sit 1 сидя (сидит, ест, прядёт), skirt_lie 1 лёжа, иначе 0"),
        uv=dict(layer="UVMap -> TEXCOORD_0", kind="по частям (cloth.py): u — дуга от шва сзади, м; v — высота вдоль оси, "
                "м; лицо — прямая проекция спереди; покрывало — плоско в позе сна, м"),
        clips={n: dict(name=C["anim"], frames=C["P"]["frames"], fps=C["P"]["fps"],
                       duration_s=round(C["P"]["frames"] / C["P"]["fps"], 4), speed_mps=C["P"].get("v", 0.0),
                       step_m=round(C["P"].get("step", 0.0), 4), stride_m=round(C["P"].get("stride", 0.0), 4),
                       cadence_steps_per_min=round(120.0 / C["P"]["T"], 1) if C["P"].get("v") else 0.0,
                       playback_rule=("скорость клипа = v / (%.2f · рост/1,58) — тогда стопа не скользит" % C["P"]["v"])
                       if C["P"].get("v") else info_out[n].get("playback_rule", "играть ×1"),
                       **{k_: v_ for k_, v_ in info_out[n].items() if k_ != "playback_rule"}) for n, C in clips.items()},
        checks=chk, glb=dict(bytes=info["bytes"], sha256=sha, nodes=len(info["nodes"])),
        seconds=dict(figure=round(t1 - t0, 2), clips=round(t2 - t1, 2), export=round(t3 - t2, 2), check=round(t4 - t3, 2)))
    if blanket is not None:
        stats["props"]["blanket"] = dict(mesh="prop_blanket", bones="кости тела, веса от ближайших вершин",
                                         bad_edges=B.edge_errors(blanket[1]),
                                         volume_ok=min(B.component_volumes(blanket[1])) > 0, **blanket[2])
    if not no_render:
        os.makedirs(previews_dir, exist_ok=True)
        tmp = os.path.join(out_dir, "frames_woman")
        os.makedirs(tmp, exist_ok=True)
        t5 = time.perf_counter()
        fmat = g.make_material("mat_furn", rough=0.9)
        for n, C in clips.items():
            if preview_clips and C.get("home", n.replace("anm_walk_", "").replace("anm_", "")) not in preview_clips.split(","):
                continue
            for key, ob in prop_obs.items():
                ob.hide_render = key != C["load"]
            for key, ob in hand_obs.items():
                ob.hide_render = C.get("home") != CL.HAND_OF[key]
            if blanket is not None:
                blanket[0].hide_render = C.get("home") != "sleep"
            if "home" in C:
                pose = C["home"]
                lift_y = PO.SEAT_Y if pose == "sleep" else 0.0
                arm_ob.location = (0.0, 0.0, lift_y)
                mk = bpy.data.objects.get("marks")
                if mk is not None:
                    mk.hide_render = True
                fo = PB.furniture_object(pose, lift_y, fmat)
                for view, nf, cols in (("side", frames_side, 4), ("game", 6, 3)):
                    ps_ = PB.render_strip(arm_ob, key_db, acts[n], dict(P=C["P"], pose=pose),
                                          os.path.join(tmp, "home_%s_%s" % (pose, view)), nf, view)
                    stats.setdefault("previews", {})["woman_%s_%s" % (pose, view)] = g.compose_png(
                        ps_, cols, os.path.join(previews_dir, "%s_%s_%s.png" % (NAME.replace("chr_", ""), pose, view)))
                bpy.data.objects.remove(fo)
                arm_ob.location = (0.0, 0.0, 0.0)
                key_db.animation_data.action = None
                continue
            mk = bpy.data.objects.get("marks")
            if mk is not None:
                mk.hide_render = False
            short = n.replace("anm_walk_", "walk_").replace("anm_", "")
            loop = C["loop"]
            ps_ = CL.render_strip(arm_ob, acts[n], C["P"], os.path.join(tmp, short + "_side"), frames_side, "side", loop)
            stats.setdefault("previews", {})["woman_" + short + "_side"] = g.compose_png(
                ps_, frames_side, os.path.join(previews_dir, NAME.replace("chr_", "") + "_" + short + "_side.png"))
            pg = CL.render_strip(arm_ob, acts[n], C["P"], os.path.join(tmp, short + "_game"), 6, "game", loop)
            stats["previews"]["woman_" + short + "_game"] = g.compose_png(
                pg, 6, os.path.join(previews_dir, NAME.replace("chr_", "") + "_" + short + "_game.png"))
        stats["seconds"]["render"] = round(time.perf_counter() - t5, 2)
    stats["seconds"]["total_in_blender"] = round(time.perf_counter() - T0, 2)
    secs = stats.pop("seconds")
    with open(os.path.join(out_dir, NAME + ".json"), "w") as fh:
        json.dump(stats, fh, indent=1, ensure_ascii=False)
    with open(os.path.join(out_dir, NAME + "_build.json"), "w") as fh:
        json.dump(dict(seconds=secs, glb_sha256=sha), fh, indent=1, ensure_ascii=False)
    short = {n: dict(verdict=c["verdict"], bad=[k_ for k_, ok in c["checks"].items() if not ok]) for n, c in chk["clips"].items()}
    print("WOMAN", json.dumps(dict(skeleton=chk["skeleton"], clips=short, seconds=secs, tris=stats["figure"]["triangles_total"],
                                   sha=sha[:16]), ensure_ascii=False))
    bad = [n for n, c in chk["clips"].items() if c["verdict"] != "в норме"]
    if probe:
        fam = {n: ("дом" if "home" in C else "основные") for n, C in clips.items()}
        caught, missed = {}, []
        for f in sorted(set(fam.values())):
            mine = {n: c for n, c in chk["clips"].items() if fam.get(n) == f}
            for k_ in sorted({k_ for c in mine.values() for k_ in c["checks"]}):
                caught.setdefault(f, {})[k_] = [n for n, c in mine.items() if not c["checks"].get(k_, True)]
                if not caught[f][k_]:
                    missed.append("%s: %s" % (f, k_))
        if missed:
            raise SystemExit("подсадка не поймана проверками: " + ", ".join(missed))
        print("PROBE поймана всеми проверками:", json.dumps(caught, ensure_ascii=False))
    elif bad:
        raise SystemExit("проверка: мимо — " + json.dumps({n: short[n] for n in bad}, ensure_ascii=False))
    return stats


def main():
    A = args()
    who = WOMEN if A.person == "all" else ((None,) if A.person == "default" else (A.person,))
    bad = []
    for pid in who:
        try:
            build(A.out, A.previews, A.no_render, A.probe, A.clips, A.frames_side, pid, A.preview_clips)
        except SystemExit as e:                       # одна не прошла — остальных всё равно собрать
            bad.append("%s: %s" % (pid, e))
    if bad:
        raise SystemExit("; ".join(bad))


if __name__ == "__main__":
    main()
