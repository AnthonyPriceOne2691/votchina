"""Фотофактуры земли для окна игры: массивы текстур Godot (техарт, 30.11.2026; слово владельца «текстуры земли нужны
еще выше разрешением, еще выше качество»). Фото — Poly Haven, CC0 (docs/лицензии.md), лежат в art/textures/ground.

Слои по порядку (номер слоя = номер в шейдере game/art/shaders/ground.gdshader):
  0 двор и утоптанная земля — park_dirt, плитка 3 м;
  1 дорога и тропа — dry_mud_field_001, 3 м;
  2 пашня и огород — brown_mud_dry, 1,3 м;
  3 луг — sparse_grass, 2 м;
  4 лес — forrest_ground_03 (хвойная подстилка), 2 м.
Выход:
  game/art/models/tex/ground_col.jpg — цвет 2048 × (2048·5), слои стопкой по вертикали (Texture2DArray);
  game/art/models/tex/ground_nrm.jpg — нормали 1024 × (1024·5): для света 1K хватает, файл вчетверо меньше.
    JPEG 4:4:4 (woodtex.write_jpg): x и y нормали лежат в цвете, а прореживание цвета 4:2:0 их портит. Цвет фото —
    4:2:0, как у источника (Blender save_render): прореживание там не видно, а файл на 10 МБ не меняется в git;
  game/art/materials/ground.tres — материал: средние по слоям (фото ложится множителем со средним 1) и плитки;
  art/out/ground_tex.json — числа; у нормалей — ошибка угла после JPEG против исходника (nrm_err_deg: среднее, 99 %,
    наибольшая по слоям), и до записи — у прежнего файла (nrm_err_before_deg), если он был.
Картинки — данные: читаем пиксели, кода из них нет. Одни входы — те же байты.
Запуск:
  blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/ground_tex.py
"""
import json
import os
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))

sys.path.insert(0, HERE)
import bpy                    # noqa: E402
import numpy as np            # noqa: E402

import woodtex as wt          # noqa: E402

LAYERS = [("yard", "park_dirt", 3.0), ("road", "dry_mud_field_001", 3.0), ("field", "brown_mud_dry", 1.3),
          ("grass", "sparse_grass", 2.0), ("forest", "forrest_ground_03", 2.0)]
SRC = os.path.join(ROOT, "art", "textures", "ground")
OUT_TEX = os.path.join(ROOT, "game", "art", "models", "tex")
OUT_MAT = os.path.join(ROOT, "game", "art", "materials", "ground.tres")
COL_N, NRM_N = 2048, 1024


def load(path):
    """Пиксели картинки как есть (байты файла / 255), строки сверху вниз, RGB."""
    im = bpy.data.images.load(path, check_existing=False)
    im.colorspace_settings.name = "Non-Color"            # без преобразований: берём ровно то, что в файле
    w, h = im.size
    px = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(px)
    bpy.data.images.remove(im)
    return px.reshape(h, w, 4)[::-1, :, :3]


def down2(a):
    """Вдвое меньше усреднением 2×2."""
    return 0.25 * (a[0::2, 0::2] + a[1::2, 0::2] + a[0::2, 1::2] + a[1::2, 1::2])


def save_jpg_photo(path, rgb, quality):
    """JPEG цвета фото через Blender (4:2:0): строки сверху вниз, значения 0..1 как есть (Non-Color). Только для цвета
    фото: данные в цвете (нормали, доли) — wt.write_jpg, 4:4:4."""
    h, w = rgb.shape[:2]
    im = bpy.data.images.new("out", w, h, alpha=False, float_buffer=False)
    im.colorspace_settings.name = "Non-Color"
    rgba = np.ones((h, w, 4), np.float32)
    rgba[..., :3] = np.clip(rgb[::-1], 0.0, 1.0)
    im.pixels.foreach_set(rgba.ravel())
    sc = bpy.context.scene
    sc.render.image_settings.file_format = "JPEG"
    sc.render.image_settings.quality = quality
    sc.render.image_settings.color_mode = "RGB"
    im.save_render(path, scene=sc)
    bpy.data.images.remove(im)
    return os.path.getsize(path)


