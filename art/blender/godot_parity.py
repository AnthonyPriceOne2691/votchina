"""Сверка кадра Godot с кадром Blender (техарт, 29.11.2026): та же изба, та же камера, то же солнце, тот же свет.

Снимок клиента (game/godot.sh snap) пишет рядом с PNG json: где изба, где камера и куда смотрит, угол камеры,
высоту и азимут солнца, файл света. Здесь Blender ставит то же и рендерит в половину кадра. Сравнение — числами,
только по пикселям избы (маска из второго рендера без земли, ужата на 2 точки от края):
- яркость L*: середина, 10-я и 90-я доли; отдельно светлые и тёмные места (по кадру Blender);
- цвет: середина насыщенности (C*) и оттенок (a*, b*);
- совпадение кадров: лучший сдвиг по корреляции перепадов яркости (±4 точки).
«мимо» — середина L* всей избы, её светлых или тёмных мест разошлась больше чем на 2,5 (около одного порога
заметности, ΔE 2,3), насыщенность — больше чем на 3, края (10-я и 90-я доли L*) — больше чем на 4, или кадры сдвинуты.
Проверено на деле: снимки 29.11 на временном свете клиента (на свету +3,8, в тени −3,7, насыщенность в тени −8;
ведущий заметил это глазом) — «мимо», снимки со светом game/art/look/summer.tscn — в допуске.
Подсадки: --plant bright (кадр Godot светлее в 1,25 раза) и --plant shift (сдвиг на 3 точки) обязаны дать «мимо».
Картинки глазами не нужны; лист «Blender | Godot» кладётся в --out для того, кто захочет посмотреть.

Оси: Godot — вверх +Y, север −Z, восток +X; Blender — вверх +Z, север +Y. Точка Godot (x, y, z) -> Blender (x, −z, y);
так же переводит и импорт glTF, поэтому изба без поворота в Godot = изба без поворота в Blender.
Азимут солнца — от севера по часовой (90 — восток), как в vlook.py.

Запуск из корня проекта:
  blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/godot_parity.py -- \
      --snap game/out/snap/izba_look.json --snap game/out/snap/izba_look_close.json --out art/out/parity
"""
import argparse
import json
import math
import os
import sys
import time

sys.dont_write_bytecode = True       # не писать __pycache__ в art/blender
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Vector  # noqa: E402

import vgeo as g  # noqa: E402
import vlook  # noqa: E402

TOL_MEDIAN, TOL_EDGES, TOL_CHROMA, TOL_SHIFT = 2.5, 4.0, 3.0, 1


def _args():
    argv = sys.argv
    return argv[argv.index("--") + 1:] if "--" in argv else []


ap = argparse.ArgumentParser()
ap.add_argument("--snap", action="append", required=True, help="json снимка Godot (PNG рядом, с тем же именем)")
ap.add_argument("--game", default="game", help="папка проекта Godot (для путей res://)")
ap.add_argument("--out", default="art/out/parity")
ap.add_argument("--scale", type=int, default=2, help="во сколько раз меньше кадра Godot рендерить")
ap.add_argument("--samples", type=int, default=32)
ap.add_argument("--plant", choices=("bright", "shift"), help="подсадка: испортить кадр Godot — проверка обязана сказать «мимо»")
A = ap.parse_args(_args())


def res_path(p):
    return os.path.join(A.game, p[len("res://"):]) if p.startswith("res://") else p


def g2b(x, y, z):
    return Vector((x, -z, y))


def read_rgba(path):
    """PNG -> массив (высота, ширина, 4) значений 0..1 как в файле (sRGB), строки снизу вверх, как в Blender."""
    im = bpy.data.images.load(path, check_existing=False)
    w, h = im.size
    buf = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(buf)
    bpy.data.images.remove(im)
    return buf.reshape(h, w, 4)


def s2l(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def lab(srgb):
    """sRGB 0..1 -> L*, a*, b* (D65)."""
    lin = s2l(np.clip(srgb, 0.0, 1.0))
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]], np.float64)
    xyz = lin @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16.0 / 116.0)
    return 116.0 * f[..., 1] - 16.0, 500.0 * (f[..., 0] - f[..., 1]), 200.0 * (f[..., 1] - f[..., 2])


def erode(m, r):
    out = m.copy()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            out &= np.roll(np.roll(m, dy, 0), dx, 1)
    return out


