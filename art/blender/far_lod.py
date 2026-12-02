"""Готовая постройка для окна и простая тень вдали (техарт, 30.11.2026; заявка ведущего «дальние уровни изб и теней»:
деревня из 101 избы — 2,34 млн примитивов с тенями и 94 вызова, около предела производства §9; вид не портим).

Для каждой модели (--models, по умолчанию избы s1..s3) из game/art/models; выход — туда же, рядом со стройкой. Новому
GLB скрипт пишет и .import (Godot берёт его при импорте и дописывает своё; есть — не трогает): у готовой материал
wood_done.tres, уровни детализации и сетка тени; у тени (--shadow) — shadow_only.tres, без касательных и уровней.
Что Godot взял так, проверяет game/art/tools/check_far.gd (с подсадками). Как окно переключает — ответ в заявке «дальние уровни изб».
- <model>_done.glb — готовая постройка: та же сетка, что у стройки, без колышков. Вершины и их данные берутся байт
  в байт из GLB стройки, Blender сетку не пересобирает: вид вблизи тот же. Номер куска (второй UV) остаётся — по
  нему ночью светится окошко (lupa_glow). Материал в .import — wood_done.tres: шейдер wood_done.gdshader — то же
  тело wood_build.gdshaderinc без кусков стройки, выреза лупы и discard, поэтому глубина и тени дешевле. Уровни
  детализации и сетку тени для глубины строит Godot при импорте (meshes/generate_lods, create_shadow_meshes): у
  готовой постройки кусков нет, вершины можно сливать. У сетки стройки это выключено: там куски.
  Дверь (куски стадии «door» из json стадий) — свой узел door рядом с корпусом, в осях модели, без своего сдвига (клиент
  и ведущий, 02.12): днём окно открывает её шейдером стройки (lupa_door_open, петля — door.center минус половина
  width_m), а wood_done вершины не двигает. Материал двери — wood_izba.tres; у её сетки в .import нет уровней
  детализации и сетки тени, как у всех сеток по кускам. Окошко со свечением остаётся в корпусе.
- <model>_shadow.glb — простая тень вдали, только с ключом --shadow, в игру пока не идёт (02.12). Оболочки сруба, кровли
  и крыльца, каждая выпуклая и замкнутая, около 600 треугольников. Тень на земле — та же: покрытие 100 %, шире не
  больше чем на 10 %, заход за настоящую до 0,44 м (числа — far_lod.json, shadow). Но оболочка больше самой избы: выпуски
  брёвен на углах (~0,3 м), свес над фронтоном (~0,5 м), заливка проёмов. Окно с ней вместо тени избы затемнило бы
  освещённые стены и фронтоны: они внутри оболочки. Если замер покажет, что тени вдали дороги, — переделка: отсечение
  лицевых граней в шейдере тени (в карту теней идут только тыльные — освещённое внутри оболочки не затеняется), кровля
  скатами отдельно, крыльцо по кускам, сверка лучами по освещённым поверхностям. Пока окно берёт тень готовой сетки:
  Godot строит для неё свою сетку тени (create_shadow_meshes) и рисует простым материалом.
Проверки с подсадками (провал — код 1, «мимо»):
- в _done нет колышков, и ни один треугольник без колышка не пропал (сверка по кускам; подсадка — потерянный
  треугольник окошка); в корпусе нет кусков двери, в узле door — только они (подсадка — кусок двери в корпусе);
- оболочка тени замкнута: по каждому ребру треугольников в одну сторону столько же, сколько в другую (правило
  владельца «свет не идёт сквозь закрытое»; подсадка — снятая грань);
- тень оболочки — та же, что у постройки: силуэт вдоль солнца (8 сторон × высоты 15°, 35°, 55°, клетка 4 см)
  покрывает силуэт постройки не меньше COVER_MIN и шире не больше EXCESS_MAX (подсадка — оболочка без кровли);
  reach_m — на сколько метров тень оболочки заходит за настоящую.
Числа — art/out/far/far_lod.json. Одни входы — те же байты.
Запуск из корня проекта:
  blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/far_lod.py -- [--models bld_izba_s1,…]
      [--shadow]  — записать и оболочку тени (только для проб)
Около 5 с на избу.
"""
import argparse
import json
import math
import os
import struct
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)

