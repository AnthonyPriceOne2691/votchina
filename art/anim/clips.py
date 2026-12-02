"""Фигурка человека со скелетом и движения: GLB, события, проверки числами, ленты кадров.

Запуск из корня проекта, одной командой:
  blender -b --python-exit-code 1 -P art/anim/clips.py -- --out art/anim/out --previews art/anim/previews
Пишет:
  art/anim/out/chr_man.glb   — тело (рубаха, порты, онучи, туфли) с ключом формы подола skirt_sit, волосы и борода на
                               кости Head, ноша (мешок, бревно) на кости Prop, ложка и веретено на кости RightHand;
                               скелет 24 кости (23 по профилю гуманоида Godot и Prop); у всех сеток развёртка TEXCOORD_0;
                               клипы 30 к/с: петли ходьбы и «стоит» (-loop, на месте: человека двигает игра),
                               «поднимает» и «кладёт», позы дома (сидит, ест, прядёт, спит — Root в точке места);
  art/anim/out/chr_man.json  — числа: кости, треугольники, шаг, события (шаг; захват и отпускание ноши с местом Prop),
                               проверки по сетке из GLB, хэш файла — от пересборки к пересборке тот же;
  art/anim/out/chr_man_build.json — время сборки (меняется каждый раз);
  art/anim/previews/<клип>_side.png и _game.png — лента кадров сбоку и с камеры игры (55°).
Ключи: --clips; --no-render (без картинок, для проверки повтора побайтно); --frames-side 8;
--probe — подсадка: каждая проверка обязана сказать «мимо» хотя бы раз.
Одни параметры — побайтно тот же GLB (случайностей нет).
"""
import argparse
import hashlib
import importlib
import json
import math
import os
import sys
import time

sys.dont_write_bytecode = True        # не писать __pycache__ рядом со скриптами
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "blender"))
if __name__ == "__main__":
    # clips.py идёт сценарием Blender (__main__), а сборки клипов берут «import clips as CL» — пусть это будет он же, а
    # не вторая копия модуля, где HGT и всё, что ставит main, осталось по умолчанию (02.12: проверка подола в клипах
    # бревна у Завида 1,65 мерила в росте 1,70 — кольцо у паха не отсекалось, 18 «протыканий»)
    sys.modules["clips"] = sys.modules[__name__]

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402

import anchors as AN  # noqa: E402
import meshkit as MK  # noqa: E402
import body as B  # noqa: E402
import gait as G  # noqa: E402
import glbread as R  # noqa: E402
import lift as L  # noqa: E402
import poses as PO  # noqa: E402
import poses_build as PB  # noqa: E402
import men_check as MC  # noqa: E402
import skel as S  # noqa: E402
import vgeo as g  # noqa: E402

T0 = time.perf_counter()
CONTACT_EPS = 0.0015    # подошва ближе к земле, чем 1,5 мм, — касается (пятка за кадр до удара висит на 1,7 мм)
SLIDE_MAX_MM = 3.0      # скольжение точки подошвы за одно касание не больше этого
SINK_MAX_MM = 1.5       # подошва не уходит в землю глубже этого
PROP_PEN_MAX_MM = 15.0  # тело входит в мешок не глубже этого (мешок мягкий, прижат к спине)
PROP_SINK_MAX_MM = 2.0  # ноша не уходит в землю глубже этого
SWAP_MM, SWAP_DEG = 1.0, 0.5    # в миг подмены ноша стоит на земле: низ на 0 ± 1 мм, наклон не больше 0,5°
STATIC_MM = 0.5         # по ту сторону подмены ноша стоит на месте
HAND_MM = 5.0           # запястье у хвата не дальше этого
FLIP_DEG_S = 1000.0     # ни одна кость не вертится быстрее (иначе — переворот решения)
BAL_MM = 0.0            # центр масс над опорой с запасом не меньше этого
WALK_COM_MM = 30.0      # с ношей центр масс над опорой — как без ноши, ± 3 см
LOOP_SEAM = 1e-5        # петля: последний ключ равен первому (иначе на стыке рывок)
COM_MARGIN_MM = 3.0     # подбор равновесия с мешком держит центр масс на 3 мм внутри допуска
SACK_LEAN_MAX = 15.0    # подбор: корпус с мешком вперёд не больше чем ещё на 15°
HZ_LOAD_MAX = 0.08      # подбор: таз под мешком вперёд не больше 8 см
HGT = 1.70              # рост собранного человека (main ставит из people.json); проверки по GLB меряют в нём

LOOPS = ("field", "road", "log", "sack", "stand")
LIFTS = {"pickup": "pickup", "putdown": "putdown"}
HOME = ("sit", "eat", "spin", "sleep")            # позы дома (poses.py): проверки — poses_build.check_glb
HAND_OF = {"spoon": "eat", "spindle": "spin"}     # ручная ноша видна только в своей позе
# Свои сборки со своими проверками — по договору: man_clips(ctx) -> got, man_check(glb, got), man_previews(…).
# (ключ в --clips, модуль, раздел chr_man.json). Модуль импортируется в main(): сам он импортирует clips.
EXTRA = (("logpair", "logpair_build", "log_pair"), ("meet", "meet_build", "meet"))


def args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="art/anim/out")
    ap.add_argument("--previews", default="art/anim/previews")
    ap.add_argument("--clips", default="field,road,log,sack,stand,pickup,putdown,sit,eat,spin,sleep,logpair,meet")
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--frames-side", type=int, default=8)
    ap.add_argument("--man", default="m1",
                    help="человек из art/people/people.json: zhdan, tretyak, zavid -> chr_man_<id>.glb; m1 — прежний носильщик")
    ap.add_argument("--season", default="summer", choices=("summer", "autumn", "winter"),
                    help="лето — рубаха; осень — свита поверх; зима — кожух и шапка -> chr_man_<id>_<сезон>.glb")
    ap.add_argument("--probe", action="store_true",
                    help="подсадка: стопа едет, бедро толще, мешок в спине, ноша мимо земли, переворот кости")
    return ap.parse_args(g.script_args())


