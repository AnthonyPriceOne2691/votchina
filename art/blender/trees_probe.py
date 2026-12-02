"""Деревья в настоящий рост против камеры игры (крыло моделей, техарт, 29.11.2026).

Слово владельца 29.11: масштаб настоящий — деревья не уменьшаем. Ель 24–30 м, сосна 25–35, берёза
22–30 м (разведка 4 — 01), изба 5,3 м: с камеры игры (55° сверху) дерево закрывает то, что стоит за ним.
Деревня из четырёх готовых изб (GLB из --out, сначала собрать izba.py) в лесу из болванок.
Кадры превью (камера игры):
  1 — лес у изб: стройка расчистила только пятно избы и клетку вокруг (3 м);
  2 — тот же лес, деревья, что закрывают избы и дворы, растворены целиком;
  3 — тот же лес, окно растворения у центра экрана (части деревьев перед точкой взгляда);
  4 — поляна: высокие деревья не ближе --clear м (по умолчанию 12) от изб, у изб кусты кучками;
  5 — камера ближе и ниже (45°), лес у изб; 6 — то же, деревья ближе --cam-fade м (40) к камере растворены.
Числа (art/out/trees_probe.json): доля видимых точек изб и дворов (лучи от камеры к точкам),
сколько деревьев пришлось бы растворять; поляна 3–18 м при четырёх сторонах камеры.

Запуск из корня проекта:
  blender -b --python-exit-code 1 -P art/blender/izba.py -- --seeds 1,2,3 --out art/out --no-render
  blender -b --python-exit-code 1 -P art/blender/trees_probe.py -- --out art/out --previews art/previews
"""
import argparse
import json
import math
import os
import random
import sys
import time

sys.dont_write_bytecode = True   # не писать __pycache__ в art/blender
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _args():
    argv = sys.argv
    return argv[argv.index("--") + 1:] if "--" in argv else []


ap = argparse.ArgumentParser()
ap.add_argument("--out", default="art/out")
ap.add_argument("--previews", default="art/previews")
ap.add_argument("--preview", default="trees_occlusion.png")
ap.add_argument("--seed", type=int, default=7)
ap.add_argument("--res", default="640x360")
ap.add_argument("--fade", type=float, default=0.22, help="непрозрачность растворённого дерева")
ap.add_argument("--clear", type=float, default=12.0, help="поляна: высокие деревья не ближе, м")
ap.add_argument("--cam-fade", dest="cam_fade", type=float, default=40.0,
                help="кадр 6: деревья ближе этого расстояния к камере растворены, м")
ap.add_argument("--no-render", action="store_true")
A = ap.parse_args(_args())
import vgeo as g  # noqa: E402
import vground as vg  # noqa: E402
import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402

TAU = g.TAU
SUN = Vector((-0.45, -0.5, 0.75)).normalized()      # на солнце (как в g.render_png)
RES = tuple(int(x) for x in A.res.split("x"))

from vtrees import KIND  # noqa: E402  болванки деревьев — общий модуль; сборка без листовых карточек (cards=False):
#                         у пробы материал без листа, карточки были бы сплошными шестиугольниками


# ---------------------------------------------------------------- деревня
HOUSES = [("bld_izba_s1.glb", (-8.5, 5.0), 3.0), ("bld_izba_s2.glb", (2.5, 7.5), -4.0),
          ("bld_izba_s3.glb", (11.0, 2.5), 6.0), ("bld_izba_s1.glb", (-2.0, -6.0), -2.0)]
HALF = (3.6, 4.3)    # полуразмеры избы в плане с крыльцом, м (7,05 × 8,36)


def house_dist(x, y):
    """Расстояние от точки до ближайшей избы (до прямоугольника, без учёта поворота)."""
    best = 1e9
    for _, (hx, hy), _ in HOUSES:
        dx = max(0.0, abs(x - hx) - HALF[0])
        dy = max(0.0, abs(y - hy) - HALF[1])
        best = min(best, math.hypot(dx, dy))
    return best


