"""Проба дыма по ветру (техарт, 30.11.2026): изба bld_izba_s1, дым из её дымника и волокового окошка при трёх
ветрах — штиль 0,5 м/с, 3 и 6 м/с с запада на восток; камера игры с 28 и 14 м, свет «день».

blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/smoke_probe.py -- --out art/out/smoke --previews art/previews

Изба — GLB главной команды izba.py (art/out/bld_izba_s1.glb), материал — цвет вершин × лист фактуры, как в
density_probe. Верх дымника и окошко — по кускам стадий «smoke» и «window» из json стадий (UV «Piece»).
Лист — <previews>/smoke_probe.png: сверху 28 м, снизу 14 м; слева направо 0,5, 3 и 6 м/с.
Числа — <out>/smoke_probe.json: время рендера кадра с дымом и без, высота и длина шлейфа, доля кадра под дымом.
Проверки («мимо» — выход 1): дым виден в каждом кадре; чем сильнее ветер, тем шлейф ниже и длиннее;
одно зерно — тот же дым, другое зерно — другой; лист не больше 1,5 МБ.
"""
import argparse
import json
import os
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import numpy as np            # noqa: E402
from mathutils import Vector  # noqa: E402

import vgeo as g              # noqa: E402
import vlook                  # noqa: E402
import vsmoke                 # noqa: E402

WINDS = (0.5, 3.0, 6.0)                     # м/с, с запада на восток (+x)
VIEWS = ((28.0, 1.99), (14.0, 2.5))         # расстояние камеры игры и высота точки взгляда (как density_probe)
RES = (640, 360)
SAMPLES = 32
SEED = 1
SHEET_MAX = 1.5e6
KEYS = ("height_m", "top_m", "length_m", "path_m", "visible_s", "width_end_m", "lean_deg", "life_s", "puffs")


def rel(p):
    return os.path.relpath(os.path.abspath(p)).replace(os.sep, "/")


def stage_range(st, key):
    return next(x["pieces"] for x in st["stages"] if x["key"] == key)


def piece_box(meshes, lo, hi):
    """Рамка кусков стройки lo…hi (номер куска — u второго UV) в осях мира: (min, max)."""
    pts = []
    for o in meshes:
        me = o.data
        lay = (me.uv_layers["Piece"] if "Piece" in me.uv_layers else me.uv_layers[1]).data
        mw = o.matrix_world
        for poly in me.polygons:
            if lo - 0.5 < lay[poly.loop_start].uv[0] < hi + 0.5:
                pts += [mw @ me.vertices[i].co for i in poly.vertices]
    if not pts:
        raise SystemExit("мимо: в избе нет кусков %d–%d" % (lo, hi))
    return Vector([min(p[k] for p in pts) for k in range(3)]), Vector([max(p[k] for p in pts) for k in range(3)])


def roof_ceiling(rmin, rmax, kmin, kmax):
    """Низ кровли над точкой (x, y): два ската от конька (рамка kmin…kmax) к свесам (рамка кровли), без толщины тёса."""
    along_y = (kmax.y - kmin.y) > (kmax.x - kmin.x)
    zt, ze = rmax.z, rmin.z
    c = (kmin + kmax) / 2

    def f(x, y):
        a, b = (x - c.x, y) if along_y else (y - c.y, x)
        lo, hi = (rmin.y, rmax.y) if along_y else (rmin.x, rmax.x)
        half = max(rmax.x - c.x, c.x - rmin.x) if along_y else max(rmax.y - c.y, c.y - rmin.y)
        if not (lo <= b <= hi and abs(a) <= half):
            return None
        return zt - (zt - ze) * abs(a) / half - 0.10
    return f


def render(path, cam, res=RES, samples=SAMPLES):
    t0 = time.perf_counter()
    g.render_png(path, res=res, engine="eevee", samples=samples, game=cam)
    return time.perf_counter() - t0