# ---------------------------------------------------------------- клипы в Blender
def bake(arm_ob, name, poses, key_db=None, key_val=0.0):
    """Позы кадров -> действие Blender: повороты всех костей (кватернионы), места Hips и Prop, ключ на каждый кадр.
    key_db — ключи формы тела: вес ключа подола пишется в то же действие и явно в каждом клипе (1 сидя, 0 в остальных),
    иначе Godot оставил бы вес от прошлого клипа. Исходная поза — тела роста позы (места Hips и Prop — от его суставов):
    у Третьяка 1,75 исходная 1,70 подняла бы таз на разницу суставов."""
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
        for kn in (PB.KEY_NAME, "skirt_lie"):
            curve('key_blocks["%s"].value' % kn, 0, kn, [float(vals.get(kn, 0.0))] * n, owner=key_db)
    return act


def loop_poses(P):
    W = G.Stand(P) if P.get("kind") == "stand" else G.Walk(P)
    N = P["frames"]
    poses, infos = [], []
    for f in range(N + 1):
        ps, info = W.pose(f / N)
        poses.append(ps)
        infos.append(info)
    poses[N] = poses[0]          # последний кадр — ровно первый: петля без шва
    infos[N] = infos[0]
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


def mat_json(M):
    q = M.to_quaternion()
    if q.w < 0:
        q = -q
    return dict(pos=[round(x, 5) for x in M.translation], quat_xyzw=[round(x, 6) for x in (q.x, q.y, q.z, q.w)],
                yaw_deg=round(math.degrees(2 * math.atan2(q.y, q.w)), 3))


def lift_events(lf):
    te = lf.P["t_event"]
    return [dict(t=round(te, 4), frame=round(te * L.FPS, 3), type="grab" if lf.kind == "pickup" else "release",
                 prop=lf.prop.name, prop_from_root=mat_json(lf.ground))]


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


# ---------------------------------------------------------------- равновесие (по позам)
def walk_com_offset(poses, infos, prop=None):
    """Средний за цикл сдвиг центра масс вперёд от середины опоры (м): середина подошв стоп, что сейчас в опоре.
    С ношей он должен быть как без неё — тогда человек с мешком не валится назад."""
    vals = []
    for ps, info in zip(poses[:-1], infos[:-1]):
        c = L.total_com(ps, prop, ps.prop_world() if prop is not None else None)
        st = [f for f in info["feet"].values() if f["stance"]]
        sz = sum(sum(p.z for p in f["sole"]) / len(f["sole"]) for f in st) / len(st)
        vals.append(c.z - sz)
    return sum(vals) / len(vals)


def sack_lean(P, field_off):
    """Мешок тот же, а тело ниже и легче или полы толще (мешок сидит дальше назад) — центр масс с мешком уходит назад.
    Корпус вперёд подбором, пока центр масс не станет над опорой как без ноши в допуске (WALK_COM_MM − COM_MARGIN_MM).
    Кто и без подбора в допуске (носильщик 1,70 летом), тому клип прежний. -> P, W, poses, infos."""
    def run(extra):
        Q = dict(P, lean=P["lean"] + extra)
        W, poses, infos = loop_poses(Q)
        return (Q, W, poses, infos), 1000 * (walk_com_offset(poses, infos, Q.get("prop")) - field_off)
    got, d = run(0.0)
    if abs(d) <= WALK_COM_MM or d > 0:
        return got
    lo, hi, best = 0.0, SACK_LEAN_MAX, None
    for _ in range(8):
        mid = 0.5 * (lo + hi)
        g_, d = run(mid)
        if d < -(WALK_COM_MM - COM_MARGIN_MM):
            lo = mid
        else:
            hi, best = mid, g_
    return best or run(hi)[0]


def lift_solved(kind, sack, body, H, abd_extra=0.0):
    """Подъём или опускание мешка. Руки висят дальше от тела на abd_extra (свита, кожух). Если с мешком центр масс
    выходит из опоры (тело ниже и легче, мешок дальше назад), таз под мешком вперёд подбором (Lift.hz_load, как у
    женщины), пока запас не станет COM_MARGIN_MM. Кто и без подбора в опоре — клип прежний. -> lf, poses, infos."""
    def run(hz):
        lf = L.Lift(kind, sack, body, H)
        lf.abd -= abd_extra
        lf.hz_load += hz
        lf.setup(sack.carry[1])
        poses, infos = lf.poses()
        return (lf, poses, infos), lift_balance(lf, poses)["loaded"]
    got, m = run(0.0)
    if m is None or m >= BAL_MM:
        return got
    lo, hi, best = 0.0, HZ_LOAD_MAX, None
    for _ in range(8):
        mid = 0.5 * (lo + hi)
        g_, m = run(mid)
        if m < BAL_MM + COM_MARGIN_MM:
            lo = mid
        else:
            hi, best = mid, g_
    return best or run(hi)[0]


def lift_balance(lf, poses):
    """Запас центра масс над опорой (м) по кадрам: до касания мешка — тело, после отрыва — тело с мешком.
    Промежуток, где человек опирается спиной на мешок или мешок ещё на земле, — только для сведения."""
    P = lf.P
    out = dict(free=[], loaded=[], leaning=[])
    for f, ps in enumerate(poses):
        t = f / L.FPS
        win = next((w for w, (a, b) in P["balance"].items() if a <= t <= b), "leaning")
        prop = lf.prop if win == "loaded" or (win == "leaning" and lf.holding(t)) else None
        c = L.total_com(ps, prop, ps.prop_world() if prop is not None else None, lf.k)
        out[win].append(L.support_margin(lf.poly, c.x, c.z))
    return {k: (round(1000 * min(v), 1) if v else None) for k, v in out.items()}