import bmesh                  # noqa: E402
import numpy as np            # noqa: E402

GAME = os.path.join(ROOT, "game", "art", "models")   # входы: GLB и json стадий постройки
OUT = os.path.join(ROOT, "art", "out", "far")
DST = GAME                          # рядом со стройкой; .import пишем сами (write_import): без него Godot возьмёт
                                    # встроенный материал, и check_materials упадёт
NO_SHADOW = ("mark", "stones")      # колышков у готовой нет; камни цоколя — в земле
PORCH = ("porch",)
YARD = ("floor", "vymostka", "fence", "veshala", "frames", "poles", "kozly", "yama", "beds")   # мелкое и сквозное
ROOF = ("roof", "ridge", "gable", "slegi", "barge")   # кровля с фронтонами — своя оболочка: общая со срубом заливала
                                                      # клин под свесом, и тень выходила шире на 10 % (02.12)
DONE_MAT = "res://art/materials/wood_done.tres"
DOOR_NODE = "door"    # дверь готовой — свой узел: днём окно открывает её шейдером стройки (lupa_door_open), а wood_done
DOOR_MAT = "res://art/materials/wood_izba.tres"   # вершины не двигает (клиент и ведущий, 02.12); материал — стройки
TILE = 16             # клеток в плитке растра
COVER_MIN = 0.98      # доля силуэта постройки, которую закрывает оболочка
EXCESS_MAX = 0.12     # насколько силуэт оболочки шире, доля силуэта постройки
CELL = 0.04           # м, клетка силуэта
ELEV = (15.0, 35.0, 55.0)
CTYPE = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


# --- GLB: чтение и запись без Blender (данные вершин — байт в байт) ---

def read_glb(path):
    with open(path, "rb") as fh:
        data = fh.read()
    n = struct.unpack("<I", data[12:16])[0]
    doc = json.loads(data[20:20 + n])
    off = 20 + n
    bn = struct.unpack("<I", data[off:off + 4])[0]
    return doc, data[off + 8:off + 8 + bn]


def accessor(doc, binary, i):
    a = doc["accessors"][i]
    bv = doc["bufferViews"][a["bufferView"]]
    dt = np.dtype(CTYPE[a["componentType"]])
    k = NCOMP[a["type"]]
    start = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    stride = bv.get("byteStride", 0)
    if stride and stride != dt.itemsize * k:
        raise ValueError("чередующиеся данные вершин не ждал")
    arr = np.frombuffer(binary, dt, a["count"] * k, start)
    return arr.reshape(a["count"], k) if k > 1 else arr.copy()


def write_glb(path, doc, chunks):
    """chunks — [(массив, тип glTF, target или None, нормализован)] по порядку аксессоров doc["accessors"] (их поля
    bufferView, byteOffset, componentType, count, type дописываются здесь)."""
    blob = bytearray()
    views, accs = [], []
    inv = {v: k for k, v in CTYPE.items()}
    for (arr, typ, target, norm), acc in zip(chunks, doc["accessors"]):
        while len(blob) % 4:
            blob.append(0)
        raw = np.ascontiguousarray(arr).tobytes()
        view = dict(buffer=0, byteOffset=len(blob), byteLength=len(raw))
        if target:
            view["target"] = target
        views.append(view)
        blob += raw
        acc.update(bufferView=len(views) - 1, componentType=inv[arr.dtype.type], count=int(arr.shape[0]), type=typ)
        if norm:
            acc["normalized"] = True
        accs.append(acc)
    while len(blob) % 4:
        blob.append(0)
    doc["bufferViews"] = views
    doc["buffers"] = [dict(byteLength=len(blob))]
    js = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    js += b" " * (-len(js) % 4)
    out = (struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(blob))
           + struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(blob), 0x004E4942) + bytes(blob))
    with open(path, "wb") as fh:
        fh.write(out)
    return len(out)


# --- готовая сетка ---