def stats(L, a, b, m):
    v = L[m]
    c = np.hypot(a[m], b[m])
    return dict(L_median=round(float(np.median(v)), 2), L_p10=round(float(np.percentile(v, 10)), 2),
                L_p90=round(float(np.percentile(v, 90)), 2), C_median=round(float(np.median(c)), 2),
                a_median=round(float(np.median(a[m])), 2), b_median=round(float(np.median(b[m])), 2))


def best_shift(Lb, Lg, m, r=4):
    """Сдвиг кадра Godot относительно Blender по корреляции перепадов яркости внутри маски."""
    def grad(L):
        gx = np.zeros_like(L)
        gy = np.zeros_like(L)
        gx[:, 1:-1] = L[:, 2:] - L[:, :-2]
        gy[1:-1, :] = L[2:, :] - L[:-2, :]
        return np.hypot(gx, gy)
    gb, gg = grad(Lb), grad(Lg)
    vb = gb[m] - gb[m].mean()
    best, scores = (0, 0), {}
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            sh = np.roll(np.roll(gg, -dy, 0), -dx, 1)[m]
            vg = sh - sh.mean()
            s = float((vb * vg).sum() / math.sqrt(float((vb * vb).sum() * (vg * vg).sum()) + 1e-12))
            scores[(dx, dy)] = s
            if s > scores.get(best, -2):
                best = (dx, dy)
    return best, round(scores[best], 4), round(scores[(0, 0)], 4)


def setup(snap, wood):
    """Сцена под снимок (на чистой сцене): изба, земля, свет профиля, солнце и камера снимка."""
    sc = bpy.context.scene
    iz = Vector((snap["изба_x"], snap["изба_y"], snap["изба_z"]))
    g.import_model(res_path(snap["изба"]), (0.0, 0.0, 0.0), 0.0, wood, finished=True)
    gm = bpy.data.materials.new("mat_ground")
    try:
        gm.use_nodes = True
    except Exception:
        pass
    gc = g.lin(g.hexs(g.PAL["grass"]))
    gm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (gc[0], gc[1], gc[2], 1)
    gm.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 1.0
    me = bpy.data.meshes.new("ground")
    h = 150.0
    me.from_pydata([(-h, -h, 0), (h, -h, 0), (h, h, 0), (-h, h, 0)], [], [(0, 1, 2, 3)])
    me.materials.append(gm)
    ground = bpy.data.objects.new("ground", me)
    sc.collection.objects.link(ground)
    look = {v: k for k, v in vlook.GODOT_FILES.items()}.get(os.path.basename(snap.get("свет", "")), "day")
    vlook.apply(look)
    sun = snap["солнце"]
    d = vlook.to_sun(sun["азимут_град"], sun["высота_град"])
    bpy.data.objects["sun"].rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    cam = snap["камера"]
    pos = g2b(cam["камера_x"] - iz.x, cam["камера_y"] - iz.y, cam["камера_z"] - iz.z)
    tgt = g2b(cam["цель_x"] - iz.x, cam["цель_y"] - iz.y, cam["цель_z"] - iz.z)
    cd = bpy.data.cameras.new("cam")
    cd.type = "PERSP"
    cd.sensor_fit = "VERTICAL"
    cd.angle_y = math.radians(cam["угол_град"])
    cd.clip_start, cd.clip_end = cam["ближняя_м"], cam["дальняя_м"]
    co = bpy.data.objects.new("cam", cd)
    sc.collection.objects.link(co)
    co.location = pos
    co.rotation_euler = (tgt - pos).to_track_quat("-Z", "Y").to_euler()
    sc.camera = co
    w, h_px = (int(x) for x in snap["кадр_пикселей"].split("x"))
    sc.render.engine = next(e.identifier for e in sc.render.bl_rna.properties["engine"].enum_items
                            if "EEVEE" in e.identifier)
    sc.eevee.taa_render_samples = A.samples
    sc.render.resolution_x, sc.render.resolution_y = w // A.scale, h_px // A.scale
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"
    return ground, look, (pos, tgt, d)