def forest(seed):
    """Большие деревья: дротики с шагом не меньше 4,5 м. Возвращает список (вид, x, y, H)."""
    rng = random.Random(seed)
    pts = []
    for _ in range(9000):
        x, y = rng.uniform(-60, 60), rng.uniform(-50, 75)
        if any((x - a) ** 2 + (y - b) ** 2 < 4.5 ** 2 for _, a, b, _ in pts):
            continue
        d = house_dist(x, y)
        if d < 3.0:                             # стройка расчистила пятно избы и клетку вокруг
            continue
        if d < 10 and rng.random() > 0.22:      # в деревне деревья редки, но есть
            continue
        r = rng.random()
        if r < 0.45:                                 # высоты — разведка 4 — 01 (art/scale.json)
            pts.append(("spruce", x, y, rng.uniform(24, 30)))
        elif r < 0.7:
            pts.append(("pine", x, y, rng.uniform(25, 35)))
        else:
            pts.append(("birch", x, y, rng.uniform(22, 30)))
    return pts


def undergrowth(seed):
    """Подлесок у изб: только кусты 1,2–2,6 м, кучками по 2–4 у стен (2–5 м от избы)."""
    rng = random.Random(seed * 31 + 5)
    pts = []
    for _, (hx, hy), _ in HOUSES:
        for _ in range(rng.randint(2, 3)):
            for _ in range(50):
                a = rng.uniform(0, TAU)
                x, y = hx + math.cos(a) * 7.0, hy + math.sin(a) * 7.5
                if 1.8 <= house_dist(x, y) <= 5.0:
                    break
            for _ in range(rng.randint(2, 4)):
                bx, by = x + rng.uniform(-1.6, 1.6), y + rng.uniform(-1.6, 1.6)
                if house_dist(bx, by) >= 1.5:
                    pts.append(("bush", bx, by, rng.uniform(1.2, 2.6)))
    return pts


def build_trees(lst, seed, tag, mat):
    objs, tris = [], 0
    by_kind = {}
    for i, (kind, x, y, H) in enumerate(lst):
        mb = g.MB()
        KIND[kind](mb, x, y, H, random.Random(seed * 1000 + i), cards=False)   # без карточек: материал без листа
        tris += mb.tris()
        by_kind.setdefault(kind, []).append(mb.tris())
        ob = g.make_object("tree_%s_%03d" % (tag, i), mb, mat)
        ob["tree_mb"] = i
        objs.append((ob, mb))
    return objs, tris, {k: (len(v), round(sum(v) / len(v))) for k, v in by_kind.items()}


def import_houses():
    mat = g.make_material("mat_vcol_wood")
    hs = []
    for fn, (x, y), rot in HOUSES:
        hs += g.import_model(os.path.join(A.out, fn), (x, y, 0.0), rot, mat)
    bpy.context.view_layer.update()
    return hs


def world_polys(objs):
    V, F = [], []
    for o in objs:
        mw = o.matrix_world
        off = len(V)
        V += [tuple(mw @ v.co) for v in o.data.vertices]
        F += [tuple(off + i for i in p.vertices) for p in o.data.polygons]
    return V, F


def cam_pos(target, half_width, az, el, fov=30.0):
    D = half_width / math.tan(math.radians(fov) / 2)
    azr, elr = math.radians(az), math.radians(el)
    return Vector(target) + Vector((math.sin(azr) * math.cos(elr), -math.cos(azr) * math.cos(elr),
                                    math.sin(elr))) * D


def samples_houses(hs, cam):
    pts = []
    for o in hs:
        mw = o.matrix_world
        nm = mw.to_3x3().inverted().transposed()
        for i, v in enumerate(o.data.vertices):
            if i % 4:
                continue
            p = mw @ v.co
            n = (nm @ v.normal).normalized()
            if n.dot((cam - p).normalized()) > 0.05:
                pts.append(p)
    return pts


def samples_yards():
    pts = []
    for _, (hx, hy), _ in HOUSES:
        for ix in range(-9, 10):
            for iy in range(-9, 10):
                x, y = hx + ix, hy + iy
                if math.hypot(ix, iy) > 9.0 or house_dist(x, y) < 0.6:
                    continue
                pts.append(Vector((x, y, 1.0)))
    return pts


def in_view(p, cam, target, half_width, fov=30.0, aspect=RES[0] / RES[1]):
    fwd = (Vector(target) - cam).normalized()
    right = fwd.cross(Vector((0, 0, 1))).normalized()
    up = right.cross(fwd)
    d = p - cam
    z = d.dot(fwd)
    if z <= 0:
        return False
    th = math.tan(math.radians(fov) / 2)
    return abs(d.dot(right) / z) <= th and abs(d.dot(up) / z) <= th / aspect