def load_model(name):
    doc, binary = read_glb(os.path.join(GAME, name + ".glb"))
    prims = [p for m in doc["meshes"] for p in m["primitives"]]
    if len(prims) != 1:
        raise ValueError("%s: сеток %d, жду одну" % (name, len(prims)))
    pr = prims[0]
    att = {k: accessor(doc, binary, v) for k, v in pr["attributes"].items()}
    idx = accessor(doc, binary, pr["indices"]).astype(np.int64).reshape(-1, 3)
    with open(os.path.join(GAME, name + "_stages.json"), encoding="utf-8") as fh:
        st = json.load(fh)
    return doc, pr, att, idx, st


def tri_pieces(att, idx):
    """Номер куска и метка колышка у каждого треугольника: второй UV (в glTF у колышка v = 0, у прочих 1)."""
    uv2 = att["TEXCOORD_1"]
    piece = np.rint(uv2[idx[:, 0], 0]).astype(np.int64)
    stake = uv2[idx[:, 0], 1] < 0.5
    return piece, stake


def done_tris(att, idx):
    piece, stake = tri_pieces(att, idx)
    return idx[~stake], piece[~stake]


def check_done(src_piece_counts, done_piece_counts, done_stakes):
    """Сверка _done с сеткой стройки: колышков нет, у каждого куска треугольников столько же."""
    bad = []
    if done_stakes:
        bad.append("колышков в готовой сетке: %d треугольников" % done_stakes)
    for p, n in sorted(src_piece_counts.items()):
        m = done_piece_counts.get(p, 0)
        if m != n:
            bad.append("кусок %d: треугольников %d вместо %d" % (p, m, n))
    return bad


def door_range(st):
    """Куски двери из json стадий (stages, key «door»): (от, до) или None — у постройки без двери."""
    for s in st.get("stages", []):
        if s["key"] == "door":
            return int(s["pieces"][0]), int(s["pieces"][1])
    return None


def door_mat_name(name):
    """Имя материала двери в GLB: имя материала стройки и «_door»; подсказка -vcol остаётся в конце."""
    for nm in ("-vcol", "_vcol"):
        if name.endswith(nm):
            return name[:-len(nm)] + "_door" + nm
    return name + "_door"


def check_door(body_counts, door_counts, door):
    """Дверь — свой узел: в корпусе кусков двери нет, в двери — только они. Что все куски на месте целиком, сверяет
    check_done по сумме корпуса и двери."""
    if door is None:
        return []
    a, b = door
    bad = ["в корпусе кусок двери %d" % p for p in sorted(body_counts) if a <= p <= b]
    bad += ["в узле %s кусок %d — не двери (двери %d–%d)" % (DOOR_NODE, p, a, b)
            for p in sorted(door_counts) if not a <= p <= b]
    if not door_counts:
        bad.append("узла %s нет" % DOOR_NODE)
    return bad


