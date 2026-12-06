"""Сборка и проверки клипов «бревно вдвоём»: anm_logpair_wait-loop, anm_logpair_lift, anm_logpair_walk-loop,
anm_logpair_lower (заявка 2026-11-30-аниматор-бревно-вдвоём.md, ответ клиента о двух Prop).

Запуск из корня проекта:
  blender -b --python-exit-code 1 -P art/anim/logpair_build.py -- --out art/anim/out --previews art/anim/previews
  ... --no-render              без лент кадров
  ... --probe --out <врем.>    подсадка: каждая проверка обязана сказать «мимо» хотя бы раз
Пишет:
  <out>/chr_logpair_test.glb   — тело, скелет 24 кости, 4 клипа 30 к/с; бревна в файле нет: его рисует окно по двум Prop;
  <out>/chr_logpair_test.json  — pair_distance_m, события taken и laid с prop_from_root, числа проверок, хэш файла;
  <out>/chr_logpair_test_build.json — время сборки;
  <previews>/logpair_<клип>_side.png и _game.png — двое с бревном: сбоку (справа, где бревно) и с камеры игры (55°).
Сборка падает с кодом 1, если любая проверка сказала «мимо» (с --probe — если какую-то подсадку не поймали).

Договор с clips.py (общий chr_man.glb): man_clips(ctx) -> got — позы и бейк на ctx["arm_ob"] (вес ключа подола 0 явно),
данные проверок и записи для chr_man.json; man_check(glb_path, got) — проверки по готовому общему GLB;
man_previews(ctx, got, tmp_dir, previews_dir, frames_side) — ленты logpair_*.png, второй скелет и бревно убираются.
Отдельная сборка (main) идёт через те же три функции.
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
import gait as G  # noqa: E402
import glbread as R  # noqa: E402
import guard as GD  # noqa: E402
import lift as L  # noqa: E402
import logpair as LP  # noqa: E402
import skel as S  # noqa: E402
import vgeo as g  # noqa: E402

T0 = time.perf_counter()
LOG_PEN_MM = 15.0       # тело не входит в бревно глубже (кроме кистей на хвате)
HAND_MM = 5.0           # запястье у хвата на бревне
SWAP_MM, SWAP_DEG = 1.0, 0.5    # в миг подмены ось на высоте радиуса ± 1 мм, ось бревна горизонтальна
STATIC_MM = 0.5         # по ту сторону подмены Prop стоит
REST_MM = 5.0           # бревно на плече не висит: в каждом кадре на плече зазор до тела не больше этого
LOOP_EPS = 1e-5         # первый и последний кадр петли
WALK_COM_MM = 30.0      # ходьба: центр масс с половиной бревна над опорой — как без ноши, ± 3 см (вбок и вперёд)
BAL_MM = 0.0            # стоя: центр масс над опорой с запасом не меньше
LIFT_BAL_MM = 3.0       # подбор подъёма (не порог): запас ниже этого — таз левее, пока не станет этим (мужчина 1,70 — 5,8)
NAMES = dict(wait="anm_logpair_wait-loop", lift="anm_logpair_lift", walk="anm_logpair_walk-loop",
             lower="anm_logpair_lower")


def args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="art/anim/out")
    ap.add_argument("--previews", default="art/anim/previews")
    ap.add_argument("--no-render", action="store_true")
    ap.add_argument("--probe", action="store_true")
    return ap.parse_args(g.script_args())


# ---------------------------------------------------------------- клипы
def copy_pose(ps):
    out = S.Pose(ps.h)
    out.G = {b: m.copy() for b, m in ps.G.items()}
    out.hips_pos, out.prop_pos = ps.hips_pos.copy(), ps.prop_pos.copy()
    return out


def free_of(hold):
    """Стороны со свободной рукой: кисть не держит бревно (hold[кисть] is None)."""
    return {sd for sd, hn in ((+1, "LeftHand"), (-1, "RightHand")) if hold.get(hn) is None}


def compute(skin, guard=None, height=S.REF_H):
    """Позы четырёх клипов для роста height: мужчина в масштабе — стойка, путь бревна, хваты и посадка ×рост/1,70."""
    k = height / S.REF_H
    ref = LP.field_reference(height)
    xb, ycar, hr = LP.solve_walk(skin, ref, height=height)
    c_loc = LP.carry_local(ycar, height)
    P = LP.pair_walk_params(xb, c_loc, hr, height)
    W = LP.PairWalk(P)
    wp, wi = LP.walk_cycle(W)
    wp[-1], wi[-1] = wp[0], wi[0]
    grip_r = LP.wrist_of(*LP.grip(*LP.carry_grip(k)), k)
    rig = LP.Rig(height=height)
    wait = LP.Wait(rig)
    wt = [wait.pose(f) for f in range(wait.N + 1)]
    wt[-1] = wt[0]
    lf = LP.PairLift(rig, skin, c_loc, xb, hr)
    lt = [lf.pose(f) for f in range(lf.N + 1)]
    dx, m = 0.0, lift_margin(lt, lf, rig)
    want = LIFT_BAL_MM / 1000
    if m < want:
        # телом легче (ниже ростом) — 78 кг бревна перевешивают к правой ноге: таз дальше от бревна, пока запас не want;
        # секущая — запас почти линеен по сдвигу. У кого запаса хватает (1,70 и выше), подъём не меняется
        d0, m0, d = 0.0, m, 0.01
        for _ in range(6):
            lf = LP.PairLift(rig, skin, c_loc, xb, hr, dx=d)
            lt = [lf.pose(f) for f in range(lf.N + 1)]
            dx, m = d, lift_margin(lt, lf, rig)
            if abs(m - want) < 3e-4 or abs(m - m0) < 1e-9:
                break
            d0, m0, d = d, m, d + (want - m) * (d - d0) / (m - m0)
    gs = {}
    if guard is not None:       # свободная кисть не входит в своё тело (guard.py): рука отходит от полы, бедра, голени
        # шов: ожидание (кадр 0) → подъём (кадр 0); опускание кончается тем же кадром. Конец подъёма — не поза ходьбы
        # (левая рука после бревна висит в осях наклонённого корпуса), его страж правит
        gs["wait"] = guard.solve([p for p, _ in wt], [free_of(h) for _, h in wt], loop=True, pins=(0,))
        gs["lift"] = guard.solve([p for p, _ in lt], [free_of(h) for _, h in lt], pins=(0,))
        gs["walk"] = guard.solve(wp, [{+1}] * len(wp), loop=True)                  # правая держит бревно
    lw = [(copy_pose(p), h) for p, h in reversed(lt)]           # опускание — подъём задом наперёд (те же позы)
    if guard is not None:
        gs["lower"] = gs["lift"]
    fe = int(round(lf.TAKEN * LP.FPS))
    ground = Vector((LP.X_GROUND * k, LP.R_LOG, 0.0))
    C = dict(
        wait=dict(poses=[p for p, _ in wt], hold=[h for _, h in wt], loop=True, v=0.0, rest=[False] * (wait.N + 1),
                  heels=[wait.heels(f) for f in range(wait.N + 1)], static=ground),
        lift=dict(poses=[p for p, _ in lt], hold=[h for _, h in lt], loop=False, v=0.0,
                  rest=[lf.on_shoulder(f / LP.FPS) for f in range(lf.N + 1)], event=dict(type="taken", f=fe),
                  tl=[f / LP.FPS for f in range(lf.N + 1)]),
        walk=dict(poses=wp, hold=[{"RightHand": grip_r, "LeftHand": None}] * len(wp), loop=True, v=P["v"],
                  rest=[True] * len(wp), infos=wi),
        lower=dict(poses=[p for p, _ in lw], hold=[h for _, h in lw], loop=False, v=0.0,
                   rest=[lf.on_shoulder((lf.N - f) / LP.FPS) for f in range(lf.N + 1)],
                   event=dict(type="laid", f=lf.N - fe), tl=[(lf.N - f) / LP.FPS for f in range(lf.N + 1)]),
    )
    for k, st in gs.items():
        C[k]["guard"] = st
    meta = dict(ref=ref, x_bias=xb, head_roll=hr, carry_y=ycar, c_loc=c_loc, P=P, W=W, rig=rig, lf=lf, ground=ground,
                lift_dx=dx)
    return C, meta


def set_events(C, meta):
    ev_pos = CL.mat_json(Matrix.Translation(meta["ground"]))
    for key in ("lift", "lower"):
        e = C[key]["event"]
        e.update(t=round(e["f"] / LP.FPS, 4), frame=e["f"], prop_from_root=ev_pos)


def digest(C):
    """Отпечаток поз всех клипов: повороты и сдвиги костей по кадрам — ровно то, что ляжет в дорожки."""
    h = hashlib.sha256()
    for k in sorted(C):
        for ps in C[k]["poses"]:
            for b, (q, t) in sorted(ps.locals().items()):
                h.update(np.array(list(q) + list(t), dtype=np.float64).tobytes())
    return h.hexdigest()


def prepare(skin, probe_on, guard=None, height=S.REF_H):
    """Позы, события, (подсадка), равновесие и повтор: второй расчёт с нуля обязан дать побайтно те же позы."""
    C, meta = compute(skin, guard, height)
    set_events(C, meta)
    d1 = digest(C)
    if probe_on:
        probe(C, meta)
    bal, bal_ok = balance(C, meta)
    C2, _ = compute(skin, guard, height)
    if probe_on:                                                 # подсадка повтора: таз на 0,1 мм в одном кадре
        ps = C2["wait"]["poses"][5]
        ps.hips_pos = ps.hips_pos + Vector((0, 0.0001, 0))
    return C, meta, bal, bal_ok, digest(C2) == d1


def probe(C, meta):
    """Порча поз после расчёта (руки и ноги не догоняют) — каждая проверка обязана её поймать."""
    up = lambda ps, d: ps.set_prop(Matrix.Translation(d) @ ps.prop_world())     # noqa: E731
    wt = C["wait"]["poses"]
    N = len(wt) - 1
    for f, ps in enumerate(wt[:N]):
        u = f / N
        if 0.2 < u < 0.5:                                        # стопа едет
            ps.hips_pos = ps.hips_pos + Vector((0, 0, 0.02 * math.sin(math.pi * (u - 0.2) / 0.3)))
        if 0.6 < u < 0.7:                                        # стопа в земле
            ps.hips_pos = ps.hips_pos - Vector((0, 0.02, 0))
        if 0.75 < u < 0.85:                                      # человек висит на 2 см над землёй: опоры нет
            ps.hips_pos = ps.hips_pos + Vector((0, 0.02, 0))
        if f == N // 3:                                          # переворот кости
            ps.G["LeftLowerArm"] = ps.G["LeftLowerArm"] @ G.Ry(120.0)
    wk = C["walk"]["poses"]
    N = len(wk) - 1
    wk[N] = meta["W"].pose(1.0 - 0.3 / N)[0]                     # шов петли
    for f, ps in enumerate(wk[:N]):
        u = f / N
        if 0.6 < u < 0.8:
            up(ps, (0, -0.04, 0))                                # бревно вдавлено в плечо на 4 см
        if 0.2 < u < 0.3:
            up(ps, (0, 0.03, 0))                                 # бревно висит над плечом
    te = C["lift"]["event"]["f"]
    for f, ps in enumerate(C["lift"]["poses"]):
        if f == te:
            up(ps, (0, 0.02, 0))                                 # в миг «взяли» на 2 см выше
        elif f in (te - 3, te - 4):
            up(ps, (0, -0.03, 0))                                # до «взяли» ушло в землю
        if f in (te + 10, te + 11):                              # кисть мимо хвата
            ps.G["RightLowerArm"] = ps.G["RightLowerArm"] @ G.Rx(6.0)
        if 2.95 < f / LP.FPS < 3.15:                             # бревно отнесено на 45 см вправо
            up(ps, (-0.45, 0, 0))


# ---------------------------------------------------------------- равновесие (по позам)
def lift_margin(lt, lf, rig):
    """Наименьший запас равновесия подъёма (м) по всем окнам — как balance(), до стража рук; lt — (поза, хват)."""
    half, poly, m = LP.LogHalf(), rig.support(), 9.0
    for f, (ps, _) in enumerate(lt):
        free = window(f / LP.FPS, lf) == "free"
        c = L.total_com(ps, None if free else half, None if free else ps.prop_world())
        m = min(m, L.support_margin(poly, c.x, c.z))
    return m


def window(tl, lf):
    """Окно равновесия по времени подъёма: free — тело; ground — руки на бревне, оно ещё на земле; loaded — тело и 78 кг;
    heave — рывок на плечо. Проверяются все (ground и heave — с полным весом)."""
    if tl < lf.REACH[1] - 1e-9:
        return "free"
    if tl <= lf.TAKEN + 1e-9:
        return "ground"
    if lf.HOLD < tl < lf.LAND:
        return "heave"
    return "loaded"


def balance(C, meta):
    rig, lf = meta["rig"], meta["lf"]
    half = LP.LogHalf()
    out, ok = {}, {}
    m = []
    for ps, (hl, hr) in zip(C["wait"]["poses"], C["wait"]["heels"]):
        c = L.total_com(ps)
        m.append(L.support_margin(rig.support(hl, hr), c.x, c.z))
    out["wait"] = dict(free_min_mm=round(1000 * min(m), 1))
    ok["wait"] = min(m) * 1000 >= BAL_MM
    poly = rig.support()
    for key in ("lift", "lower"):
        acc = dict(free=[], ground=[], loaded=[], heave=[])
        lat = []
        for ps, tl in zip(C[key]["poses"], C[key]["tl"]):
            w = window(tl, lf)
            c = L.total_com(ps, None if w == "free" else half, None if w == "free" else ps.prop_world())
            acc[w].append(L.support_margin(poly, c.x, c.z))
            if w == "loaded":
                lat.append(c.x)
        r = {k + "_min_mm": (round(1000 * min(v), 1) if v else None) for k, v in acc.items()}
        r["loaded_com_x_min_m"] = round(min(lat), 4)
        r["windows"] = ("free — тело; ground — руки на бревне, бревно ещё на земле (вес считаем полным); loaded — 78 кг в "
                        "руках и на плече; heave — рывок на плечо. Исключения допустимы для ground и heave, но проверка "
                        "берёт все окна")
        out[key] = r
        ok[key] = all(v is None or v >= BAL_MM for k, v in r.items() if k.endswith("_min_mm"))
    dx, dz = LP.walk_com(C["walk"]["poses"], C["walk"]["infos"], meta["P"]["prop"])
    rx, rz = meta["ref"]
    out["walk"] = dict(side_mm=round(1000 * dx, 1), ahead_mm=round(1000 * dz, 1), field_side_mm=round(1000 * rx, 1),
                       field_ahead_mm=round(1000 * rz, 1), diff_side_mm=round(1000 * (dx - rx), 1),
                       diff_ahead_mm=round(1000 * (dz - rz), 1))
    ok["walk"] = abs(dx - rx) * 1000 <= WALK_COM_MM and abs(dz - rz) * 1000 <= WALK_COM_MM
    return out, ok


# ---------------------------------------------------------------- проверки бревна по готовому GLB
def check_log(path, clips):
    gl = R.GLB(path)
    names = gl.names()
    anims = gl.animations()
    nodes = [names.index(n) for n in ("chr_body", "chr_hair", "chr_beard")]
    W0 = R.world_mats(gl)
    dom = []
    for nd in nodes:
        sk = gl.js["skins"][gl.js["nodes"][nd]["skin"]]
        jn = [names[j] for j in sk["joints"]]
        _, _, J0, Wt0 = R.skinned_positions(gl, nd, W0)
        dom += [jn[J0[i, int(np.argmax(Wt0[i]))]] for i in range(len(J0))]
    dom = np.array(dom)
    ip = names.index("Prop")
    out = {}
    for key, c in clips.items():
        an = anims[c["anim"]]
        times = sorted(set(float(t) for ch in an.values() for v in ch.values() for t in v[0]))
        pp, pen, pen_f, pen_b, hand, rest, rest_f = [], 0.0, None, None, 0.0, -9.0, None
        for fi, t in enumerate(times):
            W = R.world_mats(gl, an, t)
            pts = np.concatenate([R.skinned_positions(gl, nd, W)[0] for nd in nodes])
            Mp = W[ip]
            p = Mp[:3, 3].copy()
            pp.append((p, Mp[:3, 2] / np.linalg.norm(Mp[:3, 2])))
            keep = np.ones(len(pts), bool)
            for h, wl in c["hold"][fi].items():
                if wl is None:
                    continue
                keep &= dom != h
                want = Mp[:3, :3] @ np.array(wl) + p
                hand = max(hand, float(np.linalg.norm(W[names.index(h)][:3, 3] - want)))
            gap = LP.log_gap(pts[keep], p)
            i = int(np.argmin(gap))
            if -gap[i] > pen:
                pen, pen_f, pen_b = float(-gap[i]), fi, str(dom[keep][i])
            if c["rest"][fi] and gap[i] > rest:
                rest, rest_f = float(gap[i]), fi
        r = dict(log_body_penetration_max_mm=round(1000 * pen, 1), log_body_penetration_frame=pen_f,
                 log_body_penetration_bone=pen_b, hand_to_grip_max_mm=round(1000 * hand, 2))
        ok = dict(log_pen=pen * 1000 <= LOG_PEN_MM, hands=hand * 1000 <= HAND_MM)
        if any(c["rest"]):
            r.update(rest_gap_max_mm=round(1000 * rest, 1), rest_gap_frame=rest_f)
            ok["rest"] = rest * 1000 <= REST_MM
        tilt = max(math.degrees(math.asin(min(1.0, abs(float(z[1]))))) for _, z in pp)
        if "event" in c:
            fe = c["event"]["f"]
            pe = pp[fe][0]
            side = range(0, fe + 1) if c["event"]["type"] == "taken" else range(fe, len(pp))
            still = max(float(np.linalg.norm(pp[f][0] - pe)) for f in side)
            pj = np.array(c["event"]["prop_from_root"]["pos"])
            r.update(swap_frame=fe, swap_axis_height_err_mm=round(1000 * (float(pe[1]) - LP.R_LOG), 3),
                     swap_static_mm=round(1000 * still, 3), swap_json_vs_glb_mm=round(1000 * float(np.linalg.norm(pe - pj)), 3),
                     log_axis_tilt_max_deg=round(tilt, 3))
            ok["swap"] = (abs(float(pe[1]) - LP.R_LOG) * 1000 <= SWAP_MM and still * 1000 <= STATIC_MM
                          and r["swap_json_vs_glb_mm"] <= 0.5 and tilt <= SWAP_DEG)
        if "static" in c:
            gp = np.array(c["static"])
            still = max(float(np.linalg.norm(p - gp)) for p, _ in pp)
            r.update(prop_on_ground_max_mm=round(1000 * still, 3), log_axis_tilt_max_deg=round(tilt, 3))
            ok["swap"] = still * 1000 <= STATIC_MM and tilt <= SWAP_DEG
        r["checks"] = ok
        out[key] = r
    return out


# ---------------------------------------------------------------- договор с clips.py
NEXT = {NAMES["wait"]: NAMES["lift"], NAMES["lift"]: NAMES["walk"], NAMES["walk"]: NAMES["lower"],
        NAMES["lower"]: "anm_stand-loop"}
PLAYBACK = dict(
    wait="играть по кругу, пока не придёт второй; Prop стоит на оси лежащего бревна — там же, где на taken",
    lift="играть ×1 обоим разом; игра ставит двоих так, чтобы Root + prop_from_root каждого пришёлся на его точку "
         "лежащего бревна; на taken бревно переходит на две точки Prop",
    walk="скорость клипа = v / (1,26 · рост/1,70); у двоих одна фаза, второй — позади первого на pair_distance_m",
    lower="играть ×1 обоим разом; на laid бревно — снова модель игры на земле, где точки Prop")
PROP_TRACK = ("Prop — точка этого носильщика на оси бревна, поворот как у Root (ось бревна — +Z клипа); сетки бревна "
              "в файле нет — окно ставит бревно серединой между Prop двоих")


def clip_json(k, c, meta, bal):
    N = len(c["poses"]) - 1
    j = dict(name=NAMES[k], frames=N, fps=LP.FPS, duration_s=round(N / LP.FPS, 4), speed_mps=c["v"], loop=c["loop"],
             load="log_pair", skirt_key_weight=0.0, prop_track=PROP_TRACK, next_clip=NEXT[NAMES[k]],
             playback_rule=PLAYBACK[k], balance_margin_mm=bal)
    if "guard" in c:            # страж кисти (guard.py): худший запас до и после, мм; наибольший отвод руки, °
        j["hands_guard"] = c["guard"]
    if k == "walk":
        W, P = meta["W"], meta["P"]
        j.update(step_m=round(P["step"], 4), stride_m=round(P["stride"], 4), cadence_steps_per_min=round(120.0 / P["T"], 1),
                 phase_convention="фаза 0 — удар левой пятки, 0,5 — удар правой; клип на месте, вперёд — +Z glTF",
                 events=CL.events_of(W, P), gait=CL.diag(W, c["poses"], c["infos"], P))
    else:
        j.update(phase_convention="стопы на месте; вперёд — +Z glTF",
                 events=[dict(type=c["event"]["type"], t=c["event"]["t"], frame=c["event"]["frame"],
                              prop_from_root=c["event"]["prop_from_root"])] if "event" in c else [])
    return j


def section_json(meta, skin):
    lf, rs, W = meta["lf"], meta["rig"].stats, meta["W"]
    k = meta["rig"].k                                  # рост/1,70: стойка, посадка и хват — в масштабе человека
    st = lambda s: [round(s[0] * k, 4), round(s[1] * k, 4), s[2]]     # noqa: E731
    ev = {NAMES[k]: dict(type=t, t=round(f / LP.FPS, 4), frame=f, prop_from_root=CL.mat_json(Matrix.Translation(meta["ground"])))
          for k, t, f in (("lift", "taken", int(round(lf.TAKEN * LP.FPS))), ("lower", "laid", lf.N - int(round(lf.TAKEN * LP.FPS))))}
    return dict(
        pair_distance_m=LP.PAIR_D,
        log=dict(length_m=LP.L_LOG, radius_m=LP.R_LOG, held_from_ends_m=LP.END_OFF, half_mass_kg=LP.HALF_MASS,
                 model="game/art/models/bld_log_carry.glb (окно)", prop=PROP_TRACK,
                 pair_rule="оба играют одни и те же клипы в одной фазе; второй — позади первого на pair_distance_m по "
                           "пути; сдвиг фазы между двоими 0",
                 ground_axis_from_root=[round(x, 4) for x in meta["ground"]]),
        events=ev, next_clip=NEXT, playback=PLAYBACK,
        solve=dict(pelvis_left_of_feet_m=round(meta["x_bias"], 4), lift_pelvis_left_extra_m=round(meta["lift_dx"] * k, 4), head_roll_left_deg=round(meta["head_roll"], 2),
                   carry_axis_y_rest_m=round(meta["carry_y"], 4), carry_axis_rest_xz_m=[round(x * k, 4) for x in LP.CARRY_XZ],
                   carry_in_RightShoulder=[round(x, 5) for x in meta["c_loc"]],
                   right_grip_carry=dict(angle_deg=LP.CARRY_GRIP[0], along_m=round(LP.CARRY_GRIP[1] * k, 4)),
                   stance=dict(left=st(LP.STANCE[1]), right=st(LP.STANCE[-1]), pelvis_ahead_of_ankles_m=round(LP.HZ0 * k, 4)),
                   lift_arc={kk: round(v, 4) for kk, v in lf.arc.items()},
                   walk_reach_margin_mm=round(1000 * getattr(W, "reach", 0.0), 1), walk_gap_min_mm=LP.walk_contacts(W, skin),
                   rig=dict(knee_max_deg=round(rs["knee_max"], 1), ankle_dorsi_max_deg=round(rs["dorsi_max"], 1),
                            leg_margin_min_mm=round(1000 * rs["leg_margin_min"], 2),
                            elbow_flex_max_deg=round(rs["elbow_max"], 1))))


def man_clips(ctx):
    """clips.py -> позы четырёх клипов и бейк на ctx["arm_ob"] через ctx["bake"] (вес ключа подола 0 — явно).
    Новых сеток не добавляет: бревно рисует окно. -> got: clips={имя: act, check, json}, json — раздел chr_man.json."""
    t0 = time.perf_counter()
    parts = ctx["parts"]
    H = ctx.get("height", S.REF_H)                               # рост: кожа, стойка и подбор — человека
    skin = LP.Skin([parts["chr_body"], parts["chr_hair"], parts["chr_beard"]], H)
    guard = GD.Guard(ctx.get("guard_body", parts["chr_body"]), H)     # без подсадки
    C, meta, bal, bal_ok, repeat_ok = prepare(skin, bool(ctx.get("probe")), guard, height=H)
    out = {}
    for k, c in C.items():
        name = NAMES[k]
        act = ctx["bake"](ctx["arm_ob"], name, c["poses"], ctx.get("key_db"), 0.0)
        chk = dict(P=dict(fps=LP.FPS, v=c["v"], frames=len(c["poses"]) - 1), anim=name, loop=c["loop"], v=c["v"],
                   hold=c["hold"], rest=c["rest"], balance=bal[k], balance_ok=bal_ok[k], repeat_ok=repeat_ok)
        if "event" in c:
            chk["event"] = c["event"]
        if "static" in c:
            chk["static"] = [float(x) for x in c["static"]]
        out[name] = dict(act=act, check=chk, json=clip_json(k, c, meta, bal[k]))
    return dict(clips=out, json=section_json(meta, skin), seconds=round(time.perf_counter() - t0, 2))


def man_check(glb_path, got):
    """Проверки по готовому GLB (общему или отдельному): шаг, провал, подол, переворот, шов (clips.check_glb), тело в
    бревне, кисти, подмена, бревно на плече (check_log), равновесие и повтор (по позам). -> {имя: ..., checks, verdict}"""
    cl = {n: gc["check"] for n, gc in got["clips"].items()}
    ccl = {n: dict(P=c["P"], anim=c["anim"], loop=c["loop"], load=None, balance=c["balance"], balance_ok=c["balance_ok"])
           for n, c in cl.items()}
    chk = CL.check_glb(glb_path, ccl, {})
    lg = check_log(glb_path, cl)
    out = {}
    for n, c in cl.items():
        r = chk["clips"][n]
        r.update({k: v for k, v in lg[n].items() if k != "checks"})
        r["checks"].update(lg[n]["checks"])
        r["checks"]["repeat"] = c["repeat_ok"]
        r["verdict"] = "в норме" if all(r["checks"].values()) else "мимо"
        out[n] = r
    return out


def _assign(owner, act, kind):
    if owner.animation_data is None:
        owner.animation_data_create()
    owner.animation_data.action = act
    try:
        for sl in act.slots:
            if sl.target_id_type == kind:
                owner.animation_data.action_slot = sl
    except AttributeError:
        pass


def log_object():
    """Бревно для превью: цилиндр 6 м, R 0,12, ось вдоль хода (в Blender — Y)."""
    n = 18
    vs = [(LP.R_LOG * math.cos(2 * math.pi * j / n), y, LP.R_LOG * math.sin(2 * math.pi * j / n))
          for y in (-LP.L_LOG / 2, LP.L_LOG / 2) for j in range(n)]
    fs = [(j, (j + 1) % n, n + (j + 1) % n, n + j) for j in range(n)] + [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))]
    me = bpy.data.meshes.new("log_preview")
    me.from_pydata(vs, [], fs)
    me.polygons.foreach_set("use_smooth", [True] * n + [False, False])
    m = bpy.data.materials.new("mat_log_preview")
    try:
        m.use_nodes = True
    except Exception:
        pass
    c = B.lin(B.PROP_COL["bark"])
    m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (c[0], c[1], c[2], 1)
    me.materials.append(m)
    ob = bpy.data.objects.new("log_preview", me)
    bpy.context.scene.collection.objects.link(ob)
    return ob, m


def man_previews(ctx, got, tmp_dir, previews_dir, frames_side=8):
    """Ленты logpair_<клип>_side/_game.png: двое (второй позади на pair_distance_m) и бревно-цилиндр между их Prop.
    Ноши и ручная ноша на время спрятаны; второй скелет и бревно после себя убираются, действия возвращаются."""
    sc = bpy.context.scene
    arm_ob, key_db = ctx["arm_ob"], ctx.get("key_db")
    others = list(ctx.get("prop_obs", {}).values()) + list(ctx.get("hand_obs", {}).values())
    was_hidden = [(o, o.hide_render) for o in others]
    ad = arm_ob.animation_data
    was_act = (ad.action, getattr(ad, "action_slot", None)) if ad is not None else (None, None)
    was_key = key_db.animation_data.action if key_db is not None and key_db.animation_data is not None else None
    marks = bpy.data.objects.get("marks") or CL.ground_marks()
    was_marks = marks.hide_render
    arm2, _ = S.build_armature("chr_rig2")
    arm2.location = (0.0, LP.PAIR_D, 0.0)          # второй позади (вперёд — −Y в Blender) ровно на расстоянии точек
    objs2 = [B.make_object(mb, arm2, ctx["mat"]) for mb in ctx["parts"].values()]
    log, log_mat = log_object()
    res = {}
    try:
        for o in others:
            o.hide_render = True
        marks.hide_render = False
        for name, gc in got["clips"].items():
            act, c = gc["act"], gc["check"]
            _assign(arm_ob, act, "OBJECT")
            _assign(arm2, act, "OBJECT")
            if key_db is not None:
                _assign(key_db, act, "KEY")
            N = c["P"]["frames"]
            short = name.replace("anm_", "").replace("-loop", "")
            for view, nfr, cols in (("side", frames_side, 4), ("game", 6, 3)):
                paths = []
                for i in range(nfr):
                    f = round(i * N / nfr) if c["loop"] else round(i * N / (nfr - 1))
                    sc.frame_set(f)
                    marks.location.y = (c["v"] * f / LP.FPS) % 0.25
                    dg = bpy.context.evaluated_depsgraph_get()
                    pp = [a.matrix_world @ a.evaluated_get(dg).pose.bones["Prop"].head for a in (arm_ob, arm2)]
                    log.location = (pp[0] + pp[1]) / 2
                    p = os.path.join(tmp_dir, "%s_%s_%02d.png" % (short, view, i))
                    if view == "side":
                        g.render_png(p, target=(0, LP.PAIR_D / 2, 0.80), half_width=3.5, az=-90.0, el=4.0, fov=30.0,
                                     res=(720, 380), engine="eevee", samples=16, sun_dir=(-0.35, -0.6, 0.72))
                    else:
                        g.render_png(p, target=(0, LP.PAIR_D / 2, 0.55), half_width=3.1, az=-35.0, el=55.0, fov=30.0,
                                     res=(560, 420), engine="eevee", samples=16)
                    paths.append(p)
                out = os.path.join(previews_dir, "%s_%s.png" % (short, view))
                g.compose_png(paths, cols, out)
                res["%s_%s" % (short, view)] = out
    finally:
        for o in objs2 + [log]:
            me = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            bpy.data.meshes.remove(me)
        bpy.data.materials.remove(log_mat)
        arm_data = arm2.data
        bpy.data.objects.remove(arm2, do_unlink=True)
        bpy.data.armatures.remove(arm_data)
        for o, h in was_hidden:
            o.hide_render = h
        marks.hide_render = was_marks
        if ad is not None:
            ad.action = was_act[0]
            if was_act[1] is not None:
                try:
                    ad.action_slot = was_act[1]
                except Exception:
                    pass
        if key_db is not None and key_db.animation_data is not None:
            key_db.animation_data.action = was_key
    return res


# ---------------------------------------------------------------- отдельная сборка chr_logpair_test.glb
def export(arm_ob, objs, path):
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
        return fh.read()


def main():
    A = args()
    os.makedirs(A.out, exist_ok=True)
    g.fresh_scene()
    sc = bpy.context.scene
    sc.render.fps, sc.render.fps_base = 30, 1.0
    arm_ob, _ = S.build_armature("chr_rig")
    parts = B.build(thigh=1.75 if A.probe else 1.0)          # подсадка: толстое бедро обязано проткнуть подол
    mat = g.make_material("mat_chr_vcol", rough=0.85)
    part_obs = {n: B.make_object(mb, arm_ob, mat) for n, mb in parts.items()}
    ctx = dict(arm_ob=arm_ob, key_db=None, parts=parts, part_obs=part_obs, props={}, prop_obs={}, hand_obs={}, mat=mat,
               probe=A.probe, bake=CL.bake, fps=LP.FPS)
    got = man_clips(ctx)
    t2 = time.perf_counter()
    glb = os.path.join(A.out, "chr_logpair_test.glb")
    data = export(arm_ob, list(part_obs.values()), glb)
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
    with open(os.path.join(A.out, "chr_logpair_test.json"), "w") as fh:
        json.dump(doc, fh, indent=1, ensure_ascii=False)
    with open(os.path.join(A.out, "chr_logpair_test_build.json"), "w") as fh:
        json.dump(dict(seconds=secs, glb_sha256=sha), fh, indent=1, ensure_ascii=False)
    short = {n: dict(v=r["verdict"], bad=[k for k, ok in r["checks"].items() if not ok], slide=r["slide_max_mm"],
                     sink=r["sink_max_mm"], flip=r["bone_speed_max_deg_s"], pen=r["log_body_penetration_max_mm"],
                     hand=r["hand_to_grip_max_mm"], rest=r.get("rest_gap_max_mm"), bal=got["clips"][n]["check"]["balance"])
             for n, r in res.items()}
    print("LOGPAIR", json.dumps(dict(clips=short, seconds=secs, sha=sha[:16]), ensure_ascii=False))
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