# ---------------------------------------------------------------- проверки по готовому GLB
def check_glb(path, clips, props):
    gl = R.GLB(path)
    names = gl.names()
    anims = gl.animations()
    mesh_node = names.index("chr_body")
    hair_node = names.index("chr_hair")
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
    sole = np.where(P0[:, 1] < B.SOLE_Y)[0]
    out["sole_vertices"] = int(len(sole))
    md = R.mesh_data(gl, mesh_node)
    lin = lambda h: np.array(B.lin(B.COL[h]))                                       # noqa: E731
    is_c = lambda h: np.abs(md["C"] - lin(h)).max(1) < 0.01                         # noqa: E731
    pants = np.where(is_c("pants"))[0]
    # бёдра под подолом (подол — 0,56 м); кольцо у самого паха не берём: в приседе оно между ног под рубахой, сверху не видно
    hp = md["P"][pants]
    covered = pants[(hp[:, 1] > 0.60 * HGT / 1.70) & ~((hp[:, 1] > 0.795 * HGT / 1.70) & (np.abs(hp[:, 0]) < 0.15))]
    shirt = is_c("shirt") | is_c("trim")
    rad = md["P"].copy()
    rad[:, 1] = 0.0
    rad /= np.maximum(1e-9, np.linalg.norm(rad, axis=1))[:, None]
    outer = shirt & (md["P"][:, 1] < 0.93 * HGT / 1.70) & ((md["N"] * rad).sum(1) > 0.25)
    skirt_tri = md["tri"][outer[md["tri"]].all(1)]
    hips_i = names.index("Hips")
    dom = np.array([jn[J0[i, int(np.argmax(Wt0[i]))]] for i in range(len(J0))])
    not_hand = ~np.isin(dom, ["LeftHand", "RightHand"])
    dom_all = list(dom[not_hand]) + ["Head(волосы)"] * len(R.mesh_data(gl, hair_node)["P"])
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
        poke_max, poke_frames = 0, []
        pen_max, pen_frame, hand_err, pen_where = 0.0, None, 0.0, None
        for fi, t in enumerate(times):
            W = R.world_mats(gl, an, t)
            Wf.append(W)
            allp = R.skinned_positions(gl, mesh_node, W)[0]
            pos = allp[sole].copy()
            pos[:, 2] += v * t                       # клип на месте -> мир: человек идёт вперёд со скоростью v
            track.append(pos)
            n_poke = pokes(allp, skirt_tri, covered)
            if n_poke:
                poke_frames.append(fi)
            poke_max = max(poke_max, n_poke)
            if load:
                pp = R.skinned_positions(gl, prop_node, W)[0]
                prop_track.append(pp)
                body_pts = np.concatenate([allp[not_hand], R.skinned_positions(gl, hair_node, W)[0]])
                pen, pen_i = prop_penetration(pp, prop_tri, body_pts)
                if pen > pen_max:
                    pen_max, pen_frame = pen, fi
                    pen_where = (dom_all[pen_i] if pen_i is not None else None)
                if C["holding"][fi]:
                    Mp = W[names.index("Prop")]
                    for hand in prop.grips:
                        wm = grip_wrist(prop, hand, HGT / S.REF_H)
                        want = Mp[:3, :3] @ wm + Mp[:3, 3]
                        hand_err = max(hand_err, float(np.linalg.norm(W[names.index(hand)][:3, 3] - want)))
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
        # опора (§16 «всё стоит на опоре»): в каждом кадре хотя бы одна подошва на земле. Касания выше ищутся по высоте,
        # и стопа, что висит над землёй, в них просто не попадает — без этой проверки висящий человек прошёл бы
        low = track[:, :, 1].min(axis=1)
        loop_err = None
        if C["loop"]:
            loop_err = 0.0
            for ch in an.values():
                for tm, vals, _ in ch.values():
                    if len(vals) != len(tm):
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
                 support_gap_max_mm=round(1000 * max(0.0, float(low.max())), 2), support_gap_frame=int(np.argmax(low)),
                 skirt_poke_vertices_max=int(poke_max), skirt_poke_frames=poke_frames,
                 bone_speed_max_deg_s=round(flip, 1), bone_speed_max_bone=flip_bone)
        if loop_err is not None:
            r["loop_first_last_max_diff"] = float("%.2e" % loop_err)
        ok = dict(slide=r["slide_max_mm"] <= SLIDE_MAX_MM, sink=r["sink_max_mm"] <= SINK_MAX_MM, hem=poke_max == 0,
                  flips=flip <= FLIP_DEG_S, support=float(low.max()) <= CONTACT_EPS)
        if loop_err is not None:                     # шов петли — проверка, а не только число в отчёте
            ok["loop"] = loop_err <= LOOP_SEAM
        if load:
            pt = np.stack(prop_track)
            r.update(prop=load, prop_body_penetration_max_mm=round(1000 * pen_max, 1), prop_body_penetration_frame=pen_frame,
                     prop_body_penetration_bone=pen_where,
                     prop_sink_max_mm=round(-1000 * float(min(0.0, pt[:, :, 1].min())), 2),
                     hand_to_grip_max_mm=round(1000 * hand_err, 2))
            ok.update(prop_pen=pen_max * 1000 <= PROP_PEN_MAX_MM, prop_sink=r["prop_sink_max_mm"] <= PROP_SINK_MAX_MM,
                      hands=hand_err * 1000 <= HAND_MM)
            if "event" in C:
                fe = int(round(C["event"]["t"] * P["fps"]))
                Mp = Wf[fe][names.index("Prop")]
                low = float(pt[fe][:, 1].min())
                up = Mp[:3, 1] / np.linalg.norm(Mp[:3, 1])
                tilt = math.degrees(math.acos(max(-1.0, min(1.0, float(up[1])))))
                side = range(0, fe + 1) if C["event"]["type"] == "grab" else range(fe, nfr)
                still = max(float(np.linalg.norm(pt[f] - pt[fe], axis=1).max()) for f in side)
                pj = np.array(C["event"]["prop_from_root"]["pos"])
                r.update(swap_frame=fe, swap_prop_low_mm=round(1000 * low, 2), swap_prop_tilt_deg=round(tilt, 3),
                         swap_static_mm=round(1000 * still, 3),
                         swap_json_vs_glb_mm=round(1000 * float(np.linalg.norm(Mp[:3, 3] - pj)), 3))
                ok["prop_swap"] = (abs(low) * 1000 <= SWAP_MM and tilt <= SWAP_DEG and still * 1000 <= STATIC_MM
                                   and r["swap_json_vs_glb_mm"] <= 0.5)
        if "balance" in C:
            r["balance"] = C["balance"]
            ok["balance"] = C["balance_ok"]
        r["checks"] = ok
        r["verdict"] = "в норме" if all(ok.values()) else "мимо"
        out["clips"][name] = r
    return out