def write_done(name, doc, pr, att, idx, path, door):
    """Готовая сетка: корпус (всё без колышков и двери) и, если у постройки есть дверь, узел door с её кусками — в осях
    модели, без своего сдвига. Вершины обеих — байт в байт из сетки стройки, у каждой свои (куски вершин не делят)."""
    keep, kpiece = done_tris(att, idx)
    is_door = (kpiece >= door[0]) & (kpiece <= door[1]) if door else np.zeros(len(kpiece), bool)
    order = list(pr["attributes"].keys())
    norm = {k: bool(doc["accessors"][pr["attributes"][k]].get("normalized")) for k in order}
    types = {k: doc["accessors"][pr["attributes"][k]]["type"] for k in order}
    accs, chunks = [], []

    def prim(sel, material):
        used = np.unique(sel)
        remap = -np.ones(len(att["POSITION"]), np.int64)
        remap[used] = np.arange(len(used))
        tris = remap[sel]
        pos = att["POSITION"][used]
        attrs = {}
        for k in order:
            a = {}
            if k == "POSITION":
                a.update(min=[float(x) for x in pos.min(0)], max=[float(x) for x in pos.max(0)])
            attrs[k] = len(accs)
            accs.append(a)
            chunks.append((att[k][used], types[k], 34962, norm[k]))
        it = np.uint16 if len(used) < 65536 else np.uint32
        accs.append({})
        chunks.append((tris.astype(it).ravel(), "SCALAR", 34963, False))
        return dict(attributes=attrs, indices=len(accs) - 1, material=material, mode=4), len(tris), len(used)

    body, nt, nv = prim(keep[~is_door], 0)
    mat = doc["materials"][pr["material"]]
    nodes = [dict(mesh=0, name=name + "_done_mesh")]
    meshes = [dict(name=name + "_done_mesh", primitives=[body])]
    mats = [mat]
    info = dict(triangles=nt, vertices=nv)
    if is_door.any():
        dprim, dt, dv = prim(keep[is_door], 1)
        nodes.append(dict(mesh=1, name=DOOR_NODE))
        meshes.append(dict(name=DOOR_NODE, primitives=[dprim]))
        mats.append(dict(mat, name=door_mat_name(mat["name"])))
        # Godot называет сетку «<имя файла>_<имя сетки>» и по этому имени ищет её настройки в .import (02.12: с именем
        # из GLB настройки не легли, check_far показал уровни у двери; имя сетки он пишет в отчёт)
        info.update(door_node=DOOR_NODE, door_mesh=os.path.splitext(os.path.basename(path))[0] + "_" + DOOR_NODE,
                    door_pieces=list(door), door_triangles=dt, door_vertices=dv)
    nodes.append(dict(children=list(range(len(nodes))), name=name + "_done"))
    out = dict(asset=dict(version="2.0", generator="Вотчина far_lod.py"), scene=0,
               scenes=[dict(name="Scene", nodes=[len(nodes) - 1])], nodes=nodes, meshes=meshes, materials=mats,
               accessors=accs)
    for key in ("textures", "images", "samplers", "extensionsUsed"):
        if key in doc:
            out[key] = doc[key]
    info["bytes"] = write_glb(path, out, chunks)
    return info


def import_sub(mats, no_lods=()):
    """Строка _subresources для .import: материалы mats [(имя, ресурс)] — внешние; у сеток no_lods (имена сеток, как их
    зовёт Godot) нет уровней детализации и сетки тени (generate/lods и generate/shadow_meshes = 2, «Disable»), остальные —
    как в [params]. Текст — ровно как его сохраняет Godot 4.7 (с его полями по умолчанию): иначе импорт переписывает
    файл, а следующий прогон — обратно."""
    m = ",\n".join('"%s": {\n"use_external/enabled": true,\n"use_external/fallback_path": "%s",\n'
                   '"use_external/path": "%s"\n}' % (k, r, r) for k, r in mats)
    s = '_subresources={\n"materials": {\n%s\n}' % m
    if no_lods:
        s += ',\n"meshes": {\n%s\n}' % ",\n".join(
            '"%s": {\n"generate/lightmap_uv": 0,\n"generate/lods": 2,\n"generate/shadow_meshes": 2,\n'
            '"lods/normal_merge_angle": 20.0,\n"save_to_file/enabled": false,\n"save_to_file/fallback_path": "",\n'
            '"save_to_file/path": ""\n}' % k for k in no_lods)
    return s + "\n}\n"


def write_import(glb_path, stage_name, mats, lods, tangents, no_lods=()):
    """.import GLB по образцу .import стройки (те же настройки импорта, кроме своих): материалы mats [(имя, ресурс)],
    уровни детализации и сетка тени — lods (у сеток no_lods их нет), касательные — tangents. Уже есть — меняем только
    _subresources, если они другие: остальное и uid дал Godot. Возвращает «новый», «поправлен» или None."""
    path = glb_path + ".import"
    sub = import_sub(mats, no_lods)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            src = fh.read()
        a, b = src.index("_subresources="), src.index("gltf/naming_version")
        if src[a:b] == sub:
            return None
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(src[:a] + sub + src[b:])
        return "поправлен"
    with open(os.path.join(GAME, stage_name + ".glb.import"), encoding="utf-8") as fh:
        src = fh.read()
    params = src[src.index("[params]"):]
    params = params[:params.index("_subresources=")] + params[params.index("gltf/naming_version"):]
    flag = "true" if lods else "false"
    for key, val in (("meshes/generate_lods", flag), ("meshes/create_shadow_meshes", flag),
                     ("meshes/ensure_tangents", "true" if tangents else "false")):
        a = params.index(key + "=")
        params = params[:a] + key + "=" + val + params[params.index("\n", a):]
    params = params.replace("gltf/naming_version", sub + "gltf/naming_version", 1)
    res = "res://" + os.path.relpath(glb_path, os.path.join(ROOT, "game")).replace(os.sep, "/")
    out = ('[remap]\n\nimporter="scene"\nimporter_version=1\ntype="PackedScene"\n\n[deps]\n\nsource_file="%s"\n\n'
           % res) + params
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(out)
    return "новый"


