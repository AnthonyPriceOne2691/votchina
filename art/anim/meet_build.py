"""Встречные на тропе: клипы, проверки по готовому GLB, ленты кадров (заявка «встречные», механика 13.5).

Два пути, одни функции:
  1. Общая сборка: clips.py зовёт man_clips(ctx), man_check(glb, got), man_previews(ctx, got, tmp, previews, frames_side) —
     клипы ложатся в общий art/anim/out/chr_man.glb (договор ведущего 30.11).
  2. Отдельная проба — эти же три функции на своей сцене:
       blender -b --python-exit-code 1 -P art/anim/meet_build.py -- --out art/anim/out --previews art/anim/previews
     Ключи: --no-render; --no-repeat (без второй сборки — проверки повтора побайтно); --probe — подсадка: каждая проверка
     обязана сказать «мимо» хотя бы раз (писать во временную папку: --out <папка>).
     Пишет <out>/chr_meet_test.glb (фигурка, мешок, мои клипы и ходьба поля и с мешком для сверки шва) и chr_meet_test.json.
     Мешок на спину проба сажает сама, как clips.py (lift.carry_relation): клипы с мешком и их подсадка есть и в ней.
     До 06.12 посадку брала из out/chr_man.json — без общей сборки клипов с мешком не было, и подсадка писала «не
     поймана: legs_clear, lost_time, passer_wall» (досмотр). Порчи этих трёх проверок теперь есть и в клипах налегке.
Клипы: anm_meet_yield_r / _l — уступка на узкой тропе (не петля, на месте, носитель — кривая в JSON), anm_meet_yield_spot_r /
_l — «на месте» боком, спиной к стене, anm_meet_yield_sack_r / _l — с мешком (в обочину и «на месте»),
anm_walk_field_pass_l-loop / _r-loop — проход плечом (петля, ноги — ровно ходьба).
"""
import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "blender"))

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402

import body as B  # noqa: E402
import gait as G  # noqa: E402
import glbread as R  # noqa: E402
import guard as GD  # noqa: E402
import lift as L  # noqa: E402
import meet as M  # noqa: E402
import skel as S  # noqa: E402
import vgeo as g  # noqa: E402

T0 = time.perf_counter()
FPS = 30
CONTACT_EPS = 0.0015      # подошва ближе 1,5 мм к земле — касается (как в clips.py)
SLIDE_MAX_MM = 3.0        # сдвиг точки подошвы за одно касание
SINK_MAX_MM = 1.5         # подошва в земле не глубже
FLIP_DEG_S = 1000.0       # ни одна кость не вертится быстрее
SEAM_MM, SEAM_DEG = 3.0, 1.5    # начало и конец уступки против ходьбы той же фазы (ходьба в 0,55 с — между ключами)
LATERAL_M = (0.40, 0.50)  # таз уходит вбок (заявка: «около 0,4–0,5 м»)
LOST_TOL = 0.1            # уступка стоит против ровной ходьбы столько, сколько ядро держит уступающего — числом не из клипа.
# До 06.12 проверка сверяла с spec["lost"] самого клипа и порчу lost в meet.py не видела (досмотр).
YIELD_FIELD = ("map", "meet", "yield_ticks")     # налегке и «на месте»: тики ядра × clock.tick_seconds (механика 13.5).
TICK_FIELD = ("time", "clock", "tick_seconds")   # Поля нет или оно не число — lost_field и lost_time «мимо», а не
                                                 # откат на 1,5 с молча (так было до 06.12, досмотр)
LOST_SACK_S = 2.2         # с мешком перед ношей — 22 тика. ДОЛГ: число ляжет полем map.meet.yield_loaded_ticks (геймдизайнер
                          # 06.12; схему вливает ядро, заявка docs/студия/заявки/2026-12-06-ядро-уступка-с-ношей.md). Как
                          # вольют — брать оттуда тем же lost_expect, константу убрать
LEGS_MM, LEGS_DEG = 0.1, 0.05   # проход плечом: ноги и таз — ровно ходьба
LOOP_SEAM = 1e-5          # петля: последний ключ равен первому (как в clips.py)
HAND_MM = 5.0
PROP_PEN_MAX_MM = 15.0
OFF_PATH_X = 0.15         # стопа сошла с тропы: вся подошва дальше этого от оси тропы, в сторону обочины
LEGS_GAP_MM = 10.0        # голени и стопы левой и правой не ближе этого (вершина к вершине)
PASSER_X = (0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40)   # встречный: от оси тропы в сторону от уступающего, м
PASSER_GAP_MM = 25.0      # совет игре: встречному держаться там, где зазор тел не меньше этого
# проверка passer (с 30.11, §16): встречный налегке идёт в passer_x клипа от оси (договор с ядром и окном, в JSON клипа
# passer.x_m); тело и ноша уступающего не ближе PASSER_GAP_MM к его телу. Мешок за спиной задевал голову и плечо
# встречного (разбор кадров ведущего 30.11), а в зазор не входил.
# проверка passer_load (02.12): встречный под мешком (ходьба с мешком, тело и мешок) в passer_load_x клипа (passer.load_x_m).
# Налегке уступают как раз ноше, а с ношей — только ноше (механика 13.5); до 02.12 встречный в проверке шёл только налегке
PASSER_LOAD_X = (0.25, 0.30, 0.35, 0.40)
# «на месте» (механика 13.5 «Куда шагнуть», §12 «Проходы», 02.12): обе стороны закрыты — между стенами не меньше 1,6 м, по
# 0,8 м уступающему и встречному; у дерева — та же полоса. Проверка wall: тело, волосы и ноша уступающего не дальше
# WALL_M − PASSER_GAP_MM от оси; passer_wall: встречный тоже — passer_x и passer_load_x плюс его полуширина
WALL_M = 0.80
EAVE_X = (0.44, 0.50, 0.60)     # для сведения: выше какой высоты тело дальше этого от оси (низкие свесы кровли, ядро 02.12)
TURN_PASS, HEAD_PASS = 30.0, 10.0


def args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="art/anim/out")
    ap.add_argument("--previews", default="art/anim/previews")
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--no-repeat", action="store_true")
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--child", action="store_true", help="служебный: только сборка и хэш")
    ap.add_argument("--jitter", action="store_true", help="служебный: одна поза сдвинута на 0,01 мм")
    return ap.parse_args(g.script_args())


# ---------------------------------------------------------------- клипы в Blender (как clips.bake, без ключа формы)
def bake(arm_ob, name, poses, key_db=None, key_val=0.0):
    RL = S.rest_local(poses[0].h)                  # исходная поза — тела роста позы (как clips.bake)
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

    def curve(path, idx, grp, vals):
        fc = act.fcurve_ensure_for_datablock(arm_ob, path, index=idx, group_name=grp)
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
    return act


def copy_pose(ps):
    q = S.Pose(ps.h)
    q.G = {b: m.copy() for b, m in ps.G.items()}
    q.hips_pos = ps.hips_pos.copy()
    q.prop_pos = ps.prop_pos.copy()
    return q


def loop_carrier(P, N):
    return [(f / FPS, 0.0, P["v"] * f / FPS) for f in range(N + 1)]


