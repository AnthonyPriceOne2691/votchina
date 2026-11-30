"""Ткани и лица фигуры: сборка листов и превью (техарт, 30.11.2026).

Собирает:
- game/art/models/tex/cloth_layers_col.jpg (JPEG 92) и cloth_layers_nrm.jpg (JPEG 95) — шесть тканей стопкой
  (vcloth.build_layers; превью берёт ткани, прочитанные из этих JPEG, — сжатие видно);
- game/art/models/tex/faces_atlas.png — атлас лиц 6 × 3 по art/people/people.json (vfaces.build_atlas);
- art/previews/people_cloth.png — превью до 1,5 МБ, ряды:
  1) образцы плоско: 7,8 × 7,8 см в точку листа, свет сверху слева; понёва — в трёх раскрасках;
  2) цилиндр (r 12 см) под солнцем «день» (vlook) с 2 м — кусок кадра в точку экрана;
  3) он же с 14 м целиком, точки экрана увеличены вдвое;
  4) атлас лиц (столбцы — люди, строки — спокойное, довольное, голодное) и 18 голов из Blender: голова мужчины
     аниматора, развёртка лица — его face_uv, атлас — как его возьмёт Godot (с переворотом v экспортёром).
  Точка экрана — как в окне: угол обзора 30° по вертикали, 1600 строк; наклон камеры 42° (так на 14 м).
Порядок образцов: лён небелёный, лён белёный, сукно, понёва синяя, чёрная, тёмная, кожа обуви, овчина. Цвета —
из art/people/people.json (рубаха Ждана, рубаха Гостяты, порты Ждана, понёвы, обувь Ждана, светлое покрывало).
Запуск из корня проекта:
  blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/people_cloth.py -- --tmp ПАПКА
  --tex ПАПКА — куда класть листы (по умолчанию game/art/models/tex); --no-preview — только листы и атлас.
Печатает PEOPLE_CLOTH {…}: числа слоёв (контраст на мипмапах, шов, наклон нормалей), видеопамять, ΔE кожи и дерева.
"""
import hashlib
import json
import math
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bmesh  # noqa: E402
import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Vector  # noqa: E402

import vcloth  # noqa: E402
import vfaces  # noqa: E402
import vlook  # noqa: E402
import woodtex as wt  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(HERE))
PEOPLE = os.path.join(ROOT, "art", "people", "people.json")
PREVIEW = os.path.join(ROOT, "art", "previews", "people_cloth.png")
ROWS_PX = 1600
FOV = math.radians(30.0)
ELEV = 42.0
SW = 160                                   # сторона клетки превью
BG = (232, 228, 220)
WOOD = {"дерево светлое": "#C49A6C", "торец": "#E2C39A", "дерево тёмное": "#7A5234"}


def _argv():
    return sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def flag(name):
    return name in _argv()


def value(name, default):
    a = _argv()
    return a[a.index(name) + 1] if name in a else default


def s2l(h):
    return vfaces.s2l(h)


def lab(h):
    c = s2l(h)
    M = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = M @ c / np.array([0.9505, 1.0, 1.089])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.array([116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])])


def sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()[:16]


def albedo(col, dye, colorway=None):
    """Как в шейдере: множитель × 2 × цвет вершин; понёва — доли нитей × раскраска × тон."""
    if colorway is None:
        return col / vcloth.CLOTH_MEAN * s2l(dye)
    t = (col - vcloth.PONEVA_BIAS) / vcloth.CLOTH_MEAN                # доли нитей с подставкой, как в шейдере
    g, r, w = (s2l(h) for h in vcloth.PONEVA[colorway][1:])
    return np.clip(t[..., 0:1] * g + t[..., 1:2] * r + t[..., 2:3] * w, 0.0, None) * s2l(dye)


def flat(alb, nrm):
    L = np.array([-0.45, 0.55, 0.70])
    L = L / np.linalg.norm(L)
    sh = 0.30 + 0.70 * np.clip(nrm[:SW, :SW] @ L, 0.0, None) / L[2]
    return wt.to8(wt.l2s(np.clip(alb[:SW, :SW] * sh[..., None], 0.0, 1.0)))


# ---------------- Blender ----------------
def scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    ids = [e.identifier for e in sc.render.bl_rna.properties["engine"].enum_items]
    sc.render.engine = next(i for i in ids if "EEVEE" in i)
    try:
        sc.eevee.taa_render_samples = 8
    except Exception:
        pass
    try:
        bpy.context.preferences.system.anisotropic_filter = "FILTER_16"
    except Exception:
        pass
    sc.view_settings.view_transform = "Standard"
    try:
        sc.view_settings.look = "None"
    except Exception:
        pass
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    sc.render.resolution_percentage = 100
    vlook.apply("day")
    gm = bpy.data.materials.new("ground")
    gm.use_nodes = True
    gm.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (*s2l("#759A52"), 1.0)
    gm.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.95
    me = bpy.data.meshes.new("ground")
    me.from_pydata([(-30, -30, 0), (30, -30, 0), (30, 30, 0), (-30, 30, 0)], [], [(0, 1, 2, 3)])
    me.materials.append(gm)
    sc.collection.objects.link(bpy.data.objects.new("ground", me))
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    return sc, cam


