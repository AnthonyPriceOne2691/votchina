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
- Тёс: место — PLANK_SLOT досок, слой — PLANK_LAYER досок на трёх брусках-прокладках, снизу три подкладки.
- pile_check — физика кучи по самим сеткам: всё лежит (на подкладках, на двух брёвнах ниже, на брусках), ничто не
  входит в другое, подкладки на земле; опора каждого куска — из мест не позже его (значит, при любом k).
Старые pile_logs и pile_planks — для запаса амбара (barn.py) и потока случайностей бревна-ноши (piles.py).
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

import vgeo as g

LOG_L = 6.0                         # длина бревна сруба, м
LOG_R = (0.10, 0.125)               # радиус: толщина 20–25 см
PROFILE = ((0.0, 0.84), (0.07, 1.0))   # скруглённый торец, как у брёвен избы
PLANK_L, PLANK_W, PLANK_T = 4.0, 0.28, 0.05   # тёс: длина ската кровли, ширина и толщина
LOGS_PER_ROW, PLANKS_PER_LAYER = 4, 3
LOGS_WIDTH = LOGS_PER_ROW * 2 * 0.1125 + (LOGS_PER_ROW - 1) * 0.006   # ширина штабеля по середине толщин, м
PLANKS_WIDTH = PLANKS_PER_LAYER * (PLANK_W + 0.02)                      # ширина стопки тёса, м

# ---- кучи стройки: одно место — одна ноша (геймдизайнер 30.11, «куча стройки честная»)
LOG_SLOT = 1          # брёвен на место: бревно 6 м несут двое, по бревну за ходку (механика 13.6)
PLANK_SLOT = 3        # досок тёса на место — ждём слова геймдизайнера (ношу тёса несёт один); смена — эта строка
PLANK_LAYER = 3       # досок в слое кучи тёса — ширина кучи
SITE_LOG_R = (0.10, 0.115)   # толщина брёвен кучи 20–23 см, как у сруба
SITE_GAP = 0.006      # зазор опоры при сборке: бревно над подкладкой и в ложбине, доска над бруском (шум сетки ±3 мм)
TOUCH, PEN = 0.015, 0.005    # pile_check: «лежит» — зазор до опоры не больше TOUCH; «входит» — глубже PEN
SITE_IDS = ("house", "barn", "woodcutters", "carpentry", "gumno", "mill", "bakery", "fishery", "hunters", "foragers",
            "garden", "healer")   # постройки с моделью стройки: изба, амбар, первая волна (bld_game.IDS)
BALANCE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "balance", "buildings.json")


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
    if kind == "logs":
        return "%d %s по 6 м" % (LOG_SLOT, _plural(LOG_SLOT, "бревно", "бревна", "брёвен"))
    word = _plural(PLANK_SLOT, "доска", "доски", "досок")
    if PLANK_SLOT == PLANK_LAYER:
        return "слой из %d %s тёса по %g м" % (PLANK_SLOT, _plural(PLANK_SLOT, "доски", "досок", "досок"), PLANK_L)
    return "%d %s тёса по %g м" % (PLANK_SLOT, word, PLANK_L)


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
              radius=LOG_R):
    """Штабель брёвен по местам: список сеток MB (место s — сетка s, номер куска s). Брёвна в ряду лежат бок о бок
    по своим толщинам; ряд — по самому толстому бревну в нём. nest=True — «в замок», для запаса (амбар): ряды через
    один на бревно короче, бревно верхнего ряда ложится в ложбину между двумя нижними, без прокладок — штабель ниже
    и плотнее; skid_over — на сколько подкладки длиннее ширины штабеля с каждой стороны."""
    if nest:
        return _pile_logs_nested(rng, seed, slots, per_slot, per_row, length, skid_over, radius)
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