def main():
    os.makedirs(A.out, exist_ok=True)
    report = dict(tolerance=dict(L_median=TOL_MEDIAN, L_p10_p90=TOL_EDGES, C_median=TOL_CHROMA, shift_px=TOL_SHIFT),
                  plant=A.plant, frames={})
    verdict_all = "в допуске"
    for sp in A.snap:
        t0 = time.perf_counter()
        with open(sp, encoding="utf-8") as fh:
            snap = json.load(fh)
        name = snap["имя"]
        tex = os.path.join(os.path.dirname(res_path(snap["изба"])), "tex")
        g.fresh_scene()
        wood = g.make_material_tex("mat_wood_grain", os.path.join(tex, "wood_g050_col.png"),
                                   os.path.join(tex, "wood_g050_nrm.png"))
        ground, look, (pos, tgt, sund) = setup(snap, wood)
        sc = bpy.context.scene
        full = os.path.abspath(os.path.join(A.out, name + "_blender.png"))
        sc.render.image_settings.color_mode = "RGB"
        sc.render.filepath = full
        bpy.ops.render.render(write_still=True)
        ground.hide_render = True                    # маска избы: без земли, фон прозрачный
        sc.render.film_transparent = True
        sc.render.image_settings.color_mode = "RGBA"
        mpath = os.path.abspath(os.path.join(A.out, name + "_mask.png"))
        sc.render.filepath = mpath
        bpy.ops.render.render(write_still=True)
        B = read_rgba(full)[..., :3].astype(np.float64)
        M = read_rgba(mpath)[..., 3] > 0.99
        G = read_rgba(os.path.splitext(sp)[0] + ".png")[..., :3].astype(np.float64)
        hh, ww = B.shape[:2]
        s = A.scale
        G = G[:hh * s, :ww * s].reshape(hh, s, ww, s, 3)
        G = np.clip(s2l(G).mean(axis=(1, 3)), 0.0, 1.0)              # уменьшение — в линейном
        if A.plant == "bright":
            G = np.clip(G * 1.25, 0.0, 1.0)
        elif A.plant == "shift":
            G = np.roll(G, 3, axis=1)
        G = np.where(G <= 0.0031308, G * 12.92, 1.055 * G ** (1 / 2.4) - 0.055)
        m = erode(M, 2)
        Lb, ab, bb = lab(B)
        Lg, ag, bg = lab(G)
        lo, hi = np.percentile(Lb[m], 40), np.percentile(Lb[m], 60)
        parts = dict(all=m, light=m & (Lb >= hi), dark=m & (Lb <= lo))
        fr = dict(snap=sp, look=look, pixels=int(m.sum()), coverage=round(float(M.mean()), 4),
                  camera_blender=[round(x, 3) for x in pos], target_blender=[round(x, 3) for x in tgt],
                  sun_blender=[round(x, 4) for x in sund])
        for k, mk in parts.items():
            sb, sg = stats(Lb, ab, bb, mk), stats(Lg, ag, bg, mk)
            fr[k] = dict(blender=sb, godot=sg, delta={q: round(sg[q] - sb[q], 2) for q in sb})
        shift, sc_best, sc_zero = best_shift(Lb, Lg, m)
        fr["shift_px"] = dict(best=list(shift), corr_best=sc_best, corr_at_zero=sc_zero)
        why = []
        for k, title in (("all", "изба"), ("light", "свет"), ("dark", "тень")):
            d = fr[k]["delta"]
            if abs(d["L_median"]) > TOL_MEDIAN:
                why.append("%s: L* %+.1f" % (title, d["L_median"]))
            if abs(d["C_median"]) > TOL_CHROMA:
                why.append("%s: насыщенность %+.1f" % (title, d["C_median"]))
        d = fr["all"]["delta"]
        if max(abs(d["L_p10"]), abs(d["L_p90"])) > TOL_EDGES:
            why.append("края L* %+.1f / %+.1f" % (d["L_p10"], d["L_p90"]))
        if max(abs(shift[0]), abs(shift[1])) > TOL_SHIFT:
            why.append("сдвиг кадров %s" % (shift,))
        fr["verdict"] = "мимо: " + "; ".join(why) if why else "в допуске"
        if why:
            verdict_all = "мимо"
        fr["seconds"] = round(time.perf_counter() - t0, 2)
        side = os.path.join(A.out, name + "_sheet.png")
        gp = os.path.join(A.out, name + "_godot_half.png")
        g.save_png_small(G, gp)
        g.compose_png([full, gp], 2, side)
        report["frames"][name] = fr
        print("PARITY", name, fr["verdict"], "| L* Blender/Godot:", fr["all"]["blender"]["L_median"],
              fr["all"]["godot"]["L_median"], "| свет", fr["light"]["delta"]["L_median"], "| тень",
              fr["dark"]["delta"]["L_median"], "| сдвиг", shift, "| точек", fr["pixels"])
    report["verdict"] = verdict_all
    with open(os.path.join(A.out, "godot_parity.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    print("PARITY_ALL", verdict_all)
    if verdict_all != "в допуске":
        raise SystemExit(1)              # json уже записан


main()