def image(name, arr, non_color):
    H, W = arr.shape[:2]
    img = bpy.data.images.new(name, W, H, alpha=True, float_buffer=True)
    px = np.ones((H, W, 4), np.float32)
    px[..., :3] = arr[::-1]
    img.pixels.foreach_set(px.ravel())
    if non_color:
        img.colorspace_settings.name = "Non-Color"
    return img


def material(name, alb, nrm, rough, spec):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexImage")
    tc.image = image(name + "_c", alb, False)
    tn = nt.nodes.new("ShaderNodeTexImage")
    tn.image = image(name + "_n", nrm * 0.5 + 0.5, True)
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nm.uv_map = "UVMap"
    nt.links.new(tc.outputs["Color"], b.inputs["Base Color"])
    nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    b.inputs["Roughness"].default_value = rough
    for key in ("Specular IOR Level", "Specular"):
        if key in b.inputs:
            b.inputs[key].default_value = spec
            break
    return m


def cylinder(name, mat, r=0.12, h=0.26, seg=96):
    """Цилиндр с развёрткой договора: u — дуга от шва сзади (+Y, от камеры), v — высота; в плитках 0,5 м."""
    bm = bmesh.new()
    uvl = bm.loops.layers.uv.new("UVMap")
    T = vcloth.TILE_M
    bot = [bm.verts.new((r * math.sin(2 * math.pi * k / seg), r * math.cos(2 * math.pi * k / seg), 0.0)) for k in range(seg)]
    top = [bm.verts.new((v.co.x, v.co.y, h)) for v in bot]
    for k in range(seg):
        k1 = (k + 1) % seg
        f = bm.faces.new((bot[k], bot[k1], top[k1], top[k]))
        f.smooth = True
        u0, u1 = 2 * math.pi * r * k / seg / T, 2 * math.pi * r * (k + 1) / seg / T
        for lp, uv in zip(f.loops, ((u0, 0.0), (u1, 0.0), (u1, h / T), (u0, h / T))):
            lp[uvl].uv = uv
    cap = bm.faces.new(top)
    for lp in cap.loops:
        lp[uvl].uv = (lp.vert.co.x / T, lp.vert.co.y / T)
    me = bpy.data.meshes.new(name)
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def render(sc, cam, target, dist, elev, size_m, res, path, aspect=1.0):
    e = math.radians(elev)
    t = Vector(target)
    cam.location = t + Vector((0.0, -math.cos(e) * dist, math.sin(e) * dist))
    cam.rotation_euler = (t - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.sensor_fit = "VERTICAL"
    cam.data.angle_y = 2.0 * math.atan(size_m / 2.0 / dist)
    cam.data.clip_start = 0.05
    sc.render.resolution_x, sc.render.resolution_y = int(round(res * aspect)), res
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(path)
    w, h = img.size
    buf = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(buf)
    bpy.data.images.remove(img)
    return wt.to8(buf.reshape(h, w, 4)[::-1, :, :3])


def head(name, mat, col, row, loc):
    """Голова мужчины аниматора (body.head_center): радиусы x 0,083, глубина 0,096, высота 0,108 м; лицо к −Y
    (в glTF +z). Перед — проекция face_uv, атлас — клетка (col, row) с переворотом v, как в Godot."""
    rx, ry, rz = 0.083, 0.096, 0.108
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=40, v_segments=28, radius=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * rx, v.co.y * ry, v.co.z * rz))
    uvl = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        f.smooth = True
        front = all(lp.vert.co.y < 1e-6 for lp in f.loops)
        for lp in f.loops:
            p = lp.vert.co
            u, v = (0.5 + p.x / (2 * rx), 0.5 + p.z / (2 * rz)) if front else (0.01, 0.01)
            lp[uvl].uv = ((col + u) / 6.0, 1.0 - (row + 1.0 - v) / 3.0)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    ob.location = loc
    bpy.context.scene.collection.objects.link(ob)
    return ob


