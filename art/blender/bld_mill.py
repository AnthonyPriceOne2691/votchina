"""Мукомольня — три варианта по разведке 7 — 01 (§5 «Мукомольня», сводка): участок 2×2 клетки, 6×6 м.

Признак с камеры у всех: ни колеса, ни крыльев — у входа запасной жернов у стены и мешки муки, светлее кулей
с зерном у амбара.
- А — жернова в избе (из раскопок: жернова в быту): изба-однокамерка, тёс, волоковые окна, крыльцо со
  ступенью-колодой; от избы отличают только жернова и мешки у входа;
- Б — жернова в открытых сенях (реконструкция; вывод разведки): пятистенок фронтоном к камере, сени к улице
  с широким проёмом, в нём ручные жернова на ларе; концы брёвен пятой стены на боку; тёс; вымостка у входа;
- В — клеть-мельничка (реконструкция): малый неотапливаемый сруб из тонкого леса на лагах, дрань, шегла.
Дыма нет нигде геометрией: топили по-чёрному, у жилья — волоковые окна со стороны камеры (слово владельца 30.11),
дымника на кровле нет.
Здесь же общее для построек волны 1 (хлебня, рыбаки и охотники берут отсюда): пятая стена inner_wall(),
волоковое окно volok(), копоть над ним soot(), жернов millstone(), мешки муки flour_sacks().
"""
import math

from mathutils import Vector

import vgeo as g
import vprops
import vsrub

NAME = "мукомольня"
LOT = (6.0, 6.0)
CHOSEN = 2            # выбран владельцем 30.11; по умолчанию для стройки (bld_game.py)
STONE, STONE_D = g.hexs("#A9A396"), g.hexs("#77716A")         # песчаник: светлее тени, чтобы не читался колесом
FLOUR = g.mixs(vprops.LINEN, vprops.SACK, 0.40)        # мешок муки: светлее рогожного куля с зерном, но не белый
INTER = g.hexs(g.PAL["interior"])


def courses_of(G):
    return int(round((G["z_top"] - G["r"] - G["z0"]) / G["s"])) + 1


def inner_wall(rng, wood, info, G, x_in, origin=(0.0, 0.0, 0.0), protrude=0.28, door=None):
    """Пятая стена пятистенка: поперёк конька (вдоль Y) на x = x_in, венцы на высотах фронтонных стен; концы брёвен
    выходят за стены под стрехой — по ним пятистенок узнают снаружи. door=(c, первый венец, последний, ширина) —
    дверь из трёх плах лицом к x−."""
    log, board, light, dark, end = vsrub._kit(rng, wood, info, origin)
    info["_role"] = "wall"                     # венцы пятой стены — по высоте в венцы сруба (стройка по кускам)
    z0, s, r, ay = G["z0"], G["s"], G["r"], G["ay"]
    for j in range(courses_of(G)):
        zc = z0 + (j - 0.5) * s
        h0 = ay + r + protrude + rng.uniform(-0.05, 0.08)
        h1 = ay + r + protrude + rng.uniform(-0.05, 0.08)
        pieces = [(-h0, h1)]
        if door and door[1] <= j <= door[2]:
            pieces = [(-h0, door[0] - door[3] / 2 - 0.05), (door[0] + door[3] / 2 + 0.05, h1)]
        rr, tint = r * rng.uniform(0.96, 1.04), rng.uniform(0.0, 0.38)
        for lo, hi in pieces:
            if hi - lo < 0.3:
                continue
            ms = [m - lo for m in (-ay, ay) if lo + 0.15 < m < hi - 0.15] + [(hi - lo) / 2]
            log((x_in, lo, zc), (x_in, hi, zc), rr, tint, 12, mids=ms, sag=0.0 if j == 0 else 0.008)
    if door:
        info["_role"] = "door"
        c, k0, k1, w = door
        z_lo, z_hi = z0 + (k0 - 1.5) * s + r - 0.01, z0 + (k1 - 0.5) * s + r - 0.02
        for i in range(3):
            col = g.mixs(dark, light, rng.uniform(0.22, 0.42))
            board((x_in - r * 0.3, c + w / 2 - w / 3 * (i + 0.5), (z_hi + z_lo) / 2), (0, -1, 0), (0, 0, 1),
                  (-1, 0, 0), w / 6 * 1.02, (z_hi - z_lo) / 2, 0.045, 0.012, col, g.mixs(col, dark, 0.4))


def _wall_point(G, wall, c, course):
    """Наружная нормаль n, вдоль стены t (t × z = n) и точка на оси венца стены на середине c."""
    if wall in ("y-", "y+"):
        sy = -1 if wall == "y-" else 1
        return Vector((0, sy, 0)), Vector((-sy, 0, 0)), Vector((c, sy * G["ay"], G["z0"] + course * G["s"]))
    sx = -1 if wall == "x-" else 1
    return Vector((sx, 0, 0)), Vector((0, sx, 0)), Vector((sx * G["ax"], c, G["z0"] + (course - 0.5) * G["s"]))


