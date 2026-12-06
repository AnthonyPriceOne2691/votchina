"""Сборка и проверки рубки вдвоём: anm_fell_chop-loop, anm_fell_fall_a, anm_fell_fall_b, anm_fell_limb-loop, anm_fell_buck
(механика ядра 12.1, «Лесорубы работают парой»; позы и числа — fell.py).

Запуск из корня проекта:
  blender -b --python-exit-code 1 -P art/anim/fell_build.py -- --out art/anim/out --previews art/anim/previews
  ... --no-render              без лент кадров
  ... --probe --out <врем.>    подсадка: каждая проверка обязана сказать «мимо» хотя бы раз
Пишет:
  <out>/chr_fell_test.glb   — тело, скелет 24 кости, топор prop_axe на RightHand, 5 клипов 30 к/с;
  <out>/chr_fell_test.json  — события, данные падения дерева для окна, места двоих, проверки, хэш файла;
  <out>/chr_fell_test_build.json — время сборки;
  <previews>/fell_*.png — ленты кадров: двое и дерево цилиндром.
Сборка падает с кодом 1, если любая проверка сказала «мимо» (с --probe — если какую-то подсадку не поймали).

Договор с clips.py: man_clips(ctx) -> got (got["objects"] — сетка топора, её выгружает clips.py); man_check(glb, got) —
проверки по готовому GLB; man_previews(ctx, got, tmp_dir, previews_dir, frames_side) — ленты fell_*.png.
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

import body as B  # noqa: E402
import clips as CL  # noqa: E402
import fell as FE  # noqa: E402
import gait as G  # noqa: E402
import glbread as R  # noqa: E402
import lift as L  # noqa: E402
import logpair_build as LB  # noqa: E402
import skel as S  # noqa: E402
import vgeo as g  # noqa: E402

T0 = time.perf_counter()
FPS = FE.FPS
HAND_MM = 5.0            # левое запястье у своего места на топорище; ось топорища у правой кисти
GRIP_DEG = 2.0           # ось топорища в правой кисти против задуманной
HANDLE_PEN_MM = 1.0      # кисть не входит в рукоять глубже
BLADE_MM = 10.0          # середина лезвия в миг удара — у точки клина (на поверхности ствола)
NOTCH_ZONE = 0.10        # зона клина вокруг точки удара, м
NOTCH_DEPTH_MM = 40.0    # в зоне клина в миг удара лезвие входит концом не глубже (клин глубже — до трети ствола)
AXE_BODY_M = 0.02        # топор не ближе к своему телу (без кистей и предплечий)
PAIR_M = 0.20            # тела и топоры двоих не ближе
TREE_TRUNK_M, TREE_CROWN_M = 1.0, 0.5    # падающее дерево: запас до ствола и до кроны
LIE_SINK_MM = 1.0        # лежачий ствол не утоплен глубже
BAL_MM = 0.0             # центр масс над опорой, когда стоят обе ноги
GROUND_MM = 1.0          # тело (кроме подошв — у них sink) и топор не уходят в землю глубже
B_SHIFT = FE.BLOW // 2   # второй — позже на 17 кадров
NAMES = dict(chop="anm_fell_chop-loop", fall_a="anm_fell_fall_a", fall_b="anm_fell_fall_b", limb="anm_fell_limb-loop",
             buck="anm_fell_buck")


def args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="art/anim/out")
    ap.add_argument("--previews", default="art/anim/previews")
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--probe", action="store_true")
    return ap.parse_args(g.script_args())


# ---------------------------------------------------------------- позы, подсадка, равновесие, повтор
def compute(skin=None):
    """Позы всех клипов; skin — (logpair.Skin, маска без кистей и предплечий): топор отводится от своей кожи."""
    FE.CLEAR = skin
    W = FE.all_clips()
    if skin is not None:
        for k in ("chop", "limb", "fall_a", "fall_b", "buck"):          # отход и раскряжёвка начинают с кадра 0 валки
            W[k].clear_body(*skin)                                      # и обрубки — их отвод уже есть
    C = {}
    for k, w in W.items():
        fr = w.poses()
        C[k] = dict(poses=[p for p, _ in fr], info=[i for _, i in fr])
    return C, W


def digest(C):
    h = hashlib.sha256()
    for k in sorted(C):
        for ps in C[k]["poses"]:
            for b, (q, t) in sorted(ps.locals().items()):
                h.update(np.array(list(q) + list(t), dtype=np.float64).tobytes())
    return h.hexdigest()


def probe(C, W):
    """Порча поз после расчёта: каждая проверка обязана её поймать (топор в ладони, второй не отошёл, ствол утоплен,
    двое рядом — в проверках по флагу got["probe"])."""
    ch = C["chop"]["poses"]
    N = len(ch) - 1
    for f, ps in enumerate(ch[:N]):
        u = f / N
        if 0.2 < u < 0.5:                                            # стопа едет
            ps.hips_pos = ps.hips_pos + Vector((0, 0, 0.02 * math.sin(math.pi * (u - 0.2) / 0.3)))
        if 0.6 < u < 0.7:                                            # стопа в земле
            ps.hips_pos = ps.hips_pos - Vector((0, 0.02, 0))
        if f == N // 3:                                              # переворот кости
            ps.G["LeftLowerArm"] = ps.G["LeftLowerArm"] @ G.Ry(120.0)
        if f in (30, 31):                                            # левая кисть мимо топорища
            ps.G["LeftLowerArm"] = ps.G["LeftLowerArm"] @ G.Rx(6.0)
        if f in (44, 45):                                            # тело в стволе
            ps.hips_pos = ps.hips_pos + FE.D_IN * 0.35
        if 10 <= f <= 14:                                            # на замахе центр масс за пятками
            ps.hips_pos = ps.hips_pos - Vector((0, 0, 0.15))
        if 50 <= f <= 52:                                            # висит на 2 см над землёй
            ps.hips_pos = ps.hips_pos + Vector((0, 0.02, 0))
    for f in (40, 41):                                               # тело в земле по колени
        p_ = C["limb"]["poses"][f]
        p_.hips_pos = p_.hips_pos - Vector((0, 0.6, 0))
    lb = C["limb"]["poses"]
    lb[-1] = W["limb"].frame(len(lb) - 1 - 0.3)[0]                  # шов петли
    fa = C["fall_a"]["poses"]
    u_h = FE.hand_frame(-1)[0].col[0]                                # ось топорища в осях правой кисти
    for f in (80, 81, 82):                                           # топор в своё тело: топорище из кисти — в грудь.
        ps = fa[f]                                                   # До 06.12 — поворот кисти на 140°: топор уходил
        d0 = (ps.G["RightHand"] @ u_h).normalized()                  # мимо тела, порчу не ловила ни одна проверка
        d1 = (ps.pos("UpperChest") - ps.pos("RightHand")).normalized()   # (axe_body ловило только толстое бедро)
        ps.G["RightHand"] = d0.rotation_difference(d1).to_matrix() @ ps.G["RightHand"]


def balance(C):
    out, ok = {}, {}
    for k, c in C.items():
        vals, fr_ = [], []
        for fi, (ps, inf) in enumerate(zip(c["poses"], c["info"])):
            if not inf["both"]:
                continue
            fr_.append(fi)
            O, A = inf["axe"]
            M = A.to_4x4()
            M.translation = O
            com = L.total_com(ps, FE.AxeMass, M) + Vector((0.0, 0.0, inf["com_shift"]))
            vals.append(L.support_margin(inf["sup"], com.x, com.z))
        m = min(vals) if vals else None
        out[k] = dict(both_feet_min_mm=(round(1000 * m, 1) if m is not None else None), frames=len(vals),
                      worst_frame=(fr_[int(np.argmin(vals))] if vals else None),
                      rule="центр масс тела и топора над опорой, когда стоят обе ноги; шаги — как ходьба, не проверяются")
        ok[k] = m is None or m * 1000 >= BAL_MM
    return out, ok


def prepare(probe_on, skin=None):
    C, W = compute(skin)
    d1 = digest(C)
    if probe_on:
        probe(C, W)
    bal, bal_ok = balance(C)
    C2, _ = compute(skin)
    if probe_on:                                                     # подсадка повтора: таз на 0,1 мм в одном кадре
        ps = C2["chop"]["poses"][5]
        ps.hips_pos = ps.hips_pos + Vector((0, 0.0001, 0))
    return C, W, bal, bal_ok, digest(C2) == d1


# ---------------------------------------------------------------- проверки по готовому GLB
def stand_gap(pts, kind, F, top=None):
    """Зазор до стоячего ствола (м, минус — внутри): ствол с естественным наклоном θ0 к F через петлю, выступы коры."""
    C = FE.tree_place(kind)["C"]
    y = pts[:, 1]
    lean = math.tan(FE.THETA0 * FE.D2R)
    ax = C.x + F[0] * (y - FE.H_HINGE) * lean
    az = C.z + F[2] * (y - FE.H_HINGE) * lean
    r = FE.stem_r(kind, y, lobe=True)
    d = np.hypot(pts[:, 0] - ax, pts[:, 2] - az) - r
    hi = FE.TREES[kind]["hk"] * FE.TREES[kind]["H"] if top is None else top
    return np.where((y >= 0.0) & (y <= hi), d, 9.0)


def lie_gap(pts, R_):
    return np.hypot(pts[:, 0] - FE.X_TR, pts[:, 1] - R_) - R_


def trunk_gaps(c, pts, kind_list):
    tr = c["trunk"]
    if tr["type"] == "lie":
        return lie_gap(pts, tr["R"])
    top = FE.H_HINGE if (tr["go"] is not None and c["_f"] > tr["go"]) else None
    return np.min([stand_gap(pts, k, F, top) for k in kind_list for F in tr["Fs"]], axis=0)


def map_b(pts, C, ang=180.0):
    """Точки второго (в его осях) — в оси первого: поворот вокруг оси ствола."""
    ca, sa = math.cos(ang * FE.D2R), math.sin(ang * FE.D2R)
    x, z = pts[:, 0] - C.x, pts[:, 2] - C.z
    return np.stack([C.x + ca * x + sa * z, pts[:, 1], C.z - sa * x + ca * z], 1)


def hour_s():
    """Игровой час на ×1, с: balance/time.json, clock — тиков в часе × тик (250 × 0,1 = 25 с; до 06.12 — число 25 в коде)."""
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    with open(os.path.join(root, "balance", "time.json"), encoding="utf-8") as f:
        clock = json.load(f)["clock"]
    return clock["hour_ticks"]["v"] * clock["tick_seconds"]["v"]


def min_dist(a, b, where=False):
    """Наименьшее расстояние между облаками точек; where — ещё и номер ближайшей точки b (или None, если далеко)."""
    lo = np.maximum(a.min(0), b.min(0))
    hi = np.minimum(a.max(0), b.max(0))
    if np.any(lo - hi > 0.6):
        d = float(np.linalg.norm(np.maximum(lo - hi, 0.0)))
        return (d, None) if where else d
    best, bi = 9.0, None
    for i in range(0, len(a), 400):
        d = ((a[i:i + 400, None, :] - b[None, :, :]) ** 2).sum(-1)
        j = int(np.argmin(d))
        if float(d.flat[j]) < best:
            best, bi = float(d.flat[j]), j % d.shape[1]
    return (math.sqrt(best), bi) if where else math.sqrt(best)


def probe_inside(axe, W, i_chest, i_upper):
    """Подсадка axe_inside: топор в 8 % своей величины целиком в груди, между Chest и UpperChest. До кожи там дальше
    AXE_BODY_M — мера без знака его не видит, ловит только знак (досмотр 06.12)."""
    c = 0.5 * (W[i_chest][:3, 3] + W[i_upper][:3, 3])
    return c + 0.08 * (axe - axe.mean(0))


def check_fell(path, cl, probe_on):
    gl = R.GLB(path)
    names = gl.names()
    anims = gl.animations()
    nodes = [names.index(n) for n in ("chr_body", "chr_hair", "chr_beard")]
    axn = names.index("prop_axe")
    W0 = R.world_mats(gl)
    dom, tri, off = [], [], 0
    for nd in nodes:
        sk = gl.js["skins"][gl.js["nodes"][nd]["skin"]]
        jn = [names[j] for j in sk["joints"]]
        _, _, J0, Wt0 = R.skinned_positions(gl, nd, W0)
        dom += [jn[J0[i, int(np.argmax(Wt0[i]))]] for i in range(len(J0))]
        tri.append(R.mesh_data(gl, nd)["tri"] + off)
        off += len(J0)
    dom = np.array(dom)
    tri = np.concatenate(tri)
    hand_m = np.isin(dom, ["LeftHand", "RightHand"])
    sole_m = np.isin(dom, ["LeftFoot", "RightFoot", "LeftToes", "RightToes"])      # подошвы — их меряет sink
    keep_m = ~np.isin(dom, ["LeftHand", "RightHand", "LeftLowerArm", "RightLowerArm"])
    keep_tri = tri[keep_m[tri].all(1)]
    md_axe = R.mesh_data(gl, axn)
    surf = FE.AxeSurf(md_axe["P"], md_axe["tri"])    # поверхность топора из его сетки в GLB: та же мера, что в сборке
    col = np.asarray(R.mesh_data(gl, axn)["C"])[:, :3]
    is_c = lambda h: np.abs(col - np.array(B.lin(h))[:3]).max(1) < 0.01      # noqa: E731
    wood, edge = is_c(FE.AXE_COL["wood"]), is_c(FE.AXE_COL["edge"])
    iRH, iLH = names.index("RightHand"), names.index("LeftHand")
    iCh, iUC = names.index("Chest"), names.index("UpperChest")
    # ось топорища из сетки (поза покоя) в осях правой кисти — против задуманной
    P0 = R.skinned_positions(gl, axn, W0)[0]
    Mi = np.linalg.inv(W0[iRH])
    q = (Mi[:3, :3] @ P0[wood].T).T + Mi[:3, 3]
    cen = q.mean(0)
    d = np.linalg.svd(q - cen)[2][0]
    Mh, gR, _ = FE.hand_frame(-1)
    u_h = np.array(Mh.col[0])
    d = d if d @ u_h > 0 else -d
    gv = np.array(gR) - cen
    grip_mm = 1000 * float(np.linalg.norm(gv - d * (gv @ d)))
    grip_deg = math.degrees(math.acos(min(1.0, abs(float(d @ u_h)))))
    sp = (q - cen) @ d
    s_lo, s_hi = float(sp.min()), float(sp.max())

    cache = {}

    def frames(anim):
        if anim not in cache:
            an = anims[anim]
            times = sorted(set(float(t) for ch in an.values() for v in ch.values() for t in v[0]))
            fr = []
            for t in times:
                W = R.world_mats(gl, an, t)
                body = np.concatenate([R.skinned_positions(gl, nd, W)[0] for nd in nodes])
                fr.append((W, body, R.skinned_positions(gl, axn, W)[0]))
            cache[anim] = fr
        return cache[anim]

    out = {}
    for n, c in cl.items():
        fr = frames(c["anim"])
        r, ok = {}, {}
        lh = 0.0
        for fi, (W, body, axe) in enumerate(fr):
            h = c["hold"][fi]
            if h is not None:
                want = W[iRH][:3, :3] @ np.array(h) + W[iRH][:3, 3]
                lh = max(lh, float(np.linalg.norm(W[iLH][:3, 3] - want)))
        r.update(right_grip_axis_mm=round(grip_mm, 2), right_grip_angle_deg=round(grip_deg, 3),
                 left_hand_to_grip_max_mm=round(1000 * lh, 2))
        ok["hands"] = grip_mm <= HAND_MM and grip_deg <= GRIP_DEG and lh * 1000 <= HAND_MM
        pen, near_body, pen_at, near_at = 9.0, 9.0, None, None
        inside, inside_at = 0.0, None
        dom_h = dom[hand_m]
        for fi, (W, body, axe) in enumerate(fr):
            if probe_on and n == NAMES["chop"] and fi == 0:
                axe = probe_inside(axe, W, iCh, iUC)
            Mi = np.linalg.inv(W[iRH])
            qh = (Mi[:3, :3] @ body[hand_m].T).T + Mi[:3, 3] - cen
            s = np.clip(qh @ d, s_lo, s_hi)
            rad = np.linalg.norm(qh - np.outer(s, d), axis=1)
            rr = np.where(s - s_lo < 0.05, FE.AXE["r_knob"], FE.AXE["r"])
            i = int(np.argmin(rad - rr))
            if float(rad[i] - rr[i]) < pen:
                pen, pen_at = float(rad[i] - rr[i]), [fi, str(dom_h[i]), round(float(s[i] - s_lo), 3)]
            # поверхность до поверхности (до 06.12 — вершина до вершины) и со знаком, как в сборке (fell.axe_gap): мера без
            # знака топор целиком в теле или торец под подолом дальше 20 мм от кожи не видела (досмотр 06.12)
            nb, _, _, j, (sg, nrm) = surf.gap(axe, body, keep_tri, signed=True)
            if nb < near_body:
                near_body, near_at = nb, [fi, None if j is None else str(dom[j])]
            if nrm is not None and -sg > inside:
                inside, inside_at = -sg, fi
            if probe_on and n == NAMES["chop"] and fi == 0:
                r["probe_inside_unsigned_gap_mm"] = round(1000 * nb, 1)      # без знака — дальше AXE_BODY_M
        r.update(hand_to_handle_min_mm=round(1000 * pen, 2), hand_to_handle_where=pen_at,
                 axe_to_own_body_min_m=round(near_body, 4), axe_to_own_body_where=near_at,
                 axe_inside_body_max_mm=round(1000 * inside, 2), axe_inside_body_frame=inside_at)
        ok["hand_handle"] = pen * 1000 >= -HANDLE_PEN_MM
        ok["axe_body"] = near_body >= AXE_BODY_M
        ok["axe_inside"] = inside_at is None
        bl, depth = [], 0.0
        for f, N in c["targets"]:
            E = np.unique(np.round(fr[f][2][edge], 6), axis=0).mean(0)
            bl.append(float(np.linalg.norm(E - np.array(N))))
        if bl:
            r["blade_to_target_mm"] = [round(1000 * x, 2) for x in bl]
            ok["blade"] = max(bl) * 1000 <= BLADE_MM
        kinds = FE.KINDS
        bmin, amin, zmin = 9.0, 9.0, 0.0
        where = dict(body=None, axe=None, bite=None)
        # зона клина — там, где лезвие в дереве; клип на месте: дерево с лезвием уезжает назад со скоростью клипа
        vz = c["P"].get("v", 0.0) / FPS
        zone_f = {f + j: np.array(N) - np.array((0.0, 0.0, vz * j)) for f, N in c["targets"] for j in range(4)}
        for fi, (W, body, axe) in enumerate(fr):
            c["_f"] = fi
            gb = float(trunk_gaps(c, body, kinds).min())
            if gb < bmin:
                bmin, where["body"] = gb, fi
            ga = trunk_gaps(c, axe, kinds)
            if fi in zone_f:
                zn = np.linalg.norm(axe - zone_f[fi], axis=1) <= NOTCH_ZONE
                if zn.any() and float(ga[zn].min()) < zmin:
                    zmin, where["bite"] = float(ga[zn].min()), fi
                ga = ga[~zn]
            if len(ga) and float(ga.min()) < amin:
                amin, where["axe"] = float(ga.min()), fi
        r.update(trunk_body_min_mm=round(1000 * bmin, 1), trunk_axe_min_mm=round(1000 * amin, 1),
                 notch_bite_max_mm=round(-1000 * zmin, 1), trunk=c["trunk"]["type"], trunk_where_frame=where)
        ok["trunk"] = bmin >= 0.0 and amin >= 0.0 and -zmin * 1000 <= NOTCH_DEPTH_MM
        # земля (§16 «ничто не проходит сквозь другое»): тело кроме подошв и топор не ниже земли
        gmin, gat = 9.0, None
        for fi, (W, body, axe) in enumerate(fr):
            v = min(float(body[~sole_m].min(0)[1]), float(axe[:, 1].min()))
            if v < gmin:
                gmin, gat = v, fi
        r.update(ground_min_mm=round(1000 * gmin, 2), ground_frame=gat)
        ok["ground"] = -gmin * 1000 <= GROUND_MM
        r["checks"] = ok
        out[n] = r
    # двое: валка и падение — тела и топоры не ближе PAIR_M (второй — позже на 17 кадров, поворот 180° вокруг ствола)
    chop, fa, fb = (frames(NAMES[k]) for k in ("chop", "fall_a", "fall_b"))
    sub = np.arange(0, len(fr[0][1]), 3)
    pair = {}
    for kind in ("pine", "birch"):
        Cg = FE.tree_place(kind)["C"]
        ang = 60.0 if probe_on else 180.0
        best = 9.0
        Nc = len(chop) - 1
        for f in range(Nc):
            a = np.concatenate([chop[f][1][sub], chop[f][2]])
            fb_ = chop[(f - B_SHIFT) % Nc]
            best = min(best, min_dist(a, map_b(np.concatenate([fb_[1][sub], fb_[2]]), Cg, ang)))
        bestf = 9.0
        for f in range(len(fa)):
            fbi = f - B_SHIFT
            src = fb[min(fbi, len(fb) - 1)] if fbi >= 0 else chop[fbi + Nc]
            a = np.concatenate([fa[f][1][sub], fa[f][2]])
            bestf = min(bestf, min_dist(a, map_b(np.concatenate([src[1][sub], src[2]]), Cg, ang)))
        pair[kind] = dict(chop_min_m=round(best, 3), fall_min_m=round(bestf, 3))
    pair_ok = all(v["chop_min_m"] >= PAIR_M and v["fall_min_m"] >= PAIR_M for v in pair.values())
    for k in ("chop", "fall_a"):
        out[NAMES[k]]["pair_min_m"] = pair
        out[NAMES[k]]["checks"]["pair"] = pair_ok
    # падающее дерево против тел обоих
    tf = tree_fall(cl[NAMES["fall_a"]], fa, fb, probe_on)
    lie = lying(probe_on)
    for k in ("fall_a", "fall_b"):
        out[NAMES[k]]["tree_fall"] = tf
        out[NAMES[k]]["checks"]["tree_fall"] = all(v["ok"] for v in tf.values())
        out[NAMES[k]]["lying"] = lie
        out[NAMES[k]]["checks"]["lying"] = all(v["ok"] for v in lie.values())
    return out


def tree_fall(ca, fa, fb, probe_on):
    """Объём ствола (выше петли) и кроны по кадрам падения против тел обоих: запас TREE_TRUNK_M и TREE_CROWN_M."""
    res = {}
    goA = int(round(ca["go"] * FPS))
    for kind in FE.KINDS:
        pl = FE.tree_place(kind)
        C, F = pl["C"], pl["F"]
        _, th, _ = FE.fall_curve(kind)
        hinge = np.array(C + F * 0.3 * pl["R"] + Vector((0, FE.H_HINGE, 0)))
        kax = Vector((0, 1, 0)).cross(F).normalized()
        hk = FE.TREES[kind]["hk"] * FE.TREES[kind]["H"]
        tmin, cmin, worst = 9.0, 9.0, None
        for f in range(goA, len(fa)):
            i = min(f - goA, len(th) - 1)
            Rm = np.array(Matrix.Rotation(-th[i] * FE.D2R, 3, kax))
            fbi = f - B_SHIFT
            pb = fb[0][1] if probe_on else fb[min(max(fbi, 0), len(fb) - 1)][1]
            for who, pts in (("a", fa[f][1]), ("b", map_b(pb, C))):
                P = (Rm @ (pts - hinge).T).T + hinge
                zt, rt = P[:, 1], np.hypot(P[:, 0] - C.x, P[:, 2] - C.z)
                m = (zt >= FE.H_HINGE) & (zt <= hk)
                if m.any():
                    v = float((rt[m] - FE.stem_r(kind, zt[m], lobe=True)).min())
                    if v < tmin:
                        tmin, worst = v, (who, f)
                cr = FE.crown_r(kind, zt)
                m2 = cr > 0
                if m2.any():
                    cmin = min(cmin, float((rt[m2] - cr[m2]).min()))
        res[kind] = dict(trunk_min_m=round(tmin, 3), crown_min_m=round(cmin, 3), trunk_worst=worst,
                         ok=tmin >= TREE_TRUNK_M and cmin >= TREE_CROWN_M)
    return res


def lying(probe_on):
    """Лёг ствол: низ на земле по нижней огибающей, два касания по обе стороны от центра масс, комель за пнём."""
    res = {}
    for kind in FE.KINDS:
        lp = FE.lying_pose(kind)
        gap = lp["gap"] - (0.03 if probe_on else 0.0)
        s1, s2 = lp["contacts"]
        touch = [float(np.interp(s, lp["s"], gap)) for s in (s1, s2)]
        stump = float(FE.stem_r(kind, 0.0, lobe=True))
        res[kind] = dict(sink_max_mm=round(-1000 * min(0.0, float(gap.min())), 2),
                         contacts_s_m=[round(s1, 2), round(s2, 2)], com_s_m=round(lp["com"], 2),
                         touch_gap_mm=[round(1000 * x, 2) for x in touch], tilt_deg=round(lp["tilt_deg"], 3),
                         butt_past_stump_m=FE.STUMP_GAP, stump_r_m=round(stump, 3),
                         ok=(-min(0.0, float(gap.min())) * 1000 <= LIE_SINK_MM and s1 < lp["com"] < s2
                             and max(abs(x) for x in touch) * 1000 <= LIE_SINK_MM))
    return res


# ---------------------------------------------------------------- данные для окна
NEXT = {NAMES["chop"]: NAMES["fall_a"] + " / " + NAMES["fall_b"], NAMES["fall_a"]: "anm_walk_field-loop",
        NAMES["fall_b"]: "anm_walk_field-loop", NAMES["limb"]: NAMES["buck"], NAMES["buck"]: "anm_walk_field-loop"}
PLAYBACK = dict(
    chop="играть по кругу; второй — тот же клип на 17 кадров позже, Root второго — поворот Root первого на 180° вокруг "
         "оси ствола; дважды по кругу (по 4 удара), выходить на кадре 0",
    fall_a="первому, сразу за валкой; дерево начинает падать по fall_start (это миг, когда отошёл второй)",
    fall_b="второму, сразу за его валкой (на 17 кадров позже первого)",
    limb="ствол слева, ось ствола от Root: x = 0,46 м; скорость клипа = v / (0,9375 · рост/1,70); выходить на кадре 0",
    buck="с кадра 0 обрубки; рез — в cut_from_root; на logs_ready ствол сменяется двумя брёвнами")


def clip_json(k, w, bal):
    N = w.N
    return dict(name=NAMES[k], frames=N, fps=FPS, duration_s=round(N / FPS, 4), speed_mps=round(w.v, 4), loop=w.loop,
                load=None, skirt_key_weight=0.0, hand_prop=dict(mesh="prop_axe", bone="RightHand"),
                prop_track="Prop стоит у Root (ноши нет)", events=w.events, next_clip=NEXT[NAMES[k]],
                playback_rule=PLAYBACK[k], balance_margin_mm=bal,
                partner=(dict(offset_frames=B_SHIFT, root="поворот на 180° вокруг оси ствола") if k == "chop" else None))


def section_json(W, probe_on=False):
    fa, fb, limb, buck = W["fall_a"], W["fall_b"], W["limb"], W["buck"]
    trees, place, timeline = {}, {}, {}
    for kind in FE.KINDS:
        pl = FE.tree_place(kind)
        T, th, Lr = FE.fall_curve(kind)
        lp = FE.lying_pose(kind)
        stump = float(FE.stem_r(kind, 0.0, lobe=True))
        Ry = G.Ry(pl["psi"])

        def tf(v, C=pl["C"], Ry=Ry):
            p = Ry @ (Vector(v) - C)
            return [round(p.x, 3), round(p.z, 3)]

        z_butt = stump + FE.STUMP_GAP
        trees[kind] = dict(H_m=FE.TREES[kind]["H"], hinge_to_top_m=round(Lr, 3), r_cut_max_m=round(FE.r_cut(kind), 4),
                           r_place_m=round(pl["R"], 4), fall_s=round(T, 3), theta0_deg=FE.THETA0,
                           theta_deg_per_frame=[round(x, 3) for x in th],
                           lying=dict(butt_from_axis_m=round(z_butt, 3), contacts_s_m=[round(x, 2) for x in lp["contacts"]],
                                      tilt_deg=round(lp["tilt_deg"], 3), butt_r_m=round(float(lp["r"][0]), 4)))
        aR = pl["a_root"]
        place[kind] = dict(a_root_xz=[round(aR.x, 3), round(aR.z, 3)], a_yaw_deg=round(pl["psi"], 2),
                           b_root_xz=[round(-aR.x, 3), round(-aR.z, 3)], b_yaw_deg=round(pl["psi"] + 180.0, 2),
                           axis_from_a_root_xz=[round(pl["C"].x, 4), round(pl["C"].z, 4)])
        # где кончили отход (оси дерева) и путь до работы
        a_end = tf(fa.P_end)
        b_end = [-x for x in tf(fb.P_end)]
        sa0, sb0 = 12.0 - buck.ZC - 4 * FE.ADV, 6.0 - buck.ZC - 4 * FE.ADV        # Root в начале обрубки (две петли — 6 м)
        a_go = [-FE.X_TR, round(z_butt + sa0, 3)]
        b_go = [-FE.X_TR, round(z_butt + sb0, 3)]
        da, db = math.dist(a_end, a_go), math.dist(b_end, b_go)
        t_chop = 2 * W["chop"].N / FPS
        t_fall = t_chop + B_SHIFT / FPS + FE.FALL_GO + T
        loops = 2
        t_limb = loops * limb.N / FPS
        pad = 3.0 if probe_on else 0.0                                          # подсадка: отход на 3 с длиннее
        ea = t_fall + 0.2 + da / 1.26 + t_limb + buck.N / FPS + pad
        eb = t_fall + 0.2 + db / 1.26 + t_limb + buck.N / FPS + pad
        timeline[kind] = dict(chop_s=round(t_chop, 2), tree_down_s=round(t_fall, 2), walk_a_m=round(da, 2),
                              walk_b_m=round(db, 2), limb_s=round(t_limb, 2), buck_s=round(buck.N / FPS, 2),
                              end_a_s=round(ea, 2), end_b_s=round(eb, 2), hour_s=round(hour_s(), 3))
        place[kind].update(a_fall_end_xz=a_end, b_fall_end_xz=b_end, a_limb_start_xz=a_go, b_limb_start_xz=b_go,
                           limb_yaw_deg=0.0,
                           logs=dict(L1=dict(s_m=[0.0, 6.0], z_m=[round(z_butt, 3), round(z_butt + 6.0, 3)]),
                                     L2=dict(s_m=[6.0, 12.0], z_m=[round(z_butt + 6.0, 3), round(z_butt + 12.0, 3)])),
                           wait_L2_front_root_xz=[-0.31, round(z_butt + 7.2, 3)],
                           wait_L2_rear_root_xz=[-0.31, round(z_butt + 10.8, 3)], wait_yaw_deg=180.0)
    return dict(
        frame=("оси дерева: начало — ось ствола у земли, +Z — куда падает, +X — левее, Y вверх; первый (a) рубит клин "
               "со стороны падения, второй (b) — подруб с другой стороны"),
        trees=trees, place=place, timeline=timeline,
        fall_rule=("стоит с наклоном θ0 к F с самого начала (естественный наклон, валят по наклону); на fall_start ствол "
                   "поворачивается вокруг горизонтальной оси Y × F через петлю (на 0,66 м, 0,3 R от оси к F) по "
                   "theta_deg_per_frame до 90°; на tree_down — модель «лежит с сучьями»: комель на butt_from_axis_m по F "
                   "за пнём, низ ствола на земле (наклон tilt_deg); пень ниже 0,66 м остаётся"),
        roles=("b после падения обходит пень сзади и обрубает 0–6 м, режет на 6 м; a обрубает 6–12 м и режет на 12 м; оба "
               "на стороне −X (ствол слева); потом бревно 6–12 м: a — к задней точке, b — к передней, лицом к комлю"),
        logs=dict(radius_m=FE.LP.R_LOG, length_m=6.0, note="бревно окна; лежит на земле по оси ствола, s — от комля"),
        axe=dict(handle_m=FE.AXE["L"], head_kg=FE.AXE["m_head"], handle_kg=FE.AXE["m_handle"],
                 right_grip_from_end_m=FE.AXE["s_r"], left_grip_from_end_m=FE.AXE["s_l"],
                 note="прикидка аниматора: тип и вес топоров разведка не нашла; бородовидная голова, лезвие 15,5 см"),
        lying_trunk=dict(x_from_root_m=FE.X_TR, limb_r_m=FE.R_LIMB, buck_r_m=FE.R_BUCK),
        clips_order="chop-loop ×2 → fall_a / fall_b → ходьба → limb-loop ×2 → buck → ходьба к бревну → logpair")


# ---------------------------------------------------------------- договор с clips.py
def man_clips(ctx):
    t0 = time.perf_counter()
    probe_on = bool(ctx.get("probe"))
    parts = ctx["parts"]
    mbs = [parts[k] for k in ("chr_body", "chr_hair", "chr_beard") if k in parts]
    sk = LB.LP.Skin(mbs)
    sk.tri = FE.mesh_tris(mbs)                       # грани кожи: топор меряется до поверхности (FE.axe_gap)
    keep = sk.mask_not(("LeftHand", "RightHand", "LeftLowerArm", "RightLowerArm"))
    C, W, bal, bal_ok, rep = prepare(probe_on, (sk, keep))
    gaps = {}                      # зазор топор — кожа по позам: тот же способ, что проверка по GLB (FE.AxeSurf)
    for k, c in C.items():
        g_ = [FE.axe_gap(ps, *inf["axe"], sk, keep)[0] for ps, inf in zip(c["poses"], c["info"])]
        push = max([v.length for v in W[k].push.values()] + [0.0])
        gaps[k] = dict(min_mm=round(1000 * min(g_), 1), frame=int(np.argmin(g_)), push_max_mm=round(1000 * push, 1))
    print("SKIN_GAP", json.dumps(gaps, ensure_ascii=False))
    axe_ob = B.make_object(FE.axe_mesh(probe=probe_on), ctx["arm_ob"], ctx["mat"])
    axe_ob.hide_render = True
    out = {}
    for k, c in C.items():
        name, w = NAMES[k], W[k]
        act = ctx["bake"](ctx["arm_ob"], name, c["poses"], ctx.get("key_db"), 0.0)
        if isinstance(w, FE.Chop) or isinstance(w, FE.Fall):
            Fa = FE.tree_place("pine")["F"]
            Fs = [list(w.F)] if isinstance(w, FE.Fall) else [list(Fa), list(-Fa)]       # валку играют оба
            trunk = dict(type="stand", Fs=Fs, go=(int(round(w.go * FPS)) if isinstance(w, FE.Fall) else None))
        else:
            trunk = dict(type="lie", R=(FE.R_LIMB if isinstance(w, FE.Limb) else FE.R_BUCK))
        chk = dict(P=dict(fps=FPS, v=w.v, frames=w.N), anim=name, loop=w.loop, trunk=trunk,
                   hold=[None if i["hold"] is None else [float(x) for x in i["hold"]] for i in c["info"]],
                   targets=[(f, [float(x) for x in N]) for f, N, _ in w.targets], balance=bal[k], balance_ok=bal_ok[k],
                   repeat_ok=rep, go=getattr(w, "go", None))
        out[name] = dict(act=act, check=chk, json=clip_json(k, w, bal[k]))
    return dict(clips=out, json=section_json(W, probe_on), objects=[axe_ob], axe=axe_ob, probe=probe_on,
                seconds=round(time.perf_counter() - t0, 2))


def man_check(glb_path, got):
    cl = {n: gc["check"] for n, gc in got["clips"].items()}
    ccl = {n: dict(P=c["P"], anim=c["anim"], loop=c["loop"], load=None, balance=c["balance"], balance_ok=c["balance_ok"])
           for n, c in cl.items()}
    base = CL.check_glb(glb_path, ccl, {})
    own = check_fell(glb_path, cl, got.get("probe", False))
    tl = got["json"]["timeline"]                     # час у дерева: оба кончили работу к hour_s
    late = {k: round(max(v["end_a_s"], v["end_b_s"]) - v["hour_s"], 2) for k, v in tl.items()}
    own[NAMES["chop"]]["timeline_over_s"] = late
    own[NAMES["chop"]]["checks"]["timeline"] = all(x <= 0.0 for x in late.values())
    out = {}
    for n, c in cl.items():
        r = base["clips"][n]
        r.update({k: v for k, v in own[n].items() if k != "checks"})
        r["checks"].update(own[n]["checks"])
        r["checks"]["repeat"] = c["repeat_ok"]
        r["verdict"] = "в норме" if all(r["checks"].values()) else "мимо"
        out[n] = r
    return out


def _cyl(name, R_, L_, mat, n=16):
    vs = [(R_ * math.cos(2 * math.pi * j / n), R_ * math.sin(2 * math.pi * j / n), z) for z in (0.0, L_) for j in range(n)]
    fs = [(j, (j + 1) % n, n + (j + 1) % n, n + j) for j in range(n)] + [tuple(range(n - 1, -1, -1)), tuple(range(n, 2 * n))]
    me = bpy.data.meshes.new(name)
    me.from_pydata(vs, [], fs)
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def to_b(v):
    return Vector((v[0], -v[2], v[1]))


def man_previews(ctx, got, tmp_dir, previews_dir, frames_side=8):
    """Ленты fell_*.png: валка (двое и ствол), падение (двое и ствол цилиндром), обрубка и раскряжёвка (ствол лежит)."""
    sc = bpy.context.scene
    arm_ob = ctx["arm_ob"]
    others = list(ctx.get("prop_obs", {}).values()) + list(ctx.get("hand_obs", {}).values())
    was = [(o, o.hide_render) for o in others]
    axe = got["axe"]
    ad = arm_ob.animation_data
    was_act = (ad.action, getattr(ad, "action_slot", None)) if ad is not None else (None, None)
    marks = bpy.data.objects.get("marks") or CL.ground_marks()
    arm2, _ = S.build_armature("chr_rig_b")
    objs2 = [B.make_object(mb, arm2, ctx["mat"]) for mb in ctx["parts"].values()]
    objs2.append(B.make_object(FE.axe_mesh(), arm2, ctx["mat"]))
    tmat = bpy.data.materials.new("mat_trunk_preview")
    try:
        tmat.use_nodes = True
        c = B.lin(B.PROP_COL["bark"])
        tmat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (c[0], c[1], c[2], 1)
    except Exception:
        pass
    pl = FE.tree_place("pine")
    Cb = to_b(pl["C"])
    stand = _cyl("trunk_stand", FE.r_mid("pine"), 27.0, tmat)
    lie = _cyl("trunk_lie", FE.R_LIMB, 14.0, tmat)
    res = {}
    acts = {n: gc["act"] for n, gc in got["clips"].items()}

    def slot(act):
        try:
            return next(sl for sl in act.slots if sl.target_id_type == "OBJECT")
        except Exception:
            return None

    def set_b(strips):
        a2 = arm2.animation_data or arm2.animation_data_create()
        a2.action = None
        for tr in list(a2.nla_tracks):
            a2.nla_tracks.remove(tr)
        tr = a2.nla_tracks.new()
        for name, start, rep in strips:
            st = tr.strips.new(name, int(start), acts[name])
            sl = slot(acts[name])
            if sl is not None:
                try:
                    st.action_slot = sl
                except Exception:
                    pass
            st.repeat = rep

    try:
        for o in others:
            o.hide_render = True
        axe.hide_render = False
        marks.hide_render = False
        Ry = G.Ry(180.0)
        arm2.matrix_world = Matrix.Translation(Cb) @ Matrix.Rotation(math.pi, 4, "Z") @ Matrix.Translation(-Cb)
        shots = (("chop", "side", 6, None), ("chop", "game", 6, None), ("fall_a", "game", 6, None),
                 ("limb", "side", frames_side, None), ("buck", "game", 6, None))
        for k, view, nfr, _ in shots:
            name = NAMES[k]
            LB._assign(arm_ob, acts[name], "OBJECT")
            pair = k in ("chop", "fall_a")
            for o in objs2 + [arm2]:
                o.hide_render = not pair
            if k == "chop":
                set_b([(name, -(len(got["clips"][name]["check"]["hold"]) - 1 - B_SHIFT), 2.0)])
            elif k == "fall_a":
                set_b([(NAMES["fall_b"], B_SHIFT, 1.0)])
            stand.hide_render = k not in ("chop", "fall_a")
            lie.hide_render = k not in ("limb", "buck")
            if not lie.hide_render:
                Rl = FE.R_LIMB if k == "limb" else FE.R_BUCK
                lie.scale = (Rl / FE.R_LIMB, Rl / FE.R_LIMB, 1.0)
                lie.matrix_world = (Matrix.Translation(Vector((FE.X_TR, 6.0, Rl))) @ Matrix.Rotation(math.pi / 2, 4, "X")
                                    @ Matrix.Diagonal((Rl / FE.R_LIMB, Rl / FE.R_LIMB, 1.0, 1.0)))
            c = got["clips"][name]["check"]
            N = c["P"]["frames"]
            short = name.replace("anm_", "").replace("-loop", "")
            paths = []
            go = int(round(c["go"] * FPS)) if c.get("go") else None
            th = FE.fall_curve("pine")[1]
            hinge = to_b(pl["C"] + pl["F"] * 0.3 * pl["R"] + Vector((0, FE.H_HINGE, 0)))
            kax = to_b(Vector((0, 1, 0)).cross(pl["F"]).normalized())
            for i in range(nfr):
                f = round(i * N / nfr) if c["loop"] else round(i * N / (nfr - 1))
                sc.frame_set(f)
                marks.location.y = (c["P"]["v"] * f / FPS) % 0.25
                ang = FE.THETA0 if go is None or f < go else th[min(f - go, len(th) - 1)]
                stand.matrix_world = (Matrix.Translation(hinge) @ Matrix.Rotation(ang * FE.D2R, 4, kax)
                                      @ Matrix.Translation(Cb - hinge))
                p = os.path.join(tmp_dir, "fell_%s_%s_%02d.png" % (k, view, i))
                if view == "side":
                    tgt = (Cb.x * 0.5, Cb.y * 0.5, 0.85) if k == "chop" else (0.2, -0.3, 0.75)
                    g.render_png(p, target=tgt, half_width=1.9 if k == "chop" else 1.6, az=-90.0, el=5.0, fov=30.0,
                                 res=(640, 420), engine="eevee", samples=16, sun_dir=(-0.35, -0.6, 0.72))
                else:
                    big = k == "fall_a"
                    tgt = to_b(pl["C"] + pl["F"] * 3.0) + Vector((0, 0, 0.8)) if big else (Cb.x * 0.5, Cb.y * 0.5, 0.7)
                    g.render_png(p, target=tuple(tgt), half_width=6.0 if big else 2.0, az=-35.0, el=55.0, fov=30.0,
                                 res=(560, 420), engine="eevee", samples=16)
                paths.append(p)
            out = os.path.join(previews_dir, "fell_%s_%s.png" % (short.replace("fell_", ""), view))
            g.compose_png(paths, 3 if nfr <= 6 else 4, out)
            res["fell_%s_%s" % (k, view)] = out
    finally:
        for o in objs2 + [stand, lie]:
            me = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            bpy.data.meshes.remove(me)
        bpy.data.materials.remove(tmat)
        arm_data = arm2.data
        bpy.data.objects.remove(arm2, do_unlink=True)
        bpy.data.armatures.remove(arm_data)
        for o, h in was:
            o.hide_render = h
        axe.hide_render = True
        if ad is not None:
            ad.action = was_act[0]
            if was_act[1] is not None:
                try:
                    ad.action_slot = was_act[1]
                except Exception:
                    pass
    return res


# ---------------------------------------------------------------- отдельная сборка chr_fell_test.glb
def main():
    A = args()
    os.makedirs(A.out, exist_ok=True)
    g.fresh_scene()
    sc = bpy.context.scene
    sc.render.fps, sc.render.fps_base = 30, 1.0
    arm_ob, _ = S.build_armature("chr_rig")
    parts = B.build(thigh=1.75 if A.probe else 1.0)
    mat = g.make_material("mat_chr_vcol", rough=0.85)
    part_obs = {n: B.make_object(mb, arm_ob, mat) for n, mb in parts.items()}
    ctx = dict(arm_ob=arm_ob, key_db=None, parts=parts, part_obs=part_obs, props={}, prop_obs={}, hand_obs={}, mat=mat,
               probe=A.probe, bake=CL.bake, fps=FPS)
    got = man_clips(ctx)
    t2 = time.perf_counter()
    glb = os.path.join(A.out, "chr_fell_test.glb")
    data = LB.export(arm_ob, list(part_obs.values()) + got["objects"], glb)
    sha = hashlib.sha256(data).hexdigest()
    t3 = time.perf_counter()
    res = man_check(glb, got)
    t4 = time.perf_counter()
    doc = dict(got["json"], clips={n: gc["json"] for n, gc in got["clips"].items()}, checks=res,
               glb=dict(bytes=len(data), sha256=sha))
    secs = dict(clips=got["seconds"], export=round(t3 - t2, 2), check=round(t4 - t3, 2))
    if not A.no_render:
        os.makedirs(A.previews, exist_ok=True)
        tmp = os.path.join(A.out, "frames")
        os.makedirs(tmp, exist_ok=True)
        t5 = time.perf_counter()
        doc["previews"] = man_previews(ctx, got, tmp, A.previews, 8)
        secs["render"] = round(time.perf_counter() - t5, 2)
    secs["total"] = round(time.perf_counter() - T0, 2)
    with open(os.path.join(A.out, "chr_fell_test.json"), "w") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
    with open(os.path.join(A.out, "chr_fell_test_build.json"), "w") as fh:
        json.dump(dict(seconds=secs, glb_sha256=sha), fh, indent=1, ensure_ascii=False)
    short = {n: dict(v=r["verdict"], bad=[k for k, ok in r["checks"].items() if not ok], slide=r["slide_max_mm"],
                     sink=r["sink_max_mm"], flip=r["bone_speed_max_deg_s"], blade=r.get("blade_to_target_mm"),
                     lh=r["left_hand_to_grip_max_mm"], hh=r["hand_to_handle_min_mm"], hhw=r["hand_to_handle_where"],
                     ab=r["axe_to_own_body_min_m"], abw=r["axe_to_own_body_where"],
                     tb=r["trunk_body_min_mm"], ta=r["trunk_axe_min_mm"], bite=r["notch_bite_max_mm"],
                     tw=r["trunk_where_frame"], hem=r["skirt_poke_frames"], sup=r["support_gap_max_mm"],
                     bal=got["clips"][n]["check"]["balance"]["both_feet_min_mm"]) for n, r in res.items()}
    extra = {k: res[NAMES["fall_a"]].get(k) for k in ("tree_fall", "lying")}
    extra["pair"] = res[NAMES["chop"]].get("pair_min_m")
    print("FELL", json.dumps(dict(clips=short, seconds=secs, sha=sha[:16], **extra), ensure_ascii=False))
    print("TIMELINE", json.dumps(got["json"]["timeline"], ensure_ascii=False))
    if A.probe:
        allk = sorted({k for r in res.values() for k in r["checks"]})
        caught = {k: [n for n, r in res.items() if not r["checks"].get(k, True)] for k in allk}
        missed = [k for k, v in caught.items() if not v]
        if missed:
            raise SystemExit("подсадка не поймана проверками: " + ", ".join(missed))
        print("PROBE поймана всеми проверками:", json.dumps(caught, ensure_ascii=False))
    elif any(r["verdict"] != "в норме" for r in res.values()):
        raise SystemExit("проверка: мимо — " + json.dumps({n: v for n, v in short.items() if v["v"] != "в норме"},
                                                            ensure_ascii=False))


if __name__ == "__main__":
    main()
