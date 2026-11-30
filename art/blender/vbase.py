"""Основание постройки: контур на земле и цоколь на камнях (техарт, 30.11.2026; правила физики владельца: «всё стоит
на опоре, на склоне тоже», «проходы впускают тело», «ничто не проходит сквозь другое»; сводка дыр —
docs/research/разведка 9 — 01 дыры физики.md).

- footprint(parts) — контур основания: у каждой части (сруб с концами брёвен, крыльцо, навес, изгородь, кучи,
  предметы двора) выпуклый многоугольник в плане по вершинам ниже FOOT_H (рост человека: выше идти не мешает).
  Ядро займёт клетки по контуру (числа обвода box_m — геймдизайнеру в balance/buildings.json), окно вытолкнет из
  него фигуры. В json стадий — поле footprint, оси Godot: x и z (перед — +z).
- plinth_specs(boxes, r_log, z_top) и stone(mb, spec, rng) — цоколь на камнях под окладным венцом каждого сруба:
  камни под углами и вдоль стен не реже STONE_STEP (у сруба 6 м — углы и середины); верх камня — под нижним бревном, низ — на PLINTH_DEPTH ниже
  земли. Это запас на остаток перепада, когда окно выровняет площадку на склоне; на ровном камни почти не видны.
  Камень — в сетке дерева постройки (видно с начала стройки), развёртка — в одну точку листа, близкую к его
  среднему: волокон дерева на камне нет.
  Как подключить к vsrub (куски в mb.rec): n0 = len(mb.V); mb.cur = len(mb.rec); stone(mb, spec, rng);
  mb.rec.append(dict(role="stones", kind="stone", v0=n0, v1=len(mb.V))).
- pile_box(path) — рамка кучи по её GLB (границы позиций glTF), чтобы зазор от концов брёвен мерить по самой куче.
- gap_check(parts_a, parts_b) — наименьший зазор в плане между двумя группами частей (для «куча не входит в сруб»).
"""
import json
import math
import os
import struct

from mathutils import Vector

FOOT_H = 1.8          # м: выше — не мешает идти (контур основания)
PLINTH_DEPTH = 0.45   # м: низ камней цоколя ниже земли (запас на склоне 0,3–0,5 м, сводка дыр физики)
STONE_STEP = 3.0      # м: камни вдоль стены не реже — под углами и посередине стены до 6 м
STONE_R = 0.22        # м: радиус камня (бревно окладного венца ~0,16)
STONE_COL = ("#8E897F", "#77726A")   # серый камень, как валун общего вида; низ темнее
PILE_GAP = 0.05       # м: куча не ближе к концам брёвен и крыльцу (правило: не меньше 3 см)
SITE_ONLY = ("куча",)  # части контура, что есть только у стройки (кучи материала); у готовой постройки их нет
_NEUTRAL_UV = {}


def _hull(P):
    P = sorted(set((round(p[0], 4), round(p[1], 4)) for p in P))
    if len(P) < 3:
        return P

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, hi = [], []
    for p in P:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(P):
        while len(hi) >= 2 and cross(hi[-2], hi[-1], p) <= 0:
            hi.pop()
        hi.append(p)
    return lo[:-1] + hi[:-1]


def footprint(parts, height=FOOT_H):
    """Контур основания. parts — [(вид по-русски, вершины Vector в осях Blender модели[, по ней ходят])]; кучи и прочее, что окно
    ставит рядом по json, — тоже частями (их вершины — углы рамки). Возвращает поле footprint json стадий (оси
    Godot: точка [x, z], перед — +z)."""
    out, allp = [], []
    for part in parts:
        kind, pts = part[0], part[1]
        walk = bool(part[2]) if len(part) > 2 else False
        low = [(p.x, -p.y) for p in pts if p.z < height]
        if len(low) < 3:
            continue
        h = _hull(low)
        out.append(dict(kind=kind, walk=walk, poly=[[round(x, 3), round(z, 3)] for x, z in h]))
        allp += h
    hull = _hull(allp)

    def box_of(P):
        xs, zs = [p[0] for p in P], [p[1] for p in P]
        return {"-x": round(-min(xs), 3), "+x": round(max(xs), 3), "-z": round(-min(zs), 3),
                "+z": round(max(zs), 3)} if P else {}
    box = box_of(allp)
    built = box_of([tuple(q) for o in out if not o["kind"].startswith(SITE_ONLY) for q in o["poly"]])
    return dict(
        rule=("Контур основания (vbase.py): всё, что стоит на земле ниже 1,8 м, — стены с концами брёвен, крыльцо и "
              "ступени, навесы, изгороди, кучи, предметы двора; оси Godot, точка [x, z], перед — +z. parts — "
              "выпуклый многоугольник у каждой части (walk — по ней ходят: крыльцо, вымостка, пол сеней, проход под "
              "навесом; окно фигуры с неё не выталкивает), hull — у всей постройки, box_m — вынос от середины по "
              "сторонам со стройкой (кучи материала), box_built_m — у готовой постройки, без куч (обвод для "
              "balance/buildings.json: ядро займёт клетки, окно вытолкнет фигуры)."),
        box_m=box, box_built_m=built, hull=[[round(x, 3), round(z, 3)] for x, z in hull], parts=out)


def box_corners(x0, x1, y0, y1, z0=0.0, z1=0.5):
    """Углы рамки как вершины части контура (для куч и того, что окно ставит рядом по json)."""
    return [Vector((x, y, z)) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]