def nrm_err(src, path):
    """Ошибка угла нормалей файла path против исходника src (строки сверху вниз, 0..1), градусы: по слоям стопки —
    среднее, 99 %, наибольшая."""
    got = load(path)
    if got.shape != src.shape:
        return None

    def unit(a):
        v = a.astype(np.float64) * 2.0 - 1.0
        return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-6)
    out = []
    n = len(LAYERS)
    h = src.shape[0] // n
    for i in range(n):
        d = np.clip((unit(src[i * h:(i + 1) * h]) * unit(got[i * h:(i + 1) * h])).sum(-1), -1.0, 1.0)
        a = np.degrees(np.arccos(d)).ravel()
        out.append([round(float(a.mean()), 2), round(float(np.percentile(a, 99)), 2), round(float(a.max()), 1)])
    return out


def main():
    t0 = time.perf_counter()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    cols, nrms, means = [], [], []
    for key, pid, tile in LAYERS:
        c = load(os.path.join(SRC, pid, pid + "_diff_2k.jpg"))
        n = load(os.path.join(SRC, pid, pid + "_nor_gl_2k.jpg"))
        assert c.shape[:2] == (COL_N, COL_N) and n.shape[:2] == (COL_N, COL_N), (pid, c.shape, n.shape)
        lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
        means.append([round(float(x), 5) for x in lin.reshape(-1, 3).mean(0)])
        cols.append(c)
        nrms.append(down2(n))
    os.makedirs(OUT_TEX, exist_ok=True)
    col_path, nrm_path = os.path.join(OUT_TEX, "ground_col.jpg"), os.path.join(OUT_TEX, "ground_nrm.jpg")
    nrm_src = np.concatenate(nrms, 0)
    err_before = nrm_err(nrm_src, nrm_path) if os.path.exists(nrm_path) else None
    nb_col = save_jpg_photo(col_path, np.concatenate(cols, 0), 92)
    nb_nrm = wt.write_jpg(nrm_path, nrm_src, 95)
    err = nrm_err(nrm_src, nrm_path)
    lines = [
        '[gd_resource type="ShaderMaterial" load_steps=4 format=3]', "",
        '[ext_resource type="Shader" path="res://art/shaders/ground.gdshader" id="1_shader"]',
        '[ext_resource type="Texture2DArray" path="res://art/models/tex/ground_col.jpg" id="2_col"]',
        '[ext_resource type="Texture2DArray" path="res://art/models/tex/ground_nrm.jpg" id="3_nrm"]', "",
        "[resource]", 'resource_name = "ground"', "render_priority = 0", 'shader = ExtResource("1_shader")',
        'shader_parameter/col_tex = ExtResource("2_col")', 'shader_parameter/nrm_tex = ExtResource("3_nrm")']
    for i, ((key, pid, tile), m) in enumerate(zip(LAYERS, means)):
        lines.append("shader_parameter/mean%d = Vector3(%.5f, %.5f, %.5f)" % (i, m[0], m[1], m[2]))
        lines.append("shader_parameter/tile%d = %.2f" % (i, tile))
    with open(OUT_MAT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    m = 4.0 / 3.0
    rep = dict(layers=[dict(n=i, key=k, photo=p, tile_m=t, mean_lin=mm, mm_per_texel=round(t / COL_N * 1000, 2))
                       for i, ((k, p, t), mm) in enumerate(zip(LAYERS, means))],
               col=dict(path=os.path.relpath(col_path, ROOT), bytes=nb_col, size=[COL_N, COL_N * len(LAYERS)]),
               nrm=dict(path=os.path.relpath(nrm_path, ROOT), bytes=nb_nrm, size=[NRM_N, NRM_N * len(LAYERS)],
                        subsampling="4:4:4", nrm_err_deg=err, nrm_err_before_deg=err_before),
               vram_mib=dict(col_bc7=round(COL_N * COL_N * len(LAYERS) * 1.0 * m / 2 ** 20, 1),
                             nrm_bc5=round(NRM_N * NRM_N * len(LAYERS) * 1.0 * m / 2 ** 20, 1)),
               seconds=round(time.perf_counter() - t0, 2))
    os.makedirs(os.path.join(ROOT, "art", "out"), exist_ok=True)
    with open(os.path.join(ROOT, "art", "out", "ground_tex.json"), "w", encoding="utf-8") as fh:
        json.dump(rep, fh, ensure_ascii=False, indent=1)
    print("GROUND_TEX", json.dumps(rep, ensure_ascii=False))


main()
