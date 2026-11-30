import sys; sys.dont_write_bytecode = True  # noqa: E401,E702 — первой строкой, до импорта: не писать __pycache__
"""Проба земли уголка Руссы (крыло моделей «Вотчины», 29.11.2026): модуль vtown.py.

Раскладка-образец 64×48 м: улица вдоль x через середину, три площадки изб (голая земля, без изб),
тропы от дверей к улице и к реке (водопой), лес по левому краю, река по дальнему. Лето и зима,
камера игры (az 24, el 55, полуширина 18 — кадр целиком внутри участка), свет как у изб.

Числа — art/out/town/town_probe.json:
  - summer / winter: треугольники по частям, время, хэши массивов (vground.qhash), память;
  - palette: светлота L* середины слоя на картинке против кода палитры (допуск ±10): земля города,
    трава, вода, снег; подстилка и лёд — справкой;
  - frame: углы кадра на земле внутри участка (иначе в кадре край диорамы);
  - previews: хэш пикселей, хэш файла, уменьшенная копия; --compare <старый json> — сверка прогонов.

Запуск из корня проекта:
  blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/town_probe.py -- --seed 1 --out art/out/town --previews art/previews
Ключи: --seed N; --out; --previews; --px 32 (пикселей на метр); --samples 32; --compare <json>.
"""
import hashlib  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import time  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np  # noqa: E402
import bpy  # noqa: E402
from bpy_extras.object_utils import world_to_camera_view  # noqa: E402
from mathutils import Vector  # noqa: E402

import vgeo  # noqa: E402
import vground as vg  # noqa: E402
import vtown  # noqa: E402

VIEW = dict(az=24.0, el=55.0, hw=18.0, target=(1.0, -3.6), res=(796, 597))   # две панели в ряд — 1598 точек
SUN_HOUSE = (-0.45, -0.5, 0.75)        # как у изб и в пробе земли
SUMMER_SUN_COL = (1.0, 0.93, 0.82)
WINTER_SUN_COL = (1.0, 0.96, 0.9)
PALETTE_L_TOL = 10.0
PANEL_TOL = 2.0 / 255.0

LAYOUT = dict(
    size=(64.0, 48.0),
    town=[(-12.0, -13.0), (-4.0, -14.5), (9.0, -13.5), (16.0, -12.0), (17.0, -3.0), (16.0, 5.5), (7.0, 6.8),
          (-4.0, 6.5), (-11.5, 5.5), (-12.8, -4.0)],
    plots=[(-7.0, 2.6, 2.8, 2.5, 4.0), (6.5, 2.9, 3.0, 2.6, -5.0), (0.5, -9.0, 2.9, 2.6, 7.0)],
    street=dict(pts=[(-33.0, -3.2), (-14.0, -3.6), (0.0, -3.5), (14.0, -3.3), (33.0, -3.6)], width=2.2),
    paths=[[(-6.3, 0.0), (-6.0, -1.2), (-5.6, -2.6)],                       # дверь — улица
           [(7.2, 0.2), (7.6, -1.1), (8.1, -2.6)],
           [(0.0, -6.3), (0.3, -5.4), (0.6, -4.4)],
           [(12.8, 12.4), (12.4, 9.5), (12.0, 6.0), (11.6, 2.0), (11.3, -2.4)]],   # водопой: от воды к улице
    forest=[[(-33.0, -25.0), (-17.0, -25.0), (-15.5, -16.0), (-16.5, -9.0), (-15.5, -3.0), (-17.5, 1.5),
             (-22.0, 3.5), (-33.0, 3.0)]],
    river=dict(pts=[(-34.0, 5.0), (-22.0, 10.0), (-8.0, 14.0), (6.0, 16.0), (20.0, 16.5), (34.0, 15.5)],
               width=7.0, level=-0.5, depth=1.2),
    fences=[[(1.9, -1.4), (1.9, 6.2)], [(4.5, -5.0), (4.5, -12.8)]],
    walks=[("porshen", (-14.3, 3.0), (-7.5, 9.6), 0.5, 2.0), ("sapog", (15.0, 8.0), (19.5, 0.5), -0.4, 12.0)],
    scraps=3,
)