def volok(rng, wood, info, G, wall, c, course, w=0.35, origin=(0.0, 0.0, 0.0), shutter=True):
    """Волоковое окно в прорези сруба (проём "open" на один венец, как окошко избы): тёмная доска за прорезью
    и задвижка, сдвинутая вбок. wall — "y-", "y+" (стена под стрехой, венец k) или "x-", "x+" (фронтон, венец
    фронтонной стены). Возвращает середину прорези снаружи — от неё копоть."""
    log, board, light, dark, end = vsrub._kit(rng, wood, info, origin)
    n, t, A = _wall_point(G, wall, c, course)
    s, r = G["s"], G["r"]
    info["_role"] = "window"
    board(A - n * (r + 0.03), t, (0, 0, 1), n, w / 2 + 0.10, s * 0.9, 0.02, 0.006, INTER, INTER)
    if getattr(wood, "rec", None):
        wood.rec[-1].update(kind="hole", hole=True)       # тёмный проём: не материал, середина — источник дыма
    if shutter:
        col = g.mixs(dark, light, 0.3)
        board(A + t * (w * 0.34) - n * 0.03, t, (0, 0, 1), n, w * 0.30, s * 0.41, 0.03, 0.01, col,
              g.mixs(col, dark, 0.3))
    return Vector((A.x + origin[0], A.y + origin[1], A.z)) + n * r


def soot(wood, n0, c, rx, ry, rz, k=0.45, G=None, oy=0.0):
    """Копоть: дерево с вершины n0 в полуэллипсоиде над окном c темнее — видно, откуда шёл дым. G и oy — сруб
    и его сдвиг по Y: тогда копоть только ниже плоскости кровли (стены, фронтон, исподом свес), тёс сверху чистый."""
    cx, cy, cz = c
    tp = math.tan(math.radians(G["pitch"])) if G else 0.0
    for i in range(n0, len(wood.V)):
        v = wood.V[i]
        if v.z < cz - 0.25 * rz or (G and v.z > G["z_ridge_u"] - abs(v.y - oy) * tp - 0.01):
            continue
        d = ((v.x - cx) / rx) ** 2 + ((v.y - cy) / ry) ** 2 + ((v.z - cz) / rz) ** 2
        if d < 1.0:
            f = 1.0 - (1.0 - k) * (1.0 - d) ** 0.7
            wood.C[i] = tuple(x * f for x in wood.C[i])


def millstone(mb, rng, c, axis, R=0.27, th=0.11):
    """Жернов: каменный круг, на лицах — круги насечки (кольца цвета), крап по вершинам, тёмный «глаз» посередине."""
    a = Vector(axis).normalized()
    c = Vector(c)
    n0 = len(mb.V)
    col = g.mixs(STONE, STONE_D, rng.uniform(0.0, 0.3))
    g.add_log(mb, c - a * th / 2, c + a * th / 2, R, rng, segs=16, profile=((0.0, 0.92), (0.02, 1.0)), wobble=0.0,
              lump=0.015, taper=0.0, sag=0.0, col_side=g.mixs(col, STONE_D, 0.35), col_end=col,
              col_heart=g.mixs(col, STONE_D, 0.5), col_ring=g.mixs(col, STONE_D, 0.55), cap_rings=2, dome=0.004)
    for i in range(n0, len(mb.V)):
        f = rng.uniform(0.82, 1.12)
        mb.C[i] = tuple(min(1.0, x * f) for x in mb.C[i])
    eye = g.mixs(INTER, STONE_D, 0.2)
    g.add_log(mb, c - a * (th / 2 + 0.006), c + a * (th / 2 + 0.006), R * 0.2, rng, segs=8,
              profile=((0.0, 1.0), (0.01, 1.0)), wobble=0.0, lump=0.0, taper=0.0, sag=0.0, col_side=eye, col_end=eye,
              col_heart=eye, col_ring=eye, cap_rings=0, dome=0.0)


def stone_at_wall(mb, rng, x, y_face, R=0.28, th=0.11, tilt=13.0):
    """Запасной жернов на ребре, прислонён к стене y = y_face (камень снаружи, к камере)."""
    t = math.radians(tilt)
    nrm = Vector((0.0, -math.cos(t), math.sin(t)))
    c = Vector((x, y_face - R * math.sin(t) - th / 2 - 0.02, R * math.cos(t) - 0.01))
    millstone(mb, rng, c, nrm, R, th)


