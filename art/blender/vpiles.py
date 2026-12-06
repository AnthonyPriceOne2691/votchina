"""Кучи материала на площадке стройки и бревно-ноша (техарт, 30.11.2026; честные кучи — 02.12.2026).

Сверка этапа 1 с «ВиМ» (пункты 18–19, с геймдизайнером 29.11): на площадке кучи брёвен и тёса; видно столько
нош, сколько лежит (привезено минус начато). Куча — одна сетка, у каждой вершины номер места во втором UV, как у
кусков избы: тот же шейдер открывает места 0 … k−1, новая ноша опускается на кучу с высоты drop_m, начатая пропадает
сверху. Колышков у куч нет (метка в UV2.y — только у избы).
Куча стройки честная (геймдизайнер 30.11, журнал решений): одно место — одна ноша, мест — сколько материала в цене
постройки (balance/buildings.json, cost.log и cost.plank); кучи тёса нет у постройки без тёса в цене. GLB — на число
мест: bld_pile_logs_<мест>.glb, bld_pile_planks_<мест>.glb (site_logs, site_planks; собирает piles.py).
- Брёвна: место — LOG_SLOT брёвен; пирамида «в замок» на трёх подкладках: нижний ряд — по самым толстым, каждое
  бревно выше лежит в ложбине двух нижних. Ряд начинают, когда нижний полон, — куча устойчива при любом k.
- Тёс: место — PLANK_SLOT досок (ноша тёса — доска), слой — PLANK_LAYER досок на трёх брусках-прокладках, снизу три
  подкладки. Штабель запаса амбара — та же site_planks: слой из 6 досок, бруски через 5 слоёв, лежит на лагах навеса.
- Ноша — как в balance/goods.json (log, plank): длина бревна и доски — goods.length, на месте — goods.carry нош
  (LOG_SLOT, PLANK_SLOT); сечение доски PLANK_W × PLANK_T — не шире бревна (2 · LOG_R).
- pile_check — физика кучи по самим сеткам: всё лежит (на подкладках, на двух брёвнах ниже, на брусках, доска на
  доске), ничто не входит в другое, подкладки на земле; опора каждого куска — из мест не позже его (при любом k).
- load_check — ноша по самим сеткам: длина бревна и доски — goods.length, доска не шире бревна, на месте goods.carry
  нош; подсадки (load_plants) — доска и бревно 4 м, доска 0,30 м, три доски и два бревна на место.
Старые pile_logs и pile_planks — для запаса брёвен амбара (barn.py) и потока случайностей бревна-ноши (piles.py).
Бревно сруба — в настоящую длину 6 м и толщиной 20–25 см (механика 13.6: несут двое в ногу); такое же бревно —
ноша (log_carry). Коротких брёвен «для носки» нет.
Оси Blender: z вверх; куча лежит вдоль Y, поперёк — X, низ на z = 0, середина в 0. Бревно-ноша — вдоль Y, ось в 0.
Затенение каждого места — по куче, какой она была, когда это место было верхним: верх кучи всегда верный,
щели нижних рядов в игре прикроют тени солнца.
"""
import json
import math
import os

import numpy as np

import vbase
import vgeo as g

BALANCE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "balance", "buildings.json")
GOODS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "balance", "goods.json")


def goods(gid):
    """Товар из balance/goods.json: у бревна (log) и доски тёса (plank) — length, м, и carry — штук в одной ноше."""
    with open(GOODS, encoding="utf-8") as fh:
        for x in json.load(fh)["goods"]:
            if x["id"] == gid:
                return x
    raise KeyError("нет товара %s в balance/goods.json" % gid)


LOG_L = float(goods("log")["length"])     # длина бревна сруба и ноши, м — из данных (6 м)
LOG_R = (0.10, 0.125)               # радиус: толщина 20–25 см
PROFILE = ((0.0, 0.84), (0.07, 1.0))   # скруглённый торец, как у брёвен избы
PLANK_L = float(goods("plank")["length"])   # длина доски тёса в ноше, кучах и штабелях, м — из данных (6 м)
PLANK_W, PLANK_T = 0.22, 0.05       # сечение доски: не шире бревна (из бревна две доски — половина бревна)
LOGS_PER_ROW = 4

# ---- кучи стройки: одно место — одна ноша (геймдизайнер 30.11, «куча стройки честная»)
LOG_SLOT = int(goods("log")["carry"])       # брёвен на место — ноша: бревно 6 м несут двое (механика 13.6)
PLANK_SLOT = int(goods("plank")["carry"])   # досок тёса на место — ноша: одна доска (goods.json, unit «доска»)
PLANK_LAYER = 3       # досок в слое кучи тёса — ширина кучи
SITE_LOG_R = (0.10, 0.115)   # толщина брёвен кучи 20–23 см, как у сруба
SITE_GAP = 0.006      # зазор опоры при сборке: бревно над подкладкой и в ложбине, доска над подкладкой (шум сетки ±3 мм)
BOARD_GAP = 0.002     # доска на доске и на бруске: грани плоские, шума нет
LEN_TOL = 0.15        # load_check: длина бревна и доски — goods.length ± LEN_TOL, м
TOUCH, PEN = 0.015, 0.005    # pile_check: «лежит» — зазор до опоры не больше TOUCH; «входит» — глубже PEN
SITE_SKIDS = (-2.3, 0.0, 2.3)    # подкладки кучи стройки по длине, м
UNDER_CANOPY = ("barn",)         # кучи лежат поперёк лаг будущего навеса (x −2,6 / 0 / 2,6): подкладки — SKIDS_TWO
SKIDS_TWO = (-1.6, 1.6)          # две подкладки ±1,6 м — ни одна не на линии лаг (геймдизайнер 02.12)
SITE_IDS = ("house", "barn", "woodcutters", "carpentry", "gumno", "mill", "bakery", "fishery", "hunters", "foragers",
            "garden", "healer")   # постройки с моделью стройки: изба, амбар, первая волна (bld_game.IDS)


def _plural(n, one, few, many):
    n10, n100 = n % 10, n % 100
    return one if n10 == 1 and n100 != 11 else few if 2 <= n10 <= 4 and not 12 <= n100 <= 14 else many


def site_cost(bid):
    """Цена постройки в balance/buildings.json: (брёвен, тёса) — столько мест в кучах стройки."""
    with open(BALANCE, encoding="utf-8") as fh:
        for b in json.load(fh)["buildings"]:
            if b["id"] == bid:
                c = b.get("cost") or {}
                return int(c.get("log", 0)), int(c.get("plank", 0))
    raise KeyError("нет постройки %s в balance/buildings.json" % bid)


def site_glb(kind, slots):
    """Имя GLB кучи стройки: kind — logs или planks, slots — мест."""
    return "bld_pile_%s_%d.glb" % (kind, slots)


def per_slot_text(kind):
    """Что лежит на одном месте кучи: ноша из balance/goods.json."""
    if kind == "logs":
        return "%d %s по %g м" % (LOG_SLOT, _plural(LOG_SLOT, "бревно", "бревна", "брёвен"), LOG_L)
    return "%d %s тёса по %g м" % (PLANK_SLOT, _plural(PLANK_SLOT, "доска", "доски", "досок"), PLANK_L)


def site_doc(kind, slots, pos, yaw):
    """Куча в поле piles json стадий: glb на своё число мест, slots — по цене, per_slot — что в одном месте."""
    return dict(glb=site_glb(kind, slots), slots=slots, per_slot=per_slot_text(kind),
                pos=[round(x, 3) for x in pos], yaw_deg=yaw)


SITE_RULE = ("Кучи стройки честные (геймдизайнер 30.11): одно место — одна ноша, видно столько нош, сколько лежит "
             "(привезено минус начато), места 0 … k−1 открывает тот же шейдер, что куски (pieces_open = k). slots — "
             "сколько материала в цене постройки (balance/buildings.json: cost.log, cost.plank), GLB — на это число мест "
             "(bld_pile_<logs|planks>_<slots>.glb); per_slot — что лежит на одном месте. Тёса нет в цене — нет и ключа "
             "planks. pos — середина низа кучи в осях постройки Godot, yaw_deg — поворот вокруг вертикали (+Y, против "
             "часовой сверху; 0 — куча лежит вдоль z, 90 — вдоль x); с поворотом постройки поворачиваются вместе.")


def _wood():
    return g.hexs(g.PAL["wood_light"]), g.hexs(g.PAL["wood_dark"]), g.hexs(g.PAL["end_grain"])


def _log(mb, p0, p1, r, rng, tint, segs=10, wobble=0.012):
    light, dark, end = _wood()
    g.add_log(mb, p0, p1, r, rng, segs=segs, profile=PROFILE, mids=(), taper=0.05, wobble=wobble, sag=0.0,
              lump=0.025, col_side=g.mixs(light, dark, tint), col_end=end, col_heart=g.mixs(dark, end, 0.45),
              col_ring=g.mixs(dark, end, 0.35), cap_rings=0, dome=0.012)


