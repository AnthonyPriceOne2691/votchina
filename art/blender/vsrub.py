"""Сруб общего вида для облика построек (техарт, 30.11.2026) — изба из izba.py, обобщённая на прямоугольный план.

Правила те же, что у избы (визуальный стиль §12): венцы «в обло» с выпусками на углах, фронтоны из брёвен со
стёсом концов по скату, слеги, тёс по скатам (тёмный, доски с подъёмом через одну), охлупень по коньку; цвета —
палитра, торец бревна, сбег и лёгкая кривизна, как у избы. Конёк — вдоль X. Стены вдоль X (y = ±ay) — под стрехой,
стены вдоль Y (x = ±ax) — фронтонные, на полвенца ниже. W × D — внешний размер стен, м.
Проёмы — списком (стена, середина, ширина, первый венец, последний венец); стены: "x-", "x+" — фронтонные,
"y-", "y+" — под стрехой. Нижний венец (0) не режется: он порог. Дверь — три плахи в проёме (door=True).
Номера кусков стройки здесь не ведутся: стройку по кускам делают только для выбранного варианта (заявка).
Ещё: сруб на «стульях» (lift), повал верхних венцов (poval), навес на столбах — canopy(): односкатный или
двускатный, у служб рядом со срубом (разведка 7 — 01). Проверка числами — srub_check.py рядом.
"""
import math

from mathutils import Vector

import vgeo as g

PROFILE = ((0.0, 0.84), (0.07, 1.0))


def _kit(rng, mb, info, origin, segs=12):
    """Общие руки сруба и навеса: бревно и доска со сдвигом на origin (x, y; z — как дано), счёт в info:
    брёвна, доски, погонные метры брёвен, оценка объёма дерева (π·r²·L и 8·hx·hy·hz) для сверки с сеткой."""
    light, dark, end = g.hexs(g.PAL["wood_light"]), g.hexs(g.PAL["wood_dark"]), g.hexs(g.PAL["end_grain"])
    ox, oy = origin[0], origin[1]
    info.setdefault("vol_est", 0.0)

    def log(p0, p1, rr, tint, segs_=segs, mids=(), profile=PROFILE, sag=0.008):
        p0 = (p0[0] + ox, p0[1] + oy, p0[2])
        p1 = (p1[0] + ox, p1[1] + oy, p1[2])
        g.add_log(mb, p0, p1, rr, rng, segs=segs_, profile=profile, mids=mids, wobble=0.012, lump=0.025,
                  taper=0.05, sag=sag, col_side=g.mixs(light, dark, tint), col_end=end,
                  col_heart=g.mixs(dark, end, 0.45), col_ring=g.mixs(dark, end, 0.35), cap_rings=0, dome=0.012)
        L = (Vector(p1) - Vector(p0)).length
        info["logs"] += 1
        info["log_m"] += L
        info["vol_est"] += math.pi * rr * rr * L

    def board(center, ex, ey, ez, hx, hy, hz, c, col, side_col, nw=1):
        c0 = Vector(center) + Vector((ox, oy, 0.0))
        g.add_board(mb, c0, ex, ey, ez, hx, hy, hz, c, col, side_col, nw=nw)
        info["boards"] += 1
        info["vol_est"] += 8 * hx * hy * hz

    return log, board, light, dark, end


def _tes(rng, board, info, x_lo, x_hi, top, side, p, Ls, nb, roof_a, roof_b, dark):
    """Тёс одного ската: доски вдоль ската от линии top = (y, z) вниз в сторону side (±1 по Y), через одну
    с подъёмом, нижний край неровный; доски ложатся на плоскость, проходящую через top."""
    cp, sp = math.cos(p), math.sin(p)
    Lx = x_hi - x_lo
    bw = Lx / nb
    dvec = Vector((0, side * cp, -sp))
    ex = Vector((side * 1.0, 0, 0))
    nrm = ex.cross(dvec)
    for i in range(nb):
        lift = 0.0 if i % 2 == 0 else 0.028 + rng.uniform(-0.006, 0.006)
        ls = Ls * (1 - rng.uniform(0.0, 0.045))
        s0, s1, hz = -0.05, ls, 0.032
        ctr = (Vector((x_lo + bw * (i + 0.5), top[0], top[1])) + dvec * ((s0 + s1) / 2) + nrm * (hz + lift))
        col = g.mixs(roof_a, roof_b, rng.uniform(0.0, 1.0))
        board(ctr, ex, dvec, nrm, bw / 2 * 1.04, (s1 - s0) / 2, hz, 0.016, col, g.mixs(col, dark, 0.5), nw=3)