def stones_flat(mb, rng, x, y, n=2, R=0.26, th=0.10):
    for k in range(n):
        millstone(mb, rng, (x + rng.uniform(-0.03, 0.03), y + rng.uniform(-0.03, 0.03), th / 2 + k * (th + 0.004)),
                  (rng.uniform(-0.02, 0.02), rng.uniform(-0.02, 0.02), 1.0), R * (1.0 - 0.04 * k), th)


def flour_sacks(mb, rng, center, n=5, yaw_deg=0.0, mat=True, z=0.0):
    """Мешки муки: кули vprops.sacks, перекрашенные к льну — светлее кулей с зерном; рогожа под ними прежняя."""
    cm = vprops.cloth_of(mb)                     # кули — в сетке ткани (лист рогожи), если сборщик её дал
    n0 = len(cm.V)
    k = vprops.sacks(mb, rng, center, n=n, yaw_deg=yaw_deg, mat=mat, z=z)
    fl = g.lin(FLOUR)
    for i in range(n0, len(cm.V)):
        if cm.V[i].z > z + 0.03:
            cm.C[i] = g.mixs(cm.C[i], fl, 0.55)
    return k


def wood_props(info, wood, fn, *args, **kw):
    """Деревянный предмет из vprops (поленница, кадь) ложится в сетку дерева, а оценку объёма не ведёт: добавляю
    к оценке объём его сетки, делённый на 0,94 — как у брёвен сруба (обход, иначе сверка объёма уплывает)."""
    f0 = len(wood.F)
    out = fn(*args, **kw)
    vol = 0.0
    for f in wood.F[f0:]:
        p0 = wood.V[f[0]]
        for i in range(1, len(f) - 1):
            vol += p0.dot(wood.V[f[i]].cross(wood.V[f[i + 1]])) / 6.0
    info["vol_est"] = info.get("vol_est", 0.0) + vol / 0.94
    return out


def quern(rng, wood, info, props, x, y):
    """Ручные жернова на ларе: дощатый ларь (дерево), на нём два камня, порхлица — шест от верхнего камня вверх."""
    log, board, light, dark, end = vsrub._kit(rng, wood, info, (0.0, 0.0, 0.0), 8)
    col = g.mixs(light, dark, 0.45)
    board((x, y, 0.27), (1, 0, 0), (0, 1, 0), (0, 0, 1), 0.38, 0.38, 0.25, 0.02, col, g.mixs(col, dark, 0.4), nw=2)
    millstone(props, rng, (x, y, 0.565), (0, 0, 1), R=0.26, th=0.09)
    millstone(props, rng, (x, y, 0.66), (0, 0, 1), R=0.25, th=0.09)
    log((x + 0.17, y, 0.69), (x + 0.04, y + 0.08, 2.0), 0.025, 0.3, 6, profile=((0.0, 1.0), (0.01, 1.0)), sag=0.0)


# ---------------------------------------------------------------- варианты
def v_izba(rng, wood, props):
    W, D, oy = 5.0, 4.8, 0.45
    o = (0.0, oy, 0.0)
    op = [("y-", 0.0, 1.0, 1, 5), ("y-", 1.55, 0.35, 6, 6, "open"), ("x-", 0.0, 0.35, 10, 10, "open")]
    info = vsrub.srub(rng, wood, W, D, height=2.4, courses=8, pitch=40.0, eave=0.5, gable_over=0.45, openings=op,
                      origin=o)
    G = info["geom"]
    volok(rng, wood, info, G, "y-", 1.55, 6, origin=o)
    volok(rng, wood, info, G, "x-", 0.0, 10, origin=o, shutter=False)
    z_sill = G["z0"] + G["r"] - 0.01
    face_y = oy - (G["ay"] + G["r"])
    vsrub.porch(rng, wood, info, G, "y-", 0.0, 1.7, 0.95, z_sill, origin=o, stair_w=1.2)
    stone_at_wall(props, rng, -1.5, face_y, R=0.28)
    stones_flat(props, rng, -2.15, face_y - 0.62, n=2)
    flour_sacks(props, rng, (1.75, face_y - 0.85), n=5, yaw_deg=-4.0)
    info["facts"] = ("изба 5×4,8 м, 8 венцов на 2,4 м, конёк %.1f м, тёс; волоковые окна в стене и во фронтоне; "
                     "у входа жернов 0,56 м и мешки муки" % info["ridge_m"])
    info["figure"] = (-0.75, face_y - 1.55, -25.0)
    return info