def parse():
    a = vgeo.script_args()
    o = dict(seed=1, out="art/out/town", previews="art/previews", px=32, samples=32, compare="")
    conv = dict(seed=int, out=str, previews=str, px=int, samples=int, compare=str)
    for k, v in zip(a[::2], a[1::2]):
        key = k.lstrip("-")
        if key not in conv:
            raise SystemExit("неизвестный ключ " + k)
        o[key] = conv[key](v)
    return o


def secs(t):
    return round(time.perf_counter() - t, 2)


# ---------------------------------------------------------------- светлота
def lstar_srgb(rgb):
    c = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    Y = 0.2126 * c[..., 0] + 0.7152 * c[..., 1] + 0.0722 * c[..., 2]
    e = (6 / 29) ** 3
    return 116 * np.where(Y > e, np.cbrt(np.maximum(Y, e)), Y / (3 * (6 / 29) ** 2) + 4 / 29) - 16


def hex_l(h):
    return float(lstar_srgb(np.array(vgeo.hexs(h), np.float64)))


def box3(L):
    p = np.pad(L, 1, mode="edge")
    return sum(p[j:j + L.shape[0], i:i + L.shape[1]] for j in range(3) for i in range(3)) / 9.0


def project(xy, z):
    sc = bpy.context.scene
    W, H = sc.render.resolution_x, sc.render.resolution_y
    uv = np.array([tuple(world_to_camera_view(sc, sc.camera, Vector((float(x), float(y), float(zz)))))
                   for (x, y), zz in zip(xy, z)])
    ok = (uv[:, 0] > 0.01) & (uv[:, 0] < 0.99) & (uv[:, 1] > 0.01) & (uv[:, 1] < 0.99) & (uv[:, 2] > 0)
    return np.clip((uv[:, 1] * H).astype(int), 0, H - 1), np.clip((uv[:, 0] * W).astype(int), 0, W - 1), ok


def palette(png, kp, rng):
    """Середина слоя на картинке (медиана L* в точках, где слой почти один и следов нет) против кода."""
    F, G = kp["F"], kp["F"].G
    L = box3(lstar_srgb(vg.load_png(png).astype(np.float64)))
    xy = F.uniform(rng, 30000, pad=0.5)
    out = {}
    for name, (mask, hexcol, z, info) in kp["masks"].items():
        pts = xy[G.at(mask, xy[:, 0], xy[:, 1])][:1500]
        zz = np.full(len(pts), z) if z is not None else G.at(kp["Hm"], pts[:, 0], pts[:, 1])
        r, c, k = project(pts, zz) if len(pts) else (None, None, np.zeros(0, bool))
        if k.sum() < 30:
            out[name] = dict(points=int(k.sum()), verdict=("справка: " if info else "мимо: ") + "мало точек в кадре")
            continue
        med, ref = float(np.median(L[r[k], c[k]])), hex_l(hexcol)
        out[name] = dict(render_L=round(med, 1), palette_L=round(ref, 1), diff=round(med - ref, 1), code=hexcol,
                         points=int(k.sum()),
                         verdict="справка" if info else ("ok" if abs(med - ref) <= PALETTE_L_TOL else "мимо"))
    return out


def frame_check(F):
    """Углы кадра, спроецированные на z = 0, должны лежать внутри участка (запас 0,5 м)."""
    sc = bpy.context.scene
    cam = sc.camera
    o = cam.matrix_world.translation
    pts = []
    for v in cam.data.view_frame(scene=sc):
        d = cam.matrix_world @ v - o
        t = -o.z / d.z if d.z < 0 else 1e9
        p = o + d * t
        pts.append([round(p.x, 2), round(p.y, 2)])
    inside = all(F.x0 + 0.5 <= x <= F.x1 - 0.5 and F.y0 + 0.5 <= y <= F.y1 - 0.5 for x, y in pts)
    return dict(corners_xy=pts, verdict="ok" if inside else "мимо: край участка в кадре")


