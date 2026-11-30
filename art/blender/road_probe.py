import sys; sys.dont_write_bytecode = True  # noqa: E401,E702 — первой строкой, до импорта: не писать __pycache__
"""Проба дороги, огорода и троп «как в жизни» (крыло моделей «Вотчины», 30.11.2026): ключи roads, fields, real,
sites, obstacles модуля vtown.py и мелкий слой земли (он — для всех раскладок).

Участок 38×33 м — земля под весь кадр с 28 м; дорога, огород, поле и город — в середине, примерно 30×20 м:
  - грунтовая дорога по дуге: ширина 3 м, 36 проездов телеги, колея 1,30 м; зимой санный след 0,95 м;
  - огород 8×6 м грядами с тропкой по краю; край поля бороздами плуга с межой;
  - кусок города: площадка избы, стройка (щепа гуще), тропа от двери к дороге и тропа к огороду в обход валуна.
Камера игры (vgeo.game_camera: 30° по вертикали, наклон по расстоянию) с 28 и 14 м, свет vlook «день»; лето и зима.

Превью — art/previews/road_probe.png (лист 2×2 в полном цвете, до 1,5 МБ): 1 лето 28 м | 2 лето 14 м |
3 зима 28 м | 4 зима 14 м. Кадры — в --out.
Числа — art/out/road/road_probe.json:
  - summer / winter: roads (глубина колеи, см: rut_cm — по полной высоте и по сетке; свежая вмятина; промятая
    колея), fields, real, хэши массивов, треугольники, время сборки (time_s.total);
  - frames: углы кадра на земле участка; palette — середина слоя на картинке против палитры §4 (±10 по L*):
    дорога #9C7C58, пашня #6B5140; колея и санный след — справкой; rut_contrast_L — на сколько колея темнее
    полотна по L*; road_earth_share — доля полотна дороги, что на картинке с 28 м — земля, а не трава;
  - sharpness: чёткость земли в кадре лета с 14 м — средний модуль лапласиана L* без мелкого слоя и с ним;
  - numbers: коротко — глубина колеи, доля земли дороги, время сборки, чёткость до и после.

Запуск из корня проекта:
  blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/road_probe.py -- --out art/out/road --previews art/previews
Ключи: --seed 1; --out; --previews; --px 32 (пикселей на метр); --samples 32.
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
import vlook  # noqa: E402
import vtown  # noqa: E402

RES = (640, 360)                                      # кадр 16:9; лист 2×2 — 1304×744
FAR = dict(target=(-4.3, -3.5), dist=28.0, yaw=-20.0)   # наклон 47,6° (game_pitch)
NEAR = dict(target=(-6.5, 0.0), dist=14.0, yaw=-20.0)   # 42°: край города, тропа у валуна, дорога, огород
PALETTE_L_TOL = 10.0
SHEET_MAX = 1.5e6
BOULDER = (-6.4, 2.9, 0.55)                 # r — как у сетки камня (stone_mesh 0,55): тропа обходит весь камень

LAYOUT = dict(
    size=(38.0, 33.0),
    town=[(-21.0, -0.5), (-8.5, 0.0), (-7.5, 17.0), (-21.0, 17.0)],
    plots=[(-14.5, 5.0, 3.0, 3.0, 2.0)],
    paths=[[(-14.0, 1.8), (-13.7, -0.4), (-13.2, -3.1)],                          # дверь — дорога
           [(-11.3, 4.4), (-8.0, 3.2), (-4.5, 2.4), (-2.9, 2.2)]],                 # боковая дверь — огород
    roads=[dict(pts=[(-21.0, -8.5), (-12.0, -4.5), (-4.0, -3.0), (4.0, -3.8), (12.0, -6.5), (21.0, -11.0)],
                width=3.0, passes=36, gauge=1.30)],
    fields=[dict(poly=[(-2.5, 0.6), (5.5, 1.0), (5.3, 7.0), (-2.7, 6.6)], rows_deg=2.86, kind="garden"),
            dict(poly=[(0.5, -18.0), (18.5, -18.0), (17.0, -12.6), (1.0, -11.0)], rows_deg=6.0, kind="field")],
    real=True,
    sites=[(-15.5, 10.5, 1.8)],
    obstacles=[BOULDER],
    scraps=2,
)


def parse():
    a = vgeo.script_args()
    o = dict(seed=1, out="art/out/road", previews="art/previews", px=32, samples=32)
    conv = dict(seed=int, out=str, previews=str, px=int, samples=int)
    for k, v in zip(a[::2], a[1::2]):
        key = k.lstrip("-")
        if key not in conv:
            raise SystemExit("неизвестный ключ " + k)
        o[key] = conv[key](v)
    return o


def secs(t):
    return round(time.perf_counter() - t, 2)


# ---------------------------------------------------------------- светлота и точки кадра (как в town_probe)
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
                   for (x, y), zz in zip(xy, z)]).reshape(-1, 3)
    ok = (uv[:, 0] > 0.01) & (uv[:, 0] < 0.99) & (uv[:, 1] > 0.01) & (uv[:, 1] < 0.99) & (uv[:, 2] > 0)
    return np.clip((uv[:, 1] * H).astype(int), 0, H - 1), np.clip((uv[:, 0] * W).astype(int), 0, W - 1), ok


def mask_points(kp, mask, rng, n=1500):
    F, G = kp["F"], kp["F"].G
    xy = F.uniform(rng, 40000, pad=0.5)
    pts = xy[G.at(mask, xy[:, 0], xy[:, 1])][:n]
    return pts


def palette(png, kp, rng):
    """Середина слоя на картинке (медиана L* в точках, где слой почти один и следов нет) против кода палитры."""
    G = kp["F"].G
    L = box3(lstar_srgb(vg.load_png(png).astype(np.float64)))
    out = {}
    for name, (mask, hexcol, z, info) in kp["masks"].items():
        pts = mask_points(kp, mask, rng)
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


def earth_share(png, kp, rng):
    """Доля полотна дороги (доля полотна > 0,9) на картинке, где земля (красный выше зелёного), а не трава."""
    G = kp["F"].G
    img = vg.load_png(png)
    pts = mask_points(kp, kp["road"]["w"] > 0.9, rng, 4000)
    r, c, k = project(pts, G.at(kp["Hm"], pts[:, 0], pts[:, 1]))
    if not k.any():
        return dict(points=0, share=None)
    px = img[r[k], c[k]]
    return dict(points=int(k.sum()), share=round(float(np.mean(px[:, 0] > px[:, 1])), 3))


def frame_check(F, z):
    """Углы кадра на высоте земли должны лежать внутри участка (запас 0,5 м), иначе в кадре край диорамы."""
    cs = vgeo.frame_ground_corners(bpy.context.scene, z)
    ok = all(c is not None and F.x0 + 0.5 <= c[0] <= F.x1 - 0.5 and F.y0 + 0.5 <= c[1] <= F.y1 - 0.5 for c in cs)
    return dict(corners_xy=cs, verdict="ok" if ok else "мимо: край участка в кадре")


# ---------------------------------------------------------------- чёткость: средний модуль лапласиана L*
def lap_image(png):
    L = lstar_srgb(vg.load_png(png).astype(np.float64))
    return np.abs(4 * L[1:-1, 1:-1] - L[:-2, 1:-1] - L[2:, 1:-1] - L[1:-1, :-2] - L[1:-1, 2:])


def sharpness(path, kp, o, game):
    """Кадр лета с 14 м без мелкого слоя (узел fine_k = 0 — земля как до него) и с ним: средний модуль лапласиана
    L* по всему кадру и по слоям (земля города, трава, дорога, пашня — точки слоя на картинке)."""
    node = bpy.data.materials["mat_ground_town"].node_tree.nodes["fine_k"]
    off = path.replace(".png", "_nofine.png")
    node.outputs[0].default_value = 0.0
    vgeo.render_png(off, res=RES, engine="eevee", samples=o["samples"], game=game)
    node.outputs[0].default_value = 1.0
    G = kp["F"].G
    zones = {k: kp["masks"][k][0] for k in ("земля города", "трава", "дорога", "пашня") if k in kp["masks"]}
    pts = {k: mask_points(kp, m, np.random.default_rng([o["seed"], 13])) for k, m in zones.items()}
    out = {}
    for tag, p in (("before_no_fine", off), ("after_fine", path)):
        lap = lap_image(p)
        d = dict(frame=round(float(lap.mean()), 3))
        for k, xy in pts.items():
            r, c, ok = project(xy, G.at(kp["Hm"], xy[:, 0], xy[:, 1]))
            ok &= (r > 0) & (r < lap.shape[0]) & (c > 0) & (c < lap.shape[1])
            d[k] = round(float(lap[r[ok] - 1, c[ok] - 1].mean()), 3) if ok.sum() >= 30 else None
        out[tag] = d
    out["ratio_frame"] = round(out["after_fine"]["frame"] / max(out["before_no_fine"]["frame"], 1e-9), 2)
    return out


# ---------------------------------------------------------------- сцена
def boulder(kp, season):
    """Валун-препятствие (тропа его огибает): vtown.stone_mesh; зимой сверху снег."""
    G = kp["F"].G
    x, y, r = BOULDER
    V, Fc, C = vtown.stone_mesh(G, kp["Hm"], x, y, 0.55, 0.42, 0.40, 0.4, np.random.default_rng(7), sink=0.3)
    if season == "winter":
        h = (V[:, 2] - V[:, 2].min()) / max(float(np.ptp(V[:, 2])), 1e-6)
        C = C + (vg.col("snow")[None, :] - C) * vg.sstep(0.55, 0.85, h)[:, None]
    vg.np_object("boulder", V, Fc, C, mat=vg.vcol_material("mat_vcol_boulder", 0.8))


def season(o, name, rep, warm, panels):
    vgeo.fresh_scene()
    r = vtown.build_ground(LAYOUT, name, o["seed"], o["px"], keep=True)
    kp = r.pop("_keep")
    vtown.give_back()
    F, G = kp["F"], kp["F"].G
    boulder(kp, name)
    vlook.apply("day")
    frames = {}
    for tag, cam in (("far", FAR), ("near", NEAR)):
        x, y = cam["target"]
        z = float(G.at(kp["Hm"], x, y))
        path = os.path.join(o["out"], "road_%s_%s.png" % (name, tag))
        game = dict(target=(x, y, z), dist=cam["dist"], yaw=cam["yaw"])
        t = time.perf_counter()
        for _ in range(1 if warm["done"] else 2):     # первый рендер сессии иногда расходится на пиксель — прогреваем
            vgeo.render_png(path, res=RES, engine="eevee", samples=o["samples"], game=game)
        warm["done"] = True
        fr = dict(render_s=secs(t), frame=frame_check(F, z))
        fr["palette"] = pl = palette(path, kp, np.random.default_rng([o["seed"], 9]))
        for a, b, key in (("дорога", "колея", "rut_contrast_L"), ("дорога, снег", "санный след", "sled_contrast_L")):
            if "render_L" in pl.get(a, {}) and "render_L" in pl.get(b, {}):
                fr[key] = round(pl[a]["render_L"] - pl[b]["render_L"], 1)
        if name == "summer" and "road" in kp:
            fr["road_earth_share"] = earth_share(path, kp, np.random.default_rng([o["seed"], 11]))
        if name == "summer" and tag == "near":
            fr["sharpness"] = sharpness(path, kp, o, game)
        frames[tag] = fr
        panels.append(path)
    r["frames"] = frames
    rep[name] = r


def main():
    o = parse()
    T0 = time.perf_counter()
    for d in (o["out"], o["previews"]):
        os.makedirs(d, exist_ok=True)
    rep = dict(seed=o["seed"], blender=bpy.app.version_string, numpy=np.__version__, layout=LAYOUT,
               views=dict(far=FAR, near=NEAR), res=RES,
               checks=dict(palette_L_tol=PALETTE_L_TOL, sheet_max_bytes=SHEET_MAX), previews={})
    warm, panels = dict(done=False), []
    season(o, "summer", rep, warm, panels)
    season(o, "winter", rep, warm, panels)
    out = os.path.join(o["previews"], "road_probe.png")
    info = vgeo.compose_png(panels, 2, out, full=True)
    size = os.path.getsize(out)
    with open(out, "rb") as fh:
        fsha = hashlib.sha256(fh.read()).hexdigest()[:16]
    rep["previews"]["road_probe.png"] = dict(info, bytes=size, file_sha=fsha,
                                            order="1 лето 28 м | 2 лето 14 м | 3 зима 28 м | 4 зима 14 м",
                                            verdict="ok" if size <= SHEET_MAX else "мимо: тяжелее 1,5 МБ")
    s, w = rep["summer"], rep["winter"]
    fs, fw = s["frames"], w["frames"]
    area = rep["summer"]["grid"]["size_m"][0] * rep["summer"]["grid"]["size_m"][1]
    rep["numbers"] = dict(
        rut_cm=dict(summer=s["roads"][0]["rut_cm"], winter=w["roads"][0]["rut_cm"]),
        fresh_dent_cm=dict(summer=s["roads"][0]["fresh_dent_cm"], winter=w["roads"][0]["fresh_dent_cm"]),
        groove_cm=dict(summer=s["roads"][0]["groove_cm"], winter=w["roads"][0]["groove_cm"]),
        road_earth_share=fs["far"].get("road_earth_share", {}).get("share"),
        road_area_m2=s["areas_m2"].get("road"), road_share_of_plot=round(s["areas_m2"].get("road", 0) / area, 3),
        rut_contrast_L=dict(summer_28m=fs["far"].get("rut_contrast_L"), summer_14m=fs["near"].get("rut_contrast_L"),
                            winter_28m=fw["far"].get("sled_contrast_L"), winter_14m=fw["near"].get("sled_contrast_L")),
        garden_relief_cm=dict(summer=s["fields"][0]["relief_cm"], winter=w["fields"][0]["relief_cm"]),
        build_s=dict(summer=s["time_s"]["total"], winter=w["time_s"]["total"]),
        sharpness_14m=fs["near"]["sharpness"], sheet_bytes=size, total_s=secs(T0))
    rep["rss_peak_mb"], rep["footprint_peak_mb"] = vtown.rss_mb(), vtown.footprint_mb()
    with open(os.path.join(o["out"], "road_probe.json"), "w", encoding="utf-8") as fh:
        json.dump(rep, fh, ensure_ascii=False, indent=1, default=float)
    short = dict(rep["numbers"], palette={sn: {fk: {k: v.get("diff", v.get("verdict")) for k, v in fr["palette"].items()}
                                               for fk, fr in rep[sn]["frames"].items()} for sn in ("summer", "winter")},
                 frame={sn: {fk: fr["frame"]["verdict"] for fk, fr in rep[sn]["frames"].items()} for sn in ("summer", "winter")},
                 tris={sn: rep[sn]["tris"] for sn in ("summer", "winter")}, sheet=rep["previews"]["road_probe.png"]["verdict"])
    print("ROAD_PROBE", json.dumps(short, ensure_ascii=False, default=float))


main()