def v_pyatistenok(rng, wood, props):
    L, B, seni, oy = 5.6, 4.8, 2.2, 0.35        # L — вдоль конька (к камере после поворота), B — ширина фронтона
    n0 = len(wood.V)
    info = vsrub.srub(rng, wood, L, B, height=2.4, courses=9, pitch=38.0, eave=0.5, gable_over=(0.75, 0.40),
                      openings=[("x-", 0.0, 2.3, 1, 7, "open"), ("y+", 1.2, 0.35, 7, 7, "open")],
                      ridge_over=(0.10, 0.30))
    G = info["geom"]
    x_in = -(G["ax"] + G["r"]) + seni                                  # пятая стена: сени | тёплая изба
    inner_wall(rng, wood, info, G, x_in, door=(0.0, 1, 6, 0.9))
    volok(rng, wood, info, G, "y+", 1.2, 7)                            # окно избы — на боку к камере
    vsrub.rotate_from(wood, n0, 90.0)                                  # фронтон сеней лицом на юг, к камере
    vsrub.move_from(wood, n0, 0.0, oy)
    face_y = oy - (G["ax"] + G["r"])
    y_in = oy + x_in
    hw = G["ay"] - G["r"]
    vsrub.vymostka(rng, wood, info, -1.45, 1.45, face_y - 1.2, face_y - 0.05, along="x")
    vsrub.vymostka(rng, wood, info, -hw + 0.05, hw - 0.05, face_y + 2 * G["r"] + 0.02, y_in - G["r"], along="x",
                   role="floor")                                       # пол сеней
    quern(rng, getattr(props, "wood", None) or wood, info, props, 1.0, face_y + 1.15)   # жернова на ларе — вещь, не загораживают дверь избы
    flour_sacks(props, rng, (-1.15, face_y + 1.2), n=3, yaw_deg=90.0, mat=False, z=0.065)   # на полу, не в нём
    stone_at_wall(props, rng, 1.75, face_y, R=0.28)
    flour_sacks(props, rng, (-0.75, face_y - 0.8), n=2, yaw_deg=3.0, z=0.06)     # на вымостке целиком     # на вымостке, не у концов брёвен
    stones_flat(props, rng, 2.15, face_y - 0.78, n=1)
    open_h = 8 * G["s"] - 2 * G["r"]
    info["facts"] = ("пятистенок 5,6×4,8 м фронтоном к камере: сени 2,2 м с проёмом 2,3×%.1f м, в нём жернова на ларе; "
                     "конёк %.1f м, тёс; волоковое окно избы на боку" % (open_h, info["ridge_m"]))
    info.update(geom=G, srubs=[G], frame=(90.0, 0.0, oy))
    info["figure"] = (1.05, face_y - 1.5, -25.0)
    return info


def v_klet(rng, wood, props):
    W, D, oy = 4.0, 3.2, 0.6
    o = (0.0, oy, 0.0)
    info = vsrub.srub(rng, wood, W, D, height=2.0, courses=8, pitch=36.0, eave=0.4, gable_over=0.35, lift=0.14,
                      stulya_r=0.14, stulya_span=2.0, roof_kind="dran", openings=[("y-", 0.0, 0.85, 1, 6)], origin=o)
    G = info["geom"]
    z_sill = G["z0"] + G["r"] - 0.01
    face_y = oy - (G["ay"] + G["r"])
    vsrub.vymostka(rng, wood, info, -0.9, 0.9, face_y - 1.3, face_y - 0.05, along="x")
    vsrub.shegla(rng, wood, info, G, "y-", 0.0, z_sill, origin=o, reach=0.95)
    stone_at_wall(props, rng, 1.25, face_y, R=0.27)
    stone_at_wall(props, rng, -1.3, face_y, R=0.25, tilt=16.0)
    flour_sacks(props, rng, (-1.7, face_y - 1.0), n=4, yaw_deg=3.0)
    stones_flat(props, rng, 1.6, face_y - 0.95, n=2, R=0.25)
    info["facts"] = ("клеть 4×3,2 м на лагах, тонкий лес — 8 венцов на 2 м, конёк %.1f м, дрань; без печи и окон; "
                     "у входа два жернова и мешки муки" % info["ridge_m"])
    info["figure"] = (0.95, face_y - 1.75, -25.0)
    return info


VARIANTS = [
    dict(title="Жернова в избе", src="из раскопок: ручные жернова в быту, во множестве в Новгороде (разведка 7 — 01, "
         "НС); размер 5×4,8 м — доп.", build=v_izba),
    dict(title="Пятистенок: жернова в открытых сенях", src="реконструкция: мастерская в сенях (разведка 7 — 01, НС); "
         "вывод разведки — лучший для игры; 5,6×4,8 м вместо 5×8 — доп., под участок 2×2", build=v_pyatistenok),
    dict(title="Клеть-мельничка", src="реконструкция: неотапливаемая служба на лагах (разведка 7 — 01, Ф10) "
         "и жернова (НС); размер 4×3,2 м — доп.", build=v_klet),
]