# --- оболочка тени ---

def group_points(att, idx, st, stages):
    keep, piece = done_tris(att, idx)
    stage_of = {p["n"]: p["stage"] for p in st["pieces"]}
    sel = np.array([stage_of.get(int(p), "") in stages for p in piece], bool)
    pts = att["POSITION"][np.unique(keep[sel])] if sel.any() else np.zeros((0, 3), np.float32)
    return np.unique(np.round(pts.astype(np.float64), 3), axis=0)


def hull(points):
    """Выпуклая оболочка: треугольники (n, 3, 3), наружу против часовой (glTF)."""
    if len(points) < 4:
        return np.zeros((0, 3, 3))
    bm = bmesh.new()
    for p in points:
        bm.verts.new(p)
    res = bmesh.ops.convex_hull(bm, input=list(bm.verts), use_existing_faces=False)
    gone = list({g for g in res["geom_interior"] + res["geom_unused"] if isinstance(g, bmesh.types.BMVert)})
    bmesh.ops.delete(bm, geom=gone, context="VERTS")
    bmesh.ops.triangulate(bm, faces=list(bm.faces))
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    tris = np.array([[tuple(l.vert.co) for l in f.loops] for f in bm.faces], np.float64)
    bm.free()
    return tris


def closed_bad(tris):
    """Оболочки замкнуты: по каждому ребру треугольников в одну сторону столько же, сколько в другую (вершины сварены
    по мм). Так проверяется и одна оболочка, и несколько вместе, даже если они касаются. Список строк, пусто — замкнута."""
    key = {}
    for t in np.round(tris * 1000).astype(np.int64):
        for i in range(3):
            a, b = tuple(int(x) for x in t[i]), tuple(int(x) for x in t[(i + 1) % 3])
            if a == b:
                continue
            e = (a, b) if a < b else (b, a)
            key[e] = key.get(e, 0) + (1 if a < b else -1)
    return ["ребро %s–%s мм: в одну сторону на %d треугольник(а) больше" % (e[0], e[1], abs(n))
            for e, n in key.items() if n != 0][:5]


def write_shadow(name, tris, path):
    v = tris.reshape(-1, 3).astype(np.float32)
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    nv = np.repeat(n, 3, axis=0).astype(np.float32)
    ind = np.arange(len(v), dtype=np.uint16)
    accs = [dict(min=[float(x) for x in v.min(0)], max=[float(x) for x in v.max(0)]), {}, {}]
    doc = dict(asset=dict(version="2.0", generator="Вотчина far_lod.py"), scene=0,
               scenes=[dict(name="Scene", nodes=[1])],
               nodes=[dict(mesh=0, name=name + "_shadow_mesh"), dict(children=[0], name=name + "_shadow")],
               meshes=[dict(name=name + "_shadow_mesh", primitives=[dict(attributes=dict(POSITION=0, NORMAL=1),
                                                                           indices=2, material=0, mode=4)])],
               materials=[dict(name="mat_shadow", doubleSided=False)], accessors=accs)
    return write_glb(path, doc, [(v, "VEC3", 34962, False), (nv, "VEC3", 34962, False), (ind, "SCALAR", 34963, False)])


# --- силуэт вдоль солнца ---

def sun_dirs():
    out = []
    for el in ELEV:
        for k in range(8):
            az = math.radians(45.0 * k)
            e = math.radians(el)
            out.append((el, 45 * k, np.array([math.sin(az) * math.cos(e), math.sin(e), math.cos(az) * math.cos(e)])))
    return out