def visibility(cam, base_bvh, full_bvh, poly_tree, pts):
    """Сколько точек, видимых без деревьев, видно и с деревьями; какие деревья их закрывают."""
    seen_base, seen_full, occl = 0, 0, set()
    for p in pts:
        d = p - cam
        L = d.length
        dn = d / L
        hb = base_bvh.ray_cast(cam, dn, L + 1.0)
        if hb[0] is not None and hb[3] < L - 0.05:
            continue
        seen_base += 1
        hf = full_bvh.ray_cast(cam, dn, L + 1.0)
        if hf[0] is not None and hf[3] < L - 0.05 and poly_tree[hf[2]] is not None:
            occl.add(poly_tree[hf[2]])
            # за первым деревом может стоять ещё одно: ищем все до точки
            o = hf[0] + dn * 0.05
            for _ in range(6):
                rem = (p - o).length
                h2 = full_bvh.ray_cast(o, dn, rem)
                if h2[0] is None or h2[3] >= rem - 0.05 or poly_tree[h2[2]] is None:
                    break
                occl.add(poly_tree[h2[2]])
                o = h2[0] + dn * 0.05
        else:
            seen_full += 1
    return seen_base, seen_full, occl


def fade_settings(m):
    for attr, val in (("surface_render_method", "DITHERED"), ("use_transparent_shadow", False),
                      ("blend_method", "HASHED")):
        try:
            setattr(m, attr, val)
        except Exception:
            pass


def whole_fade_material(name, alpha):
    m = g.make_material(name, rough=0.95)
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Alpha"].default_value = alpha
    fade_settings(m)
    return m


def window_fade_material(name, aspect, R, soft, zf, a_min):
    """Окно у центра экрана: части деревьев ближе к камере, чем точка взгляда, внутри круга
    радиусом R (в долях высоты кадра) растворяются до a_min; край круга мягкий."""
    m = g.make_material(name, rough=0.95)
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Window"], sep.inputs[0])

    def op(kind, a=None, b=None, va=0.0, vb=0.0):
        n = nt.nodes.new("ShaderNodeMath")
        n.operation = kind
        if a is not None:
            nt.links.new(a, n.inputs[0])
        else:
            n.inputs[0].default_value = va
        if b is not None:
            nt.links.new(b, n.inputs[1])
        else:
            n.inputs[1].default_value = vb
        return n.outputs[0]

    def smooth(val, lo, hi, out_lo, out_hi):
        n = nt.nodes.new("ShaderNodeMapRange")
        n.interpolation_type = "SMOOTHSTEP"
        n.clamp = True
        nt.links.new(val, n.inputs["Value"])
        n.inputs["From Min"].default_value = lo
        n.inputs["From Max"].default_value = hi
        n.inputs["To Min"].default_value = out_lo
        n.inputs["To Max"].default_value = out_hi
        return n.outputs["Result"]

    dx = op("MULTIPLY", op("SUBTRACT", sep.outputs[0], vb=0.5), vb=aspect)
    dy = op("SUBTRACT", sep.outputs[1], vb=0.5)
    d = op("SQRT", op("ADD", op("MULTIPLY", dx, dx), op("MULTIPLY", dy, dy)))
    circle = smooth(d, R - soft, R + soft, 1.0, 0.0)
    cam = nt.nodes.new("ShaderNodeCameraData")
    near = smooth(cam.outputs["View Z Depth"], zf - 8.0, zf - 2.0, 1.0, 0.0)
    mask = op("MULTIPLY", circle, near)
    alpha = op("SUBTRACT", None, op("MULTIPLY", mask, vb=1.0 - a_min), va=1.0)
    nt.links.new(alpha, bsdf.inputs["Alpha"])
    fade_settings(m)
    return m