def _board(mb, cx, cy, cz, hx, hy, hz, col):
    light, dark, _ = _wood()
    g.add_board(mb, (cx, cy, cz), (1, 0, 0), (0, 1, 0), (0, 0, 1), hx, hy, hz, 0.008, col, g.mixs(col, dark, 0.25))


def pile_logs(rng, seed, slots=8, per_slot=2, per_row=LOGS_PER_ROW, length=LOG_L, nest=False, skid_over=0.06,
              radius=LOG_R, parts=None):
    """Штабель брёвен по местам: список сеток MB (место s — сетка s, номер куска s). Брёвна в ряду лежат бок о бок
    по своим толщинам; ряд — по самому толстому бревну в нём. nest=True — «в замок», для запаса (амбар): ряды через
    один на бревно короче, бревно верхнего ряда ложится в ложбину между двумя нижними, без прокладок — штабель ниже
    и плотнее; skid_over — на сколько подкладки длиннее ширины штабеля с каждой стороны. parts — список, куда
    дописать куски для pile_check и load_check (только nest; поток случайностей от этого не меняется)."""
    if nest:
        return _pile_logs_nested(rng, seed, slots, per_slot, per_row, length, skid_over, radius, parts)
    skid_r, sp_r = 0.07, 0.03
    ys = (-2.3, 0.0, 2.3)
    n = slots * per_slot
    radii = [rng.uniform(*radius) for _ in range(n)]
    xs = []
    for row in range((n + per_row - 1) // per_row):
        rr = radii[row * per_row:(row + 1) * per_row]
        acc = [0.0]
        for a, b in zip(rr, rr[1:]):
            acc.append(acc[-1] + a + b + 0.006)
        mid = (acc[0] - rr[0] + acc[-1] + rr[-1]) / 2
        xs += [x - mid for x in acc]
    width = max(abs(x) + r for x, r in zip(xs, radii)) * 2
    z0 = 2 * skid_r                                   # верх подкладок
    rows_top = [z0]
    for row in range((n + per_row - 1) // per_row):
        rows_top.append(rows_top[-1] + 2 * max(radii[row * per_row:(row + 1) * per_row]) + 2 * sp_r)
    out = []
    for s in range(slots):
        mb = g.MB(salt=seed * 101 + s)
        mb.cur = s
        if s == 0:                                    # подкладки поперёк кучи
            for y in ys:
                _log(mb, (-width / 2 - skid_over, y + rng.uniform(-0.1, 0.1), skid_r),
                     (width / 2 + skid_over, y + rng.uniform(-0.1, 0.1), skid_r), skid_r, rng, rng.uniform(0.35, 0.55), segs=8)
        for i in range(s * per_slot, (s + 1) * per_slot):
            row, col = divmod(i, per_row)
            zb = rows_top[row]                        # низ ряда: верх подкладок или прокладок
            if col == 0 and row > 0:                  # прокладки под рядом — с первой его ношей
                for y in ys:
                    _log(mb, (-width / 2 - skid_over, y + rng.uniform(-0.12, 0.12), zb - sp_r),
                         (width / 2 + skid_over, y + rng.uniform(-0.12, 0.12), zb - sp_r), sp_r, rng,
                         rng.uniform(0.3, 0.5), segs=6)
            r = radii[i]
            x = xs[i]
            L = length + rng.uniform(-0.1, 0.1)
            dy = rng.uniform(-0.12, 0.12)
            p0, p1 = (x, dy - L / 2, zb + r), (x, dy + L / 2, zb + r)
            if rng.random() < 0.5:
                p0, p1 = p1, p0
            _log(mb, p0, p1, r, rng, rng.uniform(0.05, 0.35))
        out.append(mb)
    return out, dict(slots=slots, per_slot=per_slot, logs=n, width_m=round(width, 3),
                     length_m=length, height_m=round(rows_top[-1] - 2 * sp_r, 3))


def _pile_logs_nested(rng, seed, slots, per_slot, per_row, length, skid_over, radius, parts=None):
    """Штабель «в замок»: ряды по per_row и per_row − 1 бревну, верхний сдвинут на полбревна, шаг ряда — √3·r."""
    skid_r = 0.07
    ys = (-2.3, 0.0, 2.3)
    n = slots * per_slot
    radii = [rng.uniform(*radius) for _ in range(n)]
    r_ref = max(radius)
    step = 2 * r_ref + 0.006
    pos, row, k = [], 0, 0
    while k < n:
        m = per_row if row % 2 == 0 else per_row - 1
        x0 = -(m - 1) * step / 2
        for c in range(m):
            if k >= n:
                break
            pos.append((x0 + c * step, row))
            k += 1
        row += 1
    width = per_row * step
    z0 = 2 * skid_r
    out = []
    for s in range(slots):
        mb = g.MB(salt=seed * 101 + s)
        mb.cur = s
        if s == 0:                                    # подкладки поперёк кучи
            for y in ys:
                v0 = len(mb.V)
                _log(mb, (-width / 2 - skid_over, y + rng.uniform(-0.1, 0.1), skid_r),
                     (width / 2 + skid_over, y + rng.uniform(-0.1, 0.1), skid_r), skid_r, rng,
                     rng.uniform(0.35, 0.55), segs=8)
                if parts is not None:
                    parts.append(dict(kind="skid", slot=s, v0=v0, v1=len(mb.V)))
        for i in range(s * per_slot, (s + 1) * per_slot):
            x, rw = pos[i]
            r = radii[i]
            zc = z0 + r_ref + rw * math.sqrt(3.0) * r_ref - (r_ref - r)      # в ложбине: низ тоньше — ниже
            L = length + rng.uniform(-0.1, 0.1)
            dy = rng.uniform(-0.12, 0.12)
            p0, p1 = (x, dy - L / 2, zc), (x, dy + L / 2, zc)
            if rng.random() < 0.5:
                p0, p1 = p1, p0
            v0 = len(mb.V)
            _log(mb, p0, p1, r, rng, rng.uniform(0.05, 0.35))
            if parts is not None:
                parts.append(dict(kind="log", slot=s, v0=v0, v1=len(mb.V)))
        out.append(mb)
    rows = max(rw for _, rw in pos) + 1
    return out, dict(slots=slots, per_slot=per_slot, logs=n, width_m=round(width, 3), length_m=length, nest=True,
                     rows=rows, height_m=round(z0 + 2 * r_ref + (rows - 1) * math.sqrt(3.0) * r_ref, 3))


def pile_planks(rng, seed, slots=6, per_layer=3, length=PLANK_L, bat_every=1, skid_over=0.06):
    """Стопка тёса по местам: место — слой из per_layer досок на прокладках; снизу три подкладки. bat_every — бруски
    -прокладки через столько слоёв (у запаса амбара тёс сухой, лежит плотно: 5); skid_over — вынос подкладок."""
    light, dark, _ = _wood()
    roof_a, roof_b = g.mixs(dark, light, 0.08), g.mixs(dark, light, 0.28)    # как тёс кровли избы
    pitch = PLANK_W + 0.02
    width = per_layer * pitch
    skid_r, bat = 0.06, 0.02
    ys = (-1.6, 0.0, 1.6)
    z0 = 2 * skid_r
    layer_h = PLANK_T + 2 * bat                       # доска и брусок-прокладка над ней
    out = []
    zb = z0
    for s in range(slots):
        mb = g.MB(salt=seed * 131 + s)
        mb.cur = s
        if bat_every == 1:
            zb = z0 + s * layer_h
        elif s > 0:
            zb += PLANK_T + (2 * bat if s % bat_every == 0 else 0.0)
        if s == 0:
            for y in ys:
                _log(mb, (-width / 2 - skid_over, y + rng.uniform(-0.08, 0.08), skid_r),
                     (width / 2 + skid_over, y + rng.uniform(-0.08, 0.08), skid_r), skid_r, rng,
                     rng.uniform(0.35, 0.55), segs=8)
        elif s % bat_every == 0:                      # бруски-прокладки на слое ниже
            for y in ys:
                _board(mb, 0.0, y + rng.uniform(-0.1, 0.1), zb - bat, width / 2 + 0.04, bat, bat,
                       g.mixs(roof_a, dark, 0.2))
        for j in range(per_layer):
            x = (j - (per_layer - 1) / 2) * pitch + rng.uniform(-0.01, 0.01)
            hw = PLANK_W / 2 + rng.uniform(-0.015, 0.01)
            L = length + rng.uniform(-0.05, 0.05)
            _board(mb, x, rng.uniform(-0.05, 0.05), zb + PLANK_T / 2, hw, L / 2, PLANK_T / 2,
                   g.mixs(roof_a, roof_b, rng.uniform(0.0, 1.0)))
        out.append(mb)
    return out, dict(slots=slots, per_layer=per_layer, boards=slots * per_layer, width_m=round(width, 3),
                     length_m=length, height_m=round(zb + PLANK_T, 3))


def pyramid(n):
    """Ряды пирамиды на n брёвен: нижний — наименьший b, при котором b + (b−1) + … ≥ n; ряды полны, кроме верхнего."""
    b = 1
    while b * (b + 1) // 2 < n:
        b += 1
    rows, k = [], n
    while k > 0:
        rows.append(min(b - len(rows), k))
        k -= rows[-1]
    return b, rows


def pyramid_pos(radii, side=0.01):
    """Пирамида «в замок» для брёвен radii (толстые — первыми): ряды (pyramid) и середины (_nest); если соседи входят
    друг в друга (толщины разные), шаг нижнего ряда шире на 5 мм, пока не разойдутся. Возвращает (ряды середин, зазор)."""
    base, rows = pyramid(len(radii))
    while True:
        pos = _nest(radii, base, rows, side)
        flat = [p for row in pos for p in row]
        if all(math.hypot(a[0] - b[0], a[1] - b[1]) >= a[2] + b[2] + 0.004
               for i, a in enumerate(flat) for b in flat[i + 1:]) or side > 0.1:
            return pos, side
        side += 0.005


def _nest(radii, base, rows, side):
    """Середины брёвен пирамиды (x, z над верхом подкладок, r): нижний ряд — шаг по самому толстому и зазор side,
    каждое выше — в ложбине двух нижних, с зазором SITE_GAP до обоих (пересечение двух окружностей)."""
    pitch = 2 * max(radii[:rows[0]]) + side
    out, prev, k = [], [], 0
    for j, m in enumerate(rows):
        cur = []
        for q in range(m):
            r = radii[k]
            if j == 0:
                x, z = (q - (base - 1) / 2) * pitch, r + SITE_GAP
            else:
                (xa, za, ra), (xb, zb, rb) = prev[q], prev[q + 1]
                da, db = r + ra + SITE_GAP, r + rb + SITE_GAP
                L = math.hypot(xb - xa, zb - za)
                ux, uz = (xb - xa) / L, (zb - za) / L
                t = (da * da - db * db + L * L) / (2 * L)
                hgt = math.sqrt(max(da * da - t * t, 0.0))
                x, z = xa + ux * t - uz * hgt, za + uz * t + ux * hgt
            cur.append((x, z, r))
            k += 1
        out.append(cur)
        prev = cur
    return out


def site_logs(rng, seed, slots, per_slot=LOG_SLOT, length=LOG_L, radius=SITE_LOG_R, skid_over=0.02, skid_ys=None):
    """Куча брёвен стройки на slots мест (место s — сетка s, номер куска s): пирамида «в замок» на трёх подкладках
    поперёк (подкладки — с первой ношей). Толстые брёвна — вниз. Брёвна прямые (без изгиба оси): лежат на подкладках
    и в ложбинах по расчёту, шум толщины сетки — в зазоре SITE_GAP. Возвращает (сетки, числа, куски для pile_check)."""
    n = slots * per_slot
    radii = sorted((rng.uniform(*radius) for _ in range(n)), reverse=True)
    pos, side = pyramid_pos(radii)
    skid_r = 0.07
    z0 = 2 * skid_r                                   # верх подкладок
    width = max(abs(x) + r for x, _, r in pos[0]) * 2
    ys = tuple(skid_ys or SITE_SKIDS)
    mbs = []
    for s in range(slots):
        mb = g.MB(salt=seed * 101 + s)
        mb.cur = s
        mbs.append(mb)
    parts = []
    for y in ys:                                      # подкладки поперёк кучи — с первой ношей
        v0 = len(mbs[0].V)
        _log(mbs[0], (-width / 2 - skid_over, y + rng.uniform(-0.1, 0.1), skid_r),
             (width / 2 + skid_over, y + rng.uniform(-0.1, 0.1), skid_r), skid_r, rng, rng.uniform(0.35, 0.55), segs=8,
             wobble=0.0)
        parts.append(dict(kind="skid", slot=0, v0=v0, v1=len(mbs[0].V)))
    for i, (x, z, r) in enumerate(p for row in pos for p in row):
        s = i // per_slot
        L = length + rng.uniform(-0.1, 0.1)
        dy = rng.uniform(-0.12, 0.12)
        p0, p1 = (x, dy - L / 2, z0 + z), (x, dy + L / 2, z0 + z)
        if rng.random() < 0.5:
            p0, p1 = p1, p0
        v0 = len(mbs[s].V)
        _log(mbs[s], p0, p1, r, rng, rng.uniform(0.05, 0.35), wobble=0.0)
        parts.append(dict(kind="log", slot=s, v0=v0, v1=len(mbs[s].V)))
    top = max(z0 + z + r for row in pos for x, z, r in row)
    return mbs, dict(slots=slots, per_slot=per_slot, logs=n, rows=[len(row) for row in pos], side_gap_m=round(side, 3),
                     width_m=round(width, 3), length_m=length, height_m=round(top, 3)), parts


def site_planks(rng, seed, slots, per_slot=PLANK_SLOT, per_layer=PLANK_LAYER, length=None, bat_every=1,
                skid_over=0.02, lags=None, skid_ys=None):
    """Куча тёса на slots мест: место — per_slot досок, слой — per_layer досок (у кучи меньше слоя — сколько есть),
    доска — PLANK_W × PLANK_T и длиной length (по умолчанию из balance/goods.json). Снизу три подкладки поперёк (с
    первой ношей): 0,7 м от концов и посередине. lags — (места опор по длине, верх) чужих опор, лаг навеса амбара:
    своих подкладок тогда нет, нижний слой лежит на лагах. Слой выше — на брусках-прокладках над опорами через
    bat_every слоёв (бруски — с первой доской слоя), между ними доска на доске. Возвращает (сетки, числа, куски)."""
    length = PLANK_L if length is None else length
    n = slots * per_slot
    per_layer = min(per_layer, n)
    light, dark, _ = _wood()
    roof_a, roof_b = g.mixs(dark, light, 0.08), g.mixs(dark, light, 0.28)    # как тёс кровли избы
    pitch = PLANK_W + 0.03
    width = per_layer * pitch
    skid_r, bat = 0.06, 0.02
    ys = tuple(lags[0]) if lags else tuple(skid_ys or (-(length / 2 - 0.7), 0.0, length / 2 - 0.7))
    mbs = []
    for s in range(slots):
        mb = g.MB(salt=seed * 131 + s)
        mb.cur = s
        mbs.append(mb)
    parts = []
    if lags is None:
        for y in ys:
            v0 = len(mbs[0].V)
            _log(mbs[0], (-width / 2 - skid_over, y + rng.uniform(-0.08, 0.08), skid_r),
                 (width / 2 + skid_over, y + rng.uniform(-0.08, 0.08), skid_r), skid_r, rng, rng.uniform(0.35, 0.55),
                 segs=8, wobble=0.0)
            parts.append(dict(kind="skid", slot=0, v0=v0, v1=len(mbs[0].V)))
        zb = 2 * skid_r + SITE_GAP                    # низ слоя: над подкладками
    else:
        zb = lags[1] + SITE_GAP                       # над лагами
    bats = 0
    for i in range(n):
        layer, col = divmod(i, per_layer)
        s = i // per_slot
        mb = mbs[s]
        if col == 0 and layer > 0:
            zt = zb + PLANK_T + BOARD_GAP             # верх слоя ниже и зазор
            if layer % bat_every == 0:                # бруски-прокладки над опорами — с первой доской слоя
                for y in ys:
                    v0 = len(mb.V)
                    _board(mb, 0.0, y + rng.uniform(-0.1, 0.1), zt + bat, width / 2 + 0.04, bat, bat,
                           g.mixs(roof_a, dark, 0.2))
                    parts.append(dict(kind="bat", slot=s, v0=v0, v1=len(mb.V)))
                zt += 2 * bat + BOARD_GAP
                bats += 1
            zb = zt
        x = (col - (per_layer - 1) / 2) * pitch + rng.uniform(-0.005, 0.005)
        hw = PLANK_W / 2 + rng.uniform(-0.015, 0.005)
        L = length + rng.uniform(-0.05, 0.05)
        v0 = len(mb.V)
        _board(mb, x, rng.uniform(-0.05, 0.05), zb + PLANK_T / 2, hw, L / 2, PLANK_T / 2,
               g.mixs(roof_a, roof_b, rng.uniform(0.0, 1.0)))
        parts.append(dict(kind="board", slot=s, v0=v0, v1=len(mb.V)))
    return mbs, dict(slots=slots, per_slot=per_slot, per_layer=per_layer, boards=n, bat_layers=bats,
                     layers=(n + per_layer - 1) // per_layer, width_m=round(width, 3), length_m=length,
                     section_m=[PLANK_W, PLANK_T], supports_m=[round(y, 2) for y in ys],
                     on_lags=lags is not None, height_m=round(zb + PLANK_T, 3)), parts


def _hollow(a, b, r):
    """Середина бревна r в ложбине брёвен a и b (x, z, r): с зазором SITE_GAP до обоих (пересечение окружностей)."""
    (xa, za, ra), (xb, zb, rb) = a, b
    da, db = r + ra + SITE_GAP, r + rb + SITE_GAP
    L = math.hypot(xb - xa, zb - za)
    ux, uz = (xb - xa) / L, (zb - za) / L
    t = (da * da - db * db + L * L) / (2 * L)
    hgt = math.sqrt(max(da * da - t * t, 0.0))
    return xa + ux * t - uz * hgt, za + uz * t + ux * hgt


def stock_logs(rng, seed, slots, lags, per_row=7, length=None, radius=SITE_LOG_R, stake_ys=(-1.8, 1.8), stake_r=0.05):
    """Штабель запаса брёвен на лагах навеса (амбар, геймдизайнер 02.12): своих подкладок нет, ряды по per_row и
    per_row − 1 бревну «в замок» — бревно короткого ряда в ложбине двух нижних; у длинного ряда внутренние — в
    ложбинах, крайние — на крайнем нижнем и у кольев. Колья — по обе стороны штабеля в stake_ys по длине (мимо лаг),
    вбиты в землю, с первой ношей. Брёвна прямые, толстые — вниз, зазор опоры SITE_GAP; место — LOG_SLOT брёвен.
    lags — (места лаг по длине, верх лаг[, вершины лаг]): с вершинами нижний ряд ложится на лаги по их модели, как
    их видит pile_check (ось и радиус), — на самую высокую под бревном. Возвращает (сетки, числа, куски)."""
    length = LOG_L if length is None else length
    n = slots * LOG_SLOT
    radii = sorted((rng.uniform(*radius) for _ in range(n)), reverse=True)
    top = lags[1]
    lm = [_model("skid", np.asarray(P, dtype=float)) for P in (lags[2] if len(lags) > 2 else ())]

    def on_lags(x):
        """Верх лаг под бревном в x и места по длине тех, на которых бревно лежит (в пределах касания)."""
        if not lm:
            return top, None
        tops = [(float(m["c"][1]), m["c"][2] + (x - m["c"][0]) / m["a"][0] * m["a"][2] + m["r"]) for m in lm]
        zt = max(t for _, t in tops)
        return zt, [y for y, t in tops if t >= zt - (TOUCH - SITE_GAP) + 0.002]
    dyr = {}
    rows, k = [], 0
    while k < n:
        rows.append(min(per_row if len(rows) % 2 == 0 else per_row - 1, n - k))
        k += rows[-1]
    side = 0.01
    while True:
        pitch = 2 * radius[1] + side
        xs = (per_row - 1) / 2 * pitch + radius[1] + SITE_GAP + stake_r      # ось кола от середины
        pos, prev, kk = [], None, 0
        for j, m in enumerate(rows):
            cur = []
            for q in range(m):
                r = radii[kk]
                kk += 1
                if j == 0:
                    x = (q - (per_row - 1) / 2) * pitch
                    zt, touch = on_lags(x)
                    z = zt + SITE_GAP + r
                    if touch:                                    # середина бревна — между лагами, на которых лежит
                        dyr[kk - 1] = (min(touch) + 0.3, max(touch) - 0.3)
                elif j % 2 == 1:
                    x, z = _hollow(prev[q], prev[q + 1], r)
                elif q == 0 or q == per_row - 1:                 # крайнее — у кола, на крайнем нижнем
                    b = prev[0] if q == 0 else prev[-1]
                    x = (-1 if q == 0 else 1) * (xs - stake_r - SITE_GAP - r)
                    z = b[1] + math.sqrt(max((r + b[2] + SITE_GAP) ** 2 - (x - b[0]) ** 2, 0.0))
                else:
                    x, z = _hollow(prev[q - 1], prev[q], r)
                cur.append((x, z, r))
            pos.append(cur)
            prev = cur
        flat = [p for row in pos for p in row]
        if all(math.hypot(a[0] - b[0], a[1] - b[1]) >= a[2] + b[2] + 0.004
               for i, a in enumerate(flat) for b in flat[i + 1:]) or side > 0.1:
            break
        side += 0.005
    mbs = []
    for s in range(slots):
        mb = g.MB(salt=seed * 101 + s)
        mb.cur = s
        mbs.append(mb)
    parts = []
    z_hold = max(z for row in pos[2::2] for x, z, r in (row[0], row[-1])) if len(pos) > 2 else top + 0.5
    for sx in (-1.0, 1.0):                                   # колья: вбиты на 0,25 м, выше оси верхних крайних брёвен
        for y in stake_ys:
            v0 = len(mbs[0].V)
            _log(mbs[0], (sx * xs, y, -0.25), (sx * xs, y + 0.001, z_hold + 0.1), stake_r, rng, rng.uniform(0.3, 0.5),
                 segs=8, wobble=0.0)
            parts.append(dict(kind="stake", slot=0, v0=v0, v1=len(mbs[0].V)))
    for i, (x, z, r) in enumerate(flat):
        s = i // LOG_SLOT
        L = length + rng.uniform(-0.1, 0.1)
        dy = rng.uniform(-0.12, 0.12)
        if i in dyr and dyr[i][0] < dyr[i][1]:
            dy = min(max(dy, dyr[i][0]), dyr[i][1])
        p0, p1 = (x, dy - L / 2, z), (x, dy + L / 2, z)
        if rng.random() < 0.5:
            p0, p1 = p1, p0
        v0 = len(mbs[s].V)
        _log(mbs[s], p0, p1, r, rng, rng.uniform(0.05, 0.35), wobble=0.0)
        parts.append(dict(kind="log", slot=s, v0=v0, v1=len(mbs[s].V)))
    return mbs, dict(slots=slots, logs=n, rows=rows, side_gap_m=round(side, 3), stakes=2 * len(stake_ys),
                     stake_x_m=round(xs, 3), width_m=round(2 * (xs + stake_r), 3), length_m=length,
                     height_m=round(max(z + r for x, z, r in flat), 3)), parts


# ---- физика кучи (правила владельца 30.11: всё на опоре, ничто не проходит сквозь другое)
def _seg_seg(p1, d1, h1, p2, d2, h2):
    """Наименьшее расстояние между отрезками p ± d·h (d — единичные)."""
    r = p1 - p2
    b, c, f = float(d1 @ d2), float(d1 @ r), float(d2 @ r)
    den = 1.0 - b * b
    t = min(h1, max(-h1, (b * f - c) / den)) if den > 1e-9 else 0.0
    s = min(h2, max(-h2, b * t + f))
    t = min(h1, max(-h1, b * s - c))
    return float(np.linalg.norm(p1 + d1 * t - (p2 + d2 * s)))


def _model(kind, P):
    """Кусок кучи по его вершинам: бревно и подкладка — цилиндр (ось по главной оси вершин, радиус — медиана у полных
    колец, без скруглённых торцов), доска и брусок — коробка по осям (их кладут по осям)."""
    lo, hi = P.min(axis=0), P.max(axis=0)
    c = P.mean(axis=0)
    ax = np.linalg.svd(P - c, full_matrices=False)[2][0]
    m = dict(kind=kind, lo=lo, hi=hi, c=c, a=ax, zc=float((lo[2] + hi[2]) / 2))
    if kind in ("log", "skid", "stake"):
        t = (P - c) @ ax
        h = float(np.abs(t).max())
        inner = np.abs(t) < h - PROFILE[-1][0] * 0.5
        rad = np.linalg.norm((P - c) - np.outer(t, ax), axis=1)
        m.update(cyl=True, h=h, hs=max(h - PROFILE[-1][0], 0.0), r=float(np.median(rad[inner] if inner.any() else rad)),
                 zc=float(c[2]))
    else:
        m.update(cyl=False, h=float(np.abs((P - c) @ ax).max()))
    return m


def _gap(A, B):
    """Зазор между кусками, м (меньше 0 — входят): цилиндры — по осям и радиусам; с коробкой — по рамкам вершин
    (подкладка под доской: верх её рамки — верх подкладки)."""
    if A["cyl"] and B["cyl"]:
        return _seg_seg(A["c"], A["a"], A["hs"], B["c"], B["a"], B["hs"]) - A["r"] - B["r"]
    return float(np.maximum(B["lo"] - A["hi"], A["lo"] - B["hi"]).max())


def pile_check(mbs, parts, move=None, fixed=None):
    """Физика кучи по сеткам: каждый кусок (бревно, доска, брусок) лежит на опоре — на подкладках или на двух брёвнах
    ниже по обе стороны оси, доска и брусок — на опорах по обе стороны своей середины (доска на доске — середина над
    её гранью); опоры — из мест не позже его, значит, при любом числе открытых мест k. Подкладки — на земле. Ничто не
    входит в другое глубже PEN. move — {номер куска: сдвиг (x, y, z)} для подсадок; fixed — чужие опоры [(вид,
    вершины)] в осях кучи (лаги навеса амбара): есть всегда, проверяются наравне. Возвращает числа и список «мимо»."""
    M = []
    for i, p in enumerate(parts):
        P = np.array([tuple(v) for v in mbs[p["slot"]].V[p["v0"]:p["v1"]]])
        if move and i in move:
            P = P + np.array(move[i])
        m = _model(p["kind"], P)
        m.update(slot=p["slot"], n=i)
        M.append(m)
    for j, (kind, P) in enumerate(fixed or ()):
        m = _model(kind, np.asarray(P, dtype=float))
        m.update(slot=-1, n=len(parts) + j)
        M.append(m)
    bad, pen, worst_touch = [], [], 0.0
    for i, A in enumerate(M):                         # ничто не входит в другое
        for B in M[i + 1:]:
            if np.any(A["lo"] > B["hi"] + 0.02) or np.any(B["lo"] > A["hi"] + 0.02):
                continue
            d = _gap(A, B)
            if d < -PEN:
                pen.append((A["n"], B["n"], round(-d, 4)))
    if pen:
        bad.append("входят друг в друга: %d пар, глубже всех %.3f м (куски %d и %d)" % (
            len(pen), max(x[2] for x in pen), *max(pen, key=lambda x: x[2])[:2]))
    float_ = []
    for A in M:
        if A["kind"] == "skid":                       # подкладки — на земле: низ в пределах −3 … +1 см
            if not -0.03 <= float(A["lo"][2]) <= 0.01:
                float_.append((A["n"], "подкладка не на земле", round(float(A["lo"][2]), 3)))
            continue
        if A["kind"] == "stake":                      # кол вбит в землю
            if float(A["lo"][2]) > 0.01:
                float_.append((A["n"], "кол не в земле", round(float(A["lo"][2]), 3)))
            continue
        a = np.array((A["a"][0], A["a"][1], 0.0))
        a /= max(np.linalg.norm(a), 1e-9)
        nrm = np.array((-a[1], a[0], 0.0))
        along, across, spans, sup = [], [], False, []
        for B in M:
            if B is A or B["slot"] > A["slot"] or (B["kind"] != "stake" and B["zc"] > A["zc"] - 0.01):
                continue
            d = _gap(A, B)
            if d > TOUCH or d < -PEN:
                continue
            if B["kind"] not in (("skid", "log", "stake") if A["kind"] == "log" else ("skid", "bat", "board")):
                continue
            sup.append((B["n"], round(d, 4)))
            if B["kind"] == "stake":                  # кол держит сбоку: точка по длине и сторона
                along.append(float((B["c"] - A["c"]) @ a))
                across.append(float((B["c"] - A["c"]) @ nrm))
                continue
            b = np.array((B["a"][0], B["a"][1], 0.0))
            b /= max(np.linalg.norm(b), 1e-9)
            if abs(float(a @ b)) > 0.7:               # вдоль: опора по длине — отрезок перекрытия, поперёк — смещение
                tb = float((B["c"] - A["c"]) @ a)
                along += [max(tb - B["h"], -A["h"]), min(tb + B["h"], A["h"])]
                off = float((B["c"] - A["c"]) @ nrm)
                if B["cyl"]:                          # бревно и подкладка держат линией
                    across.append(off)
                else:                                 # доска на доске — гранью: опора на всю её ширину
                    hw = float(np.abs(B["hi"] - B["lo"]) @ np.abs(nrm)) / 2
                    across += [off - hw, off + hw]
            else:                                     # поперёк: опора — точка по длине, поперёк перекрывает
                along.append(float((B["c"] - A["c"]) @ a))
                spans = True
        n_ok = len(sup) >= 2 if A["kind"] == "log" else len(sup) >= 1
        ok = (n_ok and along and min(along) < 0.0 < max(along) and
              (spans or (across and min(across) < 0.0 < max(across))))
        if not ok:
            float_.append((A["n"], A["kind"], sup[:4]))
        else:
            worst_touch = max(worst_touch, max(d for _, d in sup))
    if float_:
        bad.append("без опоры: %d (первый — кусок %s, %s, опоры %s)" % (len(float_), *float_[0]))
    return dict(pieces=len(M), pairs_pen=len(pen), unsupported=len(float_), worst_support_gap_m=round(worst_touch, 4),
                min_gap_m=round(min((_gap(A, B) for i, A in enumerate(M) for B in M[i + 1:]
                                     if not (np.any(A["lo"] > B["hi"] + 0.02) or np.any(B["lo"] > A["hi"] + 0.02))),
                                    default=9.9), 4)), bad


def pile_plants(mbs, parts, fixed=None):
    """Подсадки pile_check, обязаны дать «мимо»: верхний кусок поднят на 5 см; нижний (на подкладках) поднят на 5 см;
    верхний опущен на 3 см — входит в опору. Возвращает {подсадка: поймана}."""
    top = max(range(len(parts)), key=lambda i: (parts[i]["slot"], i))
    low = next(i for i, p in enumerate(parts) if p["kind"] not in ("skid", "stake"))
    out = {}
    for name, mv in (("верхний на 5 см выше", {top: (0.0, 0.0, 0.05)}),
                     ("нижний на 5 см выше", {low: (0.0, 0.0, 0.05)}),
                     ("верхний на 3 см ниже", {top: (0.0, 0.0, -0.03)})):
        out[name] = bool(pile_check(mbs, parts, mv, fixed)[1])
    return out


# ---- ноша по данным (balance/goods.json): длина, сечение, сколько на месте
LOADS = {"log": "log", "board": "plank"}              # кусок кучи → товар
WHAT = {"log": "бревно", "board": "доска"}


def _dims(P):
    """Размеры куска по главным осям его вершин: длина, ширина, толщина, м."""
    c = P.mean(axis=0)
    ax = np.linalg.svd(P - c, full_matrices=False)[2]
    t = (P - c) @ ax.T
    return tuple(float(t[:, k].max() - t[:, k].min()) for k in range(3))


def load_check(mbs, parts, slotted=True, edit=None):
    """Ноша в куче и штабеле — как в balance/goods.json, по самим сеткам: бревно и доска длиной goods.length
    (± LEN_TOL), доска не шире бревна (2 · LOG_R), на каждом месте (slotted — куча по местам) goods.carry нош.
    edit — {номер куска: правка вершин} для подсадок. Возвращает (числа, список «мимо»)."""
    spec = {k: goods(v) for k, v in LOADS.items()}
    wmax = 2 * LOG_R[1]
    lens, widths, per = {"log": [], "board": []}, [], {}
    for i, p in enumerate(parts):
        if p["kind"] not in LOADS:
            continue
        P = np.array([tuple(v) for v in mbs[p["slot"]].V[p["v0"]:p["v1"]]])
        if edit and i in edit:
            P = edit[i](P)
        L, W, _ = _dims(P)
        lens[p["kind"]].append(L)
        if p["kind"] == "board":
            widths.append(W)
        per.setdefault(p["slot"], []).append(p["kind"])
    bad = []
    for k, ls in lens.items():
        want = float(spec[k]["length"])
        off = [x for x in ls if abs(x - want) > LEN_TOL]
        if off:
            bad.append("%s не %g м: %d шт., %.2f … %.2f м" % (WHAT[k], want, len(off), min(off), max(off)))
    if widths and max(widths) > wmax + 1e-6:
        bad.append("доска шире бревна: %.3f м, бревно — до %.3f м" % (max(widths), wmax))
    wrong = []
    if slotted:
        for s in range(len(mbs)):
            ks = per.get(s, [])
            if len(set(ks)) != 1 or len(ks) != int(spec[ks[0]]["carry"]):
                wrong.append((s, len(ks)))
        if wrong:
            bad.append("на месте не одна ноша: %d мест (место %d — %d шт.)" % (len(wrong), *wrong[0]))
    stats = dict(logs=len(lens["log"]), boards=len(lens["board"]), slots_wrong=len(wrong),
                 goods_length_m={k: float(spec[k]["length"]) for k in lens if lens[k]})
    for k, ls in lens.items():
        if ls:
            stats["%s_length_m" % k] = [round(min(ls), 3), round(max(ls), 3)]
    if widths:
        stats["board_width_m"] = [round(min(widths), 3), round(max(widths), 3)]
        stats["board_width_max_m"] = round(wmax, 3)
    return stats, bad


def _resize(k, size):
    """Правка вершин для подсадки: размер куска по его k-й главной оси — size, м."""
    def f(P):
        c = P.mean(axis=0)
        ax = np.linalg.svd(P - c, full_matrices=False)[2][k]
        t = (P - c) @ ax
        return P + np.outer(t * (size / float(t.max() - t.min()) - 1.0), ax)
    return f


def load_plants(mbs, parts, slotted=True):
    """Подсадки load_check: доска и бревно 4 м — «мимо»; доска 0,24 м шириной — в порядке, 0,26 — мимо (не шире
    бревна 0,25); у кучи по местам — три доски и два бревна на одном месте — «мимо». Возвращает {подсадка: повела
    себя как надо}."""
    out = {}
    for kind in ("board", "log"):
        idx = [i for i, p in enumerate(parts) if p["kind"] == kind]
        if not idx:
            continue
        i0 = idx[-1]
        out["%s 4 м" % WHAT[kind]] = bool(load_check(mbs, parts, slotted, {i0: _resize(0, 4.0)})[1])
        if kind == "board":                      # доска не шире бревна (механика 13.6): пара числами, не от LOG_R
            for w, caught in ((0.24, False), (0.26, True)):
                hit = any(m.startswith("доска шире бревна")
                          for m in load_check(mbs, parts, slotted, {i0: _resize(1, w)})[1])
                out["доска %s м шириной — %s" % (_num(w), "мимо" if caught else "в порядке")] = hit == caught
        if slotted:
            name, n = ("три доски на место", 3) if kind == "board" else ("два бревна на место", 2)
            out[name] = bool(load_check(mbs, parts + [dict(parts[i0]) for _ in range(n - 1)], slotted)[1])
    return out


def log_carry(rng, seed, length=LOG_L, r=0.115):
    """Бревно сруба как ноша: 6 м, толщина 23 см, вдоль Y, ось в начале координат (руки и плечи — у аниматора)."""
    mb = g.MB(salt=seed * 151)
    mb.cur = 0
    _log(mb, (0.0, -length / 2, 0.0), (0.0, length / 2, 0.0), r, rng, 0.2)
    return mb, dict(length_m=length, diameter_m=round(2 * r, 3))


# ---- участок (механика §12 «Проходы», геймдизайнер 02.12: свес кровли ниже 1,8 м — стена; 06.12: между стенами соседей
# проход 1,8 м, было 1,6). Выступ за участок считается, как в тесте ядра «модель в участке»: по частям контура с
# walk = false, без куч.
LOT_OVER = {"-x": 0.6, "+x": 0.6, "-z": 0.6, "+z": 2.1}   # выступ готовой постройки за участок: сбоку, сзади, спереди
# Подсадки предела — числами решения 06.12 (проход между стенами 1,8 м), а не LOT_OVER ± 0,1: так ловится и откат
# предела, и сдвиг (досмотр ведущего 06.12: откат к 0,7/2,2 проходил молча). Выступ стороны на первое число — «мимо»,
# на второе — «в порядке».
LOT_PIN = {"-x": (0.65, 0.55), "+x": (0.65, 0.55), "-z": (0.65, 0.55), "+z": (2.15, 2.05)}
FOOT_LOW = 1.8                                            # ниже — стена (vbase.FOOT_H)
LOW_KIND = "свес кровли ниже 1,8 м"
EAVE_Z = 1.607     # м: высота стрехи охотников до 02.12 — подсадка «стреха»: доска на этой высоте с выступом из LOT_PIN


def _num(v):
    """Число для текста: 0,6, а не 0.6."""
    return ("%g" % v).replace(".", ",")


def lot_rule_text():
    """Предел выступа словами — из LOT_OVER (не строкой в коде: правка предела меняет и текст правила в json)."""
    side = {LOT_OVER["-x"], LOT_OVER["+x"]}
    if len(side) == 1 and LOT_OVER["-z"] in side:
        lim = "сбоку и сзади не больше %s м" % _num(LOT_OVER["-z"])
    else:
        lim = "слева не больше %s м, справа — %s м, сзади — %s м" % tuple(_num(LOT_OVER[k]) for k in ("-x", "+x", "-z"))
    return "%s, спереди — %s м" % (lim, _num(LOT_OVER["+z"]))


def low_parts(pieces, height=FOOT_LOW, link=0.05):
    """Части контура «ниже 1,8 м» у кусков, что не вошли в стены и крыльцо (свесы кровли, концы слег): у куска —
    его сечение ниже height в плане (вершины ниже и точки, где отрезки между вершинами пересекают height: кусок
    выпуклый), куски ближе link в плане — одна часть, выпуклый многоугольник (одна стреха — одна часть). pieces —
    вершины кусков (N×3, оси Blender). Возвращает [(LOW_KIND, вершины Vector)] для vbase.footprint."""
    from mathutils import Vector
    cut = []
    for P in pieces:
        P = np.asarray(P, dtype=float)
        if len(P) == 0 or P[:, 2].min() >= height:
            continue
        lo = P[P[:, 2] < height]
        hi = P[P[:, 2] >= height]
        if len(hi):
            a_, b_ = lo[:, None, :], hi[None, :, :]
            t = (height - 0.001 - a_[..., 2]) / (b_[..., 2] - a_[..., 2])
            lo = np.vstack([lo, (a_ + (b_ - a_) * t[..., None]).reshape(-1, 3)])
        cut.append(lo)
    par = list(range(len(cut)))

    def root(i):
        while par[i] != i:
            i = par[i]
        return i
    box = [(c[:, 0].min(), c[:, 0].max(), c[:, 1].min(), c[:, 1].max()) for c in cut]
    for i in range(len(cut)):
        for j in range(i + 1, len(cut)):
            if (box[i][0] - link <= box[j][1] and box[j][0] - link <= box[i][1] and
                    box[i][2] - link <= box[j][3] and box[j][2] - link <= box[i][3]):
                par[max(root(i), root(j))] = min(root(i), root(j))
    groups = {}
    for i, c in enumerate(cut):
        groups.setdefault(root(i), []).append(c)
    return [(LOW_KIND, [Vector(tuple(q)) for q in np.vstack(cs)]) for cs in groups.values()]


def foot_rule(foot):
    """Текст rule поля footprint под правило 02.12: свес кровли ниже 1,8 м — стена; выступ — по частям walk = false."""
    foot["rule"] = foot["rule"].replace("всё, что стоит на земле ниже 1,8 м, —", "всё, что ниже 1,8 м, —") + (
        " С 02.12 (механика §12 «Проходы», геймдизайнер): свес кровли ниже 1,8 м — стена: часть «%s» (walk = false) — "
        "выпуклый многоугольник проекции той части кровли, что ниже 1,8 м, по стрехе; она в box_m и box_built_m. "
        "lot_over_m — выступ за участок по сторонам по частям с walk = false, без куч (как тест ядра «модель в "
        "участке»): %s (с 06.12, проход между стенами 1,8 м; было 0,7 и 2,2)." % (LOW_KIND, lot_rule_text()))


def solid_box(foot):
    """Обвод частей контура с walk = false без куч (оси Godot): {сторона: вынос от середины, м}."""
    import vbase
    pts = [q for p in foot["parts"] if not p["walk"] and not p["kind"].startswith(vbase.SITE_ONLY) for q in p["poly"]]
    return {"-x": -min(q[0] for q in pts), "+x": max(q[0] for q in pts), "-z": -min(q[1] for q in pts),
            "+z": max(q[1] for q in pts)}


def lot_over(foot, lot, box=None):
    """Выступ готовой постройки за участок по сторонам: по частям контура с walk = false, без куч (foot — поле
    footprint, lot — (по x, по z)). Возвращает ({сторона: выступ, м}, список «мимо» — где больше LOT_OVER)."""
    box = box or solid_box(foot)
    half = {"-x": lot[0] / 2, "+x": lot[0] / 2, "-z": lot[1] / 2, "+z": lot[1] / 2}
    over = {k: round(float(box[k]) - half[k], 3) for k in LOT_OVER}
    return over, ["выступ за участок %s %.3f м, предел %.2f" % (k, over[k], LOT_OVER[k]) for k in LOT_OVER
                  if over[k] > LOT_OVER[k] + 1e-6]


def lot_over_plants(foot, lot, fparts):
    """Подсадки предела выступа числами решения 06.12 (LOT_PIN), значение True — подсадка повела себя как надо:
    выступ стороны на первое число обязан дать «мимо», на второе — «в порядке» (откат и сдвиг предела ловятся);
    «стреха охотников» — доска на высоте прежней стрехи охотников (EAVE_Z) с выступом слева идёт путём частей
    контура (low_parts → vbase.footprint): на 0,65 — «мимо», на 0,55 — «в порядке»; «свес на 1,9 м» — такая же доска
    выше 1,8 м стеной не считается (выступ не вырос). fparts — части контура без куч. «Мимо» — по списку ошибок самой
    lot_over, а не своим сравнением с LOT_OVER: так подсадка ловит и сдвиг предела, и порчу сравнения."""
    import vbase
    half = {"-x": lot[0] / 2, "+x": lot[0] / 2, "-z": lot[1] / 2, "+z": lot[1] / 2}
    box = solid_box(foot)
    out = {}
    side = {"-x": "слева", "+x": "справа", "-z": "сзади", "+z": "спереди"}
    for k, pair in LOT_PIN.items():
        for v, must in zip(pair, (True, False)):
            moved = dict(box)
            moved[k] = half[k] + v
            hit = any(m.startswith("выступ за участок %s " % k) for m in lot_over(foot, lot, moved)[1])
            out["%s %s — %s" % (side[k], _num(v), "мимо" if must else "в порядке")] = hit == must
    base_x = lot_over(foot, lot)[0]["-x"]
    for name, z, v, must in (("стреха охотников", EAVE_Z, LOT_PIN["-x"][0], True),
                             ("стреха охотников", EAVE_Z, LOT_PIN["-x"][1], False),
                             ("свес на 1,9 м", 1.9, LOT_PIN["-x"][0], None)):
        x0, x1 = -(half["-x"] + v), -half["-x"] + 0.5
        slab = [(x, y, zz) for x in (x0, x1) for y in (-1.0, 1.0) for zz in (z - 0.05, z)]
        ov, bad = lot_over(vbase.footprint(list(fparts) + low_parts([slab])), lot)
        if must is None:
            out[name] = ov["-x"] <= base_x + 1e-6
        else:
            hit = any(m.startswith("выступ за участок -x ") for m in bad)
            out["%s %s — %s" % (name, _num(v), "мимо" if must else "в порядке")] = hit == must
    return out


# ---- куча стройки не входит ни в один кусок постройки (геймдизайнер 02.12: все куски готовой, без разбора стадий)
def pile_mesh(path, pos, yaw):
    """Сетка кучи из её GLB на месте из json (pos — оси Godot, yaw_deg): (вершины N×3 в осях Blender постройки,
    грани). Импортированное сразу удаляется из файла сцены."""
    import bpy
    from mathutils import Matrix
    before = {k: set(getattr(bpy.data, k)) for k in ("objects", "meshes", "materials", "images", "textures")}
    bpy.ops.import_scene.gltf(filepath=path)
    new = {k: [x for x in getattr(bpy.data, k) if x not in before[k]] for k in before}
    M = Matrix.Translation((pos[0], -pos[2], pos[1])) @ Matrix.Rotation(math.radians(yaw), 4, "Z")
    V, F = [], []
    for o in new["objects"]:
        if o.type == "MESH":
            W = M @ o.matrix_world
            off = len(V)
            V += [tuple(W @ v.co) for v in o.data.vertices]
            F += [tuple(i + off for i in p.vertices) for p in o.data.polygons]
    for k in ("objects", "meshes", "materials", "textures", "images"):
        for x in new[k]:
            getattr(bpy.data, k).remove(x)
    return np.array(V), F


def into_check(V, F, piles, move=None):
    """Куча стройки не входит ни в один кусок постройки: V, F — сетка всех кусков готовой постройки (оси Blender),
    piles — {имя: (вершины, грани)} куч на местах. Вершина кучи внутри куска глубже PEN (по ближайшей грани и её
    нормали) или вершина куска внутри кучи — «мимо». move — {имя: сдвиг (x, y, z)} для подсадок. Возвращает
    ({имя: вершин внутри}, «мимо»)."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    tb = BVHTree.FromPolygons([tuple(v) for v in V], [tuple(f) for f in F])
    Vb = np.array([tuple(v) for v in V])
    out, bad = {}, []
    for name, (PV, PF) in piles.items():
        PV = np.asarray(PV) + np.array(move.get(name, (0.0, 0.0, 0.0)) if move else (0.0, 0.0, 0.0))
        tp = BVHTree.FromPolygons([tuple(v) for v in PV], PF)
        n = 0
        for v in PV:
            loc, nrm, _, _ = tb.find_nearest(Vector(v), 0.3)
            n += loc is not None and (Vector(v) - loc).dot(nrm) < -PEN
        lo, hi = PV.min(axis=0) - 0.05, PV.max(axis=0) + 0.05
        for v in Vb[np.all((Vb > lo) & (Vb < hi), axis=1)]:
            loc, nrm, _, _ = tp.find_nearest(Vector(v), 0.3)
            n += loc is not None and (Vector(v) - loc).dot(nrm) < -PEN
        out[name] = int(n)
        if n:
            bad.append("куча %s входит в постройку: %d вершин" % (name, n))
    return out, bad


def into_plants(V, F, piles, extra=None):
    """Подсадки into_check, обязаны дать «мимо»: куча брёвен сдвинута серединой к ближайшей вершине постройки на
    высоте 0,2–0,6 м («куча на стене»); extra — {подсадка: (имя кучи, сдвиг)}, у амбара — «подкладка в лаге».
    Возвращает {подсадка:
    поймана}."""
    Vb = np.array([tuple(v) for v in V])
    name = "logs" if "logs" in piles else next(iter(piles))
    c = np.asarray(piles[name][0]).mean(axis=0)
    mid = Vb[(Vb[:, 2] > 0.2) & (Vb[:, 2] < 0.6)]          # на высоте брёвен кучи: стена, столб, а не лага у земли
    mid = mid if len(mid) else Vb
    near = mid[np.argmin(np.linalg.norm(mid[:, :2] - c[:2], axis=1))]
    plants = {"куча на стене": (name, (float(near[0] - c[0]), float(near[1] - c[1]), 0.0))}
    plants.update(extra or {})
    return {k: bool(into_check(V, F, {nm: piles[nm]}, {nm: mv})[1]) for k, (nm, mv) in plants.items()}


# ---------------------------------------------------------------- опора в участке (механика 14.9, 02.12)
GROUND_OVER_M = 0.25      # всё, что стоит на земле, — не дальше этого за участком сбоку и сзади (геймдизайнер 02.12)
GROUND_H = 0.1            # «на земле» — ниже 0,1 м над основанием
AXIS_TOL = 0.001          # ось стены и середина камня — внутри участка или на его границе: допуск 1 мм на счёт
GROUND_RULE = ("Опора в участке (механика 14.9, геймдизайнер 02.12): сбоку и сзади ось стены и середины "
               "камней (у сруба "
               "на стульях — стульев) — внутри участка или на его границе, допуск 1 мм; всё, что стоит на земле (ниже "
               "0,1 м: камни, нижний венец, столбы, ступени, колья, предметы двора), — не дальше GROUND_OVER_M за "
               "участком сбоку и сзади, спереди — до 2,1 м. Концы брёвен за наружной плоскостью стен висят и сюда не "
               "идут (их предел — выступ 0,6 м); кучи не в счёт; колышки разметки — в счёт: вбиты в землю, а за "
               "участком может быть вода. Больше 0 — за границей, м.")


def _over_sides(P, lot):
    """Выступ точек плана Blender (x, y) за участок по сторонам Godot: −x, +x, −z (зад: +y Blender), +z (перёд)."""
    hx, hz = lot[0] / 2, lot[1] / 2
    P = np.asarray(P, dtype=float).reshape(-1, 2)
    return {"-x": float((-P[:, 0]).max() - hx), "+x": float(P[:, 0].max() - hx),
            "-z": float(P[:, 1].max() - hz), "+z": float((-P[:, 1]).max() - hz)}


def ground_parts(pieces, boxes=()):
    """pieces — [(имя, вершины Blender (N, 3), бревно стены?)]: точки ниже GROUND_H. У бревна стены, что заходит в
    сруб (boxes — наружные плоскости [(x0, x1, y0, y1)]), точки за плоскостями — висящий конец, не опора.
    Возвращает (на земле, висящие концы) — списки (имя, точки плана (N, 2))."""
    on, hang = [], []
    for name, V, wall in pieces:
        V = np.asarray(V, dtype=float).reshape(-1, 3)
        V = V[V[:, 2] < GROUND_H]
        if wall and len(boxes) and len(V):
            inb = np.zeros(len(V), dtype=bool)
            for x0, x1, y0, y1 in boxes:
                inb |= ((V[:, 0] > x0 - 0.002) & (V[:, 0] < x1 + 0.002) &
                        (V[:, 1] > y0 - 0.002) & (V[:, 1] < y1 + 0.002))
            if inb.any() and (~inb).any():
                hang.append((name, V[~inb, :2]))
                V = V[inb]
        if len(V):
            on.append((name, V[:, :2]))
    return on, hang


def ground_check(lot, on, axes, stones, hang=()):
    """Опора в участке. on — точки на земле [(имя, (N, 2))], axes — оси стен [(имя, x0, x1, y0, y1)] в плане Blender,
    stones — середины камней и стульев [(имя, x, y)]. Возвращает (замер по сторонам, ошибки)."""
    lim = {"-x": GROUND_OVER_M, "+x": GROUND_OVER_M, "-z": GROUND_OVER_M, "+z": LOT_OVER["+z"]}
    groups = {"axis_over_m": [(n, [(x0, y0), (x1, y1)]) for n, x0, x1, y0, y1 in axes],
              "stone_over_m": [(n, [(x, y)]) for n, x, y in stones],
              "ground_over_m": list(on), "hanging_over_m": list(hang)}
    doc, bad = dict(limit_m=lim, rule=GROUND_RULE), []
    for key, items in groups.items():
        doc[key] = {}
        for side in ("-x", "+x", "-z", "+z"):
            w = max(((_over_sides(P, lot)[side], n) for n, P in items), default=None)
            if w is None:
                continue
            doc[key][side] = [round(w[0], 3), w[1]]
            if key in ("axis_over_m", "stone_over_m") and side != "+z" and w[0] > AXIS_TOL:
                bad.append("%s за участком (%s) на %.3f м: %s" % (
                    "ось стены" if key == "axis_over_m" else "середина опоры", side, w[0], w[1]))
            if key == "ground_over_m" and w[0] > lim[side] + 1e-6:
                bad.append("на земле за участком (%s) на %.3f м при пределе %.2f: %s" % (side, w[0], lim[side], w[1]))
    return doc, bad


def ground_plants(lot, on, axes, stones):
    """Подсадки опоры. Пары числами решения (механика 14.9, геймдизайнер 02.12; спереди — 06.12), записанными прямо,
    а не от констант (досмотр ведущего 06.12): на земле за участком сбоку и сзади 0,24 м — в порядке, 0,26 — мимо,
    спереди 2,05 — в порядке, 2,15 — мимо; ось стены и середина камня за границей сзади на 0,8 мм — в порядке, на
    1,2 мм — мимо. И порча: всё сдвинуто назад на 0,5 м. Возвращает {подсадка: повела себя как надо}."""
    hx, hz = lot[0] / 2, lot[1] / 2
    out = {}
    spot = {"-x": lambda o: (-hx - o, 0.0), "+x": lambda o: (hx + o, 0.0), "-z": lambda o: (0.0, hz + o),
            "+z": lambda o: (0.0, -hz - o)}
    for side, pair in (("-x", (0.24, 0.26)), ("+x", (0.24, 0.26)), ("-z", (0.24, 0.26)), ("+z", (2.05, 2.15))):
        for o, caught in zip(pair, (False, True)):
            _, b = ground_check(lot, list(on) + [("колышек-подсадка", np.array([spot[side](o)]))], axes, stones)
            hit = any(m.startswith("на земле") and "(%s)" % side in m for m in b)
            out["на земле %s за участком на %s м — %s" % (SIDE_NAME[side], _num(o), "мимо" if caught else "в порядке")] \
                = hit == caught
    for what, pair in (("ось стены", (0.0008, 0.0012)), ("середина опоры", (0.0008, 0.0012))):
        for o, caught in zip(pair, (False, True)):
            if what == "ось стены":
                _, b = ground_check(lot, on, list(axes) + [("ось-подсадка", -0.5, 0.5, hz + o, hz + o)], stones)
            else:
                _, b = ground_check(lot, on, axes, list(stones) + [("камень-подсадка", 0.0, hz + o)])
            hit = any(m.startswith(what) and "(-z)" in m for m in b)
            out["%s сзади за границей на %s мм — %s" % (what, _num(round(o * 1000, 3)), "мимо" if caught else
                                                         "в порядке")] = hit == caught
    rear = max(a[4] for a in axes) if axes else max(float(np.asarray(P)[:, 1].max()) for _, P in on)
    d = hz + 0.5 - rear
    _, b1 = ground_check(lot, [(n, np.asarray(P) + np.array([0.0, d])) for n, P in on],
                         [(n, x0, x1, y0 + d, y1 + d) for n, x0, x1, y0, y1 in axes],
                         [(n, x, y + d) for n, x, y in stones])
    out["всё сдвинуто назад на 0,5 м — мимо"] = any(m.startswith("ось стены" if axes else "на земле") and "(-z)" in m
                                                     for m in b1)
    return out


# ---- общие пороги стройки (механика §12, 14.9) и пары подсадок к ним: числами решения, записанными прямо, а не от
# констант (досмотр ведущего 06.12). Судит подсадку та же функция, что и постройку, — не своя копия порога.
SIDE_NAME = {"-x": "слева", "+x": "справа", "-z": "сзади", "+z": "спереди"}
PASS_MIN = 0.8            # м: проход с ношей — пара с бревном гуськом (механика §12 «Размеры по физике»)
PASS_PIN = (0.82, 0.78)   # в порядке, мимо
STRIP = {"-x": 1.5, "+x": 1.5, "-z": 1.5, "+z": 3.0}    # полоса куч за участком: сбоку и сзади, перед дверью (14.9)
STRIP_PIN = {"-x": (1.45, 1.55), "+x": (1.45, 1.55), "-z": (1.45, 1.55), "+z": (2.95, 3.05)}
PILE_GAP = 0.03           # м: куча и штабель не ближе к стройке (своё: запас на сжатие вершин и шов)
PILE_GAP_PIN = (0.035, 0.025)
STACK_MAX_H = 1.6         # м: штабель запаса — до плеча (механика §12, амбар)
STACK_PIN = (1.60, 1.61)


def pass_problems(width, what="проход"):
    """Проход с ношей не уже PASS_MIN. Пусто — в порядке."""
    return [] if width >= PASS_MIN - 1e-9 else ["%s %.2f м, нужно %s" % (what, width, _num(PASS_MIN))]


def gap_problems(gap, what="куча"):
    """Куча и штабель не ближе PILE_GAP к стройке. Пусто — в порядке."""
    return [] if gap >= PILE_GAP - 1e-9 else ["%s ближе %s см к стройке: %.3f м" % (what, _num(PILE_GAP * 100), gap)]


def stack_problems(h, what="штабель"):
    """Штабель запаса не выше плеча (STACK_MAX_H). Пусто — в порядке."""
    return [] if h <= STACK_MAX_H + 1e-9 else ["%s %.3f м — выше плеча, %s м" % (what, h, _num(STACK_MAX_H))]


def strip_over(parts, lot):
    """На сколько кучи стройки (части vbase.SITE_ONLY) выходят за свою полосу (механика 14.9); ≤ 0 — в полосе.
    parts — части vbase.footprint (план: x, z; +z — перёд), lot — (ширина, глубина) участка."""
    lim = {k: lot[0 if k in ("-x", "+x") else 1] / 2 + STRIP[k] for k in STRIP}
    pts = [q for p in parts if p["kind"].startswith(vbase.SITE_ONLY) for q in p["poly"]]
    if not pts:
        return -9.9
    ext = {"-x": -min(q[0] for q in pts), "+x": max(q[0] for q in pts),
           "-z": -min(q[1] for q in pts), "+z": max(q[1] for q in pts)}
    return max(ext[k] - lim[k] for k in lim)


def pin_plants(lot, stack=False):
    """Пары подсадок общих порогов стройки для участка lot (stack — и штабель запаса до плеча). Каждую судит та же
    функция, что и постройку. Возвращает {подсадка: повела себя как надо}."""
    def verdict(caught):
        return "мимо" if caught else "в порядке"
    out = {}
    for w, caught in zip(PASS_PIN, (False, True)):
        out["проход %s м — %s" % (_num(w), verdict(caught))] = bool(pass_problems(w)) == caught
    for gp, caught in zip(PILE_GAP_PIN, (False, True)):
        out["куча в %s см от стройки — %s" % (_num(round(gp * 100, 3)), verdict(caught))] = \
            bool(gap_problems(gp)) == caught
    if stack:
        for h, caught in zip(STACK_PIN, (False, True)):
            out["штабель %s м — %s" % (_num(h), verdict(caught))] = bool(stack_problems(h)) == caught
    hx, hz = lot[0] / 2, lot[1] / 2
    for side, pair in STRIP_PIN.items():
        for o, caught in zip(pair, (False, True)):
            e = (hx if side in ("-x", "+x") else hz) + o              # внешний край кучи-подсадки 1 × 1 м
            sg = -1.0 if side in ("-x", "-z") else 1.0
            if side in ("-x", "+x"):
                poly = [(sg * e, -0.5), (sg * (e - 1.0), -0.5), (sg * (e - 1.0), 0.5), (sg * e, 0.5)]
            else:
                poly = [(-0.5, sg * e), (0.5, sg * e), (0.5, sg * (e - 1.0)), (-0.5, sg * (e - 1.0))]
            over = strip_over([dict(kind=vbase.SITE_ONLY[0] + " — подсадка", poly=poly)], lot)
            out["куча %s за участком на %s м — %s" % (SIDE_NAME[side], _num(o), verdict(caught))] = \
                (over > 1e-6) == caught
    return out