def smoke_share(path, bare_path):
    """Доля кадра, где дым заметно меняет картинку (разница с кадром без дыма больше 3 % по любому каналу),
    и средний цвет этих пикселей (sRGB)."""
    a = g.load_png(path)[..., :3]
    b = g.load_png(bare_path)[..., :3]
    mask = np.abs(a - b).max(axis=-1) > 0.03
    col = a[mask].mean(axis=0) if mask.any() else np.zeros(3)
    return float(mask.mean()), "#%02X%02X%02X" % tuple(int(round(x * 255)) for x in col)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--izba", default=os.path.join(HERE, "..", "out"), help="папка с bld_izba_s1.glb, json стадий и tex/")
    ap.add_argument("--out", default=os.path.join(HERE, "..", "out", "smoke"))
    ap.add_argument("--previews", default=os.path.join(HERE, "..", "previews"))
    A = ap.parse_args(argv)
    os.makedirs(A.out, exist_ok=True)
    os.makedirs(A.previews, exist_ok=True)
    bad = []

    # одно зерно — тот же дым, другое — другой (по оси струи, без сцены)
    p1, _ = vsmoke.plume_path((0.0, 0.0, 5.0), (3.0, 0.0), seed=SEED)
    p2, _ = vsmoke.plume_path((0.0, 0.0, 5.0), (3.0, 0.0), seed=SEED)
    p3, _ = vsmoke.plume_path((0.0, 0.0, 5.0), (3.0, 0.0), seed=SEED + 1)
    same = all(tuple(a["p"]) == tuple(b["p"]) for a, b in zip(p1, p2))
    other = max((a["p"] - b["p"]).length for a, b in zip(p1, p3))
    if not same:
        bad.append("одно зерно дало разный дым")
    if other < 0.05:
        bad.append("другое зерно дало тот же дым")

    sc = g.fresh_scene()
    tex = os.path.join(A.izba, "tex")
    wood = g.make_material_tex("mat_wood_grain", os.path.join(tex, "wood_g050_col.png"),
                               os.path.join(tex, "wood_g050_nrm.png"))
    meshes = g.import_model(os.path.abspath(os.path.join(A.izba, "bld_izba_s1.glb")), base_mat=wood, finished=True)
    with open(os.path.join(A.izba, "bld_izba_s1_stages.json"), encoding="utf-8") as fh:
        st = json.load(fh)
    smin, smax = piece_box(meshes, *stage_range(st, "smoke"))
    origin = ((smin.x + smax.x) / 2, (smin.y + smax.y) / 2, smax.z - 0.12)   # чуть ниже кромки: дым идёт из короба
    wmin, wmax = piece_box(meshes, *stage_range(st, "window"))
    rl, rr = stage_range(st, "roof_left"), stage_range(st, "roof_right")
    rmin, rmax = piece_box(meshes, min(rl[0], rr[0]), max(rl[1], rr[1]))
    kmin, kmax = piece_box(meshes, *stage_range(st, "ridge"))
    lmin, lmax = piece_box(meshes, stage_range(st, "base")[0], stage_range(st, "course7")[1])
    wc = (wmin + wmax) / 2
    if (wmax.y - wmin.y) < (wmax.x - wmin.x):          # окошко в стене поперёк y
        wn = (0.0, 1.0 if wc.y > 0 else -1.0)
        face = Vector((wc.x, wmax.y if wn[1] > 0 else wmin.y, wc.z))
    else:
        wn = (1.0 if wc.x > 0 else -1.0, 0.0)
        face = Vector((wmax.x if wn[0] > 0 else wmin.x, wc.y, wc.z))
    n3, t3 = Vector((wn[0], wn[1], 0.0)), Vector((-wn[1], wn[0], 0.0))
    corners = [Vector((x, y, 0.0)) for x in (lmin.x, lmax.x) for y in (lmin.y, lmax.y)]
    span = (min((c - face).dot(t3) for c in corners), max((c - face).dot(t3) for c in corners))
    overhang = max((Vector((x, y, 0.0)) - Vector((face.x, face.y, 0.0))).dot(n3)
                   for x in (rmin.x, rmax.x) for y in (rmin.y, rmax.y))
    ceiling = roof_ceiling(rmin, rmax, kmin, kmax)
    print("SMOKE origin", [round(x, 3) for x in origin], "window", [round(x, 3) for x in face], wn,
          "span", [round(x, 2) for x in span], "overhang", round(overhang, 2))

    # земля, небо и солнце — крошечным кадром (как density_probe), потом свет «день»
    g.render_png(os.path.join(A.out, "_warm.png"), res=(64, 36), engine="eevee", samples=1,
                 game=dict(target=(0.0, 0.0, 2.0), dist=28.0))
    vlook.apply("day")
    vol_cfg, bare = {}, {}
    for dist, tz in VIEWS:
        vol_cfg["%d" % dist] = vsmoke.eevee_volumes(sc, dist)
        cam = dict(target=(0.0, 0.0, tz), dist=dist)
        pth = os.path.join(A.out, "bare_d%d.png" % dist)
        render(pth, cam)                                        # прогрев: шейдеры, тени
        bare[dist] = (pth, render(pth, cam))
        print("BARE", dist, round(bare[dist][1], 2), "с")

    rows, shots = [], {}
    for wi, u in enumerate(WINDS):
        vsmoke.set_wind(u, 0.0)
        tag = ("%.1f" % u).replace(".", ",")
        objs = vsmoke.plume("smoke_%d" % wi, origin, seed=SEED)
        wobjs = vsmoke.window_smoke("wsmoke_%d" % wi, tuple(face), wn, ceiling=ceiling, overhang=overhang,
                                    span=span, seed=SEED)
        row = dict(wind_ms=u, plume={k: objs[0][k] for k in KEYS}, window={k: wobjs[0][k] for k in KEYS}, frames={})
        for dist, tz in VIEWS:
            vsmoke.eevee_volumes(sc, dist)
            cam = dict(target=(0.0, 0.0, tz), dist=dist)
            pth = os.path.join(A.out, "smoke_u%s_d%d.png" % (tag, dist))
            render(pth, cam, res=(64, 36), samples=1)            # прогрев: шейдер объёма новой струи
            dt_ = render(pth, cam)
            share, col = smoke_share(pth, bare[dist][0])
            # тот же кадр без тени дыма на сам дым: сколько она стоит и насколько меняет картинку
            sc.eevee.use_volumetric_shadows = False
            pns = os.path.join(A.out, "noshadow_u%s_d%d.png" % (tag, dist))
            dns = render(pns, cam)
            sc.eevee.use_volumetric_shadows = True
            a, b = g.load_png(pth)[..., :3], g.load_png(pns)[..., :3]
            mask = np.abs(a - g.load_png(bare[dist][0])[..., :3]).max(axis=-1) > 0.03
            sh_diff = float(np.abs(a - b)[mask].mean() * 255) if mask.any() else 0.0
            row["frames"]["%d" % dist] = dict(render_s=round(dt_, 2), bare_s=round(bare[dist][1], 2),
                                              no_self_shadow_s=round(dns, 2),
                                              self_shadow_diff_8bit=round(sh_diff, 2),
                                              smoke_share=round(share, 4), smoke_color=col)
            shots[(u, dist)] = pth
            if share < 0.002:
                bad.append("%s м/с, %d м: дыма в кадре не видно" % (tag, dist))
            print("SMOKE", tag, dist, round(dt_, 2), "с", "доля", round(share, 4), col)
        print("PLUME", tag, json.dumps(row["plume"], ensure_ascii=False), "WINDOW", json.dumps(row["window"]))
        vsmoke.remove(objs + wobjs)
        rows.append(row)

    hs = [r["plume"]["height_m"] for r in rows]
    ls = [r["plume"]["length_m"] for r in rows]
    if not (hs[0] > hs[1] > hs[2]):
        bad.append("с ветром шлейф не ниже: высоты %s" % hs)
    if not (ls[0] < ls[1] < ls[2]):
        bad.append("с ветром шлейф не длиннее: длины %s" % ls)

    sheet = os.path.join(A.previews, "smoke_probe.png")
    info = g.compose_png([shots[(u, VIEWS[0][0])] for u in WINDS] + [shots[(u, VIEWS[1][0])] for u in WINDS], 3,
                         sheet, full=True)
    size = os.path.getsize(sheet)
    if size > SHEET_MAX:
        bad.append("лист %d байт — больше 1,5 МБ" % size)
    verdict = "в порядке" if not bad else "мимо: " + "; ".join(bad)
    out = dict(
        what="дым по ветру: дымник и волоковое окошко избы bld_izba_s1, art/blender/vsmoke.py",
        izba=rel(os.path.join(A.izba, "bld_izba_s1.glb")), light="day", res=list(RES), taa_samples=SAMPLES,
        seed=SEED, wind_dir="с запада на восток (+x)", origin_m=[round(x, 3) for x in origin],
        window_m=[round(x, 3) for x in face], window_normal=list(wn),
        eevee_volume=vol_cfg, bare_render_s={"%d" % d: round(bare[d][1], 2) for d, _ in VIEWS},
        winds=rows, seed_check=dict(same=same, other_seed_max_m=round(other, 2)),
        numbers=("height_m — подъём оси видимой струи над верхом дымника; top_m — верхнего края (1,5 сигмы); "
                 "length_m — как далеко по ветру видно дым; видна, пока поперёк оси гасит не меньше %d %% света; "
                 "smoke_share — доля кадра, где дым меняет цвет больше чем на 3 %%" % round(vsmoke.VIS_TAU * 100)),
        sheet=dict(path=rel(sheet), bytes=size, layout="сверху 28 м, снизу 14 м; слева направо 0,5, 3, 6 м/с",
                   info=info if isinstance(info, dict) else None),
        verdict=verdict)
    with open(os.path.join(A.out, "smoke_probe.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print("SHEET", rel(sheet), size)
    print("VERDICT", verdict)
    if bad:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