def main():
    t0 = time.time()
    os.makedirs(A.out, exist_ok=True)
    g.fresh_scene()
    hs = import_houses()
    mat = g.make_material("mat_vcol_tree", rough=0.95)
    whole = whole_fade_material("mat_vcol_tree_fade", A.fade)
    target = (1.0, 2.0, 1.5)
    cams = {"far": dict(target=target, half_width=30.0, az=28.0, el=55.0),
            "near": dict(target=(0.5, 1.0, 1.5), half_width=15.0, az=28.0, el=45.0)}
    zf = cams["far"]["half_width"] / math.tan(math.radians(15.0))
    window = window_fade_material("mat_vcol_tree_window", RES[0] / RES[1], 0.36, 0.08, zf, 0.12)

    big = forest(A.seed)
    edge, tri_edge, kinds_edge = build_trees(big, A.seed, "edge", mat)
    clear_list = [t for t in big if house_dist(t[1], t[2]) >= A.clear]
    under = undergrowth(A.seed)
    clr, tri_clr, kinds_clr = build_trees(clear_list + under, A.seed + 1, "clear", mat)
    t_build = time.time() - t0

    hV, hF = world_polys(hs)
    base_bvh = BVHTree.FromPolygons(hV, hF)

    def full(objs):
        V, F = list(hV), list(hF)
        pt = [None] * len(hF)
        for ti, (ob, mb) in enumerate(objs):
            off = len(V)
            V += [tuple(p) for p in mb.V]
            F += [tuple(off + i for i in f) for f in mb.F]
            pt += [ti] * len(mb.F)
        return BVHTree.FromPolygons(V, F), pt

    bvh_edge, pt_edge = full(edge)
    bvh_clr, pt_clr = full(clr)
    yards = samples_yards()
    rows, occl_sets = {}, {}
    for ck, cp in cams.items():
        cam = cam_pos(cp["target"], cp["half_width"], cp["az"], cp["el"])
        hp = [p for p in samples_houses(hs, cam) if in_view(p, cam, cp["target"], cp["half_width"])]
        yp = [p for p in yards if in_view(p, cam, cp["target"], cp["half_width"])]
        for vk, (bvh, pt, lst) in {"edge": (bvh_edge, pt_edge, big),
                                   "clear": (bvh_clr, pt_clr, clear_list + under)}.items():
            hb, hfv, ho = visibility(cam, base_bvh, bvh, pt, hp)
            yb, yfv, yo = visibility(cam, base_bvh, bvh, pt, yp)
            inview = sum(1 for (k, x, y, H) in lst
                         if in_view(Vector((x, y, H * 0.6)), cam, cp["target"], cp["half_width"]))
            occl = ho | yo
            occl_sets[(ck, vk)] = occl
            rows["%s_%s" % (vk, ck)] = dict(
                houses_visible=round(hfv / max(1, hb), 3), yards_visible=round(yfv / max(1, yb), 3),
                house_points=hb, yard_points=yb, trees_in_view=inview, trees_to_fade=len(occl),
                tall_to_fade=sum(1 for i in occl if lst[i][3] >= 12.0))
    t_vis = time.time() - t0 - t_build

    frames, prev = [], None
    if not A.no_render:
        def show(objs, on):
            for ob, _ in objs:
                ob.hide_render = not on

        def set_mat(objs, ids, m_on):
            for ti, (ob, _) in enumerate(objs):
                ob.data.materials[0] = m_on if (ids is None or ti in ids) else mat

        ncp = cams["near"]
        ncam = cam_pos(ncp["target"], ncp["half_width"], ncp["az"], ncp["el"])
        near_ids = {ti for ti, (kind, x, y, H) in enumerate(big)
                    if (Vector((x, y, 0.7 * H)) - ncam).length < A.cam_fade}
        plan = [("1_edge", edge, clr, set(), whole, "far", set()),
                ("2_edge_whole_fade", edge, clr, occl_sets[("far", "edge")], whole, "far", set()),
                ("3_edge_window_fade", edge, clr, None, window, "far", set()),
                ("4_clear_bushes", clr, edge, set(), whole, "far", set()),
                ("5_near_edge", edge, clr, set(), whole, "near", set()),
                ("6_near_edge_cam_fade", edge, clr, set(), whole, "near", near_ids)]
        for name, on, off, ids, m_on, ck, hide in plan:
            cp = cams[ck]
            show(off, False)
            show(on, True)
            for ti in hide:                     # растворены у камеры (в Godot — затухание по расстоянию)
                on[ti][0].hide_render = True
            set_mat(on, ids, m_on)
            os.makedirs(os.path.join(A.out, "trees_tmp"), exist_ok=True)
            path = os.path.join(A.out, "trees_tmp", "trees_%s.png" % name)
            g.render_png(path, cp["target"], cp["half_width"], az=cp["az"], el=cp["el"], res=RES)
            frames.append(path)
        os.makedirs(A.previews, exist_ok=True)
        sha, W, H, fi, th = vg.stitch(frames, os.path.join(A.previews, A.preview), cols=2)
        prev = dict(name=A.preview, pixels_sha=sha, size=[W, H], file=fi,
                    order="камера 55°: 1 лес у изб | 2 растворение целых деревьев | 3 окно у центра экрана | "
                          "4 поляна с кустами; камера ближе, 45°: 5 лес у изб | 6 деревья ближе %g м к камере растворены"
                          % A.cam_fade)
    t_render = time.time() - t0 - t_build - t_vis

    info = dict(seed=A.seed, clear_m=A.clear, whole_fade_alpha=A.fade,
                window=dict(radius_of_frame_height=0.36, soft=0.08, alpha_min=0.12, depth_from_focus_m=[-8, -2]),
                trees_edge=len(big), trees_clear_tall=len(clear_list), bushes=len(under),
                tris_edge=tri_edge, tris_clear=tri_clr, kinds_edge=kinds_edge, kinds_clear=kinds_clr,
                visibility=rows, preview=prev,
                seconds=dict(build=round(t_build, 2), visibility=round(t_vis, 2), render=round(t_render, 2)))
    return info