# ---------------------------------------------------------------- лето и зима
def season(o, name, rep, warm):
    vgeo.fresh_scene()
    r = vtown.build_ground(LAYOUT, name, o["seed"], o["px"], keep=True)
    kp = r.pop("_keep")
    vtown.give_back()
    vg.lights(SUN_HOUSE, sun_col=WINTER_SUN_COL if name == "winter" else SUMMER_SUN_COL)
    x, y = VIEW["target"]
    z = float(kp["F"].G.at(kp["Hm"], x, y))
    path = os.path.join(o["out"], "town_%s.png" % name)
    r["mem_before_render_mb"] = vtown.mem_now()        # сейчас, а не пик: доля земли и доля рендера
    t = time.perf_counter()
    for _ in range(1 if warm["done"] else 2):     # первый рендер сессии иногда расходится на пиксель — прогреваем
        vgeo.render_png(path, target=(x, y, z), half_width=VIEW["hw"], az=VIEW["az"], el=VIEW["el"], fov=30.0,
                        res=VIEW["res"], engine="eevee", samples=o["samples"])
    warm["done"] = True
    r["time_s"]["render"] = secs(t)
    r["mem_after_render_mb"] = vtown.mem_now()
    r["frame"] = frame_check(kp["F"])
    r["palette"] = palette(path, kp, np.random.default_rng([o["seed"], 9]))
    r["panel_pixels_sha"] = hashlib.sha256(np.rint(vg.load_png(path) * 255).astype(np.uint8).tobytes()).hexdigest()[:16]
    r["rss_after_render_mb"], r["footprint_after_render_mb"] = vtown.rss_mb(), vtown.footprint_mb()
    rep[name] = r
    return path


def compare(rep, path):
    with open(path, encoding="utf-8") as fh:
        old = json.load(fh)
    out = {}
    for name, cur in rep["previews"].items():
        prev = old.get("previews", {}).get(name, {})
        if "thumb" not in prev:
            out[name] = "нет в прошлом прогоне"
            continue
        d = float(np.abs(np.array(cur["thumb"]) - np.array(prev["thumb"])).max())
        out[name] = dict(max_diff=round(d, 4), verdict="ok" if d <= PANEL_TOL else "мимо",
                         same_pixels=cur["pixels_sha"] == prev.get("pixels_sha"),
                         same_file_bytes=cur["file_sha"] == prev.get("file_sha"))
    for s in ("summer", "winter"):
        oh = old.get(s, {}).get("hashes", {})
        out["hashes_same_" + s] = {k: v == oh.get(k) for k, v in rep[s]["hashes"].items()}
        out["panel_same_" + s] = rep[s]["panel_pixels_sha"] == old.get(s, {}).get("panel_pixels_sha")
    return out


def main():
    o = parse()
    T0 = time.perf_counter()
    for d in (o["out"], o["previews"]):
        os.makedirs(d, exist_ok=True)
    rep = dict(seed=o["seed"], blender=bpy.app.version_string, numpy=np.__version__, view=VIEW, layout=LAYOUT,
               checks=dict(palette_L_tol=PALETTE_L_TOL, panel_tol=round(PANEL_TOL, 4)), previews={})
    warm = dict(done=False)
    panels = [season(o, "summer", rep, warm), season(o, "winter", rep, warm)]
    out = os.path.join(o["previews"], "town_probe.png")
    h, w, hh, fi, th = vg.stitch(panels, out)
    with open(out, "rb") as fh:
        fsha = hashlib.sha256(fh.read()).hexdigest()[:16]
    rep["previews"]["town_probe.png"] = dict(pixels_sha=h, file_sha=fsha, size=[w, hh], file=fi, thumb=th,
                                             order="1 лето | 2 зима (камера игры, свет как у изб)")
    if o["compare"]:
        rep["compare"] = compare(rep, o["compare"])
    rep["total_s"] = secs(T0)
    rep["rss_peak_mb"], rep["footprint_peak_mb"] = vtown.rss_mb(), vtown.footprint_mb()
    with open(os.path.join(o["out"], "town_probe.json"), "w", encoding="utf-8") as fh:
        json.dump(rep, fh, ensure_ascii=False, indent=1, default=float)
    short = {s: dict(tris=rep[s]["tris"], time=rep[s]["time_s"], palette={k: v.get("diff", v.get("verdict"))
                     for k, v in rep[s]["palette"].items()}, frame=rep[s]["frame"]["verdict"]) for s in ("summer", "winter")}
    print("TOWN_PROBE", json.dumps(dict(short, total_s=rep["total_s"], rss_peak_mb=rep["rss_peak_mb"],
                                        footprint_peak_mb=rep["footprint_peak_mb"],
                                        compare=rep.get("compare")), ensure_ascii=False))


main()
