"""Проба плотности застройки (просьба геймдизайнера к вопросу 12, 30.11.2026): 3×3 избы на 2×2 клетки с зазором
между стенами 3; 4,5 и 6 м камерой игры — видно ли землю в зазорах и крыльца. Развилка вида: выбор владельца.

blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/density_probe.py -- --izba art/out --out art/out/density --previews art/previews

Избы — GLB главной команды izba.py (bld_izba_s1…s3), каждая повёрнута передом на юг: дверь к −Y, как модель с
углом 0 (механика 14.5). Числа — по маскам Workbench без сглаживания, точные цвета:
- земля: доля видимой земли в зазорах вокруг средней избы, по сторонам (юг — перед её дверью, север — за ней);
- крыльца: доля видимого крыльца средней избы и крыльца северного соседа (оно стоит в зазоре за средней избой);
для камеры по умолчанию (поворот −20°, смотрит на север) и обратной (160°, смотрит на юг), с 14, 28 и 70 м.
Превью — EEVEE, свет «день»: <previews>/density_probe.png, 3 зазора в ряд, сверху 28 м, снизу 14 м.
Проверка: в каждой маске есть все цвета (иначе сцена собрана не так) — «мимо», выход 1.
"""
import argparse
import json
import math
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bmesh                 # noqa: E402
import bpy                   # noqa: E402
import numpy as np           # noqa: E402
from mathutils import Matrix, Vector   # noqa: E402

import vgeo as g             # noqa: E402
import vlook                 # noqa: E402

GAPS = (3.0, 4.5, 6.0)
VIEWS = ((14.0, 2.5), (28.0, 1.99), (70.0, 1.99))      # расстояние, высота точки взгляда (как в игре)
YAWS = (-20.0, 160.0)
DOOR, PORCH = (77, 79), (81, 91)                       # куски двери и крыльца (json стадий избы)
HALF = 3.0                                             # полстены сруба 6×6
MASK_RES = (960, 540)
COL = dict(body=(0, 0, 0), porch_c=(1, 0, 0), porch_n=(1, 1, 0), porch=(0, 0, 1),
           S=(0, 1, 0), N=(0, 1, 1), W=(1, 0, 1), E=(1, 1, 1))


def piece_layer(me):
    """Номер куска стройки — в UV «Piece» (второй набор UV; импорт glTF может назвать его иначе)."""
    return "Piece" if "Piece" in me.uv_layers else me.uv_layers[1].name


def piece_of(me):
    uv = me.uv_layers[piece_layer(me)].data
    return [uv[p.loop_start].uv[0] for p in me.polygons]