def sweep():
    """Числа без картинок: доля видимых точек изб и дворов при поляне радиусом r вокруг изб и
    растворении деревьев у камеры (дерево ближе fade м к камере не рисуется — в Godot это затухание
    по расстоянию); камера с четырёх сторон (поворот есть), дальняя 55° и ближняя 45°. Худшая сторона."""
    g.fresh_scene()
    hs = import_houses()
    mat = g.make_material("mat_vcol_tree", rough=0.95)
    big = forest(A.seed)
    allobjs, _, _ = build_trees(big, A.seed, "sw", mat)
    hV, hF = world_polys(hs)
    base_bvh = BVHTree.FromPolygons(hV, hF)
    yards = samples_yards()
    cams = {"far": (30.0, 55.0, (1.0, 2.0, 1.5)), "near": (15.0, 45.0, (0.5, 1.0, 1.5))}
    out = {}
    for r in (3.0, 6.0, 9.0, 12.0, 15.0, 18.0):
        for fade in (0.0, 25.0, 40.0):
            worst = {}
            for ck, (hw, el, tgt) in cams.items():
                hv, yv = [], []
                for az in (28.0, 118.0, 208.0, 298.0):
                    cam = cam_pos(tgt, hw, az, el)
                    keep = [(ob, mb) for (ob, mb), t in zip(allobjs, big) if house_dist(t[1], t[2]) >= r
                            and (Vector((t[1], t[2], 0.7 * t[3])) - cam).length >= fade]
                    V, F = list(hV), list(hF)
                    pt = [None] * len(hF)
                    for ti, (ob, mb) in enumerate(keep):
                        off = len(V)
                        V += [tuple(q) for q in mb.V]
                        F += [tuple(off + i for i in f) for f in mb.F]
                        pt += [ti] * len(mb.F)
                    bvh = BVHTree.FromPolygons(V, F)
                    hp = [q for q in samples_houses(hs, cam) if in_view(q, cam, tgt, hw)]
                    yp = [q for q in yards if in_view(q, cam, tgt, hw)]
                    hb, hfv, _ = visibility(cam, base_bvh, bvh, pt, hp)
                    yb, yfv, _ = visibility(cam, base_bvh, bvh, pt, yp)
                    hv.append(hfv / max(1, hb))
                    yv.append(yfv / max(1, yb))
                worst[ck] = dict(houses_min=round(min(hv), 2), houses_avg=round(sum(hv) / 4, 2),
                                 yards_min=round(min(yv), 2), yards_avg=round(sum(yv) / 4, 2))
            out["clear_%g_fade_%g" % (r, fade)] = worst
    return out


info = main()
t = time.time()
info["sweep_clear_m"] = sweep()
info["seconds"]["sweep"] = round(time.time() - t, 2)
with open(os.path.join(A.out, "trees_probe.json"), "w", encoding="utf-8") as fh:
    json.dump(info, fh, ensure_ascii=False, indent=1)
print("TREES_PROBE", json.dumps(dict(visibility=info["visibility"], preview=info["preview"],
                                     seconds=info["seconds"]), ensure_ascii=False))