def _pile_logs_nested(rng, seed, slots, per_slot, per_row, length, skid_over, radius):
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
                _log(mb, (-width / 2 - skid_over, y + rng.uniform(-0.1, 0.1), skid_r),
                     (width / 2 + skid_over, y + rng.uniform(-0.1, 0.1), skid_r), skid_r, rng,
                     rng.uniform(0.35, 0.55), segs=8)
        for i in range(s * per_slot, (s + 1) * per_slot):
            x, rw = pos[i]
            r = radii[i]
            zc = z0 + r_ref + rw * math.sqrt(3.0) * r_ref - (r_ref - r)      # в ложбине: низ тоньше — ниже
            L = length + rng.uniform(-0.1, 0.1)
            dy = rng.uniform(-0.12, 0.12)
            p0, p1 = (x, dy - L / 2, zc), (x, dy + L / 2, zc)
            if rng.random() < 0.5:
                p0, p1 = p1, p0
            _log(mb, p0, p1, r, rng, rng.uniform(0.05, 0.35))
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


def site_logs(rng, seed, slots, per_slot=LOG_SLOT, length=LOG_L, radius=SITE_LOG_R, skid_over=0.02):
    """Куча брёвен стройки на slots мест (место s — сетка s, номер куска s): пирамида «в замок» на трёх подкладках
    поперёк (подкладки — с первой ношей). Толстые брёвна — вниз. Брёвна прямые (без изгиба оси): лежат на подкладках
    и в ложбинах по расчёту, шум толщины сетки — в зазоре SITE_GAP. Возвращает (сетки, числа, куски для pile_check)."""
    n = slots * per_slot
    radii = sorted((rng.uniform(*radius) for _ in range(n)), reverse=True)
    pos, side = pyramid_pos(radii)
    skid_r = 0.07
    z0 = 2 * skid_r                                   # верх подкладок
    width = max(abs(x) + r for x, _, r in pos[0]) * 2
    ys = (-2.3, 0.0, 2.3)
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


def site_planks(rng, seed, slots, per_slot=PLANK_SLOT, per_layer=PLANK_LAYER, length=PLANK_L, skid_over=0.02):
    """Куча тёса стройки на slots мест: место — per_slot досок, слой — per_layer досок; снизу три подкладки (с первой
    ношей), слой выше — на трёх брусках-прокладках (с первой доской слоя, на полном слое ниже)."""
    light, dark, _ = _wood()
    roof_a, roof_b = g.mixs(dark, light, 0.08), g.mixs(dark, light, 0.28)    # как тёс кровли избы
    pitch = PLANK_W + 0.03
    width = per_layer * pitch
    skid_r, bat = 0.06, 0.02
    ys = (-1.6, 0.0, 1.6)
    n = slots * per_slot
    mbs = []
    for s in range(slots):
        mb = g.MB(salt=seed * 131 + s)
        mb.cur = s
        mbs.append(mb)
    parts = []
    for y in ys:
        v0 = len(mbs[0].V)
        _log(mbs[0], (-width / 2 - skid_over, y + rng.uniform(-0.08, 0.08), skid_r),
             (width / 2 + skid_over, y + rng.uniform(-0.08, 0.08), skid_r), skid_r, rng, rng.uniform(0.35, 0.55), segs=8,
             wobble=0.0)
        parts.append(dict(kind="skid", slot=0, v0=v0, v1=len(mbs[0].V)))
    zb = 2 * skid_r + SITE_GAP                        # низ слоя
    for i in range(n):
        layer, col = divmod(i, per_layer)
        s = i // per_slot
        mb = mbs[s]
        if col == 0 and layer > 0:                    # бруски-прокладки на слой ниже — с первой доской слоя
            zt = zb + PLANK_T + SITE_GAP              # низ брусков: верх слоя ниже и зазор
            for y in ys:
                v0 = len(mb.V)
                _board(mb, 0.0, y + rng.uniform(-0.1, 0.1), zt + bat, width / 2 + 0.04, bat, bat,
                       g.mixs(roof_a, dark, 0.2))
                parts.append(dict(kind="bat", slot=s, v0=v0, v1=len(mb.V)))
            zb = zt + 2 * bat + SITE_GAP
        x = (col - (per_layer - 1) / 2) * pitch + rng.uniform(-0.005, 0.005)
        hw = PLANK_W / 2 + rng.uniform(-0.015, 0.005)
        L = length + rng.uniform(-0.05, 0.05)
        v0 = len(mb.V)
        _board(mb, x, rng.uniform(-0.05, 0.05), zb + PLANK_T / 2, hw, L / 2, PLANK_T / 2,
               g.mixs(roof_a, roof_b, rng.uniform(0.0, 1.0)))
        parts.append(dict(kind="board", slot=s, v0=v0, v1=len(mb.V)))
    return mbs, dict(slots=slots, per_slot=per_slot, per_layer=per_layer, boards=n,
                     layers=(n + per_layer - 1) // per_layer, width_m=round(width, 3), length_m=length,
                     height_m=round(zb + PLANK_T, 3)), parts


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
    if kind in ("log", "skid"):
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