# ---------------------------------------------------------------- мои клипы
def meet_entries(sack=None, probe_on=False, jitter=False, guard=None, height=S.REF_H, over=None):
    """Позы и данные шести клипов (без ходьбы для сверки — её печёт clips.py или отдельная проба) в росте height;
    over — числа ходьбы из общей сборки (отвод рук в свите, наклон с мешком): уступка входит в ту же ходьбу.
    guard — страж кисти (guard.py): свободная рука отходит от своего тела, пока корпус доворачивается к встречному."""
    both = {+1, -1}
    clips = {}
    over = over or {}
    Pf = G.walk_params("field", height)
    Pf.update(over.get("field", {}))
    Wf = G.Walk(Pf)
    N = Pf["frames"]
    for spec, pre, spot in ((M.SPEC_FIELD, "anm_meet_yield_", False), (M.SPEC_SPOT, "anm_meet_yield_spot_", True)):
        for side, key in ((+1, "r"), (-1, "l")):        # в обочину и «на месте» боком (spot: стена в WALL_M)
            y = M.Yield(Pf, spec, side)
            poses, infos = y.poses()
            clips[pre + key] = dict(P=Pf, poses=poses, infos=infos, loop=False, kind="yield", load=None,
                                    carrier=y.carrier_table(), events=y.events(), plan=y, ref="anm_walk_field-loop",
                                    ref_T=Pf["T"], side=side, spot=spot, passer_x=spec["passer_x"],
                                    passer_load_x=spec["passer_load_x"])
            if guard is not None:
                clips[pre + key]["guard"] = guard.solve(poses, [both] * len(poses), pins=(0, len(poses) - 1))
    for sg, key in ((+1, "l"), (-1, "r")):
        poses = [M.pass_pose(Wf, f / N, sg * TURN_PASS, sg * HEAD_PASS)[0] for f in range(N + 1)]
        poses[N] = poses[0]
        clips["anm_walk_field_pass_%s-loop" % key] = dict(P=Pf, poses=poses, loop=True, kind="pass", load=None,
                                                         carrier=loop_carrier(Pf, N), ref="anm_walk_field-loop",
                                                         ref_T=Pf["T"], turn=sg * TURN_PASS)
        if guard is not None:
            clips["anm_walk_field_pass_%s-loop" % key]["guard"] = guard.solve(poses, [both] * len(poses), loop=True)
    if sack is not None and getattr(sack, "carry", None) is not None:
        Ps = G.walk_params("sack", height)
        Ps.update(over.get("sack", {}))
        Ps["prop"] = sack
        for side, key in ((+1, "r"), (-1, "l")):
            y = M.Yield(Ps, M.SPEC_SACK, side)
            poses, infos = y.poses()
            clips["anm_meet_yield_sack_" + key] = dict(P=Ps, poses=poses, infos=infos, loop=False, kind="yield",
                                                       load="sack", prop_obj=sack, carrier=y.carrier_table(),
                                                       events=y.events(), plan=y, ref="anm_walk_sack-loop",
                                                       ref_T=Ps["T"], side=side, spot=True,     # и «на месте»
                                                       passer_x=M.SPEC_SACK["passer_x"],
                                                       passer_load_x=M.SPEC_SACK["passer_load_x"])
    for n, C in clips.items():
        C["anim"] = n
    if jitter:
        clips["anm_meet_yield_r"]["poses"][5].hips_pos.x += 1e-5
    if probe_on:
        probe(clips)
    return clips