def gap_check(parts_a, parts_b):
    """Наименьший зазор в плане между многоугольниками двух групп частей footprint, м (меньше 0 — входят друг в
    друга). Многоугольники выпуклые: зазор — по разделяющей оси."""
    def sep(A, B):
        best = -1e9
        for P, Q in ((A, B), (B, A)):
            for i in range(len(P)):
                (ax, az), (bx, bz) = P[i - 1], P[i]
                nx, nz = bz - az, -(bx - ax)
                L = math.hypot(nx, nz)
                if L < 1e-9:
                    continue
                nx, nz = nx / L, nz / L
                pa = [x * nx + z * nz for x, z in P]
                pb = [x * nx + z * nz for x, z in Q]
                best = max(best, min(pb) - max(pa), min(pa) - max(pb))
        return best
    return min((sep(a["poly"], b["poly"]) for a in parts_a for b in parts_b), default=1e9)


def pile_box(path):
    """Рамка кучи по её GLB: (min, max) позиций в осях glTF (= Godot), из границ аксессоров POSITION."""
    with open(path, "rb") as fh:
        data = fh.read()
    n = struct.unpack("<I", data[12:16])[0]
    doc = json.loads(data[20:20 + n])
    lo, hi = [1e9] * 3, [-1e9] * 3
    for node in doc.get("nodes", []):
        if "translation" in node and node.get("mesh") is not None:
            raise ValueError("сдвиг узла в куче %s не учтён" % path)
    for mesh in doc["meshes"]:
        for prim in mesh["primitives"]:
            acc = doc["accessors"][prim["attributes"]["POSITION"]]
            lo = [min(a, b) for a, b in zip(lo, acc["min"])]
            hi = [max(a, b) for a, b in zip(hi, acc["max"])]
    return lo, hi


def plinth_specs(boxes, r_log, z_top, step=STONE_STEP, depth=PLINTH_DEPTH):
    """Где камни цоколя: у каждого сруба (vroof.Box — наружные плоскости стен) под осями брёвен окладного венца —
    углы и вдоль стен не реже step. z_top — низ нижнего бревна (верх камня). Возвращает [(x, y, низ, верх)]."""
    out = []
    for b in boxes:
        xa, xb, ya, yb = b.x0 + r_log, b.x1 - r_log, b.y0 + r_log, b.y1 - r_log
        pts = set()
        for (x0, y0), (x1, y1) in (((xa, ya), (xb, ya)), ((xb, ya), (xb, yb)), ((xb, yb), (xa, yb)),
                                   ((xa, yb), (xa, ya))):
            L = math.hypot(x1 - x0, y1 - y0)
            k = max(1, math.ceil(L / step))
            for i in range(k):
                t = i / k
                pts.add((round(x0 + (x1 - x0) * t, 3), round(y0 + (y1 - y0) * t, 3)))
        out += [(x, y, -depth, z_top) for x, y in sorted(pts)]
    return out


def _neutral_uv(sheet_path):
    """Точка листа фактуры, где цвет ближе всего к среднему листа и ровнее всего (блоки 16×16): на камне — без
    волокон, цвет ≈ цвет вершин."""
    if sheet_path in _NEUTRAL_UV:
        return _NEUTRAL_UV[sheet_path]
    import bpy
    import numpy as np
    im = bpy.data.images.load(os.path.abspath(sheet_path), check_existing=False)
    w, h = im.size
    px = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(px)
    bpy.data.images.remove(im)
    a = px.reshape(h, w, 4)[:, :, :3]
    B = 16
    hb, wb = h // B, w // B
    blk = a[:hb * B, :wb * B].reshape(hb, B, wb, B, 3)
    mean, std = blk.mean(axis=(1, 3)), blk.std(axis=(1, 3)).mean(axis=-1)
    gm = a.reshape(-1, 3).mean(axis=0)
    score = np.abs(mean - gm).sum(axis=-1) + 2.0 * std
    j, i = np.unravel_index(int(np.argmin(score)), score.shape)
    uv = ((i + 0.5) * B / w, (j + 0.5) * B / h)             # строки пикселей Blender — снизу вверх, как v
    _NEUTRAL_UV[sheet_path] = uv
    return uv


def stone(mb, spec, rng, sheet_path=None, r=STONE_R):
    """Камень цоколя в сетку mb: неровный столбик от низа до верха spec = (x, y, низ, верх), шире у земли.
    sheet_path — лист фактуры сетки: развёртка камня — в одну ровную точку листа (без волокон)."""
    import vgeo as g
    x, y, z0, z1 = spec
    f0 = len(mb.F)
    top, low = g.hexs(STONE_COL[0]), g.hexs(STONE_COL[1])
    g.add_log(mb, (x, y, z0), (x, y, z1), r * rng.uniform(0.9, 1.1), rng, segs=7, profile=((0.0, 0.7), (0.06, 1.0)),
              wobble=0.05, lump=0.10, taper=0.2, sag=0.0, col_side=g.mixs(low, top, 0.6), col_end=top,
              col_heart=top, col_ring=top, cap_rings=0, dome=0.0)
    if sheet_path:
        uv = _neutral_uv(sheet_path)
        for k in range(f0, len(mb.F)):
            mb.UV[k] = (uv,) * len(mb.F[k])