def raster(tris_uv, u0, v0, w, h):
    """Клетки (h, w), чей центр внутри хотя бы одного треугольника. Плитками по TILE клеток, numpy сразу по всем
    треугольникам плитки (02.12: циклом по треугольникам было около 90 с на избу)."""
    m = np.zeros((h, w), bool)
    t = np.asarray(tris_uv, np.float64).reshape(-1, 3, 2)
    a, b, c = t[:, 0], t[:, 1], t[:, 2]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    ok = np.abs(area) >= 1e-10
    a, b, c, sg = a[ok], b[ok], c[ok], np.sign(area[ok])
    if not len(a):
        return m
    edges = []                       # ребро p→q: (q − p) × (точка − p), со знаком обхода, = A·u + B·v + C
    for p, q in ((a, b), (b, c), (c, a)):
        A = -(q[:, 1] - p[:, 1]) * sg
        B = (q[:, 0] - p[:, 0]) * sg
        C = ((q[:, 1] - p[:, 1]) * p[:, 0] - (q[:, 0] - p[:, 0]) * p[:, 1]) * sg
        edges.append((A, B, C))
    lo = np.minimum(np.minimum(a, b), c)
    hi = np.maximum(np.maximum(a, b), c)
    i0 = np.clip(np.floor((lo[:, 0] - u0) / CELL).astype(np.int64), 0, w)
    i1 = np.clip(np.floor((hi[:, 0] - u0) / CELL).astype(np.int64) + 1, 0, w)
    j0 = np.clip(np.floor((lo[:, 1] - v0) / CELL).astype(np.int64), 0, h)
    j1 = np.clip(np.floor((hi[:, 1] - v0) / CELL).astype(np.int64) + 1, 0, h)
    live = (i1 > i0) & (j1 > j0)
    tx0, tx1, ty0, ty1 = i0 // TILE, (i1 - 1) // TILE, j0 // TILE, (j1 - 1) // TILE
    for ty in range((h + TILE - 1) // TILE):
        row = live & (ty0 <= ty) & (ty1 >= ty)
        if not row.any():
            continue
        y0, y1 = ty * TILE, min((ty + 1) * TILE, h)
        V = v0 + (np.arange(y0, y1) + 0.5) * CELL
        for tx in range((w + TILE - 1) // TILE):
            sel = np.nonzero(row & (tx0 <= tx) & (tx1 >= tx))[0]
            if not len(sel):
                continue
            x0, x1 = tx * TILE, min((tx + 1) * TILE, w)
            U = u0 + (np.arange(x0, x1) + 0.5) * CELL
            inside = None
            for A, B, C in edges:
                e = (A[sel, None, None] * U[None, None, :] + B[sel, None, None] * V[None, :, None]
                     + C[sel, None, None]) >= 0
                inside = e if inside is None else inside & e
            m[y0:y1, x0:x1] |= inside.any(0)
    return m


def reach(T, H):
    """Насколько далеко тень оболочки заходит за тень постройки, м: шаги по клеткам (8 соседей) от силуэта постройки,
    пока он не закроет силуэт оболочки."""
    rest = H & ~T
    D = T.copy()
    k = 0
    while rest.any() and k < 400:
        E = D.copy()
        E[1:] |= D[:-1]
        E[:-1] |= D[1:]
        D = E.copy()
        D[:, 1:] |= E[:, :-1]
        D[:, :-1] |= E[:, 1:]
        rest &= ~D
        k += 1
    return round(k * CELL, 3)


def shadow_match(true_tris, hull_tris):
    """По каждому солнцу: доля силуэта постройки под оболочкой и лишнее оболочки (доля силуэта постройки)."""
    rows = []
    for el, az, s in sun_dirs():
        up = np.array([0.0, 1.0, 0.0])
        e1 = np.cross(up, s)
        e1 /= np.linalg.norm(e1)
        e2 = np.cross(s, e1)
        tu = np.stack([true_tris @ e1, true_tris @ e2], -1)
        hu = np.stack([hull_tris @ e1, hull_tris @ e2], -1)
        allp = np.concatenate([tu.reshape(-1, 2), hu.reshape(-1, 2)])
        u0, v0 = allp.min(0) - CELL
        w, h = (np.ceil((allp.max(0) + CELL - (u0, v0)) / CELL)).astype(int)
        T = raster(tu, u0, v0, w, h)
        H = raster(hu, u0, v0, w, h)
        nt = max(int(T.sum()), 1)
        rows.append(dict(el=el, az=az, cover=round(float((T & H).sum()) / nt, 4),
                         excess=round(float((H & ~T).sum()) / nt, 4), reach_m=reach(T, H)))
    return rows


def judge_match(rows):
    bad = []
    for r in rows:
        if r["cover"] < COVER_MIN:
            bad.append("солнце %g° с %d°: тень оболочки закрывает %.1f %% тени постройки (нужно %.0f %%)"
                       % (r["el"], r["az"], 100 * r["cover"], 100 * COVER_MIN))
        if r["excess"] > EXCESS_MAX:
            bad.append("солнце %g° с %d°: тень оболочки шире на %.1f %% (можно %.0f %%)"
                       % (r["el"], r["az"], 100 * r["excess"], 100 * EXCESS_MAX))
    return bad


def model(name, probes, shadow):
    t0 = time.perf_counter()
    doc, pr, att, idx, st = load_model(name)
    piece, stake = tri_pieces(att, idx)
    src_counts = {int(p): int(n) for p, n in zip(*np.unique(piece[~stake], return_counts=True))}
    done_tmp = os.path.join(OUT, name + "_done.glb")   # пишем рядом, в игру — в конце, после своего .import
    door = door_range(st)
    info = write_done(name, doc, pr, att, idx, done_tmp, door)
    dd, db = read_glb(done_tmp)                     # сверка — по записанному файлу, как его возьмёт Godot
    counts, stakes_left = [], 0                     # по сеткам: корпус, дверь
    for m in dd["meshes"]:
        dpr = m["primitives"][0]
        datt = {k: accessor(dd, db, v) for k, v in dpr["attributes"].items()}
        didx = accessor(dd, db, dpr["indices"]).astype(np.int64).reshape(-1, 3)
        dpiece, dstake = tri_pieces(datt, didx)
        counts.append({int(p): int(n) for p, n in zip(*np.unique(dpiece, return_counts=True))})
        stakes_left += int(dstake.sum())
    body_counts, door_counts = counts[0], (counts[1] if len(counts) > 1 else {})
    done_counts = dict(body_counts)
    for p, n in door_counts.items():
        done_counts[p] = done_counts.get(p, 0) + n
    bad = check_done(src_counts, done_counts, stakes_left) + check_door(body_counts, door_counts, door)
    stages = {p["stage"] for p in st["pieces"]}
    body_st = stages - set(NO_SHADOW) - set(PORCH) - set(YARD)
    roof_st = {x for x in body_st if x.startswith(ROOF)}
    groups = [("сруб", body_st - roof_st), ("кровля", roof_st), ("крыльцо", set(PORCH) & stages)]
    hull_tris = np.concatenate([hull(group_points(att, idx, st, s)) for _, s in groups if s] or [np.zeros((0, 3, 3))])
    bad += closed_bad(hull_tris)
    keep, kpiece = done_tris(att, idx)
    stage_of = {p["n"]: p["stage"] for p in st["pieces"]}
    true_sel = np.array([stage_of.get(int(p), "") not in NO_SHADOW for p in kpiece], bool)
    true_tris = att["POSITION"][keep[true_sel]].astype(np.float64)
    rows = shadow_match(true_tris, hull_tris)
    bad += judge_match(rows)
    shadow_tmp = os.path.join(OUT, name + "_shadow.glb")
    nb_sh = write_shadow(name, hull_tris, shadow_tmp)
    mat_key = doc["materials"][pr["material"]]["name"]
    for nm in ("-vcol", "_vcol"):                    # Godot отрезает эту подсказку от имени материала
        mat_key = mat_key[:-len(nm)] if mat_key.endswith(nm) else mat_key
    done_path = os.path.join(DST, name + "_done.glb")
    shadow_path = os.path.join(DST, name + "_shadow.glb") if shadow else shadow_tmp
    new_imports = []
    # сначала .import, потом GLB одним переименованием: чужой импорт не схватит GLB без своего .import
    done_mats = [(mat_key, DONE_MAT)] + ([(door_mat_name(mat_key), DOOR_MAT)] if door_counts else [])
    moves = [(done_tmp, done_path, done_mats, True, [info["door_mesh"]] if door_counts else [])]
    if shadow:   # пробы: материала shadow_only в игре пока нет, см. шапку
        moves.append((shadow_tmp, shadow_path, [("mat_shadow", "res://art/materials/shadow_only.tres")], False, []))
    for tmp, path, mats, lods, no_lods in moves:
        how = write_import(path, name, mats, lods, lods, no_lods)
        if how:
            new_imports.append("%s: %s" % (os.path.basename(path) + ".import", how))
        os.replace(tmp, path)
    rep = dict(model=name, done=dict(info, path=os.path.relpath(done_path, ROOT),
                                     triangles_stage_mesh=int(len(idx)), stake_triangles=int(stake.sum())),
               shadow=dict(path=os.path.relpath(shadow_path, ROOT), triangles=int(len(hull_tris)), bytes=nb_sh,
                           groups=[g for g, s in groups if s],
                           cover_min=min(r["cover"] for r in rows), excess_max=max(r["excess"] for r in rows),
                           reach_max_m=max(r["reach_m"] for r in rows),
                           by_sun=rows),
               new_imports=new_imports, verdict="в порядке" if not bad else bad)
    if probes:
        pr_rep = {}
        lost = dict(done_counts)
        win = max(p["n"] for p in st["pieces"] if p["stage"] == "window") if "window" in stages else max(lost)
        lost[win] = lost.get(win, 1) - 1
        pr_rep["потерянный треугольник"] = check_done(src_counts, lost, 0) or "НЕ ПОЙМАНО"
        if door:   # кусок двери остался в корпусе (окно не повернёт его вместе с дверью)
            body2 = dict(body_counts)
            body2[door[0]] = door_counts.get(door[0], 1)
            pr_rep["кусок двери в корпусе"] = check_door(body2, door_counts, door) or "НЕ ПОЙМАНО"
        pr_rep["снятая грань"] = closed_bad(hull_tris[1:]) or "НЕ ПОЙМАНО"
        h2 = np.concatenate([hull(group_points(att, idx, st, g)) for n, g in groups if g and n != "кровля"])
        pr_rep["оболочка без кровли"] = judge_match(shadow_match(true_tris, h2))[:2] or "НЕ ПОЙМАНО"
        rep["probes"] = pr_rep
        if any(v == "НЕ ПОЙМАНО" for v in pr_rep.values()):
            rep["verdict"] = (rep["verdict"] if isinstance(rep["verdict"], list) else []) + ["проверка ослепла"]
    rep["seconds"] = round(time.perf_counter() - t0, 2)
    return rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default="bld_izba_s1,bld_izba_s2,bld_izba_s3")
    ap.add_argument("--no-probes", action="store_true")
    ap.add_argument("--shadow", action="store_true", help="оболочку тени — в игру (только для проб)")
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    A = ap.parse_args(argv)
    os.makedirs(DST, exist_ok=True)
    reps = [model(m, not A.no_probes, A.shadow) for m in A.models.split(",") if m]
    with open(os.path.join(OUT, "far_lod.json"), "w", encoding="utf-8") as fh:
        json.dump(reps, fh, ensure_ascii=False, indent=1)
    for r in reps:
        short = dict(model=r["model"], done=r["done"]["triangles"], stage=r["done"]["triangles_stage_mesh"],
                     shadow=r["shadow"]["triangles"], cover_min=r["shadow"]["cover_min"],
                     excess_max=r["shadow"]["excess_max"], reach_max_m=r["shadow"]["reach_max_m"],
                     verdict=r["verdict"], probes=r.get("probes"),
                     s=r["seconds"])
        print("FAR_LOD", json.dumps(short, ensure_ascii=False))
    if any(r["verdict"] != "в порядке" for r in reps):
        raise SystemExit("мимо: см. art/out/far/far_lod.json")


if __name__ == "__main__":
    main()