def grip_wrist(prop, hand, k=1.0):
    gp, palm, fing = prop.grips[hand]
    palm = palm.normalized()
    fing = (fing - palm * fing.dot(palm)).normalized()
    return np.array(gp - fing * (0.075 * k) - palm * (0.022 * k))


def prop_penetration(pp, tri, body):
    """Насколько глубоко точки тела вошли в ношу (м): ближайшая грань ноши смотрит наружу — точка за ней внутри."""
    lo, hi = pp.min(0) - 0.03, pp.max(0) + 0.03
    idx = np.where(np.all((body > lo) & (body < hi), axis=1))[0]
    if not len(idx):
        return 0.0, None
    bvh = BVHTree.FromPolygons([tuple(p) for p in pp], [tuple(int(i) for i in f) for f in tri])
    worst, wi = 0.0, None
    for i in idx:
        p = Vector(body[i])
        loc, nor, _, dist = bvh.find_nearest(p, 0.2)
        if loc is not None and (p - loc).dot(nor) < 0 and dist > worst:
            worst, wi = dist, int(i)
    return worst, wi


def pokes(allp, skirt_tri, covered):
    """Сколько вершин порток вылезло сквозь подол: вершина бедра, что в исходной позе под подолом, оказалась
    снаружи ближайшей грани подола (годится и для ходьбы, и для глубокого приседа)."""
    if len(skirt_tri) == 0:
        return 0
    used = np.unique(skirt_tri)
    remap = {int(i): k for k, i in enumerate(used)}
    bvh = BVHTree.FromPolygons([tuple(p) for p in allp[used]], [tuple(remap[int(i)] for i in f) for f in skirt_tri])
    n = 0
    for i in covered:
        p = Vector(allp[i])
        loc, nor, _, dist = bvh.find_nearest(p, 0.06)
        if loc is not None and (p - loc).dot(nor) > 0.003:
            n += 1
    return n


# ---------------------------------------------------------------- подсадка
def probe(key, P, poses, lf=None):
    """Порча поз, которую каждая проверка обязана поймать (поза меняется после расчёта — руки и ноги не догоняют)."""
    N = len(poses) - 1
    for f, ps in enumerate(poses):
        u = f / N
        if key == "stand":
            if 0.2 < u < 0.5:                                    # стопа едет
                ps.hips_pos = ps.hips_pos + Vector((0, 0, 0.02 * math.sin(math.pi * (u - 0.2) / 0.3)))
            if 0.6 < u < 0.8:                                    # стопа уходит в землю
                ps.hips_pos = ps.hips_pos - Vector((0, 0.02, 0))
            if 0.85 < u < 0.95:                                  # человек висит на 2 см над землёй: опоры нет
                ps.hips_pos = ps.hips_pos + Vector((0, 0.02, 0))
        elif lf is None:
            if 0.12 < u < 0.30:
                ps.hips_pos = ps.hips_pos + Vector((0, 0, 0.02 * math.sin(math.pi * (u - 0.12) / 0.18)))
            if key == "sack" and 0.6 < u < 0.8:                  # мешок вдавлен в спину на 5 см
                M = ps.prop_world()
                ps.set_prop(Matrix.Translation(ps.G["UpperChest"] @ Vector((0, 0, 0.05))) @ M)
            if key == "field" and f == N // 2:                   # переворот кости
                ps.G["LeftLowerArm"] = ps.G["LeftLowerArm"] @ G.Ry(120.0)
        else:
            te = int(round(lf.P["t_event"] * L.FPS))
            if 0.40 < u < 0.55:
                ps.hips_pos = ps.hips_pos + Vector((0, 0, 0.02 * math.sin(math.pi * (u - 0.40) / 0.15)))
            pre = f < te if lf.kind == "pickup" else f > te
            if f == te:                                          # мешок в миг подмены на 2 см выше земли
                ps.set_prop(Matrix.Translation((0, 0.02, 0)) @ ps.prop_world())
            elif pre and abs(f - te) in (3, 4):                  # мешок на земле ушёл в неё на 3 см
                ps.set_prop(Matrix.Translation((0, -0.03, 0)) @ ps.prop_world())
            if lf.holding(f / L.FPS) and abs(f - te) in (8, 9):  # мешок вдавлен в спину
                ps.set_prop(Matrix.Translation(ps.G["UpperChest"] @ Vector((0, 0, 0.06))) @ ps.prop_world())
            lo, hi = lf.P["balance"]["loaded"]
            if lo + 0.2 < f / L.FPS < lo + 0.4:                  # мешок отнесён на 45 см назад: центр масс за пятками
                ps.set_prop(Matrix.Translation(ps.G["UpperChest"] @ Vector((0, 0, -0.45))) @ ps.prop_world())


# ---------------------------------------------------------------- превью
def ground_marks():
    """Полоски на земле через 0,25 м — по ним видно, стоит ли стопа (клип на месте, земля уезжает назад)."""
    mb = g.MB()
    dark = g.hexs("#5E7F45")
    for i in range(-24, 25):
        y0 = i * 0.25
        a = mb.v((-1.2, y0 - 0.012, 0.0015), dark)
        b = mb.v((1.2, y0 - 0.012, 0.0015), dark)
        c = mb.v((1.2, y0 + 0.012, 0.0015), dark)
        d = mb.v((-1.2, y0 + 0.012, 0.0015), dark)
        mb.f(a, b, c, d, smooth=False)
    m = g.make_material("mat_marks", rough=1.0)
    return g.make_object("marks", mb, m)


def render_strip(arm_ob, act, P, path_prefix, nframes, view, loop=True):
    sc = bpy.context.scene
    arm_ob.animation_data.action = act
    if hasattr(arm_ob.animation_data, "action_slot") and len(act.slots):
        arm_ob.animation_data.action_slot = act.slots[0]
    marks = bpy.data.objects.get("marks") or ground_marks()
    N = P["frames"]
    paths = []
    for i in range(nframes):
        f = round(i * N / nframes) if loop else round(i * N / (nframes - 1))
        sc.frame_set(f)
        t = f / P["fps"]
        marks.location.y = (P.get("v", 0.0) * t) % 0.25           # земля уезжает назад (в Blender назад — +Y)
        p = "%s_%02d.png" % (path_prefix, i)
        if view == "side":
            g.render_png(p, target=(0, 0.12 if not loop else 0, 0.80 if not loop else 0.86),
                         half_width=0.85 if not loop else 0.78, az=90.0, el=3.0, fov=30.0, res=(300, 560),
                         engine="eevee", samples=16, sun_dir=(0.35, -0.6, 0.72))
        else:
            g.render_png(p, target=(0, 0.1 if not loop else 0, 0.70 if not loop else 0.75), half_width=0.95,
                         az=35.0, el=55.0, fov=30.0, res=(380, 420), engine="eevee", samples=16)
        paths.append(p)
    return paths