def head_material(name, atlas_img, skin_hex):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    tx = nt.nodes.new("ShaderNodeTexImage")
    tx.image = atlas_img
    mul = nt.nodes.new("ShaderNodeVectorMath")
    mul.operation = "MULTIPLY"
    mul.inputs[1].default_value = tuple(s2l(skin_hex))
    nt.links.new(tx.outputs["Color"], mul.inputs[0])
    nt.links.new(mul.outputs[0], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = 0.7
    return m


def main():
    tex_dir = value("--tex", os.path.join(ROOT, "game", "art", "models", "tex"))
    tmp = value("--tmp", "")
    if not flag("--no-preview") and not tmp:
        raise SystemExit("нужен --tmp ПАПКА для кадров превью (не в проекте)")
    rel = (lambda p: os.path.relpath(p, ROOT))
    with open(PEOPLE, encoding="utf-8") as fh:
        P = json.load(fh)
    info = vcloth.build_layers(tex_dir)
    arrays = info.pop("arrays")
    cols, nrms = arrays["col"], arrays["nrm"]
    faces = vfaces.build_atlas(PEOPLE, os.path.join(tex_dir, "faces_atlas.png"))
    faces.pop("linear")
    out = dict(cloth={k: v for k, v in info.items()}, faces=faces,
               sha={k: sha(os.path.join(tex_dir, f)) for k, f in
                    (("col", "cloth_layers_col.jpg"), ("nrm", "cloth_layers_nrm.jpg"), ("faces", "faces_atlas.png"))})
    de = {}
    for key, t in P["skin_tones"].items():
        if isinstance(t, dict):
            de[key] = {w: round(float(np.linalg.norm(lab(t["hex"]) - lab(c))), 1) for w, c in WOOD.items()}
    out["skin_dE_wood"] = de
    if flag("--no-preview"):
        print("PEOPLE_CLOTH " + json.dumps(out, ensure_ascii=False))
        return
    # образцы
    ppl = {p["id"]: p for p in P["people"]}
    zh, go = ppl["zhdan"]["clothes"], ppl["gostyata"]["clothes"]
    samples = [(0, zh["shirt"]["color"], None), (1, go["shirt"]["color"], None), (2, zh["pants"]["color"], None),
               (3, go["poneva"]["tone"], 0), (3, go["poneva"]["tone"], 1), (3, go["poneva"]["tone"], 2),
               (4, zh["shoes"]["color"], None), (5, P["blanket"]["variants"]["светлая овчина"], None)]
    sc, cam = scene()
    sc.eevee.taa_render_samples = 1                             # как в окне: ткань — одна выборка на точку экрана
    row1, row2, row3 = [], [], []
    for k, (layer, dye, cw) in enumerate(samples):
        name = vcloth.LAYERS[layer]
        alb = albedo(cols[layer], dye, cw)
        nrm = nrms[layer]
        row1.append(flat(alb, nrm))
        mat = material("m%d" % k, np.clip(alb, 0.0, 1.0), nrm, vcloth.ROUGH[name], 0.5 if name == "leather" else 0.4)
        ob = cylinder("c%d" % k, mat)
        ppm2 = ROWS_PX / (2 * 2.0 * math.tan(FOV / 2))
        ppm14 = ROWS_PX / (2 * 14.0 * math.tan(FOV / 2))
        row2.append(render(sc, cam, (0, -0.12, 0.13), 2.0, ELEV, SW / ppm2, SW, os.path.join(tmp, "c2_%d.png" % k)))
        r14 = render(sc, cam, (0, 0, 0.13), 14.0, ELEV, (SW // 2) / ppm14, SW // 2, os.path.join(tmp, "c14_%d.png" % k))
        row3.append(np.repeat(np.repeat(r14, 2, 0), 2, 1))
        ob.hide_render = True
    # головы
    atlas_img = bpy.data.images.load(os.path.join(tex_dir, "faces_atlas.png"))
    for p in P["people"]:
        col = p["face"]["column"]
        hm = head_material("h%d" % col, atlas_img, P["skin_tones"][p["skin"]]["hex"])
        for row in range(3):
            head("head%d_%d" % (col, row), hm, col, row, (-0.55 + 0.22 * col, 0.0, 1.60 + 0.26 * (1 - row)))
    sc.eevee.taa_render_samples = 8
    hw, hh = 560, 384
    heads = render(sc, cam, (0.0, 0.0, 1.60), 3.0, 8.0, 0.96, hh, os.path.join(tmp, "heads.png"), hw / hh)
    # лист
    g = 10
    atlas8 = _read_png_rgb(os.path.join(tex_dir, "faces_atlas.png"))[::2, ::2]
    W = 8 * SW + 9 * g
    H = 3 * SW + atlas8.shape[0] + 5 * g
    sheet = np.empty((H, W, 3), np.uint8)
    sheet[:] = BG
    for r, row in enumerate((row1, row2, row3)):
        for k, im in enumerate(row):
            y, x = g + r * (SW + g), g + k * (SW + g)
            sheet[y:y + SW, x:x + SW] = im[:SW, :SW]
    y = g + 3 * (SW + g)
    sheet[y:y + atlas8.shape[0], g:g + atlas8.shape[1]] = atlas8
    x = 2 * g + atlas8.shape[1]
    hw2 = min(hw, W - x - g)
    sheet[y:y + hh, x:x + hw2] = heads[:hh, :hw2]
    nbytes = wt.write_png(PREVIEW, sheet)
    q = 1
    while nbytes > 1.5e6 and q < 16:
        q *= 2
        nbytes = wt.write_png(PREVIEW, (sheet // q * q + q // 2).astype(np.uint8))
    out["preview"] = dict(path=rel(PREVIEW), size=[W, H], bytes=nbytes, quant=q)
    print("PEOPLE_CLOTH " + json.dumps(out, ensure_ascii=False))


def _read_png_rgb(path):
    img = bpy.data.images.load(path)
    w, h = img.size
    buf = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(buf)
    bpy.data.images.remove(img)
    return wt.to8(buf.reshape(h, w, 4)[::-1, :, :3])


main()