def probe(clips):
    """Порча поз и кривых после расчёта: каждая проверка обязана сказать «мимо» хотя бы в одном клипе."""
    C = clips["anm_meet_yield_r"]
    for f, ps in enumerate(C["poses"]):
        t = f / FPS
        if 1.0 < t < 1.3:                                         # стопы в паузе едут
            ps.hips_pos = ps.hips_pos + Vector((0, 0, 0.02 * math.sin(math.pi * (t - 1.0) / 0.3)))
        if 1.5 < t < 1.62:                                        # стопа уходит в землю
            ps.hips_pos = ps.hips_pos - Vector((0, 0.02, 0))
        if 1.75 < t < 1.85:                                       # человек висит на 2 см над землёй: опоры нет
            ps.hips_pos = ps.hips_pos + Vector((0, 0.02, 0))
        if 1.12 < t < 1.32:                                       # в миг встречи корпус на 0,3 м к встречному: задевает
            ps.hips_pos = ps.hips_pos + Vector((C["side"] * 0.3, 0, 0))
    P = clips["anm_meet_yield_l"]["poses"]
    P[len(P) // 2].G["LeftLowerArm"] = P[len(P) // 2].G["LeftLowerArm"] @ G.Ry(120.0)   # переворот кости
    last = copy_pose(P[-1])                                       # шов: последний кадр мимо ходьбы на 1 см
    last.hips_pos = last.hips_pos + Vector((0.01, 0, 0))
    P[-1] = last
    P = clips["anm_walk_field_pass_l-loop"]["poses"]
    p10 = copy_pose(P[10])                                        # ноги не как у ходьбы
    p10.G["LeftLowerLeg"] = p10.G["LeftLowerLeg"] @ G.Rx(5.0)
    P[10] = p10
    end = copy_pose(P[-1])                                        # петля со швом
    end.G["Head"] = end.G["Head"] @ G.Ry(6.0)
    P[-1] = end
    C = clips["anm_meet_yield_spot_r"]                            # «на месте»: в стоянке тело на 0,25 м к стене — в ней
    for f, ps in enumerate(C["poses"]):
        if 1.0 < f / FPS < 1.3:
            p2 = copy_pose(ps)
            p2.hips_pos = p2.hips_pos + Vector((-C["side"] * 0.25, 0, 0))
            C["poses"][f] = p2
    clips["anm_meet_yield_spot_l"]["passer_load_x"] = 0.50       # встречный с мешком за полосой 0,8 м — в стене
    if "anm_meet_yield_sack_r" in clips:
        for f, ps in enumerate(clips["anm_meet_yield_sack_r"]["poses"]):
            Mw = ps.prop_world()
            if 20 <= f <= 24:                                     # мешок ушёл с рук на 2 см вверх
                ps.set_prop(Matrix.Translation(ps.G["UpperChest"] @ Vector((0, 0.02, 0))) @ Mw)
            if 40 <= f <= 44:                                     # мешок вдавлен в спину на 6 см
                ps.set_prop(Matrix.Translation(ps.G["UpperChest"] @ Vector((0, 0, 0.06))) @ Mw)
            if f == 35:                                           # правое бедро к левой ноге: голени сходятся
                ps.G["RightUpperLeg"] = G.Rz(20.0) @ ps.G["RightUpperLeg"]
        C = clips["anm_meet_yield_sack_l"]
        C["carrier"] = [(t, 0.5 * x, z) for t, x, z in C["carrier"]]   # вбок вдвое меньше
        stand_longer(C)                                           # и на 8 кадров дольше: стоит на месте
    # налегке — порчи тех же проверок, что выше ловятся только с мешком (досмотр 06.12: без клипов с мешком отдельная
    # проба писала «не поймана: legs_clear, lost_time, passer_wall»), и пропавшее поле ядра
    stand_longer(clips["anm_meet_yield_spot_l"])                  # lost_time: стоит на 8 кадров дольше
    C = clips["anm_meet_yield_spot_r"]
    C["yield_field"] = ("map", "meet", "yield_ticks_probe")       # lost_field: поля ядра нет — «мимо», а не 1,5 с молча
    C["passer_x"] = 0.60                                          # passer_wall: встречный налегке за своей полосой
    P = clips["anm_meet_yield_r"]["poses"]
    p6 = copy_pose(P[6])                                          # legs_clear: правое бедро к левой ноге в 0,2 с — там
    p6.G["RightUpperLeg"] = G.Rz(20.0) @ p6.G["RightUpperLeg"]     # ноги ближе всего (119,7 мм); на кадре 50 стопы
    P[6] = p6                                                     # разнесены, и 20° их не сводили


def stand_longer(C, n=8):
    """Подсадка: уступка стоит на месте ещё n кадров — дольше, чем ядро держит уступающего."""
    t1, x1, z1 = C["carrier"][-1]
    for i in range(1, n + 1):
        C["poses"].append(C["poses"][-1])
        C["carrier"].append((t1 + i / FPS, x1, z1))


# ---------------------------------------------------------------- проверки по готовому GLB
def rot_deg(a, b):
    Ra = a[:3, :3] / np.linalg.norm(a[:3, :3], axis=0)
    Rb = b[:3, :3] / np.linalg.norm(b[:3, :3], axis=0)
    c = max(-1.0, min(1.0, (float(np.trace(Ra.T @ Rb)) - 1) / 2))
    return math.degrees(math.acos(c))


def pose_diff(Wa, Wb, idx):
    mm = max(float(np.linalg.norm(Wa[i][:3, 3] - Wb[i][:3, 3])) for i in idx) * 1000
    return mm, max(rot_deg(Wa[i], Wb[i]) for i in idx)


def grip_wrist(prop, hand, k=1.0):
    gp, palm, fing = prop.grips[hand]
    palm = palm.normalized()
    fing = (fing - palm * fing.dot(palm)).normalized()
    return np.array(gp - fing * (0.075 * k) - palm * (0.022 * k))


def prop_penetration(pp, tri, body):
    """Насколько глубоко точки тела вошли в ношу (м) — как в clips.py."""
    lo, hi = pp.min(0) - 0.03, pp.max(0) + 0.03
    idx = np.where(np.all((body > lo) & (body < hi), axis=1))[0]
    if not len(idx):
        return 0.0
    bvh = BVHTree.FromPolygons([tuple(p) for p in pp], [tuple(int(i) for i in f) for f in tri])
    worst = 0.0
    for i in idx:
        p = Vector(body[i])
        loc, nor, _, dist = bvh.find_nearest(p, 0.2)
        if loc is not None and (p - loc).dot(nor) < 0 and dist > worst:
            worst = dist
    return worst


def pokes(allp, skirt_tri, covered):
    """Вершины порток сквозь подол — как в clips.py."""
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


def longest_run(flags):
    best = cur = 0
    for f in flags:
        cur = cur + 1 if f else 0
        best = max(best, cur)
    return best


def balance_num(path):
    """Число поля баланса: path = (файл без .json, раздел, …, поле) -> (число, None) или (None, почему нет)."""
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    name = "balance/%s.json: %s" % (path[0], ".".join(path[1:]))
    try:
        with open(os.path.join(root, "balance", path[0] + ".json"), encoding="utf-8") as f:
            node = json.load(f)
        for key in path[1:]:
            node = node[key]
        v = node["v"]
    except (OSError, ValueError) as e:
        return None, "%s — файл не читается (%s)" % (name, type(e).__name__)
    except (KeyError, TypeError):
        return None, "%s — поля нет" % name
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
        return None, "%s — не число больше нуля: %r" % (name, v)
    return v, None


def lost_expect(load, field=YIELD_FIELD):
    """Сколько уступка стоит против ходьбы по ядру (с): (секунды, откуда) или (None, почему нет) — тогда lost_field и
    lost_time «мимо». Налегке — поле field (map.meet.yield_ticks) × clock.tick_seconds; с ношей — LOST_SACK_S (долг до
    поля map.meet.yield_loaded_ticks)."""
    if load:
        return LOST_SACK_S, "LOST_SACK_S (22 тика; долг — поле map.meet.yield_loaded_ticks)"
    ticks, why = balance_num(field)
    tick, why_t = balance_num(TICK_FIELD)
    if ticks is None or tick is None:
        return None, why or why_t
    return ticks * tick, ".".join(field[1:])


def check_glb(path, clips):
    """Проверки моих клипов по готовому GLB (общему или пробному): в нём же ходьба anm_walk_field-loop и
    anm_walk_sack-loop — по ним шов и ноги прохода плечом. Ключ формы (вес 0) кожу не трогает."""
    gl = R.GLB(path)
    names = gl.names()
    ni = {n: i for i, n in enumerate(names)}
    anims = gl.animations()
    body = ni["chr_body"]
    W0 = R.world_mats(gl)
    _, P0, J0, Wt0 = R.skinned_positions(gl, body, W0)
    sole = np.where(P0[:, 1] < B.SOLE_Y)[0]
    md = R.mesh_data(gl, body)
    lin = lambda h: np.array(B.lin(B.COL[h]))                                       # noqa: E731
    is_c = lambda h: np.abs(md["C"] - lin(h)).max(1) < 0.01                         # noqa: E731
    pants = np.where(is_c("pants"))[0]
    hp = md["P"][pants]
    hgt = next(iter(clips.values()))["P"]["height"]          # рост тела клипов: области полы и штанов — в его масштабе
    covered = pants[(hp[:, 1] > 0.60 * hgt / 1.70) & ~((hp[:, 1] > 0.795 * hgt / 1.70) & (np.abs(hp[:, 0]) < 0.15))]
    shirt = is_c("shirt") | is_c("trim")
    rad = md["P"].copy()
    rad[:, 1] = 0.0
    rad /= np.maximum(1e-9, np.linalg.norm(rad, axis=1))[:, None]
    outer = shirt & (md["P"][:, 1] < 0.93 * hgt / 1.70) & ((md["N"] * rad).sum(1) > 0.25)
    skirt_tri = md["tri"][outer[md["tri"]].all(1)]
    skin = gl.js["skins"][gl.js["nodes"][body]["skin"]]
    jn = [names[j] for j in skin["joints"]]
    dom = np.array([jn[J0[i, int(np.argmax(Wt0[i]))]] for i in range(len(J0))])
    not_hand = ~np.isin(dom, ["LeftHand", "RightHand"])
    hair = ni["chr_hair"]
    bone_idx = [ni[b] for b in S.NAMES]
    leg_idx = [ni[b] for b in ["Hips"] + sorted(M.LEGS)]
    shinL = np.where(np.isin(dom, ["LeftLowerLeg", "LeftFoot", "LeftToes"]))[0]       # голени и стопы
    shinR = np.where(np.isin(dom, ["RightLowerLeg", "RightFoot", "RightToes"]))[0]
    tri_body = [tuple(int(i) for i in f) for f in md["tri"]]
    walk_f = anims["anm_walk_field-loop"]
    Tw_f = G.walk_params("field", hgt)["T"]
    # встречный под мешком (passer_load): ходьба с мешком из того же файла, тело и мешок, своя скорость
    walk_s = anims.get("anm_walk_sack-loop")
    Pws = G.walk_params("sack", hgt)
    Tw_s, v_s = Pws["T"], Pws["v"]
    sack_n = ni.get("prop_sack")
    tri_sack = ([tuple(int(i) + len(P0) for i in f) for f in R.mesh_data(gl, sack_n)["tri"]]
                if sack_n is not None else [])
    beard = ni.get("chr_beard")

    def passer_load_mesh(t):
        Ws = R.world_mats(gl, walk_s, (0.25 * Tw_s + t) % Tw_s)
        return np.concatenate([R.skinned_positions(gl, body, Ws)[0], R.skinned_positions(gl, sack_n, Ws)[0]])

    def half_width(fn, T):                    # полуширина встречного поперёк хода за цикл ходьбы, м
        return max(float(np.abs(fn((k / 24.0) * T)[:, 0]).max()) for k in range(24))
    hw_light = half_width(lambda t: R.skinned_positions(gl, body, R.world_mats(gl, walk_f, t))[0], Tw_f)
    hw_load = half_width(passer_load_mesh, Tw_s) if walk_s is not None and sack_n is not None else None
    out = {}
    for name, C in clips.items():
        P = C["P"]
        an = anims[C["anim"]]
        times = sorted(set(float(t) for ch in an.values() for v in ch.values() for t in v[0]))
        car = C["carrier"]
        load = C["load"]
        prop = C.get("prop_obj")
        track, hips_w, Wf = [], [], []
        poke_max, hand_err, pen_max = 0, 0.0, 0.0
        legs_gap = (9.0, None)
        gap_pass = {x: (9.0, None) for x in sorted(set(PASSER_X) | {C.get("passer_x", 0.2)})}
        gap_load = {x: (9.0, None) for x in sorted(set(PASSER_LOAD_X) | {C.get("passer_load_x", 0.3)})}
        wall_far, eave = 0.0, {x: 0.0 for x in EAVE_X}
        for t in times:
            fi = min(len(car) - 1, int(round(t * FPS)))
            _, cx, cz = car[fi]
            off = np.array([cx, 0.0, cz])
            W = R.world_mats(gl, an, t)
            Wf.append(W)
            allp = R.skinned_positions(gl, body, W)[0]
            track.append(allp[sole] + off)
            hips_w.append(W[ni["Hips"]][:3, 3] + off)
            poke_max = max(poke_max, pokes(allp, skirt_tri, covered))
            a, b_ = allp[shinL], allp[shinR]          # ноги не задевают друг друга: ближайшие вершины голеней и стоп
            dl = float(np.sqrt(((a[:, None, :] - b_[None, :, :]) ** 2).sum(-1)).min())
            if dl < legs_gap[0]:
                legs_gap = (dl, t)
            if C["kind"] == "yield":                  # зазор до встречного в сценке превью (для сведения)
                pv = R.skinned_positions(gl, body, R.world_mats(gl, walk_f, (0.25 * Tw_f + t) % Tw_f))[0]
                _, pz = C["plan"].passer(t)
                pv = pv * np.array([-1.0, 1.0, -1.0]) + np.array([0.0, 0.0, pz])
                near = (allp + off)[::3]
                if load:                              # ноша — тоже: мешок за спиной задевал встречного (кадры 30.11)
                    near = np.concatenate([near, R.skinned_positions(gl, ni["prop_" + load], W)[0] + off])
                near = near[np.abs(near[:, 2] - pz) < 0.7]          # дальше 0,7 м вдоль тропы — не встреча
                if len(near):
                    pbvh = BVHTree.FromPolygons([tuple(p) for p in pv], tri_body)
                    for x in gap_pass:                 # встречный на x от оси тропы, в сторону от уступающего: и на
                        # passer_x клипа, если его нет в PASSER_X (до 06.12 там оставалось 9 м — passer «в норме» без замера)
                        for p in near - np.array([C["side"] * x, 0.0, 0.0]):
                            hit = pbvh.find_nearest(Vector(p), 0.5)
                            if hit[0] is None:
                                continue
                            d = -hit[3] if hit[3] < 0.15 and inside_mesh(pbvh, p) else hit[3]   # минус — внутри тела
                            if d < gap_pass[x][0]:
                                gap_pass[x] = (d, t)
                # всё уступающего: тело, волосы, борода, ноша — к стене «на месте» и под низкие свесы (для сведения)
                allw = [allp + off, R.skinned_positions(gl, hair, W)[0] + off]
                if beard is not None:
                    allw.append(R.skinned_positions(gl, beard, W)[0] + off)
                if load:
                    allw.append(R.skinned_positions(gl, ni["prop_" + load], W)[0] + off)
                allw = np.concatenate(allw)
                lat_w = -C["side"] * allw[:, 0]
                wall_far = max(wall_far, float(lat_w.max()))
                for x in EAVE_X:
                    m_ = lat_w >= x
                    if m_.any():
                        eave[x] = max(eave[x], float(allw[m_, 1].max()))
                if hw_load is not None:              # встречный под мешком: голова на 0,6 м впереди таза, мешок позади
                    pzs = C["plan"].z_meet + v_s * (C["plan"].spec["t_meet"] - t)
                    pvs = passer_load_mesh(t) * np.array([-1.0, 1.0, -1.0]) + np.array([0.0, 0.0, pzs])
                    near_s = allw[::3]
                    near_s = near_s[np.abs(near_s[:, 2] - pzs) < 1.0]
                    if len(near_s):
                        sbvh = BVHTree.FromPolygons([tuple(p) for p in pvs], tri_body + tri_sack)
                        for x in gap_load:
                            for p in near_s - np.array([C["side"] * x, 0.0, 0.0]):
                                hit = sbvh.find_nearest(Vector(p), 0.5)
                                if hit[0] is None:
                                    continue
                                d = -hit[3] if hit[3] < 0.15 and inside_mesh(sbvh, p) else hit[3]
                                if d < gap_load[x][0]:
                                    gap_load[x] = (d, t)
            if load:
                pn = ni["prop_" + load]
                pp = R.skinned_positions(gl, pn, W)[0]
                pts = np.concatenate([allp[not_hand], R.skinned_positions(gl, hair, W)[0]])
                pen_max = max(pen_max, prop_penetration(pp, R.mesh_data(gl, pn)["tri"], pts))
                Mp = W[ni["Prop"]]
                for hand in prop.grips:
                    want = Mp[:3, :3] @ grip_wrist(prop, hand) + Mp[:3, 3]
                    hand_err = max(hand_err, float(np.linalg.norm(W[ni[hand]][:3, 3] - want)))
        track = np.stack(track)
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
                    sg = track[g0:f + 1, k][:, [0, 2]]
                    slides.append(float(np.linalg.norm(sg - sg[0], axis=1).max()))
                    touches += 1
                f += 1
        flip, flip_bone = 0.0, None
        for a, b in zip(Wf[:-1], Wf[1:]):
            for bn, i in zip(S.NAMES, bone_idx):
                sp = rot_deg(a[i], b[i]) * FPS
                if sp > flip:
                    flip, flip_bone = sp, bn
        r = dict(frames=nfr - 1, duration_s=round(times[-1], 4), slide_max_mm=round(1000 * max(slides), 2),
                 slide_mean_mm=round(1000 * float(np.mean(slides)), 2), contacts_checked=touches,
                 sink_max_mm=round(-1000 * float(min(0.0, track[:, :, 1].min())), 2), skirt_poke_vertices_max=int(poke_max),
                 bone_speed_max_deg_s=round(flip, 1), bone_speed_max_bone=flip_bone,
                 legs_gap_min_mm=round(1000 * legs_gap[0], 1), legs_gap_t_s=round(legs_gap[1], 3))
        low = track[:, :, 1].min(axis=1)              # опора: в каждом кадре хотя бы одна подошва на земле (§16)
        r.update(support_gap_max_mm=round(1000 * max(0.0, float(low.max())), 2), support_gap_frame=int(np.argmax(low)))
        ok = dict(slide=r["slide_max_mm"] <= SLIDE_MAX_MM, sink=r["sink_max_mm"] <= SINK_MAX_MM, hem=poke_max == 0,
                  flips=flip <= FLIP_DEG_S, legs_clear=legs_gap[0] * 1000 >= LEGS_GAP_MM,
                  support=float(low.max()) <= CONTACT_EPS)
        if load:
            r.update(hand_to_grip_max_mm=round(1000 * hand_err, 2), prop_body_penetration_max_mm=round(1000 * pen_max, 1))
            ok.update(hands=hand_err * 1000 <= HAND_MM, prop_pen=pen_max * 1000 <= PROP_PEN_MAX_MM)
        ref = anims[C["ref"]]
        Tw = C["ref_T"]
        if C["kind"] == "yield":
            s = C["side"]
            plan = C["plan"]
            hw = np.stack(hips_w)
            lat = float(np.max(-s * hw[:, 0]))
            off_path = [bool(np.all(-s * track[f][:, 0] >= OFF_PATH_X)) for f in range(nfr)]
            dur = times[-1]
            fwd = car[-1][2] - car[0][2]
            lost = dur - fwd / P["v"]
            lost_want, lost_ref = lost_expect(C["load"], C.get("yield_field", YIELD_FIELD))
            ta = plan.ph0 * Tw
            tb = (plan.ph1 % 1.0) * Tw or Tw
            Wr0, Wr1 = R.world_mats(gl, ref, ta), R.world_mats(gl, ref, tb)
            s0 = pose_diff(Wf[0], Wr0, bone_idx)
            s1 = pose_diff(Wf[-1], Wr1, bone_idx)
            # лишний скачок скорости на шве: первый шаг клипа против того же шага ходьбы, последний шаг клипа против
            # шага ходьбы, что привёл бы в ту же позу; мм за кадр, худший сустав (у ровной ходьбы — 0)
            Wr0n, Wr1p = R.world_mats(gl, ref, ta + 1 / FPS), R.world_mats(gl, ref, tb - 1 / FPS)
            j0 = max(float(np.linalg.norm((Wf[1][i][:3, 3] - Wf[0][i][:3, 3]) - (Wr0n[i][:3, 3] - Wr0[i][:3, 3])))
                     for i in bone_idx) * 1000
            j1 = max(float(np.linalg.norm((Wf[-1][i][:3, 3] - Wf[-2][i][:3, 3]) - (Wr1[i][:3, 3] - Wr1p[i][:3, 3])))
                     for i in bone_idx) * 1000
            r.update(lateral_hips_m=round(lat, 3), lateral_feet_m=round(float(np.max(-s * track[:, :, 0])), 3),
                     forward_m=round(fwd, 4), lost_s=round(lost, 3),
                     lost_expect_s=[None if lost_want is None else round(lost_want, 3), lost_ref],
                     off_path_s=round(longest_run(off_path) / FPS, 3),
                     seam_start_mm=round(s0[0], 3), seam_start_deg=round(s0[1], 3),
                     seam_end_mm=round(s1[0], 3), seam_end_deg=round(s1[1], 3),
                     seam_speed_jump_mm_per_frame=[round(j0, 2), round(j1, 2)],
                     seam_against="%s в %.3f и %.3f с" % (C["ref"], ta, tb),
                     passer_gap_min_mm={"%.2f" % x: [round(1000 * v[0], 1), None if v[1] is None else round(v[1], 3)]
                                        for x, v in gap_pass.items()},
                     passer_load_gap_min_mm={"%.2f" % x: [round(1000 * v[0], 1), None if v[1] is None else round(v[1], 3)]
                                             for x, v in gap_load.items()},
                     wall_far_m=round(wall_far, 4), wall_gap_mm=round(1000 * (WALL_M - wall_far), 1),
                     eave_height_m={"%.2f" % x: round(v, 3) for x, v in eave.items()},
                     passer_far_m=dict(light=round(C["passer_x"] + hw_light, 3),
                                       load=round(C["passer_load_x"] + hw_load, 3) if hw_load is not None else None))
            ok.update(walk_seam=max(s0[0], s1[0]) <= SEAM_MM and max(s0[1], s1[1]) <= SEAM_DEG,
                      lateral=LATERAL_M[0] <= lat <= LATERAL_M[1],
                      lost_field=lost_want is not None,
                      lost_time=lost_want is not None and abs(lost - lost_want) <= LOST_TOL,
                      passer=gap_pass[C["passer_x"]][0] * 1000 >= PASSER_GAP_MM)
            if hw_load is not None:
                ok.update(passer_load=gap_load[C["passer_load_x"]][0] * 1000 >= PASSER_GAP_MM)
            if C.get("spot"):                        # «на месте»: стена в WALL_M с обеих сторон
                far_p = max(C["passer_x"] + hw_light, C["passer_load_x"] + (hw_load or 0.0))
                ok.update(wall=(WALL_M - wall_far) * 1000 >= PASSER_GAP_MM,
                          passer_wall=(WALL_M - far_p) * 1000 >= PASSER_GAP_MM)
        else:                                        # проход плечом: ноги и таз — ровно ходьба, петля без шва
            legs = (0.0, 0.0)
            for W, t in zip(Wf, times):
                d = pose_diff(W, R.world_mats(gl, ref, t), leg_idx)
                legs = (max(legs[0], d[0]), max(legs[1], d[1]))
            loop_err = 0.0
            for ch in an.values():
                for tm, vals, _ in ch.values():
                    d = vals[-1] - vals[0]
                    if len(d) == 4 and np.dot(vals[-1], vals[0]) < 0:
                        d = vals[-1] + vals[0]
                    loop_err = max(loop_err, float(np.abs(d).max()))
            r.update(legs_vs_walk_mm=round(legs[0], 4), legs_vs_walk_deg=round(legs[1], 4),
                     loop_first_last_max_diff=float("%.2e" % loop_err))
            ok.update(legs_as_walk=legs[0] <= LEGS_MM and legs[1] <= LEGS_DEG, loop=loop_err <= LOOP_SEAM)
        r["checks"] = ok
        r["verdict"] = "в норме" if all(ok.values()) else "мимо"
        out[name] = r
    return out


def inside_mesh(bvh, p):
    """Точка внутри замкнутой сетки: луч почти вверх пересекает её нечётное число раз. Нормаль ближайшей грани
    знак не даёт: у края силуэта она поперёк, и точка в 0,5 м снаружи выходила «внутри»."""
    d = Vector((0.013, 1.0, 0.007)).normalized()
    o, n = Vector(p), 0
    for _ in range(24):
        hit = bvh.ray_cast(o, d, 5.0)
        if hit[0] is None:
            break
        n += 1
        o = hit[0] + d * 1e-5
    return n % 2 == 1


def passer_offset(r, key="passer_gap_min_mm"):
    """Ближе всего к оси, где встречный ещё проходит с зазором от PASSER_GAP_MM (дальше от оси зазор не меньше)."""
    rows = sorted((float(x), mm) for x, (mm, _) in r.get(key, {}).items())
    best = None
    for x, mm in reversed(rows):
        if mm < PASSER_GAP_MM:
            break
        best = x
    return best


# ---------------------------------------------------------------- данные для игры
RULES = dict(
    who="налегке уступает ноше, с ношей — бревну и тёсу, перед телегой сходят все (механика 13.5)",
    yield_clip=("узко (уже 1,2 м) — anm_meet_yield_r/_l, с мешком — anm_meet_yield_sack_r/_l; «на месте» (обе стороны "
                "закрыты: стена, вода, ствол, механика 13.5) налегке — anm_meet_yield_spot_r/_l (боком, спиной к стене), "
                "с мешком — тот же anm_meet_yield_sack_r/_l. Клип на месте (Root стоит), как "
                "ходьба; узел человека = место в начале клипа + поворот тропы · (x, 0, z) носителя (carrier) в тот же миг "
                "клипа, между кадрами линейно. Стопы в опоре стоят в мире при любой скорости игры, пока время носителя = "
                "время клипа"),
    start="вправо — на ударе левой пятки ходьбы (фаза 0), конец в фазе 0,5; влево — наоборот; дальше next_clip с "
          "next_clip_start_s. Последний удар пятки клипа совпадает с ударом ходьбы на старте — след ставить один",
    core=("уступка стоит lost_s против ровной ходьбы: налегке 1,5 с — 15 тиков ядра, с мешком перед ношей 2,2 с — 22 тика; "
          "если ядро держит человека столько тиков с "
          "t0, клип начинается на ударе нужной пятки в любой миг от t0 − (duration_s − lost_s) до t0, и после клипа "
          "человек там же, где его держит ядро; удар не попал в окно — подогнать ходьбу на ±10 % за секунду до встречи"),
    passer=("встречный не останавливается: налегке идёт в passer.x_m от оси тропы в сторону от уступающего, под мешком — в "
            "passer.load_x_m (зазор тел от 25 мм: ближе passer_offset_min_m и passer_load_offset_min_m нельзя), рядом с "
            "уступающим — в passer.alongside_t_s; «на месте» — середина своей полосы 0,8 м (0,40 м), стены в 0,8 м от оси "
            "клип проверяет с обеих сторон (wall_gap_mm, passer_far_m). У дерева — тот же клип: начало ставить так, чтобы "
            "стоянка (passer.alongside_z_m от начала клипа) пришлась до ствола или после него, а не рядом"),
    shoulder_pass=("от 1,2 м — anm_walk_field_pass_l-loop (встречный слева) / _r-loop: смешивать с anm_walk_field-loop "
                   "той же фазы (sync), вес 0 → 1 → 0 за 0,6–1 с, пока встречный рядом; ноги, таз и ноша — ровно ходьба, "
                   "стопы при смешивании не едут; сдвиг по тропе — у игры"))


def clip_json(n, C):
    P = C["P"]
    N = len(C["poses"]) - 1
    d = dict(name=n, frames=N, fps=FPS, duration_s=round(N / FPS, 4), loop=C["loop"], load=C["load"], kind=C["kind"],
             speed_mps=P["v"], skirt_key_weight=0.0)
    if "guard" in C:            # страж кисти (guard.py): худший запас до и после, мм; наибольший отвод руки, °
        d["hands_guard"] = C["guard"]
    if C["kind"] == "yield":
        sm = C["plan"].summary()
        pre = "sack_" if C["load"] else ("spot_" if C.get("spot") else "")
        d.update(sm, walk_clip=C["ref"], next_clip=C["ref"], next_clip_start_s=round(sm["end_phase"] * P["T"], 4),
                 mirror="anm_meet_yield_%s%s" % (pre, "l" if C["side"] > 0 else "r"), spot=bool(C.get("spot")),
                 prop_track=("Prop едет за костью %s, руки на ушках" % C["prop_obj"].carry[0]) if C["load"]
                 else "Prop стоит у Root (ноши нет — игра её прячет)",
                 carrier=dict(t=[round(t, 4) for t, _, _ in C["carrier"]], x=[round(x, 5) for _, x, _ in C["carrier"]],
                              z=[round(z, 5) for _, _, z in C["carrier"]]),
                 events=C["events"], passer_offset_min_m=None, passer_load_offset_min_m=None,
                 leg_margin_min_mm=round(1000 * min(f["margin"] for i in C["infos"] for f in i["feet"].values()), 2))
    else:
        d.update(turn_deg=C["turn"], blend_with=C["ref"], playback_rule="как ходьба поля: v / (1,26 · рост/1,70)",
                 prop_track="Prop стоит у Root (ноши нет — игра её прячет)")
    return d


# ---------------------------------------------------------------- договор с clips.py
def man_clips(ctx):
    """Позы шести клипов, печать на ctx["arm_ob"] через ctx["bake"] (вес ключа формы 0 — явно в каждом клипе).
    got = dict(clips={имя: dict(act, check, json)}, json=правила для игры)."""
    guard = GD.Guard(ctx.get("guard_body", ctx["parts"]["chr_body"]), ctx.get("height", S.REF_H))     # без подсадки
    entries = meet_entries(ctx["props"].get("sack"), bool(ctx.get("probe")), bool(ctx.get("jitter")), guard,
                           ctx.get("height", S.REF_H), ctx.get("walk_over"))
    out = {}
    for n, C in entries.items():
        act = ctx["bake"](ctx["arm_ob"], n, C["poses"], ctx.get("key_db"), 0.0)
        out[n] = dict(act=act, check=C, json=clip_json(n, C))
    return dict(clips=out, json=RULES)


def man_check(glb_path, got):
    """{имя клипа: числа, checks={проверка: bool}, verdict} по готовому GLB; совет встречному — в json клипа."""
    res = check_glb(glb_path, {n: c["check"] for n, c in got["clips"].items()})
    for n, r in res.items():
        if "passer_gap_min_mm" in r:
            got["clips"][n]["json"]["passer_offset_min_m"] = passer_offset(r)
            got["clips"][n]["json"]["passer_load_offset_min_m"] = passer_offset(r, "passer_load_gap_min_mm")
            for k in ("wall_gap_mm", "eave_height_m", "passer_far_m"):
                got["clips"][n]["json"][k] = r.get(k)
    return res


# ---------------------------------------------------------------- превью
def path_object():
    """Тропа 0,8 м (утоптанная земля) и полоски через 0,25 м поперёк. Blender: (x, −z, y)."""
    mb = g.MB()
    soil, mark = g.hexs("#A3896A"), g.hexs("#5E7F45")
    z0, z1, hw = -3.0, 5.0, 0.40
    a, b = mb.v((-hw, -z1, 0.0008), soil), mb.v((hw, -z1, 0.0008), soil)
    c, d = mb.v((hw, -z0, 0.0008), soil), mb.v((-hw, -z0, 0.0008), soil)
    mb.f(a, b, c, d, smooth=False)
    for i in range(int(z0 / 0.25), int(z1 / 0.25) + 1):
        y0 = -i * 0.25
        q = [mb.v((x, y0 + dy, 0.0013), mark) for x, dy in ((-1.2, -0.012), (1.2, -0.012), (1.2, 0.012), (-1.2, 0.012))]
        mb.f(*q, smooth=False)
    return g.make_object("meet_path", mb, g.make_material("mat_meet_path", rough=1.0))


def prints_object(name, events):
    """Следы уступающего — места ударов пятки из событий клипа (середина подошвы, поворот носка)."""
    mb = g.MB()
    dark = g.hexs("#6F5A40")
    for e in events:
        if "print_world" not in e:
            continue
        x, z, yaw = e["print_world"]["x"], e["print_world"]["z"], math.radians(e["print"]["yaw_deg"])
        ctr = mb.v((x, -z, 0.0018), dark)
        ring = []
        for j in range(14):
            a_ = 2 * math.pi * j / 14
            lx, lz = 0.05 * math.cos(a_), 0.13 * math.sin(a_)
            wx, wz = lx * math.cos(yaw) + lz * math.sin(yaw), -lx * math.sin(yaw) + lz * math.cos(yaw)
            ring.append(mb.v((x + wx, -(z + wz), 0.0018), dark))
        for j in range(14):
            mb.f(ctr, ring[(j + 1) % 14], ring[j], smooth=False)
    return g.make_object(name, mb, g.make_material("mat_" + name, rough=1.0))


def assign(idb, act, kind):
    if idb.animation_data is None:
        idb.animation_data_create()
    idb.animation_data.action = act
    if act is not None and hasattr(idb.animation_data, "action_slot"):
        sl = [s for s in act.slots if s.target_id_type == kind]
        if sl:
            idb.animation_data.action_slot = sl[0]


def render_clip(C, act, arm_ob, key_db, passer, prefix, view, nfr, target, half):
    sc = bpy.context.scene
    assign(arm_ob, act, "OBJECT")
    if key_db is not None:                     # вес подола — из своего клипа (0), а не из дорожек NLA других
        assign(key_db, act, "KEY")
    if passer:
        assign(passer[0], passer[1], "OBJECT")
    N = len(C["poses"]) - 1
    paths = []
    for i in range(nfr):
        f = round(i * N / nfr) if C["loop"] else round(i * N / (nfr - 1))
        sc.frame_set(f)
        t, cx, cz = C["carrier"][f]
        arm_ob.location = (cx, -cz, 0.0)
        if passer:
            px, pz = C["plan"].passer(t)
            passer[0].location = (px, -pz, 0.0)
        p = "%s_%02d.png" % (prefix, i)
        if view == "side":
            g.render_png(p, target=target, half_width=half, az=70.0, el=6.0, fov=30.0, res=(340, 420),
                         engine="eevee", samples=16, sun_dir=(0.35, -0.6, 0.72))
        else:
            g.render_png(p, target=target, half_width=half, az=35.0, el=55.0, fov=30.0, res=(400, 400),
                         engine="eevee", samples=16)
        paths.append(p)
    return paths


def man_previews(ctx, got, tmp_dir, previews_dir, frames_side=8):
    """Ленты meet_*.png: тропа со следами и полосками через 25 см, встречный идёт мимо. После себя всё убирает:
    тропу, следы, встречного и его действие; видимость ноши и ручной ноши — как была; arm_ob — в начало координат."""
    arm_ob, key_db = ctx["arm_ob"], ctx.get("key_db")
    entries = {n: c["check"] for n, c in got["clips"].items()}
    acts = {n: c["act"] for n, c in got["clips"].items()}
    os.makedirs(previews_dir, exist_ok=True)
    tmp = os.path.join(tmp_dir, "meet_frames")
    os.makedirs(tmp, exist_ok=True)
    keep_obs = list(ctx.get("prop_obs", {}).items()) + list(ctx.get("hand_obs", {}).items())
    saved = {ob.name: ob.hide_render for _, ob in keep_obs}
    mk = bpy.data.objects.get("marks")             # полоски ходьбы из clips.py: у меня своя тропа
    mk_saved = mk.hide_render if mk is not None else None
    if mk is not None:
        mk.hide_render = True
    made, new_obs = {}, [path_object()]
    marks = {}
    for i, (n, C) in enumerate(entries.items()):
        if C["kind"] == "yield":
            marks[n] = prints_object("meet_prints_%d" % i, C["events"])
            new_obs.append(marks[n])
    hgt = ctx.get("height", S.REF_H)               # встречный — то же тело в том же росте
    pob, _ = S.build_armature("meet_passer", hgt)  # встречный: ходьба поля навстречу, рядом с уступающим — в t_meet
    pkids = [B.make_object(mb, pob, ctx["mat"]) for mb in ctx["parts"].values()]
    Pf = G.walk_params("field", hgt)
    Pf.update((ctx.get("walk_over") or {}).get("field", {}))
    Wf = G.Walk(Pf)
    nmax = max(len(C["poses"]) for C in entries.values())
    pact = ctx["bake"](pob, "meet_passer_walk", [Wf.pose(0.25 + f / (FPS * Pf["T"]))[0] for f in range(nmax)])
    pob.rotation_euler = (0.0, 0.0, math.pi)
    jobs = [("anm_meet_yield_r", "meet_yield_r_side", "side", frames_side, (-0.2, -0.6, 0.85), 1.35, True),
            ("anm_meet_yield_r", "meet_yield_r_game", "game", 6, (-0.2, -0.6, 0.45), 1.6, True),
            ("anm_walk_field_pass_l-loop", "meet_pass_l_game", "game", 6, (0.0, -0.7, 0.5), 1.3, False),
            ("anm_meet_yield_sack_r", "meet_yield_sack_r_game", "game", 6, (-0.2, -0.6, 0.45), 1.6, True),
            ("anm_meet_yield_spot_r", "meet_yield_spot_r_game", "game", 6, (-0.2, -0.6, 0.45), 1.6, True)]
    try:
        for n, short, view, nfr, target, half, with_passer in jobs:
            if n not in entries:
                continue
            C = entries[n]
            for key, ob in ctx.get("prop_obs", {}).items():
                ob.hide_render = key != C["load"]
            for ob in ctx.get("hand_obs", {}).values():
                ob.hide_render = True
            for o in pkids:
                o.hide_render = not with_passer
            for m_, ob in marks.items():
                ob.hide_render = m_ != n
            ps = render_clip(C, acts[n], arm_ob, key_db, (pob, pact) if with_passer else None,
                             os.path.join(tmp, short), view, nfr, target, half)
            out = os.path.join(previews_dir, short + ".png")
            g.compose_png(ps, nfr, out)
            made[short] = out
    finally:
        for ob in pkids + [pob] + new_obs:
            bpy.data.objects.remove(ob, do_unlink=True)
        bpy.data.actions.remove(pact)
        for _, ob in keep_obs:
            ob.hide_render = saved[ob.name]
        if mk is not None:
            mk.hide_render = mk_saved
        arm_ob.location = (0.0, 0.0, 0.0)
        arm_ob.animation_data.action = None
        if key_db is not None and key_db.animation_data is not None:
            key_db.animation_data.action = None
        shutil.rmtree(tmp, ignore_errors=True)
    return made


# ---------------------------------------------------------------- отдельная проба
def export(path, objs, arm_ob):
    arm_ob.animation_data.action = None
    for pb in arm_ob.pose.bones:
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.location = (0, 0, 0)
    bpy.context.view_layer.update()
    keep = {o.name for o in objs} | {arm_ob.name}
    for o in list(bpy.context.view_layer.objects):
        o.select_set(o.name in keep)
    bpy.context.view_layer.objects.active = arm_ob
    bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=True, export_yup=True,
                              export_cameras=False, export_lights=False, export_normals=True,
                              export_vertex_color="ACTIVE", export_all_vertex_colors=False,
                              export_active_vertex_color_when_no_material=True,
                              export_materials="EXPORT", export_skins=True, export_influence_nb=4,
                              export_animations=True, export_animation_mode="ACTIONS", export_force_sampling=True,
                              export_frame_step=1, export_optimize_animation_size=False, export_def_bones=False,
                              export_extras=False, export_morph=False)
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def repeat_sha(A):
    """Вторая сборка в отдельном Blender, во временную папку: тот же GLB побайтно (в подсадке — со сдвигом позы)."""
    tmp = tempfile.mkdtemp(prefix="meet_repeat_")
    try:
        cmd = [bpy.app.binary_path, "-b", "--python-exit-code", "1", "-P", os.path.abspath(__file__), "--",
               "--out", tmp, "--no-render", "--no-repeat", "--child"] + (["--probe", "--jitter"] if A.probe else [])
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        for line in res.stdout.splitlines():
            if line.startswith("MEET_SHA "):
                return line.split()[1]
        return "нет хэша (код %d)" % res.returncode
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    A = args()
    os.makedirs(A.out, exist_ok=True)
    g.fresh_scene()
    sc = bpy.context.scene
    sc.render.fps = FPS
    sc.render.fps_base = 1.0
    arm_ob, _ = S.build_armature("chr_rig")
    parts = B.build(thigh=1.75 if A.probe else 1.0)          # подсадка: толстое бедро обязано проткнуть подол
    mat = g.make_material("mat_chr_vcol", rough=0.85)
    part_obs = {n: B.make_object(mb, arm_ob, mat) for n, mb in parts.items()}
    objs = list(part_obs.values())
    sack = B.props()["sack"]
    sack.carry = ("UpperChest", L.carry_relation(sack, parts["chr_body"]))   # как в clips.py: полная и без общей сборки
    prop_obs = {"sack": B.make_object(sack.mb, arm_ob, mat)}
    objs.append(prop_obs["sack"])
    ctx = dict(arm_ob=arm_ob, key_db=None, parts=parts, part_obs=part_obs, props={"sack": sack}, prop_obs=prop_obs,
               hand_obs={}, mat=mat, probe=A.probe, bake=bake, fps=FPS, jitter=A.jitter)
    t1 = time.perf_counter()
    refs = [G.walk_params("field"), dict(G.walk_params("sack"), prop=sack)]   # ходьба для сверки шва (в общей — clips.py)
    for P in refs:
        W = G.Walk(P)
        N = P["frames"]
        poses = [W.pose(f / N)[0] for f in range(N + 1)]
        poses[N] = poses[0]
        bake(arm_ob, P["name"] + "-loop", poses)
    got = man_clips(ctx)
    t2 = time.perf_counter()
    glb = os.path.join(A.out, "chr_meet_test.glb")
    sha = export(glb, objs, arm_ob)
    t3 = time.perf_counter()
    if A.child:
        print("MEET_SHA", sha)
        return
    chk = man_check(glb, got)
    t4 = time.perf_counter()
    rep = None if A.no_repeat else repeat_sha(A)
    t5 = time.perf_counter()
    stats = dict(note="встречные на тропе: уступка (узко, уже 1,2 м) и проход плечом (от 1,2 м); механика 13.5",
                 rules=got["json"], clips={n: c["json"] for n, c in got["clips"].items()},
                 reference_clips=[P["name"] + "-loop" for P in refs],
                 checks=dict(clips=chk, repeat=dict(sha256=sha, second_build=rep, ok=(rep == sha) if rep else None)),
                 glb=dict(bytes=os.path.getsize(glb), sha256=sha),
                 seconds=dict(clips=round(t2 - t1, 2), export=round(t3 - t2, 2), check=round(t4 - t3, 2),
                              repeat=round(t5 - t4, 2)))
    bad = {n: [k for k, ok in c["checks"].items() if not ok] for n, c in chk.items() if c["verdict"] != "в норме"}
    if rep is not None and rep != sha:
        bad["repeat"] = ["repeat"]
    if not A.no_render and not bad and not A.probe:
        t6 = time.perf_counter()
        stats["previews"] = sorted(man_previews(ctx, got, A.out, A.previews, 8))
        stats["seconds"]["render"] = round(time.perf_counter() - t6, 2)
    stats["seconds"]["total_in_blender"] = round(time.perf_counter() - T0, 2)
    with open(os.path.join(A.out, "chr_meet_test.json"), "w") as fh:
        json.dump(stats, fh, indent=1, ensure_ascii=False)
    short = {n: {k: v for k, v in c.items() if k not in ("checks", "bone_speed_max_bone", "seam_against")} | {"bad": bad.get(n, [])}
             for n, c in chk.items()}
    print("MEET", json.dumps(dict(clips=short, repeat=stats["checks"]["repeat"], seconds=stats["seconds"]), ensure_ascii=False))
    if A.probe:
        keys = sorted({k for c in chk.values() for k in c["checks"]} | {"repeat"})
        caught = {k: [n for n, c in chk.items() if not c["checks"].get(k, True)] for k in keys}
        caught["repeat"] = ["вторая сборка"] if rep is not None and rep != sha else []
        missed = [k for k, v in caught.items() if not v]
        if missed:
            raise SystemExit("подсадка не поймана проверками: " + ", ".join(missed))
        print("PROBE поймана всеми проверками:", json.dumps(caught, ensure_ascii=False))
    elif bad:
        raise SystemExit("проверка: мимо — " + json.dumps(bad, ensure_ascii=False))


if __name__ == "__main__":        # blender -P запускает как главный; clips.py берёт только man_clips, man_check, man_previews
    main()