def srub(rng, mb, W, D, height=2.4, courses=8, pitch=40.0, eave=0.5, gable_over=0.5, protrude=0.30,
         overlap=1.16, openings=(), nboards=None, segs=12, origin=(0.0, 0.0, 0.0), roof=True, slegi=2,
         lift=0.0, poval=None, stulya_r=0.16, stulya_span=3.0):
    """Сруб с кровлей в mb. Возвращает сведения: брёвна, доски, высоты, габарит кровли.
    lift > 0 — сруб на «стульях»: поднят на lift м, под углами и под стенами через ≤ stulya_span м — толстые
    вкопанные чурбаки (стулья), как у амбаров. poval=(k, шаг) — повал: венцы стен под стрехой с k-го
    выдвинуты наружу на шаг за венец, кровля ложится на верхний; проёмы этих стен — ниже k."""
    info = dict(logs=0, boards=0, log_m=0.0)
    log, board, light, dark, end = _kit(rng, mb, info, origin, segs)
    roof_a, roof_b = g.mixs(dark, light, 0.08), g.mixs(dark, light, 0.28)   # тёс тёмный, как у избы
    ox, oy, oz = origin
    n = courses
    s = height / n
    r = 0.5 * s * overlap
    ax, ay = W / 2 - r, D / 2 - r
    pk, pstep = poval if poval else (n, 0.0)
    ayk = lambda k: ay + pstep * max(0, k - pk + 1)      # повал: венец k стены под стрехой
    for (w, c, wd, k0, k1) in openings:
        assert not (w and w.startswith("y") and k1 >= pk), "проём стены под стрехой заходит в повал"
    z0 = oz + lift + r - 0.02
    p = math.radians(pitch)
    tp, cp, sp = math.tan(p), math.cos(p), math.sin(p)
    y_out = ayk(n - 1) + r + eave
    z_top = z0 + (n - 1) * s + r
    z_eave = z_top + 0.03 - (r + eave) * tp
    z_ridge_u = z_eave + y_out * tp
    Lx = 2 * (ax + r + gable_over)
    info.update(r=round(r, 4), wall_top_m=round(z_top - oz, 3),
                ridge_m=round(z_ridge_u + 0.29 - oz, 3) if roof else None)

    def cut(x0, x1, gaps):
        segs_, cur = [], x0
        for lo, hi in sorted(gaps):
            if lo > cur:
                segs_.append((cur, lo))
            cur = max(cur, hi)
        if x1 > cur:
            segs_.append((cur, x1))
        return [sg for sg in segs_ if sg[1] - sg[0] > 0.30]

    def seg(axis, c1, z, lo, hi, rr, segs_, tint, cross, **kw):
        """Бревно вдоль оси axis на линии c1, от lo до hi; кольца вершин у пересечений с поперечными стенами."""
        ms = [m for m in (cross, -cross) if lo + 0.15 < m < hi - 0.15]
        P = (lambda t: (t, c1, z)) if axis == "x" else (lambda t: (c1, t, z))
        if rng.random() < 0.5:
            log(P(hi), P(lo), rr, tint, segs_, mids=[hi - m for m in ms] + [(hi - lo) / 2], **kw)
        else:
            log(P(lo), P(hi), rr, tint, segs_, mids=[m - lo for m in ms] + [(hi - lo) / 2], **kw)

    def gaps_for(wall, course, half_ext=0.05):
        out = []
        for (w, c, wd, k0, k1) in openings:
            if w == wall and k0 <= course <= k1:
                out.append((c - (wd + half_ext * 2) / 2, c + (wd + half_ext * 2) / 2))
        return out

    # ---- стены под стрехой (вдоль X)
    for k in range(n):
        for wall, sy in (("y-", -1), ("y+", +1)):
            e0 = ax + r + protrude + rng.uniform(-0.06, 0.10)
            e1 = ax + r + protrude + rng.uniform(-0.06, 0.10)
            rr = r * rng.uniform(0.96, 1.04)
            tint = rng.uniform(0.0, 0.38)
            for lo, hi in cut(-e0, e1, gaps_for(wall, k) if k > 0 else []):
                seg("x", sy * ayk(k), z0 + k * s, lo, hi, rr, segs, tint, ax)
    # ---- фронтонные стены (вдоль Y) и фронтоны: выше стрехи брёвна короче, концы стёсаны по скату
    ymax = (lambda zc: y_out - (zc + 0.86 * r - z_eave) / tp + 0.04) if roof else (lambda zc: 1e9)
    ylim = lambda z: y_out - (z - z_eave) / tp + 0.04
    for wall, sx in (("x-", -1), ("x+", +1)):
        j = 0
        while True:
            zc = z0 + (j - 0.5) * s
            if not roof and j >= n:
                break
            ayg = max(ayk(max(j - 1, 0)), ayk(min(j, n - 1)))   # доходит до обоих соседних венцов (повал)
            half = min(ayg + r + protrude, ymax(zc))
            if half < 0.40:
                break
            full = half >= ayg + r + protrude - 0.01
            if not full:
                half = min(ayg + r + protrude, ymax(zc - 1.8 * r))
            e0 = half + (rng.uniform(-0.06, 0.10) if full else 0.0)
            e1 = half + (rng.uniform(-0.06, 0.10) if full else 0.0)
            rr = r * rng.uniform(0.96, 1.04)
            tint = rng.uniform(0.0, 0.38)
            n0 = len(mb.V)
            if j == 0 and lift <= 0.0:       # нижний венец наполовину в земле: дешёвый
                seg("y", sx * ax, zc, -e0, e1, rr, 8, tint, ayg, profile=((0.0, 0.90), (0.05, 1.0)), sag=0.0)
            else:
                for lo, hi in cut(-e0, e1, gaps_for(wall, j)):
                    seg("y", sx * ax, zc, lo, hi, rr, max(8, segs - 2) if j > n else segs, tint, ayg)
            if roof and not full:            # стёс по скату
                for v in mb.V[n0:]:
                    lim = ylim(v.z)
                    if abs(v.y - oy) > lim:
                        v.y = oy + math.copysign(max(lim, 0.0), v.y - oy)
            j += 1
    # ---- двери: три плахи в проёме
    for (w, c, wd, k0, k1) in openings:
        if w is None or not w.startswith(("x", "y")):
            continue
        # низ проёма — верх венца под ним, верх — верх последнего вырезанного венца (как дверь избы)
        if w.startswith("x"):                # венец j фронтонной стены — на высоте z0 + (j − 0,5)·s
            z_lo, z_hi = z0 + (k0 - 1.5) * s + r - 0.01, z0 + (k1 - 0.5) * s + r - 0.02
        else:                                # венец k стены под стрехой — на высоте z0 + k·s
            z_lo, z_hi = z0 + (k0 - 1) * s + r - 0.01, z0 + k1 * s + r - 0.02
        sgn = -1 if w.endswith("-") else 1
        for i in range(3):
            pw = wd / 3
            col = g.mixs(dark, light, rng.uniform(0.22, 0.42))
            if w.startswith("x"):            # наружу — ±x; ex × ey = ez
                ctr = (sgn * (ax + 0.02), c + wd / 2 - pw * (i + 0.5), (z_hi + z_lo) / 2)
                board(ctr, (0, sgn, 0), (0, 0, 1), (sgn, 0, 0), pw / 2 * 1.02, (z_hi - z_lo) / 2, 0.045, 0.012,
                      col, g.mixs(col, dark, 0.4))
            else:                            # наружу — ±y
                ctr = (c + wd / 2 - pw * (i + 0.5), sgn * (ay + 0.02), (z_hi + z_lo) / 2)
                board(ctr, (-sgn, 0, 0), (0, 0, 1), (0, sgn, 0), pw / 2 * 1.02, (z_hi - z_lo) / 2, 0.045, 0.012,
                      col, g.mixs(col, dark, 0.4))
    def stulya():
        """Стулья поднятого сруба: под фронтонными стенами — под нижним венцом (он на полвенца ниже), под стенами
        под стрехой — между углами; шаг не больше stulya_span м. Вкопаны на 0,35 м."""
        if lift <= 0.0:
            return
        pts = []
        ny = max(1, math.ceil(2 * ay / stulya_span))
        for sx in (-1, 1):
            for i in range(ny + 1):
                pts.append((sx * ax, -ay + 2 * ay * i / ny, z0 - 0.5 * s - r))
        nx = max(1, math.ceil(2 * ax / stulya_span))
        for sy in (-1, 1):
            for i in range(1, nx):
                pts.append((-ax + 2 * ax * i / nx, sy * ay, z0 - r))
        for (x, y, zt) in pts:
            log((x, y, oz - 0.35), (x, y, zt + 0.04), stulya_r * rng.uniform(0.92, 1.08), rng.uniform(0.2, 0.5),
                10, sag=0.0)
        info["stulya"] = len(pts)

    if not roof:
        stulya()
        info["log_m"] = round(info["log_m"], 2)
        return info
    # ---- кровля: тёс вдоль ската, через одну доску с подъёмом, нижний край неровный
    Ls = y_out / cp
    nb = nboards or max(4, round(Lx / 0.875))
    for side in (+1, -1):
        _tes(rng, board, info, -Lx / 2, Lx / 2, (0.0, z_ridge_u), side, p, Ls, nb, roof_a, roof_b, dark)
    # ---- слеги под тёсом и охлупень по коньку
    for side in (+1, -1):
        dvec = Vector((0, side * cp, -sp))
        nrm = Vector((side * 1.0, 0, 0)).cross(dvec)
        for k in range(slegi):
            c = Vector((0, 0, z_ridge_u)) + dvec * (Ls * (k + 1) / (slegi + 1)) - nrm * (0.10 + 0.005)
            log((-(Lx / 2 - 0.06), c.y, c.z), (Lx / 2 - 0.06, c.y, c.z), 0.10, 0.3, 8, mids=[Lx / 2 - 0.06], sag=0.02)
    ridge_z = z_ridge_u + 0.09
    log((-Lx / 2 - 0.30, 0, ridge_z), (Lx / 2 + 0.30, 0, ridge_z), 0.20, 0.15, max(8, segs - 2),
        mids=[Lx * k / 6 for k in range(1, 6)], sag=0.05)
    stulya()
    info["log_m"] = round(info["log_m"], 2)
    info["roof_m"] = [round(Lx + 0.6, 2), round(2 * y_out, 2)]
    return info


