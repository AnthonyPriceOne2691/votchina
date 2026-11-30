"""Кучи материала на площадке стройки и бревно-ноша (техарт, 30.11.2026).

Сверка этапа 1 с «ВиМ» (пункты 18–19, с геймдизайнером 29.11): на площадке две кучи — брёвна и тёс; видно столько
нош, сколько лежит (привезено минус начато); нош больше, чем мест, — куча полная. Куча — одна сетка, у каждой
вершины номер места во втором UV, как у кусков избы: тот же шейдер открывает места 0 … k−1, новая ноша опускается
на кучу с высоты drop_m, начатая пропадает сверху. Колышков у куч нет (метка в UV2.y — только у избы).
- Брёвна: 8 мест, одна ноша — 2 бревна сруба; штабель в 4 ряда по 4 бревна на поперечных прокладках, снизу
  три подкладки (появляются с первой ношей).
- Тёс: 6 мест, одна ноша — слой из 3 досок на прокладках.
Бревно сруба — в настоящую длину 6 м и толщиной 20–25 см (механика 13.6: несут двое в ногу); такое же бревно —
ноша (log_carry). Коротких брёвен «для носки» нет.
Оси Blender: z вверх; куча лежит вдоль Y, поперёк — X, низ на z = 0, середина в 0. Бревно-ноша — вдоль Y, ось в 0.
Затенение каждого места — по куче, какой она была, когда это место было верхним: верх кучи всегда верный,
щели нижних рядов в игре прикроют тени солнца.
"""
import math

import vgeo as g

LOG_L = 6.0                         # длина бревна сруба, м
LOG_R = (0.10, 0.125)               # радиус: толщина 20–25 см
PROFILE = ((0.0, 0.84), (0.07, 1.0))   # скруглённый торец, как у брёвен избы
PLANK_L, PLANK_W, PLANK_T = 4.0, 0.28, 0.05   # тёс: длина ската кровли, ширина и толщина
LOGS_PER_ROW, PLANKS_PER_LAYER = 4, 3
LOGS_WIDTH = LOGS_PER_ROW * 2 * 0.1125 + (LOGS_PER_ROW - 1) * 0.006   # ширина штабеля по середине толщин, м
PLANKS_WIDTH = PLANKS_PER_LAYER * (PLANK_W + 0.02)                      # ширина стопки тёса, м


def _wood():
    return g.hexs(g.PAL["wood_light"]), g.hexs(g.PAL["wood_dark"]), g.hexs(g.PAL["end_grain"])


def _log(mb, p0, p1, r, rng, tint, segs=10):
    light, dark, end = _wood()
    g.add_log(mb, p0, p1, r, rng, segs=segs, profile=PROFILE, mids=(), taper=0.05, wobble=0.012, sag=0.0,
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


def log_carry(rng, seed, length=LOG_L, r=0.115):
    """Бревно сруба как ноша: 6 м, толщина 23 см, вдоль Y, ось в начале координат (руки и плечи — у аниматора)."""
    mb = g.MB(salt=seed * 151)
    mb.cur = 0
    _log(mb, (0.0, -length / 2, 0.0), (0.0, length / 2, 0.0), r, rng, 0.2)
    return mb, dict(length_m=length, diameter_m=round(2 * r, 3))