def split_template(path, k):
    """Изба из GLB: тело и крыльцо отдельными сетками в мировых координатах, середина сруба и поворот двери к −Y."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=os.path.abspath(path))
    new = [o for o in bpy.data.objects if o not in before]
    src = next(o for o in new if o.type == "MESH")
    me = src.data.copy()
    me.transform(src.matrix_world)
    pc = piece_of(me)
    door = [p for p, u in zip(me.polygons, pc) if DOOR[0] - 0.5 < u < DOOR[1] + 0.5]
    dc = sum((p.center for p in door), Vector()) / len(door)
    parts = {}
    for part, keep in (("body", lambda u: u > 3.5 and not (PORCH[0] - 0.5 < u < PORCH[1] + 0.5)),   # без колышков
                       ("porch", lambda u: PORCH[0] - 0.5 < u < PORCH[1] + 0.5)):
        m2 = me.copy()
        bm = bmesh.new()
        bm.from_mesh(m2)
        lay = bm.loops.layers.uv[piece_layer(me)]
        dead = [f for f in bm.faces if not keep(f.loops[0][lay].uv[0])]
        bmesh.ops.delete(bm, geom=dead, context="FACES")
        bm.to_mesh(m2)
        bm.free()
        m2.name = "izba%d_%s" % (k, part)
        parts[part] = m2
    vs = [v.co for v in parts["body"].vertices if v.co.z < 1.0]
    c = Vector(((min(v.x for v in vs) + max(v.x for v in vs)) / 2, (min(v.y for v in vs) + max(v.y for v in vs)) / 2, 0))
    wall = round(math.atan2(dc.y - c.y, dc.x - c.x) / (math.pi / 2)) * (math.pi / 2)   # стена с дверью: кратно 90°
    turn = -math.pi / 2 - wall                                      # дверь — к −Y (дверь избы не посередине стены)
    shift = dc - c
    for o in new:
        bpy.data.objects.remove(o, do_unlink=True)
    print("IZBA", k, "дверь от середины сруба, м:", round(shift.x, 2), round(shift.y, 2), "поворот, °",
          round(math.degrees(turn), 1))
    return parts, c, turn


def place(mesh, name, c, turn, at):
    ob = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(ob)
    ob.matrix_world = Matrix.Translation(Vector((at[0], at[1], 0))) @ Matrix.Rotation(turn, 4, "Z") @ \
        Matrix.Translation(-c)
    return ob


def quad(name, x0, x1, y0, y1, z=0.02):
    me = bpy.data.meshes.new(name)
    me.from_pydata([(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)], [], [(0, 1, 2, 3)])
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def build(templates, gap):
    """9 изб и полосы земли вокруг средней. Возвращает объекты по ролям."""
    P = 2 * HALF + gap
    roles = dict(body=[], porch=[], porch_c=[], porch_n=[], strips={})
    for j in (-1, 0, 1):
        for i in (-1, 0, 1):
            k = (i + 1 + 3 * (j + 1)) % 3
            parts, c, turn = templates[k]
            at = (i * P, j * P)
            roles["body"].append(place(parts["body"], "body_%d_%d" % (i, j), c, turn, at))
            role = "porch_c" if (i, j) == (0, 0) else "porch_n" if (i, j) == (0, 1) else "porch"
            roles[role].append(place(parts["porch"], "porch_%d_%d" % (i, j), c, turn, at))
    h, e = HALF, HALF + gap
    roles["strips"] = dict(S=quad("strip_S", -e, e, -e, -h), N=quad("strip_N", -e, e, h, e),
                           W=quad("strip_W", -e, -h, -h, h), E=quad("strip_E", h, e, -h, h))
    return roles


def all_objs(roles):
    out = roles["body"] + roles["porch"] + roles["porch_c"] + roles["porch_n"] + list(roles["strips"].values())
    return out


def mask_counts(roles, dist, tz, yaw, path, show):
    sc = bpy.context.scene
    sc.render.engine = "BLENDER_WORKBENCH"
    sh = sc.display.shading
    sh.light, sh.color_type = "FLAT", "OBJECT"
    sh.show_shadows = sh.show_cavity = sh.show_object_outline = False
    sc.display.render_aa = "OFF"
    sc.render.dither_intensity = 0.0                    # без шума при записи 8 бит — цвета масок точные
    sc.view_settings.view_transform = "Standard"
    sc.render.resolution_x, sc.render.resolution_y = MASK_RES
    sc.render.resolution_percentage = 100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    for role in ("body", "porch", "porch_c", "porch_n"):
        for o in roles[role]:
            o.color = COL[role] + (1.0,)
            o.hide_render = role not in show
    for k, o in roles["strips"].items():
        o.color = COL[k] + (1.0,)
        o.hide_render = "strips" not in show
    for nm in ("ground", "yard"):
        if nm in bpy.data.objects:
            bpy.data.objects[nm].hide_render = True
    g.game_camera(sc, (0.0, 0.0, tz), dist, yaw)
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    a = np.round(g.load_png(path)[..., :3] * 255).astype(np.int32)
    key = a[..., 0] * 65536 + a[..., 1] * 256 + a[..., 2]
    out = {}
    for name, c in COL.items():
        out[name] = int((key == (c[0] * 255) * 65536 + (c[1] * 255) * 256 + c[2] * 255).sum())
    return out


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--izba", default=os.path.join(HERE, "..", "out"))
    ap.add_argument("--out", default=os.path.join(HERE, "..", "out", "density"))
    ap.add_argument("--previews", default=os.path.join(HERE, "..", "previews"))
    A = ap.parse_args(argv)
    os.makedirs(A.out, exist_ok=True)
    res, bad, shots = {}, [], {}
    for gap in GAPS:
        g.fresh_scene()
        templates = [split_template(os.path.join(A.izba, "bld_izba_s%d.glb" % s), s) for s in (1, 2, 3)]
        roles = build(templates, gap)
        key_g = ("%.1f" % gap).replace(".", ",")
        res[key_g] = {}
        for dist, tz in VIEWS:
            for yaw in YAWS:
                tag = "g%s_d%d_y%d" % (key_g, dist, yaw)
                full = mask_counts(roles, dist, tz, yaw, os.path.join(A.out, tag + "_a.png"),
                                   ("body", "porch", "porch_c", "porch_n", "strips"))
                free = mask_counts(roles, dist, tz, yaw, os.path.join(A.out, tag + "_b.png"), ("strips",))
                solo = mask_counts(roles, dist, tz, yaw, os.path.join(A.out, tag + "_c.png"), ("porch_c", "porch_n"))
                row = {}
                for side in ("S", "N", "W", "E"):
                    if free[side] == 0:
                        bad.append("%s: полоса %s не в кадре" % (tag, side))
                    row["ground_" + side] = round(full[side] / max(1, free[side]), 3)
                for pr in ("porch_c", "porch_n"):
                    if solo[pr] == 0:
                        row[pr] = None                  # крыльцо за краем кадра
                    else:
                        row[pr] = round(full[pr] / solo[pr], 3)
                res[key_g]["%d м, поворот %d°" % (dist, yaw)] = row
                print("DENSITY", key_g, dist, yaw, json.dumps(row))
        # превью: EEVEE, свет «день», камера по умолчанию; избы — тем же импортом, что диорама (цвет вершин × лист
        # фактуры, без колышков), маски скрыты
        for o in all_objs(roles):
            o.hide_render = True
        tex = os.path.join(A.izba, "tex")
        wood = g.make_material_tex("mat_wood_grain", os.path.join(tex, "wood_g050_col.png"),
                                   os.path.join(tex, "wood_g050_nrm.png"))
        P = 2 * HALF + gap
        for j in (-1, 0, 1):
            for i in (-1, 0, 1):
                k = (i + 1 + 3 * (j + 1)) % 3
                parts, c, turn = templates[k]
                at = Vector((i * P, j * P, 0.0)) - Matrix.Rotation(turn, 4, "Z") @ c
                g.import_model(os.path.join(A.izba, "bld_izba_s%d.glb" % (k + 1)), tuple(at), math.degrees(turn), wood,
                               finished=True)
        for dist, tz in VIEWS[:2]:
            pth = os.path.join(A.out, "shot_g%s_d%d.png" % (key_g, dist))
            if "ground" not in bpy.data.objects:
                g.render_png(pth, res=(64, 36), engine="eevee", samples=1, game=dict(target=(0, 0, tz), dist=dist))
            bpy.data.objects["ground"].hide_render = False
            vlook.apply("day")
            g.render_png(pth, res=(640, 360), engine="eevee", samples=32, game=dict(target=(0, 0, tz), dist=dist))
            shots[(gap, dist)] = pth
    order = [shots[(gp, 28.0)] for gp in GAPS] + [shots[(gp, 14.0)] for gp in GAPS]
    sheet = os.path.join(A.previews, "density_probe.png")
    info = g.compose_png(order, 3, sheet, full=True)
    with open(os.path.join(A.out, "density_probe.json"), "w", encoding="utf-8") as f:
        json.dump(dict(gaps_m=list(GAPS), views=[list(v) for v in VIEWS], yaws=list(YAWS), result=res,
                       sheet=dict(path="art/previews/density_probe.png", info=info if isinstance(info, dict) else None)),
                  f, ensure_ascii=False,
                  indent=1)
    print("SHEET", sheet, info)
    print("VERDICT", "в порядке" if not bad else "мимо: " + "; ".join(bad))
    if bad:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