# ---------------------------------------------------------------- сборка
def main():
    A = args()
    os.makedirs(A.out, exist_ok=True)
    g.fresh_scene()
    sc = bpy.context.scene
    sc.render.fps = 30
    sc.render.fps_base = 1.0
    t0 = time.perf_counter()
    H = B.MEN[A.man]["height"]                       # рост человека (people.json height_m); m1 — 1,70
    globals()["HGT"] = H
    arm_ob, rig_err = S.build_armature("chr_rig", H)
    parts = B.build(H, thigh=1.75 if A.probe else 1.0, man=A.man, probe=A.probe, season=A.season)  # подсадка: бедро толще
    mat = g.make_material("mat_chr_vcol", rough=0.85)
    part_obs = {name: B.make_object(mb, arm_ob, mat) for name, mb in parts.items()}
    objs = list(part_obs.values())
    props = B.props(season=A.season, height=H)
    sack = props["sack"]
    sack.carry = ("UpperChest", L.carry_relation(sack, parts["chr_body"], H))
    prop_obs = {}
    for key, pr in props.items():
        prop_obs[key] = B.make_object(pr.mb, arm_ob, mat)
        objs.append(prop_obs[key])
    # ручная ноша поз дома — на кости RightHand (anchors.HAND_PROPS); подсадка: веретено мимо кисти на 6 см
    spoon_mb = PO.spoon_mesh(H)
    spindle_mb, grip_rest = PO.spindle_mesh(H, offset=0.06 if A.probe else 0.0)
    hand_obs = {"spoon": B.make_object(spoon_mb, arm_ob, mat), "spindle": B.make_object(spindle_mb, arm_ob, mat)}
    objs += list(hand_obs.values())
    # TEXCOORD_0: по ней Godot строит касательные ключа формы. Сетка со своей развёрткой по договору ткани (cloth.py)
    # её сохраняет: add_cyl_uv переписала бы слой UVMap
    uv_split = {o.name: PO.add_cyl_uv(o) for o in objs if not o.data.uv_layers}
    # ключ формы подола сидя: весами между тазом и бедром задняя пола уходит в лавку на 93 мм (poses.skirt_key)
    seat = PO.Seat(H)
    sk = PO.Skinner(parts["chr_body"], H)
    cloth = sk.mask(*B.SKIRT_KEYS) & (sk.V[:, 1] < 0.95 * H / S.REF_H)     # подол рубахи, свиты, кожуха
    bench = [b for b in PO.furniture("sit") if b[0] == "bench"][0]
    delta, moved, worst = PO.skirt_key(sk, seat.reference(), bench[1:], cloth, seat=seat)
    body_ob = part_obs["chr_body"]
    body_ob.shape_key_add(name="Basis", from_mix=False)
    kb = body_ob.shape_key_add(name=PB.KEY_NAME, from_mix=False)
    kb.data.foreach_set("co", [x for i, p in enumerate(sk.V) for x in S.to_b(Vector(p + delta[i]))])
    kb.value = 0.0
    # подол лёжа (ключ skirt_lie) и покрывало спящему — субагент женщин (poses.Sleep.lie_key, poses.blanket_mesh)
    sleep_obj = PO.Sleep(PO.sleep_params(H), parts)
    d_lie, moved_lie, worst_lie = sleep_obj.lie_key(keys=B.SKIRT_KEYS, probe=A.probe)
    kl = body_ob.shape_key_add(name="skirt_lie", from_mix=False)
    kl.data.foreach_set("co", [x for i, p in enumerate(sk.V) for x in S.to_b(Vector(p + d_lie[i]))])
    kl.value = 0.0
    bl_mb, bl_info = PO.blanket_mesh(sleep_obj, probe=A.probe)
    blanket_ob = MK.make_object_t(bl_mb, arm_ob, mat)
    objs.append(blanket_ob)
    key_db = body_ob.data.shape_keys
    t1 = time.perf_counter()
    clips, acts, info_out = {}, {}, {}
    keys = A.clips.split(",")
    walk_ref, walk_over = {}, {}
    for key in keys:
        if key in {k for k, _, _ in EXTRA}:                   # свои сборки — ниже, по договору man_clips
            continue
        if key in HOME:                                       # позы дома (лупа): Root — в точке места, Prop у Root
            pf, cls_ = PO.CLASSES[key]
            P = pf(H)
            obj = sleep_obj if key == "sleep" else cls_(P, seat)
            if key == "sleep":
                P = sleep_obj.P
            N = int(round(P["T"] * PO.FPS))
            poses = [obj.pose(f / N) for f in range(N)]
            poses.append(poses[0])                            # последний кадр — ровно первый: петля без шва
            if A.probe:
                PB.probe(key, poses, N, obj, P)
            P["frames"], P["fps"] = N, PO.FPS
            name, wkey = P["name"], (0.0 if key == "sleep" else 1.0)
            acts[name] = bake(arm_ob, name + "-loop", poses, key_db, {PB.KEY_NAME: wkey, "skirt_lie": 1.0 - wkey})
            hp = AN.HAND_PROPS.get(key)
            info_out[name] = dict(
                events=[], load=None, loop=True, pose=key,
                anchor=AN.anchor_name(key, P["place"], 1) + " (и любая " + key + "_" + P["place"] + "_N)",
                hand_prop=dict(mesh="prop_" + hp[1], bone=hp[0]) if hp else None, skirt_key_weight=wkey,
                pose_numbers={k: round(v, 3 if k.endswith("_m") else 1) for k, v in obj.stats.items()},
                playback_rule="играть ×1; Root — в точке места (anchors.py), лицом по +Z точки")
            if key == "sleep":
                info_out[name].update(contact=obj.contact, also_for="sleep_polati_N — тот же клип")
            clips[name] = dict(P=P, anim=name + "-loop", loop=True, load=None, home=key)
            continue
        if key in LIFTS:
            # свита и кожух: руки висят дальше от полы (подсадка — без этого, кисть обязана войти в полу)
            lf, poses, infos = lift_solved(LIFTS[key], sack, parts["chr_body"], H,
                                           0.0 if A.probe else B.coat_arm_abd(A.season))
            if A.probe:
                probe(key, None, poses, lf)
            P = dict(lf.P, frames=lf.N, fps=L.FPS, v=0.0)
            bal = lift_balance(lf, poses)
            bal_ok = all(v is None or v >= BAL_MM for k, v in bal.items() if k != "leaning")
            name = P["name"]
            ev = lift_events(lf)
            kn = [x for i in infos for x in i["knee"]]
            dz = [x for i in infos for x in i["dorsi"]]
            info_out[name] = dict(
                events=ev, load="sack", loop=False,
                stance={("L" if s > 0 else "R"): dict(ankle=[round(c, 4) for c in A_], toe_out_deg=L.STANCE[s][2])
                        for s, (A_, _, _) in lf.feet.items()},
                lift=dict(knee_max_deg=round(max(kn), 1), ankle_dorsi_max_deg=round(max(dz), 1),
                          leg_margin_min_mm=round(1000 * min(x for i in infos for x in i["margin"]), 2),
                          arm_reach_margin_min_mm=round(1000 * lf.reach_min, 1), elbow_flex_max_deg=round(lf.elbow_max, 1),
                          balance_margin_mm=bal, sack_ground_z_m=round(lf.z_ground, 4),
                          norm="колено до 130°, голеностоп до 40° (пятки на земле), локоть до 155°, руки дотягиваются"),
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
        if not A.probe:                                   # свита и кожух толще рубахи: руки отведены дальше
            P["arm_abd"] = P["arm_abd"] + B.coat_arm_abd(A.season)
        if key == "sack" and "field" in walk_ref:         # равновесие с мешком — подбором наклона (sack_lean)
            P, W, poses, infos = sack_lean(P, walk_ref["field"])
        else:
            W, poses, infos = loop_poses(P)
        walk_over[key] = {kk: P[kk] for kk in ("arm_abd", "lean") if kk in P}     # те же числа — встречным
        if A.probe:
            probe(key, P, poses)
            if key == "road":                                 # шов петли: последний кадр не равен первому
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
            gd = diag(W, poses, infos, P)
            ev = events_of(W, P)
        info_out[name] = dict(events=ev, gait=gd, load=P.get("load"), loop=True,
                              arm_reach_margin_mm=round(1000 * getattr(W, "reach", 0.0), 1) if P.get("load") else None)
        acts[name] = bake(arm_ob, name + "-loop", poses, key_db, 0.0)
        clips[name] = ent
    if "field" in walk_ref and "sack" in walk_ref:
        d = 1000 * (walk_ref["sack"] - walk_ref["field"])
        bal = dict(com_ahead_of_support_field_mm=round(1000 * walk_ref["field"], 1),
                   com_ahead_of_support_sack_mm=round(1000 * walk_ref["sack"], 1), diff_mm=round(d, 1))
        clips["anm_walk_sack"].update(balance=bal, balance_ok=abs(d) <= WALK_COM_MM)
    # бревно вдвоём и встречные: свои позы и проверки, бейк — на тот же скелет и с весом ключа подола 0
    # страж кисти (guard.py) смотрит на тело без подсадки: толстая кисть подсадки обязана войти в тело, а не увести руку
    guard_body = B.build(H, man=A.man, season=A.season)["chr_body"] if A.probe else parts["chr_body"]
    ctx = dict(arm_ob=arm_ob, key_db=key_db, parts=parts, part_obs=part_obs, props=props, prop_obs=prop_obs,
               hand_obs=hand_obs, mat=mat, probe=A.probe, bake=bake, fps=30, guard_body=guard_body,
               height=H,     # рост — во все клипы
               walk_over=walk_over)          # ходьба встречных — с теми же отводом рук и наклоном с мешком
    extra = {}
    for key, modname, section in EXTRA:
        if key in keys:
            mod = importlib.import_module(modname)
            got = mod.man_clips(ctx)
            for n_, gc_ in got["clips"].items():
                acts[n_] = gc_["act"]
            new_obs = list(got.get("objects", ()))        # свои сетки сборки (топор рубки) — в общий файл
            uv_split.update({o.name: PO.add_cyl_uv(o) for o in new_obs if not o.data.uv_layers})
            objs += new_obs
            extra[key] = (mod, got, section)
    t2 = time.perf_counter()
    arm_ob.animation_data.action = None
    if key_db.animation_data is not None:
        # экспортёр берёт анимацию ключей формы из дорожек NLA ключа: по дорожке на клип, полоса — то же действие
        key_db.animation_data.action = None
        for act in acts.values():
            tr = key_db.animation_data.nla_tracks.new()
            tr.name = act.name
            st = tr.strips.new(act.name, 0, act)
            st.action_slot = next(sl for sl in act.slots if sl.target_id_type == "KEY")
    for pb in arm_ob.pose.bones:
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.location = (0, 0, 0)
    base = "chr_man" if A.man == "m1" else "chr_man_" + A.man     # у каждого человека свой файл: свой рост, свои клипы
    if A.season != "summer":
        base += "_" + A.season
    glb = os.path.join(A.out, base + ".glb")
    print("BLANKET", json.dumps(dict(bl_info, lie_moved=int(moved_lie), lie_worst_mm=round(1000 * worst_lie, 1)),
                                ensure_ascii=False))
    bpy.context.view_layer.update()          # слой узнаёт о новых сетках только после обновления (Blender 5.2)
    keep = {o.name for o in objs} | {arm_ob.name}
    for o in list(bpy.context.view_layer.objects):
        o.select_set(o.name in keep)
    bpy.context.view_layer.objects.active = arm_ob
    kw = dict(filepath=glb, export_format="GLB", use_selection=True, export_yup=True,
              export_cameras=False, export_lights=False, export_normals=True,
              export_tangents=True,                 # касательные в GLB — шейдеру тканей техарта (cloth.py, п. 7)
              export_vertex_color="ACTIVE", export_all_vertex_colors=False,
              export_active_vertex_color_when_no_material=True,
              export_materials="EXPORT", export_skins=True, export_influence_nb=4,
              export_animations=True, export_animation_mode="ACTIONS", export_force_sampling=True,
              export_frame_step=1, export_optimize_animation_size=False, export_def_bones=False,
              export_extras=False, export_morph=True)
    have = bpy.ops.export_scene.gltf.get_rna_type().properties.keys()
    for kk, vv in (("export_morph_normal", True), ("export_morph_tangent", False), ("export_morph_animation", True),
                   ("export_try_sparse_sk", False), ("export_merge_animation", "ACTION")):
        if kk in have:
            kw[kk] = vv
    bpy.ops.export_scene.gltf(**kw)
    t3 = time.perf_counter()
    if A.man != "m1":                                 # проверки по цвету GLB — палитрой этого человека
        B.COL.update(B.palette(A.man))
    chk = check_glb(glb, {n: C for n, C in clips.items() if "home" not in C}, props)
    home = {C["home"]: dict(P=C["P"], anim=C["anim"], pose=C["home"]) for C in clips.values() if "home" in C}
    if home:                                          # позы дома — по коже с ключом формы (poses_build.Skin)
        # меряют в росте человека; ткань туловища — не ниже колен (рубаха 0,556, свита 0,515, кожух 0,505 роста 1,70):
        # ниже — сапог, даже если цвет его потёртости совпал с цветом пояса (сапоги Завида, допуск цвета 0,02)
        hk = PB.check_glb(glb, home, dict(spindle_grip_rest=list(grip_rest), k=H / S.REF_H, torso_min_y=0.45,
                                          shoe_col=B.COL["shoe"]))     # обувь человека: у Третьяка и Завида #4A3428
        for n, C in clips.items():
            if "home" in C:
                chk["clips"][n] = hk["clips"][C["home"]]
        chk["morph"] = dict(targets=hk["morph_targets"], names=hk["morph_names"])
    for mod, got, _ in extra.values():
        chk["clips"].update(mod.man_check(glb, got))
    # слои одежды, борода и волосы в туловище, кисти в своём теле, одна ткань на грань (art/anim/men_check.py)
    t35 = time.perf_counter()
    mc, mc_meta = MC.check(glb, parts)
    for n_, r_ in chk["clips"].items():
        m_ = mc.get(n_)
        if m_ is None:
            continue
        r_.update({kk: vv for kk, vv in m_.items() if kk != "checks"})
        r_["checks"].update(m_["checks"])
        r_["verdict"] = "в норме" if all(r_["checks"].values()) else "мимо"
    chk["men_check"] = dict(mc_meta, missing=[n_ for n_ in chk["clips"] if n_ not in mc])    # время — в _build.json
    t4 = time.perf_counter()
    with open(glb, "rb") as fh:
        sha = hashlib.sha256(fh.read()).hexdigest()
    info = g.glb_info(glb)
    tri = {k: mb.tris() for k, mb in parts.items()}
    stats = dict(
        figure=dict(height_m=H, season=A.season, bones=len(S.NAMES), bone_names=S.NAMES, extra_bones=list(S.EXTRA), triangles=tri,
                    triangles_total=sum(tri.values()), vertices_total=sum(len(mb.V) for mb in parts.values()),
                    bbox_m=dict(y_max=round(max(p.y for mb in parts.values() for p in mb.V), 3),
                                x_halfspan_tpose=round(max(abs(p.x) for mb in parts.values() for p in mb.V), 3)),
                    closed_parts_bad_edges=sum(B.edge_errors(mb) for mb in parts.values()),
                    rig_build_axes_err=float("%.2e" % rig_err), body_mass_kg=L.BODY_MASS),
        props={k: dict(mesh="prop_" + k, bone="Prop", triangles=pr.mb.tris(), mass_kg=pr.mass,
                       size_m=[round(x, 3) for x in pr.size], com_m=[round(x, 4) for x in pr.com],
                       volume_m3=round(getattr(pr, "volume", 0.0), 4) or None,
                       origin="середина низа, как лежит на земле; оси glTF: Y вверх",
                       symmetric_yaw=pr.symmetric_yaw, bad_edges=B.edge_errors(pr.mb),
                       carry=dict(bone=pr.carry[0], prop_in_bone=mat_json(pr.carry[1]))) for k, pr in props.items()},
        hand_props={k: dict(mesh="prop_" + k, bone="RightHand", clip="anm_%s-loop" % ("eat_table" if k == "spoon" else
                                                                                       "spin_bench"),
                            triangles=mb_.tris(), rule="видна только в своём клипе; вес 1 к RightHand")
                    for k, mb_ in (("spoon", spoon_mb), ("spindle", spindle_mb))},
        skirt_key=dict(name=PB.KEY_NAME, vertices_moved=int(moved), max_shift_in_pose_mm=round(1000 * worst, 1),
                       rule="ткань, что в позе сидя внутри лавки, — на верх сиденья или на переднюю грань, зазор 4 мм; "
                            "вес в каждом клипе: 1 сидя, 0 лёжа и в остальных", morph=chk.get("morph")),
        uv=dict(layer="UVMap -> TEXCOORD_0", kind="цилиндр вокруг оси тела (x = 0, z = 0 glTF), шов сзади; нужна Godot: "
                "по ней он строит касательные ключа формы", seam_corners_shifted=uv_split),
        clips={n: dict(name=C["anim"], frames=C["P"]["frames"], fps=C["P"]["fps"],
                       duration_s=round(C["P"]["frames"] / C["P"]["fps"], 4), speed_mps=C["P"].get("v", 0.0),
                       step_m=round(C["P"].get("step", 0.0), 4), stride_m=round(C["P"].get("stride", 0.0), 4),
                       cadence_steps_per_min=round(120.0 / C["P"]["T"], 1) if C["P"].get("v") else 0.0,
                       phase_convention="фаза 0 — удар левой пятки, 0,5 — удар правой; клип на месте, вперёд — +Z glTF"
                       if C["P"].get("v") else "стопы на месте; вперёд — +Z glTF",
                       playback_rule=("скорость клипа = v / (%.2f · рост/1,70) — тогда стопа не скользит" % C["P"]["v"])
                       if C["P"].get("v") else info_out[n].get("playback_rule", "играть ×1"),
                       prop_track=("Prop едет за костью %s" % props[C["load"]].carry[0]) if C["load"] and C["loop"]
                       else ("Prop: мешок с земли и обратно" if C["load"] else "Prop стоит у Root (ноши нет — игра её прячет)"),
                       **{k: v for k, v in info_out[n].items() if k != "playback_rule"}) for n, C in clips.items()},
        checks=chk, glb=dict(bytes=info["bytes"], sha256=sha, nodes=len(info["nodes"])),
        seconds=dict(figure=round(t1 - t0, 2), clips=round(t2 - t1, 2), export=round(t3 - t2, 2),
                     check=round(t4 - t3, 2), men_check=round(t4 - t35, 1)))
    for mod, got, section in extra.values():
        stats["clips"].update({n_: gc_["json"] for n_, gc_ in got["clips"].items()})
        stats[section] = got["json"]
        stats["seconds"][section + "_clips"] = got.get("seconds")
    if not A.no_render:
        os.makedirs(A.previews, exist_ok=True)
        tmp = os.path.join(A.out, "frames")
        os.makedirs(tmp, exist_ok=True)
        t5 = time.perf_counter()
        fmat = g.make_material("mat_furn", rough=0.9)
        for n, C in clips.items():
            for key, ob in prop_obs.items():
                ob.hide_render = key != C["load"]
            for key, ob in hand_obs.items():
                ob.hide_render = C.get("home") != HAND_OF[key]
            blanket_ob.hide_render = C.get("home") != "sleep"
            if "home" in C:                               # позы дома: мебель коробками, ленты как в poses_build
                pose = C["home"]
                lift_y = PO.SEAT_Y if pose == "sleep" else 0.0
                arm_ob.location = (0.0, 0.0, lift_y)
                mk = bpy.data.objects.get("marks")
                if mk is not None:
                    mk.hide_render = True
                fo = PB.furniture_object(pose, lift_y, fmat)
                for view, nf, cols in (("side", A.frames_side, 4), ("game", 6, 3)):
                    ps_ = PB.render_strip(arm_ob, key_db, acts[n], dict(P=C["P"], pose=pose),
                                          os.path.join(tmp, "home_%s_%s" % (pose, view)), nf, view)
                    stats.setdefault("previews", {})["home_%s_%s" % (pose, view)] = g.compose_png(
                        ps_, cols, os.path.join(A.previews, "home_%s_%s.png" % (pose, view)))
                bpy.data.objects.remove(fo)
                arm_ob.location = (0.0, 0.0, 0.0)
                key_db.animation_data.action = None
                continue
            short = n.replace("anm_walk_", "walk_").replace("anm_", "")
            loop = C["loop"]
            ps_ = render_strip(arm_ob, acts[n], C["P"], os.path.join(tmp, short + "_side"), A.frames_side, "side", loop)
            stats.setdefault("previews", {})[short + "_side"] = g.compose_png(
                ps_, A.frames_side, os.path.join(A.previews, short + "_side.png"))
            pg = render_strip(arm_ob, acts[n], C["P"], os.path.join(tmp, short + "_game"), 6, "game", loop)
            stats["previews"][short + "_game"] = g.compose_png(pg, 6, os.path.join(A.previews, short + "_game.png"))
        for mod, got, _ in extra.values():
            stats.setdefault("previews", {}).update(mod.man_previews(ctx, got, tmp, A.previews, A.frames_side))
        stats["seconds"]["render"] = round(time.perf_counter() - t5, 2)
    stats["seconds"]["total_in_blender"] = round(time.perf_counter() - T0, 2)
    secs = stats.pop("seconds")          # время сборки — в отдельный отчёт: файл данных от пересборки к пересборке тот же
    with open(os.path.join(A.out, base + ".json"), "w") as fh:
        json.dump(stats, fh, indent=1, ensure_ascii=False)
    with open(os.path.join(A.out, base + "_build.json"), "w") as fh:
        json.dump(dict(seconds=secs, glb_sha256=sha), fh, indent=1, ensure_ascii=False)
    stats["seconds"] = secs
    short = {n: dict(verdict=c["verdict"], bad=[k for k, ok in c["checks"].items() if not ok]) for n, c in chk["clips"].items()}
    print("CLIPS", json.dumps(dict(skeleton=chk["skeleton"], clips=short, seconds=stats["seconds"],
                                   tris=stats["figure"]["triangles_total"], sha=sha[:16]), ensure_ascii=False))
    bad = [n for n, c in chk["clips"].items() if c["verdict"] != "в норме"]
    if A.probe:
        # каждая проверка обязана сказать «мимо» внутри своей сборки: при общих именах (hands, slide, loop…) рабочая
        # подсадка одной сборки иначе прикрыла бы мёртвую подсадку другой
        fam = {n: ("дом" if "home" in C else "основные") for n, C in clips.items()}
        for key, (mod, got, _) in extra.items():
            fam.update({n: key for n in got["clips"]})
        caught, missed = {}, []
        for f in sorted(set(fam.values())):
            mine = {n: c for n, c in chk["clips"].items() if fam.get(n) == f}
            for k in sorted({k for c in mine.values() for k in c["checks"]}):
                caught.setdefault(f, {})[k] = [n for n, c in mine.items() if not c["checks"].get(k, True)]
                if not caught[f][k]:
                    missed.append("%s: %s" % (f, k))
        if missed:
            raise SystemExit("подсадка не поймана проверками: " + ", ".join(missed))
        print("PROBE поймана всеми проверками:", json.dumps(caught, ensure_ascii=False))
    elif bad:
        raise SystemExit("проверка: мимо — " + json.dumps({n: short[n] for n in bad}, ensure_ascii=False))


if __name__ == "__main__":        # blender -P запускает как главный; импорт (другие сборки) берёт только помощники
    main()
