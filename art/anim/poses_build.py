"""Позы людей дома (лупа): GLB с телом, ложкой, веретеном и четырьмя клипами, числа, проверки по готовому GLB, ленты.

Запуск из корня проекта:
  blender -b --python-exit-code 1 -P art/anim/poses_build.py -- --out art/anim/out --previews art/anim/previews
Пишет:
  art/anim/out/chr_poses_test.glb  — тело (с ключом формы подола skirt_sit), волосы, борода, prop_spoon и prop_spindle на
                                     RightHand; клипы anm_sit_bench-loop, anm_eat_table-loop, anm_spin_bench-loop,
                                     anm_sleep_bench-loop (30 к/с, Root — в точке anchors.py, Prop — у Root);
  art/anim/out/chr_poses_test.json — числа: клипы, ключ подола, проверки по GLB, хэш, время;
  art/anim/previews/home_<поза>_side.png и _game.png — ленты кадров сбоку и с камеры игры (55°) с мебелью-коробками.
Ключи: --no-render; --probe (подсадка: каждая проверка обязана сказать «мимо»); --no-skirt-key (тело как в body.py,
без ключа — видно, как подол уходит в лавку); --clips sit,eat,spin,sleep.
Одни параметры — побайтно тот же GLB.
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
from mathutils.bvhtree import BVHTree  # noqa: E402

import anchors as AN  # noqa: E402
import body as B  # noqa: E402
import gait as G  # noqa: E402
import glbread as R  # noqa: E402
import poses as PO  # noqa: E402
import skel as S  # noqa: E402
import vgeo as g  # noqa: E402

T0 = time.perf_counter()
FOOT_EPS_MM, FOOT_SLIDE_MM = 1.5, 1.0     # подошва не ниже пола больше 1,5 мм и не едет больше 1 мм
SEAT_TOL = 0.010                          # ягодицы на высоте сиденья ± 1 см
BOX_MM = 10.0                             # тело не входит в коробку мебели глубже 1 см
LIE_TOL = 0.010                           # лёжа: спина на поверхности ± 1 см, ничто не ниже её больше 1 см
SPOON_MM = 30.0                           # ложка у рта в верхней точке — ближе 3 см
SPINDLE_MM = 5.0                          # веретено в руке: ось у хвата касается поверхности кисти (зазор до 5 мм)
FLIP_DEG_S = 1000.0
ELBOW_MAX = 150.0
KNEE = (-2.0, 150.0, 10.0)                # сгиб колена от и до, боковой увод не больше
HIP = (-25.0, 125.0, -25.0, 45.0)         # бедро: сгиб от и до, отведение от и до
KEY_NAME = "skirt_sit"
POSES = ("sit", "eat", "spin", "sleep")


def args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="art/anim/out")
    ap.add_argument("--previews", default="art/anim/previews")
    ap.add_argument("--clips", default=",".join(POSES))
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--no-skirt-key", action="store_true")
    ap.add_argument("--frames-side", type=int, default=8)
    ap.add_argument("--probe", action="store_true")
    return ap.parse_args(g.script_args())


# ---------------------------------------------------------------- клипы в Blender
def bake(arm_ob, key, name, poses, key_val):
    """Позы кадров -> действие: повороты всех костей, места Hips и Prop; вес ключа подола — в том же действии."""
    RL = S.rest_local()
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

    def curve(owner, path, idx, grp, vals):
        fc = act.fcurve_ensure_for_datablock(owner, path, index=idx, group_name=grp)
        fc.keyframe_points.add(n)
        fc.keyframe_points.foreach_set("co", [x for f in range(n) for x in (float(f), vals[f])])
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
        fc.update()

    for b in S.NAMES:
        arm_ob.pose.bones[b].rotation_mode = "QUATERNION"
        for i in range(4):
            curve(arm_ob, 'pose.bones["%s"].rotation_quaternion' % b, i, b, [q[i] for q in rot[b]])
    for b in S.Pose.FREE:
        for i in range(3):
            curve(arm_ob, 'pose.bones["%s"].location' % b, i, b, [v[i] for v in loc[b]])
    if key is not None:
        if key.animation_data is None:
            key.animation_data_create()
        key.animation_data.action = act
        curve(key, 'key_blocks["%s"].value' % KEY_NAME, 0, KEY_NAME, [float(key_val)] * n)
    return act


def assign(arm_ob, key, act):
    arm_ob.animation_data.action = act
    for owner, kind in ((arm_ob, "OBJECT"), (key, "KEY")):
        if owner is None:
            continue
        owner.animation_data.action = act
        try:
            for sl in act.slots:
                if sl.target_id_type == kind:
                    owner.animation_data.action_slot = sl
        except AttributeError:
            pass


# ---------------------------------------------------------------- подсадка
def probe(key, poses, N, cls, P):
    """Порча поз после расчёта (руки и ноги не догоняют): каждая проверка обязана сказать «мимо» хотя бы раз."""
    for f, ps in enumerate(poses[:N]):
        u = f / N
        if key == "sit":
            if 0.15 < u < 0.35:                               # таз на 3 см выше: стопы и ягодицы висят
                ps.hips_pos = ps.hips_pos + Vector((0, 0.03, 0))
            if 0.45 < u < 0.55:                               # таз на 3 см ниже: стопы в полу, ягодицы в лавке
                ps.hips_pos = ps.hips_pos - Vector((0, 0.03, 0))
            if 0.65 < u < 0.85:                               # стопы едут
                ps.hips_pos = ps.hips_pos + Vector((0, 0, 0.02 * math.sin(math.pi * (u - 0.65) / 0.2)))
            if 0.90 < u < 0.95:                               # бедро задрано на 60° — за пределом тела
                ps.G["LeftUpperLeg"] = G.Rx(-60.0) @ ps.G["LeftUpperLeg"]
        elif key == "eat":
            if 0.22 < u < 0.34:                               # первая ложка мимо рта: кисть повёрнута на 45°
                ps.G["RightHand"] = ps.G["RightHand"] @ G.Rx(45.0)
            if 0.70 < u < 0.80:                               # левая рука вдавлена в стол
                for b in ("LeftUpperArm", "LeftLowerArm", "LeftHand"):
                    ps.G[b] = G.Rx(12.0) @ ps.G[b]
            if f == N // 2 + 3:                               # переворот кости
                ps.G["LeftLowerArm"] = ps.G["LeftLowerArm"] @ G.Ry(120.0)
        elif key == "spin":
            if 0.30 < u < 0.40:                               # локоть сложен на 165°
                ya = (ps.G["LeftUpperArm"] @ Vector((0, 1, 0))).normalized()
                yf = (ps.G["LeftLowerArm"] @ Vector((0, 1, 0))).normalized()
                n = ya.cross(yf).normalized()
                y2 = Matrix.Rotation(math.radians(165.0), 3, n) @ ya
                ps.G["LeftLowerArm"] = Matrix((n, y2, n.cross(y2))).transposed()
            if 0.60 < u < 0.70:                               # верх тела завален к прялке на 20°
                up = [b for b in S.NAMES if b in ("Spine", "Chest", "UpperChest", "Neck", "Head") or
                      b.startswith(("Left", "Right")) and not b.endswith(("UpperLeg", "LowerLeg", "Foot", "Toes"))]
                for b in up:
                    ps.G[b] = G.Rz(-20.0) @ ps.G[b]
            if 0.02 < u < 0.06:                               # «держит», а рука отведена: пальцы далеко от кудели
                # вся рука — в исходную позу (в сторону и вниз), а не поворотом на 80°: поворот уводил кисть вверх к
                # кудели, и у 1,75 пальцы оставались в 119,9 мм от неё (02.12) — подсадка не ловилась
                for b_ in ("LeftUpperArm", "LeftLowerArm", "LeftHand"):
                    ps.G[b_] = S.REST_AXES[b_].copy()
            if 0.75 < u < 0.85:                               # пряха съехала по лавке к прялке: левое бедро в лопасти
                ps.hips_pos = ps.hips_pos + Vector((AN.DISTAFF["x"] - 0.16, 0, 0))   # от места прялки, а не числом
            if f == 0:                                        # сдвиг точки хвата вернулся и ниже 1,70 (как до 06.12)
                PO.hold_shift_k = lambda k_: k_ - 1.0
        elif key == "sleep":
            if 0.30 < u < 0.50:                               # таз на 3 см ниже верха лежанки
                ps.hips_pos = ps.hips_pos - Vector((0, 0.03, 0))
            if 0.55 < u < 0.62:                               # рука отведена в сторону на 30° — за край лавки
                ps.G["LeftUpperArm"] = G.Rz(30.0) @ ps.G["LeftUpperArm"]
            elif 0.62 <= u < 0.68:
                ps.G["LeftUpperArm"] = G.Rz(-30.0) @ ps.G["LeftUpperArm"]
            if 0.70 < u < 0.80:                               # голень уведена вбок на 30°
                ty = (ps.G["LeftUpperLeg"] @ Vector((0, 1, 0))).normalized()     # вокруг оси бедра: голень вбок
                ps.G["LeftLowerLeg"] = Matrix.Rotation(math.radians(30.0), 3, ty) @ ps.G["LeftLowerLeg"]
    if key == "sleep":                                        # шов: последний кадр не равен первому
        last = cls.pose(0.0)
        last.G["Head"] = G.Rx(5.0) @ last.G["Head"]
        poses[N] = last


# ---------------------------------------------------------------- чтение GLB: разреженные данные и морф
def acc_any(gl, i):
    a = gl.js["accessors"][i]
    if "sparse" not in a:
        return gl.acc(i)
    nc = R._NC[a["type"]]
    base = gl.acc(i).astype(float).copy() if "bufferView" in a else np.zeros((a["count"], nc))
    sp = a["sparse"]

    def raw(view, ctype, count, ncomp, off):
        bv = gl.js["bufferViews"][view]
        dt = np.dtype(R._CT[ctype])
        start = bv.get("byteOffset", 0) + off
        return np.frombuffer(gl.bin, dtype=dt, count=count * ncomp, offset=start)

    idx = raw(sp["indices"]["bufferView"], sp["indices"]["componentType"], sp["count"], 1,
              sp["indices"].get("byteOffset", 0)).astype(int)
    vals = raw(sp["values"]["bufferView"], a["componentType"], sp["count"], nc, sp["values"].get("byteOffset", 0))
    base[idx] = vals.reshape(-1, nc)
    return base


class Skin:
    """Кожа узла GLB с морфом: положения вершин при мировых матрицах W и весе ключа wm."""

    def __init__(self, gl, node):
        nd = gl.js["nodes"][node]
        sk = gl.js["skins"][nd["skin"]]
        self.joints = sk["joints"]
        self.ibm = gl.acc(sk["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
        pr = gl.js["meshes"][nd["mesh"]]["primitives"][0]
        self.P = gl.acc(pr["attributes"]["POSITION"])
        self.J = gl.acc(pr["attributes"]["JOINTS_0"]).astype(int)
        self.Wt = gl.acc(pr["attributes"]["WEIGHTS_0"])
        self.C = gl.acc(pr["attributes"]["COLOR_0"])[:, :3] if "COLOR_0" in pr["attributes"] else None
        tg = pr.get("targets", [])
        self.dPs = [acc_any(gl, t["POSITION"]) for t in tg]
        self.dP = self.dPs[0] if tg else None
        self.mesh = nd["mesh"]

    def __call__(self, W, wm=0.0):
        """wm — вес ключа 0 (число) или веса всех ключей (список)."""
        if np.ndim(wm) == 0:
            P = self.P if (self.dP is None or wm == 0.0) else self.P + wm * self.dP
        else:
            P = self.P.copy()
            for w_, dP in zip(wm, self.dPs):
                if w_:
                    P = P + w_ * dP
        Sm = np.stack([W[j] @ self.ibm[k] for k, j in enumerate(self.joints)])
        Ph = np.concatenate([P, np.ones((len(P), 1))], 1)
        out = np.zeros((len(P), 3))
        for c in range(4):
            out += self.Wt[:, c:c + 1] * np.einsum("nij,nj->ni", Sm[self.J[:, c]], Ph)[:, :3]
        return out

    def dominant(self, names):
        return np.array([names[self.joints[self.J[i, int(np.argmax(self.Wt[i]))]]] for i in range(len(self.P))])


def color_is(C, hexs, tol=0.02):
    """Цвет вершин GLB (sRGB «ColGame» или линейный) против hex: годится и тот, и другой."""
    s = np.array(g.hexs(hexs))
    lin = np.array(B.lin(hexs))
    return (np.abs(C - s).max(1) < tol) | (np.abs(C - lin).max(1) < tol)


def morph_weight(an, mesh_node, t):
    ch = an.get(mesh_node, {})
    if "weights" not in ch:
        return 0.0
    tm, vals, interp = ch["weights"]
    v = vals.reshape(len(tm), -1)[:, 0]
    return float(np.interp(t, tm, v))


def morph_weights(an, mesh_node, t):
    """Веса всех ключей формы узла в миг t (список)."""
    ch = an.get(mesh_node, {})
    if "weights" not in ch:
        return [0.0]
    tm, vals, interp = ch["weights"]
    v = vals.reshape(len(tm), -1)
    return [float(np.interp(t, tm, v[:, j])) for j in range(v.shape[1])]


# ---------------------------------------------------------------- проверки по готовому GLB
def check_glb(path, clips, meta):
    gl = R.GLB(path)
    names = gl.names()
    anims = gl.animations()
    W0 = R.world_mats(gl)
    nb = names.index("chr_body")
    body = Skin(gl, nb)
    # жёсткие части головы (волосы, борода; у женщины — уборы): meta["head_nodes"], по умолчанию — мужские
    heads = [Skin(gl, names.index(n)) for n in meta.get("head_nodes", ("chr_hair", "chr_beard")) if n in names]
    blanket = Skin(gl, names.index("prop_blanket")) if "prop_blanket" in names else None
    spoon, spindle = Skin(gl, names.index("prop_spoon")), Skin(gl, names.index("prop_spindle"))
    mesh_of_body = gl.js["nodes"][nb]["mesh"]
    P0 = body.P
    k = meta.get("k", 1.0)
    out = dict(animations={a: sorted({p for ch in an.values() for p in ch}) for a, an in anims.items()},
               morph_targets=len(gl.js["meshes"][mesh_of_body]["primitives"][0].get("targets", [])),
               morph_names=gl.js["meshes"][mesh_of_body].get("extras", {}).get("targetNames"))
    dom = body.dominant(names)
    sole = np.where(P0[:, 1] < B.SOLE_Y)[0]
    sole_l, sole_r = sole[P0[sole, 0] > 0], sole[P0[sole, 0] < 0]
    tc = meta.get("torso_cols", (B.COL["shirt"], B.COL["belt"], B.COL["trim"]))
    torso = np.zeros(len(P0), bool)
    for hx in tc:
        torso |= color_is(body.C, hx)
    if "torso_min_y" in meta:              # ниже этого (доля роста 1,70) ткани туловища нет — там обувь
        torso &= P0[:, 1] > meta["torso_min_y"] * k
    pants = color_is(body.C, meta.get("pants_col", B.COL["pants"]))
    # обувь — по цвету человека (meta["shoe_col"]); кто цвет назвал, у того «туфель не нашлось» — мимо, а не «в норме»
    shoe = np.where(color_is(body.C, meta.get("shoe_col", B.COL["shoe"])))[0]
    shoe_needed = "shoe_col" in meta
    bl_tri = R.mesh_data(gl, names.index("prop_blanket"))["tri"] if blanket is not None else None
    bed = [b for b in PO.furniture("sleep") if b[0] == "bed"][0]
    skinc = np.zeros(len(P0), bool)
    for hx in (B.COL["skin"], B.COL["nose"], B.COL["eye"]):
        skinc |= color_is(body.C, hx)
    clothes = np.where(~skinc)[0]                                     # всё, кроме кожи, — одежда и обувь
    hips_rest = float(W0[names.index("Hips")][1, 3])
    skirt_v = np.where(torso & (P0[:, 1] < hips_rest - 0.15 * k))[0]  # подол: от середины бедра вниз
    butt = np.where((torso | pants) & (P0[:, 1] > 0.55 * k) & (P0[:, 1] < 0.95 * k) & (P0[:, 2] < 0.05 * k))[0]
    arm = np.array([d.endswith(("UpperArm", "LowerArm", "Hand")) for d in dom])
    back = np.where(torso & ~arm & (P0[:, 2] < 0.02 * k) & (P0[:, 1] > 0.70 * k) & (P0[:, 1] < 1.40 * k))[0]
    hand_r = np.where(dom == "RightHand")[0]
    tri = R.mesh_data(gl, nb)["tri"]
    hand_set = set(int(i) for i in hand_r)
    hand_tri = [tuple(int(i) for i in t) for t in tri if all(int(i) in hand_set for i in t)]
    bowl = np.where(color_is(spoon.C, PO.SPOON["col_bowl"]))[0]
    grip = np.array(meta["spindle_grip_rest"])
    zone = np.where(np.linalg.norm(spindle.P - grip, axis=1) < 0.03)[0]
    hand_name = [names[j] for j in spindle.joints]
    sp_w_ok = bool(all(hand_name[spindle.J[i, int(np.argmax(spindle.Wt[i]))]] == "RightHand" and spindle.Wt[i].max() > 0.999
                       for i in range(len(spindle.P))))
    so_w_ok = bool(all(names[spoon.joints[spoon.J[i, int(np.argmax(spoon.Wt[i]))]]] == "RightHand" and spoon.Wt[i].max() > 0.999
                       for i in range(len(spoon.P))))
    mouth_rest = np.append(np.array(PO.MOUTH * k), 1.0)
    head_i = names.index("Head")
    out["clips"] = {}
    for key, C in clips.items():
        P = C["P"]
        an = anims[C["anim"]]
        times = sorted(set(float(t) for ch in an.values() for v in ch.values() for t in v[0]))
        boxes = [b for b in PO.furniture(key) if b[0] != "bed"]
        rec = dict(feet=[], seat=[], seat_pants=[], box={b[0]: 0.0 for b in boxes}, box_where={}, lie_back=[],
                   lie_min=[], spoon=[], spindle=[], elbow=0.0, knee=[999.0, -999.0, 0.0], hip=[0.0, 0.0, 0.0, 0.0],
                   wm=[], sole=[], nokey_box=0.0)
        Wf = []
        for fi, t in enumerate(times):
            W = R.world_mats(gl, an, t)
            Wf.append(W)
            wm = morph_weight(an, nb, t)
            rec["wm"].append(wm)
            pb = body(W, morph_weights(an, nb, t))
            pso, psp = spoon(W), spindle(W)
            allp = np.concatenate([pb] + [h(W) for h in heads])
            if key != "sleep":
                rec["sole"].append(pb[sole])
                rec["feet"].append((pb[sole_l, 1].min(), pb[sole_r, 1].min()))
                q = pb[butt]
                over = (np.abs(q[:, 0]) < 0.28) & (q[:, 2] > -PO.SEAT_D) & (q[:, 2] < 0.0)
                rec["seat"].append(float(q[over, 1].min()) if over.any() else 9.0)
                qp = pb[np.intersect1d(butt, np.where(pants)[0])]
                ov = (np.abs(qp[:, 0]) < 0.28) & (qp[:, 2] > -PO.SEAT_D) & (qp[:, 2] < 0.0)
                rec["seat_pants"].append(float(qp[ov, 1].min()) if ov.any() else 9.0)
                if wm > 0 and fi == 0:
                    rec["nokey_box"] = float(PO.box_depth(body(W, 0.0), *boxes[0][1:]).max())
            else:
                rec["lie_back"].append(float(pb[back, 1].min()))
                rec["lie_min"].append(float(allp[:, 1].min()))
                i = int(np.argmin(allp[:, 1]))
                rec["lie_where"] = str(dom[i]) if i < len(pb) else "волосы/борода"
                rec.setdefault("cloth_low", []).append(float(pb[clothes, 1].min()))
                caps = []
                for s_ in ("Left", "Right"):
                    hp_, kn_, an_ = (W[names.index(s_ + b)][:3, 3] for b in ("UpperLeg", "LowerLeg", "Foot"))
                    caps += [(hp_, kn_, 0.056 * k), (kn_, an_, 0.050 * k)]
                q = pb[skirt_v]
                dmin = np.full(len(q), 9.0)
                for a_, b_, r_ in caps:
                    ab = b_ - a_
                    tt = np.clip(((q - a_) @ ab) / (ab @ ab), 0.0, 1.0)
                    dmin = np.minimum(dmin, np.linalg.norm(q - (a_ + tt[:, None] * ab), axis=1) - r_)
                far = np.minimum(dmin, q[:, 1])
                ab_all = np.concatenate([np.abs(allp[:, 0])] + ([np.abs(blanket(W)[:, 0])] if blanket is not None else []))
                rec.setdefault("side_over", []).append(float(ab_all.max()) - SEAT_HALF)
                rec.setdefault("bell", []).append(float(far.max()))
                if float(far.max()) >= max(rec["bell"]):
                    rec["bell_where"] = [round(float(x), 3) for x in P0[skirt_v[int(np.argmax(far))]]]
                if blanket is not None and (fi % 3 == 0 or fi == len(times) - 1):
                    pbl = blanket(W)
                    npk, dep, fout = cover_check(pbl, bl_tri, pb, shoe)
                    rec.setdefault("cover", []).append((npk, dep, fout, float(PO.box_depth(pbl, *bed[1:]).max()), fi))
            every = np.concatenate([allp, pso if key == "eat" else np.zeros((0, 3)), psp if key == "spin" else np.zeros((0, 3))])
            for nm, lo, hi in boxes:
                dep = PO.box_depth(every, lo, hi)
                if dep.max() > rec["box"][nm]:
                    rec["box"][nm] = float(dep.max())
                    i = int(np.argmax(dep))
                    rec["box_where"][nm] = dict(frame=fi, part=("тело " + str(dom[i])) if i < len(pb) else
                                                ("волосы/борода" if i < len(allp) else "реквизит"))
            if key == "eat":
                mth = W[head_i] @ np.linalg.inv(W0[head_i]) @ mouth_rest
                c = pso[bowl].mean(0)
                rec["spoon"].append((float(c[1]), float(np.linalg.norm(c - mth[:3]))))
            if key == "spin":                         # пальцы левой — до коробки кудели; фаза тяги
                tip = W[names.index("LeftHand")][:3, 3] + W[names.index("LeftHand")][:3, 1] * (0.15 * k)
                kb = [b for b in PO.furniture("spin") if b[0] == "kudel"][0]
                gap_ = np.maximum(0.0, np.maximum(np.array(kb[1]) - tip, tip - np.array(kb[2])))
                rec.setdefault("kudel", []).append((float(np.linalg.norm(gap_)), (t / times[-1] * P["drafts"]) % 1.0))
            if key == "spin":                         # до поверхности кисти (BVH по её треугольникам в этом кадре)
                bvh = BVHTree.FromPolygons([tuple(p) for p in pb], hand_tri)
                d = min(bvh.find_nearest(Vector(p), 0.5)[3] for p in psp[zone])
                rec["spindle"].append(float(d))
            for side, sfx in ((1, "Left"), (-1, "Right")):
                ua, la = W[names.index(sfx + "UpperArm")][:3, 1], W[names.index(sfx + "LowerArm")][:3, 1]
                el = math.degrees(math.acos(max(-1.0, min(1.0, float(ua @ la) / np.linalg.norm(ua) / np.linalg.norm(la)))))
                rec["elbow"] = max(rec["elbow"], el)
                Mt = W[names.index(sfx + "UpperLeg")][:3, :3]
                Mt = Mt / np.linalg.norm(Mt, axis=0)
                sh = W[names.index(sfx + "LowerLeg")][:3, 1]
                sh = sh / np.linalg.norm(sh)
                flex = math.degrees(math.atan2(-float(sh @ Mt[:, 2]), float(sh @ Mt[:, 1])))
                sidew = math.degrees(math.asin(min(1.0, abs(float(sh @ Mt[:, 0])))))
                kn = rec["knee"]
                kn[0], kn[1], kn[2] = min(kn[0], flex), max(kn[1], flex), max(kn[2], sidew)
                Mh = W[names.index("Hips")][:3, :3]
                Mh = Mh / np.linalg.norm(Mh, axis=0)
                tl = Mh.T @ Mt[:, 1]
                hf = math.degrees(math.atan2(tl[2], -tl[1]))
                ab = math.degrees(math.atan2(side * tl[0], math.hypot(tl[1], tl[2])))
                hp = rec["hip"]
                if fi == 0 and side == 1:
                    hp[:] = [hf, hf, ab, ab]
                hp[0], hp[1], hp[2], hp[3] = min(hp[0], hf), max(hp[1], hf), min(hp[2], ab), max(hp[3], ab)
        # петля и скорость костей — как в clips.py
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
        bi = [names.index(b) for b in S.NAMES]
        for a, b in zip(Wf[:-1], Wf[1:]):
            for nm, i in zip(S.NAMES, bi):
                Ra = a[i][:3, :3] / np.linalg.norm(a[i][:3, :3], axis=0)
                Rb = b[i][:3, :3] / np.linalg.norm(b[i][:3, :3], axis=0)
                c = max(-1.0, min(1.0, (float(np.trace(Ra.T @ Rb)) - 1) / 2))
                sp = math.degrees(math.acos(c)) * P["fps"] if "fps" in P else math.degrees(math.acos(c)) * PO.FPS
                if sp > flip:
                    flip, flip_bone = sp, nm
        r = dict(frames=len(times) - 1, duration_s=round(times[-1], 4), skirt_key_weight=[round(min(rec["wm"]), 3),
                 round(max(rec["wm"]), 3)], loop_first_last_max_diff=float("%.2e" % loop_err),
                 bone_speed_max_deg_s=round(flip, 1), bone_speed_max_bone=flip_bone, elbow_max_deg=round(rec["elbow"], 1),
                 knee_flex_deg=[round(rec["knee"][0], 1), round(rec["knee"][1], 1)], knee_sideways_max_deg=round(rec["knee"][2], 2),
                 hip_flex_deg=[round(rec["hip"][0], 1), round(rec["hip"][1], 1)],
                 hip_abduction_deg=[round(rec["hip"][2], 1), round(rec["hip"][3], 1)],
                 furniture_depth_max_mm={n: round(1000 * v, 1) for n, v in rec["box"].items()},
                 furniture_depth_where=rec["box_where"])
        ok = dict(seam=loop_err <= 1e-5, speed=flip <= FLIP_DEG_S, elbow=rec["elbow"] <= ELBOW_MAX,
                  knee=KNEE[0] <= rec["knee"][0] and rec["knee"][1] <= KNEE[1] and rec["knee"][2] <= KNEE[2],
                  hip=HIP[0] <= rec["hip"][0] and rec["hip"][1] <= HIP[1] and HIP[2] <= rec["hip"][2] and rec["hip"][3] <= HIP[3])
        for n, v in rec["box"].items():
            ok[n if n != "kudel" else "distaff"] = ok.get(n if n != "kudel" else "distaff", True) and v * 1000 <= BOX_MM
        if key != "sleep":
            tr = np.stack(rec["sole"])
            low = np.array(rec["feet"])
            slide = 0.0
            for j in range(tr.shape[1]):
                inside = tr[:, j, 1] <= FOOT_EPS_MM / 1000
                if inside.any():
                    seg = tr[inside, j][:, [0, 2]]
                    slide = max(slide, float(np.linalg.norm(seg - seg[0], axis=1).max()))
            seat = np.array(rec["seat"])
            r.update(sole_low_mm=[round(1000 * float(low.min()), 2), round(1000 * float(low.max()), 2)],
                     sole_slide_max_mm=round(1000 * slide, 3),
                     buttocks_y_m=[round(float(seat.min()), 4), round(float(seat.max()), 4)], seat_y_m=PO.SEAT_Y,
                     thighs_low_over_seat_m=[round(min(rec["seat_pants"]), 4), round(max(rec["seat_pants"]), 4)],
                     bench_depth_without_skirt_key_mm=round(1000 * rec["nokey_box"], 1))
            ok["feet"] = (abs(low).max() * 1000 <= FOOT_EPS_MM) and slide * 1000 <= FOOT_SLIDE_MM
            ok["seat"] = bool(np.all(np.abs(seat - PO.SEAT_Y) <= SEAT_TOL))
        else:
            lb, lm = np.array(rec["lie_back"]), np.array(rec["lie_min"])
            r.update(back_low_m=[round(float(lb.min()), 4), round(float(lb.max()), 4)], lowest_m=round(float(lm.min()), 4),
                     lowest_part=rec.get("lie_where"), clothes_low_mm=round(1000 * min(rec["cloth_low"]), 2),
                     hem_far_from_legs_or_bench_max_mm=round(1000 * max(rec["bell"]), 1), hem_far_rest=rec.get("bell_where"))
            ok["cloth_support"] = min(rec["cloth_low"]) >= -CLOTH_LOW_MM / 1000
            ok["hem_bell"] = max(rec["bell"]) <= BELL_MM / 1000
            r["over_bench_edge_max_mm"] = round(1000 * max(rec["side_over"]), 1)
            ok["on_bench"] = max(rec["side_over"]) <= ON_BENCH_MM / 1000
            ok["lying"] = bool(np.all(np.abs(lb) <= LIE_TOL) and lm.min() >= -LIE_TOL)
            if rec.get("cover"):
                cv = rec["cover"]
                r.update(cover=dict(frames_checked=len(cv), poke_vertices_max=max(c[0] for c in cv),
                                    poke_depth_max_mm=round(1000 * max(c[1] for c in cv), 1),
                                    feet_uncovered_max=max(c[2] for c in cv),
                                    bench_depth_max_mm=round(1000 * max(c[3] for c in cv), 2),
                                    rule="тело под покрывалом не выше его низа больше 3 мм; все вершины туфель под ним; "
                                         "покрывало не входит в лежанку глубже 2 мм"))
                ok["cover"] = max(c[0] for c in cv) == 0
                ok["cover_feet"] = max(c[2] for c in cv) == 0 and (len(shoe) > 0 or not shoe_needed)
                ok["cover_bench"] = max(c[3] for c in cv) * 1000 <= COVER_BENCH_MM
        if key == "eat":
            ys = np.array([a for a, _ in rec["spoon"]])
            ds = np.array([b for _, b in rec["spoon"]])
            n = P["spoons"]
            nfr = len(times) - 1
            tops = []
            for s in range(n):
                fr = np.arange(int(round(s * nfr / n)), int(round((s + 1) * nfr / n)))
                j = fr[int(np.argmax(ys[fr]))]
                tops.append(dict(frame=int(j), t_s=round(times[j], 3), mouth_mm=round(1000 * float(ds[j]), 1)))
            r.update(spoon_tops=tops, spoon_min_mm=round(1000 * float(ds.min()), 1), spoon_weights_one_bone=so_w_ok)
            ok["spoon"] = so_w_ok and all(t["mouth_mm"] <= SPOON_MM for t in tops)
        if key == "spin":
            hold = [d_ for d_, ph_ in rec["kudel"] if ph_ < 0.15]
            r.update(spindle_to_hand_surface_max_mm=round(1000 * max(rec["spindle"]), 2), spindle_weights_one_bone=sp_w_ok,
                     spindle_grip_vertices=int(len(zone)), fingers_to_kudel_hold_max_mm=round(1000 * max(hold), 1),
                     body_in_distaff_mm=round(1000 * max(rec["box"].get("distaff", 0.0), rec["box"].get("kudel", 0.0)), 2))
            ok["kudel_reach"] = max(hold) <= KUDEL_REACH
            ok["distaff_touch"] = rec["box"].get("distaff", 0.0) == 0.0 and rec["box"].get("kudel", 0.0) == 0.0
            ok["spindle"] = sp_w_ok and len(zone) > 0 and max(rec["spindle"]) * 1000 <= SPINDLE_MM
            # ниже 1,70 сдвига нет: он уводил кисть от кудели, но в предел 12 см укладывался — его возврат был виден только по
            # отпечатку (досмотр 06.12). Мерим само правило на росте ниже 1,70, а не клип: у m1 и Третьяка его не видно
            off = max(abs(a - b) for h in SPIN_SHORT_H for a, b in zip(PO.spin_params(h)["draft_hold"], PO.DRAFT_HOLD))
            r["spin_hold_shift_below_170_mm"] = round(1000 * off, 3)
            ok["spin_hold_rule"] = off < 1e-6
        ok = {n: bool(v) for n, v in ok.items()}
        r["checks"] = ok
        r["verdict"] = "в норме" if all(ok.values()) else "мимо"
        out["clips"][key] = r
    return out


COVER_MM = 3.0           # тело выше низа покрывала не больше этого
CLOTH_LOW_MM = 0.5       # лёжа одежда не ниже верха лежанки
BELL_MM = 30.0           # лёжа подол не дальше 3 см от ног или лежанки
KUDEL_REACH = 0.12       # пряха: пальцы левой у кудели в фазе «держит» не дальше 12 см
SPIN_SHORT_H = (1.50, 1.58, 1.65, 1.69)   # пряха ниже 1,70: точка хвата без сдвига (правило 06.12, spin_hold_rule)
ON_BENCH_MM = 30.0       # лёжа тело и покрывало не дальше 3 см за край лавки вбок
SEAT_HALF = PO.SEAT_D / 2
COVER_BENCH_MM = 2.0     # покрывало в лежанке не глубже этого


def cover_check(pbl, tri, pts, shoe):
    """Покрывало в кадре: сколько вершин тела под ним вылезло выше его низа (и насколько), сколько вершин туфель не
    накрыто. Луч сверху вниз в точке (x, z) вершины: первое касание — верх покрывала, второе — его низ."""
    bvh = BVHTree.FromPolygons([tuple(p) for p in pbl], [tuple(int(i) for i in t) for t in tri])
    lo, hi = pbl.min(0), pbl.max(0)
    cand = np.where((pts[:, 0] > lo[0]) & (pts[:, 0] < hi[0]) & (pts[:, 2] > lo[2]) & (pts[:, 2] < hi[2]))[0]
    down = Vector((0.0, -1.0, 0.0))
    poke, worst, covered = 0, 0.0, set()
    for i in cand:
        x, y, z = (float(c) for c in pts[i])
        h1 = bvh.ray_cast(Vector((x, float(hi[1]) + 0.5, z)), down, 5.0)
        if h1[0] is None:
            continue
        h2 = bvh.ray_cast(Vector((x, h1[0].y - 1e-4, z)), down, 5.0)
        if h2[0] is None:
            continue
        covered.add(int(i))
        if y > h2[0].y + COVER_MM / 1000:
            poke += 1
            worst = max(worst, y - h2[0].y)
    return poke, worst, sum(1 for i in shoe if int(i) not in covered)


# ---------------------------------------------------------------- превью: мебель коробками
FURN_COL = {"bench": ("#A07E58", "#86684A"), "table": ("#A07E58", "#86684A"), "distaff": ("#B08E66", "#987752"),
            "kudel": ("#D8CCAE", "#C8BB9A"), "bed": ("#A07E58", "#86684A"), "bowl": ("#7A5A3C", "#6A4D33")}


def box_into(mb, lo, hi, lift, col):
    top, side = g.hexs(col[0]), g.hexs(col[1])
    x0, y0, z0 = lo
    x1, y1, z1 = hi

    def v(x, y, z, c):
        return mb.v(tuple(S.to_b(Vector((x, y + lift, z)))), c)

    X, Y, Z = (x0, x1), (y0, y1), (z0, z1)
    faces = [((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0)), ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)),
             ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)), ((0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0)),
             ((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0)), ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1))]
    for fi, fc in enumerate(faces):
        c = top if fi == 3 else side
        ids = [v(X[a], Y[b], Z[cc], c) for a, b, cc in fc]
        mb.f(*ids, smooth=False)


def cyl_into(mb, c0, r, h, lift, col, n=18):
    top, side = g.hexs(col[0]), g.hexs(col[1])

    def v(p, cc):
        return mb.v(tuple(S.to_b(Vector((p[0], p[1] + lift, p[2])))), cc)

    bot = [v((c0[0] + r * math.sin(2 * math.pi * j / n), c0[1], c0[2] + r * math.cos(2 * math.pi * j / n)), side) for j in range(n)]
    tp = [v((c0[0] + r * math.sin(2 * math.pi * j / n), c0[1] + h, c0[2] + r * math.cos(2 * math.pi * j / n)), top) for j in range(n)]
    for j in range(n):
        jj = (j + 1) % n
        mb.f(bot[j], bot[jj], tp[jj], tp[j], smooth=False)
    cb, ct = v(c0, side), v((c0[0], c0[1] + h, c0[2]), top)
    for j in range(n):
        jj = (j + 1) % n
        mb.f(ct, tp[j], tp[jj], smooth=False)
        mb.f(cb, bot[jj], bot[j], smooth=False)


def furniture_object(key, lift, mat):
    mb = g.MB()
    for nm, lo, hi in PO.furniture(key):
        if nm == "kudel":
            x, z = AN.DISTAFF["x"], AN.DISTAFF["z"]
            cyl_into(mb, (x, lo[1], z), PO.KUDEL["r"], hi[1] - lo[1], lift, FURN_COL[nm])
        else:
            box_into(mb, lo, hi, lift, FURN_COL[nm])
        if nm == "table":
            for sx in (-1, 1):
                for zz in (PO.TABLE_GAP + 0.06, PO.TABLE_GAP + PO.TABLE_DEPTH - 0.06):
                    box_into(mb, (sx * 0.47 - 0.03, 0.0, zz - 0.03), (sx * 0.47 + 0.03, PO.TABLE_Y - PO.TABLE_SLAB, zz + 0.03),
                             lift, FURN_COL[nm])
            cyl_into(mb, (0.0, PO.TABLE_Y, PO.BOWL_Z), PO.BOWL["r"], PO.BOWL["h"], lift, FURN_COL["bowl"])
    return g.make_object("furn_" + key, mb, mat)


VIEWS = {  # поза: (сбоку: цель, полуширина, кадр), (камера игры: цель, полуширина, кадр)
    "seat": (((0, -0.02, 0.64), 0.72, (380, 420)), ((0, -0.05, 0.60), 0.85, (380, 420))),
    "sleep": (((0, 0.02, 0.62), 1.02, (560, 300)), ((0, 0.0, 0.52), 1.10, (420, 380))),
}


def render_strip(arm_ob, key_db, act, C, prefix, nframes, view):
    sc = bpy.context.scene
    assign(arm_ob, key_db, act)
    N = C["P"]["frames"]
    v = VIEWS["sleep" if C["pose"] == "sleep" else "seat"][0 if view == "side" else 1]
    paths = []
    for i in range(nframes):
        sc.frame_set(round(i * N / nframes))
        p = "%s_%02d.png" % (prefix, i)
        if view == "side":
            g.render_png(p, target=v[0], half_width=v[1], az=90.0, el=3.0, fov=30.0, res=v[2], engine="eevee", samples=16,
                         sun_dir=(0.35, -0.6, 0.72), ground_col="#8A7458")
        else:
            g.render_png(p, target=v[0], half_width=v[1], az=35.0, el=55.0, fov=30.0, res=v[2], engine="eevee", samples=16,
                         ground_col="#8A7458")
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
    arm_ob, rig_err = S.build_armature("chr_rig")
    parts = B.build()
    mat = g.make_material("mat_chr_vcol", rough=0.85)
    objs = {name: B.make_object(mb, arm_ob, mat) for name, mb in parts.items()}
    spoon_mb = PO.spoon_mesh()
    spindle_mb, grip_rest = PO.spindle_mesh(offset=0.06 if A.probe else 0.0)
    objs["prop_spoon"] = B.make_object(spoon_mb, arm_ob, mat)
    objs["prop_spindle"] = B.make_object(spindle_mb, arm_ob, mat)
    uv_split = {name: PO.add_cyl_uv(ob) for name, ob in objs.items()}    # TEXCOORD_0: Godot строит по ней касательные
    # низ тела сидя и ключ подола под него
    seat = PO.Seat()
    sk = PO.Skinner(parts["chr_body"])
    cloth = sk.mask("shirt", "trim") & (sk.V[:, 1] < 0.95)
    bench = [b for b in PO.furniture("sit") if b[0] == "bench"][0]
    delta, moved, worst = PO.skirt_key(sk, seat.reference(), bench[1:], cloth, seat=seat)
    key_db = None
    body_ob = objs["chr_body"]
    if not A.no_skirt_key:
        body_ob.shape_key_add(name="Basis", from_mix=False)
        kb = body_ob.shape_key_add(name=KEY_NAME, from_mix=False)
        co = [x for i, p in enumerate(sk.V) for x in S.to_b(Vector(p + delta[i]))]
        kb.data.foreach_set("co", co)
        kb.value = 0.0
        key_db = body_ob.data.shape_keys
    t1 = time.perf_counter()
    clips, acts, info = {}, {}, {}
    for key in A.clips.split(","):
        pf, cls_ = PO.CLASSES[key]
        P = pf()
        obj = cls_(P, parts) if key == "sleep" else cls_(P, seat)
        N = int(round(P["T"] * PO.FPS))
        poses = [obj.pose(f / N) for f in range(N)]
        poses.append(poses[0])                    # последний кадр — ровно первый: петля без шва
        if A.probe:
            probe(key, poses, N, obj, P)
        name = P["name"] + "-loop"
        acts[key] = bake(arm_ob, key_db, name, poses, 0.0 if key == "sleep" else 1.0)
        P["frames"], P["fps"] = N, PO.FPS
        clips[key] = dict(P=P, anim=name, pose=key)
        st = {n: round(v, 3 if n.endswith("_m") else 1) for n, v in obj.stats.items()}
        info[key] = dict(name=name, frames=N, fps=PO.FPS, duration_s=round(N / PO.FPS, 3), loop=True,
                         anchor=AN.anchor_name(key, P["place"], 1) + " (и любая " + key + "_" + P["place"] + "_N)",
                         hand_prop=AN.HAND_PROPS.get(key), skirt_key_weight=0.0 if key == "sleep" else 1.0,
                         pose_numbers=st)
        if key == "sleep":
            info[key]["contact"] = obj.contact
            info[key]["also_for"] = "sleep_polati_N — тот же клип"
    t2 = time.perf_counter()
    for ob in (arm_ob,):
        ob.animation_data.action = None
    if key_db is not None and key_db.animation_data is not None:
        # экспортёр берёт анимацию ключей формы из дорожек NLA ключа: по дорожке на клип, полоса — то же действие
        key_db.animation_data.action = None
        for key, act in acts.items():
            tr = key_db.animation_data.nla_tracks.new()
            tr.name = act.name
            st = tr.strips.new(act.name, 0, act)
            st.action_slot = next(sl for sl in act.slots if sl.target_id_type == "KEY")
    for pb in arm_ob.pose.bones:
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.location = (0, 0, 0)
    glb = os.path.join(A.out, "chr_poses_test.glb")
    bpy.context.view_layer.update()
    keep = {o.name for o in objs.values()} | {arm_ob.name}
    for o in list(bpy.context.view_layer.objects):
        o.select_set(o.name in keep)
    bpy.context.view_layer.objects.active = arm_ob
    kw = dict(filepath=glb, export_format="GLB", use_selection=True, export_yup=True, export_cameras=False,
              export_lights=False, export_normals=True, export_vertex_color="ACTIVE", export_all_vertex_colors=False,
              export_active_vertex_color_when_no_material=True, export_materials="EXPORT", export_skins=True,
              export_influence_nb=4, export_animations=True, export_animation_mode="ACTIONS",
              export_force_sampling=True, export_frame_step=1, export_optimize_animation_size=False,
              export_def_bones=False, export_extras=False, export_morph=key_db is not None)
    have = bpy.ops.export_scene.gltf.get_rna_type().properties.keys()
    for kk, vv in (("export_morph_normal", True), ("export_morph_tangent", False), ("export_morph_animation", True),
                   ("export_try_sparse_sk", False), ("export_merge_animation", "ACTION")):
        if kk in have:
            kw[kk] = vv
    print("EXPORT", sorted(k_ for k_ in kw if "morph" in k_ or "merge" in k_ or "sparse" in k_))
    bpy.ops.export_scene.gltf(**kw)
    t3 = time.perf_counter()
    meta = dict(spindle_grip_rest=list(grip_rest))
    chk = check_glb(glb, clips, meta)
    t4 = time.perf_counter()
    with open(glb, "rb") as fh:
        sha = hashlib.sha256(fh.read()).hexdigest()
    ginfo = g.glb_info(glb)
    tri = {k: mb.tris() for k, mb in parts.items()}
    stats = dict(
        figure=dict(height_m=S.REF_H, bones=len(S.NAMES), triangles=tri, rig_build_axes_err=float("%.2e" % rig_err)),
        hand_props=dict(spoon=dict(mesh="prop_spoon", bone="RightHand", triangles=spoon_mb.tris(), length_m=0.19),
                        spindle=dict(mesh="prop_spindle", bone="RightHand", triangles=spindle_mb.tris(), length_m=0.23,
                                     whorl="розовый шифер (овручские пряслица)")),
        skirt_key=dict(name=KEY_NAME, exported=key_db is not None, vertices_moved=int(moved),
                       max_shift_in_pose_mm=round(1000 * worst, 1),
                       rule="ткань, что в позе сидя внутри лавки, — на верх сиденья или на переднюю грань, зазор 4 мм; "
                            "вес 1 в клипах сидя, 0 лёжа и в остальных клипах тела",
                       seat=dict(hips_m=[round(x, 4) for x in seat.hips],
                                 knees_m={("L" if s > 0 else "R"): [round(x, 4) for x in L["K"]] for s, L in seat.legs.items()},
                                 ankles_m={("L" if s > 0 else "R"): [round(x, 4) for x in L["A"]] for s, L in seat.legs.items()})),
        uv=dict(layer="UVMap -> TEXCOORD_0", kind="цилиндр вокруг оси тела (x = 0, z = 0 glTF), u — угол, шов сзади (−Z), "
                "v — высота / 1,70", seam_corners_shifted=uv_split),
        furniture={k: [(n, list(lo), list(hi)) for n, lo, hi in PO.furniture(k)] for k in POSES},
        clips=info, checks=chk, glb=dict(bytes=ginfo["bytes"], triangles=ginfo["triangles"], sha256=sha,
                                         nodes=len(ginfo["nodes"])),
        seconds=dict(figure=round(t1 - t0, 2), clips=round(t2 - t1, 2), export=round(t3 - t2, 2), check=round(t4 - t3, 2)))
    if not A.no_render:
        os.makedirs(A.previews, exist_ok=True)
        tmp = os.path.join(A.out, "frames_home")
        os.makedirs(tmp, exist_ok=True)
        fmat = g.make_material("mat_furn", rough=0.9)
        t5 = time.perf_counter()
        for key, C in clips.items():
            lift = PO.SEAT_Y if key == "sleep" else 0.0
            arm_ob.location = (0.0, 0.0, lift)
            fo = furniture_object(key, lift, fmat)
            objs["prop_spoon"].hide_render = key != "eat"
            objs["prop_spindle"].hide_render = key != "spin"
            for view, nf, cols in (("side", A.frames_side, 4), ("game", 6, 3)):
                ps_ = render_strip(arm_ob, key_db, acts[key], C, os.path.join(tmp, key + "_" + view), nf, view)
                stats.setdefault("previews", {})["home_%s_%s" % (key, view)] = g.compose_png(
                    ps_, cols, os.path.join(A.previews, "home_%s_%s.png" % (key, view)))
            bpy.data.objects.remove(fo)
        arm_ob.location = (0.0, 0.0, 0.0)
        stats["seconds"]["render"] = round(time.perf_counter() - t5, 2)
    stats["seconds"]["total_in_blender"] = round(time.perf_counter() - T0, 2)
    with open(os.path.join(A.out, "chr_poses_test.json"), "w") as fh:
        json.dump(stats, fh, indent=1, ensure_ascii=False)
    short = {n: dict(verdict=c["verdict"], bad=[k for k, ok in c["checks"].items() if not ok]) for n, c in chk["clips"].items()}
    print("POSES", json.dumps(dict(clips=short, morph=chk["morph_targets"], anims=chk["animations"], sha=sha[:16],
                                   seconds=stats["seconds"]), ensure_ascii=False))
    if A.probe:
        allk = sorted({k for c in chk["clips"].values() for k in c["checks"]})
        caught = {k: [n for n, c in chk["clips"].items() if not c["checks"].get(k, True)] for k in allk}
        missed = [k for k, v in caught.items() if not v]
        print("PROBE", json.dumps(caught, ensure_ascii=False))
        if missed:
            raise SystemExit("подсадка не поймана проверками: " + ", ".join(missed))
    elif [n for n, c in chk["clips"].items() if c["verdict"] != "в норме"]:
        raise SystemExit("проверка: мимо — " + json.dumps({n: s for n, s in short.items() if s["verdict"] != "в норме"},
                                                          ensure_ascii=False))


if __name__ == "__main__":        # blender -P запускает как главный; clips.py берёт отсюда проверки, подсадку и ленты поз
    main()