def pile_check(mbs, parts, move=None):
    """Физика кучи по сеткам: каждый кусок (бревно, доска, брусок) лежит на опоре — на подкладках или на двух брёвнах
    ниже по обе стороны оси, доска и брусок — на опорах по обе стороны своей середины; опоры — из мест не позже его,
    значит, при любом числе открытых мест k. Подкладки — на земле. Ничто не входит в другое глубже PEN.
    move — {номер куска: сдвиг (x, y, z)} для подсадок. Возвращает числа и список «мимо»."""
    M = []
    for i, p in enumerate(parts):
        P = np.array([tuple(v) for v in mbs[p["slot"]].V[p["v0"]:p["v1"]]])
        if move and i in move:
            P = P + np.array(move[i])
        m = _model(p["kind"], P)
        m.update(slot=p["slot"], n=i)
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
        a = np.array((A["a"][0], A["a"][1], 0.0))
        a /= max(np.linalg.norm(a), 1e-9)
        nrm = np.array((-a[1], a[0], 0.0))
        along, across, spans, sup = [], [], False, []
        for B in M:
            if B is A or B["slot"] > A["slot"] or B["zc"] > A["zc"] - 0.01:
                continue
            d = _gap(A, B)
            if d > TOUCH or d < -PEN:
                continue
            if B["kind"] not in (("skid", "log") if A["kind"] == "log" else ("skid", "bat", "board")):
                continue
            sup.append((B["n"], round(d, 4)))
            b = np.array((B["a"][0], B["a"][1], 0.0))
            b /= max(np.linalg.norm(b), 1e-9)
            if abs(float(a @ b)) > 0.7:               # вдоль: опора по длине — отрезок перекрытия, поперёк — смещение
                tb = float((B["c"] - A["c"]) @ a)
                along += [max(tb - B["h"], -A["h"]), min(tb + B["h"], A["h"])]
                across.append(float((B["c"] - A["c"]) @ nrm))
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


def pile_plants(mbs, parts):
    """Подсадки pile_check, обязаны дать «мимо»: верхний кусок поднят на 5 см; нижний (на подкладках) поднят на 5 см;
    верхний опущен на 3 см — входит в опору. Возвращает {подсадка: поймана}."""
    top = max(range(len(parts)), key=lambda i: (parts[i]["slot"], i))
    low = next(i for i, p in enumerate(parts) if p["kind"] != "skid")
    out = {}
    for name, mv in (("верхний на 5 см выше", {top: (0.0, 0.0, 0.05)}),
                     ("нижний на 5 см выше", {low: (0.0, 0.0, 0.05)}),
                     ("верхний на 3 см ниже", {top: (0.0, 0.0, -0.03)})):
        out[name] = bool(pile_check(mbs, parts, mv)[1])
    return out


def log_carry(rng, seed, length=LOG_L, r=0.115):
    """Бревно сруба как ноша: 6 м, толщина 23 см, вдоль Y, ось в начале координат (руки и плечи — у аниматора)."""
    mb = g.MB(salt=seed * 151)
    mb.cur = 0
    _log(mb, (0.0, -length / 2, 0.0), (0.0, length / 2, 0.0), r, rng, 0.2)
    return mb, dict(length_m=length, diameter_m=round(2 * r, 3))