def canopy(rng, mb, W, D, h_eave=2.1, pitch=22.0, kind="shed", overhang=0.45, post_r=0.10, beam_r=0.10,
           span=3.0, origin=(0.0, 0.0, 0.0), nboards=None, segs=10):
    """Навес на столбах — у служб рядом со срубом (разведка 7 — 01: «сруб, навес и свой предмет у входа»).
    Столбы вкопаны на 0,5 м, по ним прогоны вдоль X, по прогонам — тёс вдоль ската, как у сруба.
    kind="shed" — односкатный: низ спереди (−Y), верх сзади; "gable" — двускатный, конёк вдоль X на коньковом
    прогоне, его держат столбы по торцам, сверху охлупень. W × D — снаружи по столбам (оси столбов на 0,15 м
    внутрь), h_eave — низ тёса над передним прогоном, м. Возвращает сведения, в том числе просвет под прогоном."""
    info = dict(logs=0, boards=0, log_m=0.0, posts=0)
    log, board, light, dark, end = _kit(rng, mb, info, origin, segs)
    roof_a, roof_b = g.mixs(dark, light, 0.08), g.mixs(dark, light, 0.28)
    oz = origin[2]
    p = math.radians(pitch)
    tp, cp = math.tan(p), math.cos(p)
    yf, yb = -D / 2 + 0.15, D / 2 - 0.15
    nxp = max(1, math.ceil((W - 0.3) / span))
    xs = [-W / 2 + 0.15 + (W - 0.3) * i / nxp for i in range(nxp + 1)]
    if kind == "shed":
        roof_z = lambda y: oz + h_eave + (y - yf) * tp          # низ тёса над линией y
        rows = [(yf, xs), (yb, xs)]
    else:
        roof_z = lambda y: oz + h_eave + (yb - abs(y)) * tp
        rows = [(yf, xs), (0.0, [xs[0], xs[-1]]), (yb, xs)]
    for (y, xr) in rows:                                          # столбы и прогоны
        zb = roof_z(y) - beam_r
        for x in xr:
            log((x, y, oz - 0.5), (x, y, zb), post_r * rng.uniform(0.92, 1.08), rng.uniform(0.15, 0.45), segs,
                sag=0.0)
            info["posts"] += 1
        log((-W / 2 - 0.10, y, zb), (W / 2 + 0.10, y, zb), beam_r, rng.uniform(0.1, 0.35), segs,
            mids=[W / 2 + 0.10 - x for x in xr[1:-1]] + [W / 2 + 0.10], sag=0.01)
    x_lo, x_hi = -W / 2 - 0.25, W / 2 + 0.25
    nb = nboards or max(2, round((x_hi - x_lo) / 0.875))
    if kind == "shed":
        ytop = yb + overhang
        Ls = (ytop - (yf - overhang)) / cp
        _tes(rng, board, info, x_lo, x_hi, (ytop, roof_z(ytop)), -1, p, Ls, nb, roof_a, roof_b, dark)
        top = roof_z(ytop) + 0.10
    else:
        Ls = (yb + overhang) / cp
        for side in (+1, -1):
            _tes(rng, board, info, x_lo, x_hi, (0.0, roof_z(0.0)), side, p, Ls, nb, roof_a, roof_b, dark)
        log((x_lo - 0.2, 0.0, roof_z(0.0) + 0.07), (x_hi + 0.2, 0.0, roof_z(0.0) + 0.07), 0.15, 0.15, segs,
            mids=[(x_hi - x_lo + 0.4) * k / 4 for k in range(1, 4)], sag=0.03)
        top = roof_z(0.0) + 0.22
    info["log_m"] = round(info["log_m"], 2)
    info.update(clear_front_m=round(roof_z(yf) - 2 * beam_r - oz, 3), top_m=round(top - oz, 3),
                roof_m=[round(x_hi - x_lo, 2), round(Ls * cp * (1 if kind == "shed" else 2), 2)])
    return info
