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
    брёвна, доски, погонные метры брёвен, оценка объёма дерева для сверки с сеткой: бревно — многогранник
    segs граней, сечение (segs/2)·r²·sin(2π/segs) (у жерди в 4–6 граней круг π·r² завышал на 17–36 %), доска —
    8·hx·hy·hz."""
    light, dark, end = g.hexs(g.PAL["wood_light"]), g.hexs(g.PAL["wood_dark"]), g.hexs(g.PAL["end_grain"])
    ox, oy = origin[0], origin[1]
    info.setdefault("vol_est", 0.0)

    def start():
        """Стройка по кускам: если у сетки есть список mb.rec, каждое бревно и доска — свой кусок (mb.cur)."""
        rec = getattr(mb, "rec", None)
        if rec is not None:
            mb.cur = len(rec)
        return len(mb.V)

    def note(kind, n0, **kw):
        rec = getattr(mb, "rec", None)
        if rec is not None:
            rec.append(dict(role=info.get("_role", "?"), kind=kind, v0=n0, v1=len(mb.V), **kw))

    def log(p0, p1, rr, tint, segs_=segs, mids=(), profile=PROFILE, sag=0.008):
        p0 = (p0[0] + ox, p0[1] + oy, p0[2])
        p1 = (p1[0] + ox, p1[1] + oy, p1[2])
        n0 = start()
        g.add_log(mb, p0, p1, rr, rng, segs=segs_, profile=profile, mids=mids, wobble=0.012, lump=0.025,
                  taper=0.05, sag=sag, col_side=g.mixs(light, dark, tint), col_end=end,
                  col_heart=g.mixs(dark, end, 0.45), col_ring=g.mixs(dark, end, 0.35), cap_rings=0, dome=0.012)
        L = (Vector(p1) - Vector(p0)).length
        info["logs"] += 1
        info["log_m"] += L
        info["vol_est"] += 0.5 * segs_ * math.sin(2 * math.pi / segs_) * rr * rr * L
        note("log", n0, L=L, r=rr)

    def board(center, ex, ey, ez, hx, hy, hz, c, col, side_col, nw=1):
        c0 = Vector(center) + Vector((ox, oy, 0.0))
        n0 = start()
        g.add_board(mb, c0, ex, ey, ez, hx, hy, hz, c, col, side_col, nw=nw)
        info["boards"] += 1
        info["vol_est"] += 8 * hx * hy * hz
        note("board", n0, area=4 * hx * hy, t=2 * hz)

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


def _dran(rng, board, x_lo, x_hi, top, side, p, Ls, roof_a, roof_b, dark, row=0.28, piece=(0.16, 0.34)):
    """Дрань одного ската: ряды тонких колотых пластин внахлёст сверху вниз (ряд по row м); пластина — вдоль ската
    (волокно листа фактуры идёт вниз по скату, как у колотой драни), в ряду куски по piece м. Тон спокойный: у ряда
    свой, у куска — малый разброс и изредка выбивается. С камеры — полосы рядов вдоль конька и частые щели, а не
    «шахматка квадратов» (было до 30.11: куски 0,28–0,55 м с тоном вразброс — замечание агента построек)."""
    cp, sp = math.cos(p), math.sin(p)
    dvec = Vector((0, side * cp, -sp))
    ex = Vector((side * 1.0, 0, 0))
    nrm = ex.cross(dvec)
    nrow = max(2, math.ceil((Ls + 0.05) / row))
    hl = row * 0.75                          # пластина длиннее шага ряда: нахлёст
    for k in range(nrow):
        d1 = min(Ls, (k + 1) * row) + rng.uniform(-0.02, 0.02)   # нижний край ряда, м по скату от конька
        d0 = d1 - 2 * hl
        lift = 0.004 + 0.008 * (k % 2)      # 30.11: пластина лежит на слеге (правило построителя опускает слегу на 1,5 см)
        x = x_lo - rng.uniform(0.0, 0.15)
        t_row = min(1.0, max(0.0, rng.gauss(0.5, 0.12)))           # у ряда свой тон
        while x < x_hi - 0.05:
            w = min(rng.uniform(*piece), x_hi - x)
            t = t_row + rng.gauss(0.0, 0.07) + (rng.uniform(-0.35, 0.35) if rng.random() < 0.08 else 0.0)
            col = g.mixs(roof_a, roof_b, min(1.0, max(0.0, t)))
            ctr = Vector((x + w / 2, top[0], top[1])) + dvec * ((d0 + d1) / 2) + nrm * (0.014 + lift)
            board(ctr, dvec, -ex, nrm, hl, w / 2 * 0.97, 0.012, 0.004, col, g.mixs(col, dark, 0.5))   # dvec × (−ex) = nrm
            x += w


def gable_roof(rng, log, board, info, x_lo, x_hi, y_out, z_ridge_u, p, slegi=2, segs=12, nboards=None,
               roof_a=None, roof_b=None, dark=None, kind="tes", ridge_over=(0.30, 0.30)):
    """Двускатная кровля с коньком вдоль X над y = 0: тёс по скатам (_tes), слеги под тёсом, охлупень.
    x_lo…x_hi — края тёса по X, y_out — полуширина по стрехе, z_ridge_u — низ тёса у конька. Общая для сруба
    и для связки срубов под одной кровлей (двойня)."""
    cp, sp = math.cos(p), math.sin(p)
    Lx = x_hi - x_lo
    Ls = y_out / cp
    nb = nboards or max(4, round(Lx / 0.875))
    info["_role"] = "roof"
    for side in (+1, -1):
        if kind == "dran":
            _dran(rng, board, x_lo, x_hi, (0.0, z_ridge_u), side, p, Ls, roof_a, roof_b, dark)
        else:
            _tes(rng, board, info, x_lo, x_hi, (0.0, z_ridge_u), side, p, Ls, nb, roof_a, roof_b, dark)
    info["_role"] = "slegi"
    for side in (+1, -1):                    # слеги под тёсом
        dvec = Vector((0, side * cp, -sp))
        nrm = Vector((side * 1.0, 0, 0)).cross(dvec)
        for k in range(slegi):
            c = Vector((0, 0, z_ridge_u)) + dvec * (Ls * (k + 1) / (slegi + 1)) - nrm * (0.10 + 0.005)
            log((x_lo + 0.06, c.y, c.z), (x_hi - 0.06, c.y, c.z), 0.10, 0.3, 8, mids=[Lx / 2 - 0.06], sag=0.02)
    info["_role"] = "ridge"
    ridge_z = z_ridge_u + 0.09               # охлупень по коньку
    log((x_lo - ridge_over[0], 0, ridge_z), (x_hi + ridge_over[1], 0, ridge_z), 0.20, 0.15, max(8, segs - 2),
        mids=[Lx * k / 6 for k in range(1, 6)], sag=0.05)
    return Ls


def srub(rng, mb, W, D, height=2.4, courses=8, pitch=40.0, eave=0.5, gable_over=0.5, protrude=0.30,
         overlap=1.16, openings=(), nboards=None, segs=12, origin=(0.0, 0.0, 0.0), roof=True, slegi=2,
         lift=0.0, poval=None, stulya_r=0.16, stulya_span=3.0, cover=True, frontons=None, protrude_x=None,
         roof_kind="tes", ridge_over=(0.30, 0.30)):
    """Сруб с кровлей в mb. Возвращает сведения: брёвна, доски, высоты, габарит кровли.
    lift > 0 — сруб на «стульях»: поднят на lift м, под углами и под стенами через ≤ stulya_span м — толстые
    вкопанные чурбаки (стулья), как у амбаров. poval=(k, шаг) — повал: венцы стен под стрехой с k-го
    выдвинуты наружу на шаг за венец, кровля ложится на верхний; проёмы этих стен — ниже k.
    gable_over — свес кровли за фронтоны, число или пара (у x−, у x+): большой свес над дверью во фронтоне.
    cover=False — фронтоны есть, а тёса, слег и охлупня нет: кровлю кладёт связка (двойня). frontons — какие
    фронтонные стены ("x-", "x+") идут выше стрехи; остальные кончаются верхним венцом.
    Проём шестым полем "open" — без двери (ворота нараспашку, тёмный проём).
    protrude_x=(у x−, у x+) — выпуски брёвен стен под стрехой за фронтонные стены (у двойни внутренние короче).
    roof_kind: "tes" — тёс вдоль ската (как изба), "dran" — дрань рядами поперёк ската.
    ridge_over=(у x−, у x+) — насколько охлупень выходит за тёс; фронтону к камере — короче.
    В info["geom"] — высоты и полуразмеры для крыльца, сеней и связки."""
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
    for op_ in openings:
        w, c, wd, k0, k1 = op_[:5]
        assert not (w and w.startswith("y") and k1 >= pk), "проём стены под стрехой заходит в повал"
    z0 = oz + lift + r - 0.02
    p = math.radians(pitch)
    tp, cp, sp = math.tan(p), math.cos(p), math.sin(p)
    y_out = ayk(n - 1) + r + eave
    z_top = z0 + (n - 1) * s + r
    z_eave = z_top + 0.03 - (r + eave) * tp
    z_ridge_u = z_eave + y_out * tp
    go_m, go_p = gable_over if isinstance(gable_over, (tuple, list)) else (gable_over, gable_over)
    x_lo, x_hi = -(ax + r + go_m), ax + r + go_p
    Lx = x_hi - x_lo
    frontons = ("x-", "x+") if frontons is None else tuple(frontons)
    info.update(r=round(r, 4), wall_top_m=round(z_top - oz, 3),
                ridge_m=round(z_ridge_u + 0.29 - oz, 3) if roof else None,
                geom=dict(z0=z0, s=s, r=r, ax=ax, ay=ay, y_out=y_out, z_top=z_top, z_eave=z_eave,
                          z_ridge_u=z_ridge_u, pitch=pitch, x_lo=x_lo, x_hi=x_hi, ay_top=ayk(n - 1), n=n,
                          ox=ox, oy=oy))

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
        for op_ in openings:
            w, c, wd, k0, k1 = op_[:5]
            if w == wall and k0 <= course <= k1:
                out.append((c - (wd + half_ext * 2) / 2, c + (wd + half_ext * 2) / 2))
        return out

    # ---- стены под стрехой (вдоль X)
    info["_role"] = "wall"
    px_m, px_p = protrude_x if protrude_x else (protrude, protrude)
    for k in range(n):
        for wall, sy in (("y-", -1), ("y+", +1)):
            e0 = ax + r + px_m + rng.uniform(-0.06, 0.10)
            e1 = ax + r + px_p + rng.uniform(-0.06, 0.10)
            rr = r * rng.uniform(0.96, 1.04)
            tint = rng.uniform(0.0, 0.38)
            for lo, hi in cut(-e0, e1, gaps_for(wall, k) if k > 0 else []):
                seg("x", sy * ayk(k), z0 + k * s, lo, hi, rr, segs, tint, ax)
    # ---- фронтонные стены (вдоль Y) и фронтоны: выше стрехи брёвна короче, концы стёсаны по скату
    ymax_r = lambda zc: y_out - (zc + 0.86 * r - z_eave) / tp + 0.04
    ylim = lambda z: y_out - (z - z_eave) / tp + 0.04
    for wall, sx in (("x-", -1), ("x+", +1)):
        fr = roof and wall in frontons
        ymax = ymax_r if fr else (lambda zc: 1e9)
        j = 0
        while True:
            zc = z0 + (j - 0.5) * s
            if not fr and j >= n:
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
            info["_role"] = "gable" if j >= n else "wall"
            n0 = len(mb.V)
            if j == 0 and lift <= 0.0:       # нижний венец наполовину в земле: дешёвый
                seg("y", sx * ax, zc, -e0, e1, rr, 8, tint, ayg, profile=((0.0, 0.90), (0.05, 1.0)), sag=0.0)
            else:
                for lo, hi in cut(-e0, e1, gaps_for(wall, j)):
                    seg("y", sx * ax, zc, lo, hi, rr, max(8, segs - 2) if j > n else segs, tint, ayg)
            if fr and not full:              # стёс по скату
                for v in mb.V[n0:]:
                    lim = ylim(v.z)
                    if abs(v.y - oy) > lim:
                        v.y = oy + math.copysign(max(lim, 0.0), v.y - oy)
            j += 1
    # ---- двери: три плахи в проёме
    info["_role"] = "door"
    for op_ in openings:
        w, c, wd, k0, k1 = op_[:5]
        if w is None or not w.startswith(("x", "y")) or (len(op_) > 5 and op_[5] == "open"):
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
        info["_role"] = "stulya"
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
    # ---- кровля: тёс вдоль ската, через одну доску с подъёмом, нижний край неровный; слеги, охлупень
    if cover:
        gable_roof(rng, log, board, info, x_lo, x_hi, y_out, z_ridge_u, p, slegi, segs, nboards, roof_a, roof_b, dark,
                   kind=roof_kind, ridge_over=ridge_over)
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
        info["_role"] = "post"
        for x in xr:
            log((x, y, oz - 0.5), (x, y, zb), post_r * rng.uniform(0.92, 1.08), rng.uniform(0.15, 0.45), segs,
                sag=0.0)
            info["posts"] += 1
        info["_role"] = "beam"
        log((-W / 2 - 0.10, y, zb), (W / 2 + 0.10, y, zb), beam_r, rng.uniform(0.1, 0.35), segs,
            mids=[W / 2 + 0.10 - x for x in xr[1:-1]] + [W / 2 + 0.10], sag=0.01)
    x_lo, x_hi = -W / 2 - 0.25, W / 2 + 0.25
    nb = nboards or max(2, round((x_hi - x_lo) / 0.875))
    info["_role"] = "roof"
    if kind == "shed":
        ytop = yb + overhang
        Ls = (ytop - (yf - overhang)) / cp
        _tes(rng, board, info, x_lo, x_hi, (ytop, roof_z(ytop)), -1, p, Ls, nb, roof_a, roof_b, dark)
        top = roof_z(ytop) + 0.10
    else:
        Ls = (yb + overhang) / cp
        for side in (+1, -1):
            _tes(rng, board, info, x_lo, x_hi, (0.0, roof_z(0.0)), side, p, Ls, nb, roof_a, roof_b, dark)
        info["_role"] = "ridge"
        log((x_lo - 0.2, 0.0, roof_z(0.0) + 0.07), (x_hi + 0.2, 0.0, roof_z(0.0) + 0.07), 0.15, 0.15, segs,
            mids=[(x_hi - x_lo + 0.4) * k / 4 for k in range(1, 4)], sag=0.03)
        top = roof_z(0.0) + 0.22
    info["log_m"] = round(info["log_m"], 2)
    info.update(clear_front_m=round(roof_z(yf) - 2 * beam_r - oz, 3), top_m=round(top - oz, 3),
                roof_m=[round(x_hi - x_lo, 2), round(Ls * cp * (1 if kind == "shed" else 2), 2)])
    return info


# ---------------------------------------------------------------- пристройки и двор у сруба
def rotate_from(mb, n0, deg, center=(0.0, 0.0)):
    """Повернуть вершины mb с номера n0 вокруг вертикали через center (x, y) на deg градусов против часовой.
    +90° ставит фронтон x− лицом на юг (−Y): конёк — к камере."""
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    cx, cy = center
    for v in mb.V[n0:]:
        x, y = v.x - cx, v.y - cy
        v.x, v.y = cx + x * ca - y * sa, cy + x * sa + y * ca


def _wall_frame(geom, wall, origin):
    """Наружная нормаль n, вдоль стены t (t = n × z, правая тройка для досок) и точка наружной грани стены
    на её середине — для крыльца, рундука и шеглы. Стены "x-" и "y-" (вход к камере — "y-")."""
    ox, oy = origin[0], origin[1]
    if wall == "x-":
        n, face = Vector((-1.0, 0.0, 0.0)), Vector((ox - (geom["ax"] + geom["r"]), oy, 0.0))
    elif wall == "y-":
        n, face = Vector((0.0, -1.0, 0.0)), Vector((ox, oy - (geom["ay"] + geom["r"]), 0.0))
    else:
        raise ValueError("крыльцо — у стены x- или y-")
    t = n.cross(Vector((0.0, 0.0, 1.0)))
    return n, t, face


def porch(rng, mb, info, geom, wall, c, width, depth, z_deck, origin=(0.0, 0.0, 0.0), stair_w=1.0, segs=10):
    """Крыльцо или рундук у двери: площадка из плах вровень с порогом (z_deck — верх плах), под ней прогоны на
    стульях (высокая) или срубец из колод (низкая, как у избы), ступени-колоды вниз к камере.
    c — середина по стене (локальная ось стены), width — вдоль стены, depth — наружу. Возвращает высоту и выход."""
    log, board, light, dark, end = _kit(rng, mb, info, (0.0, 0.0, 0.0), segs)
    info["_role"] = "porch"
    n, t, face = _wall_frame(geom, wall, origin)
    oz = origin[2]
    base = face + t * c - n * 0.10                  # от стены, чуть заходя в бревно — без щели
    P = lambda d, u, z: base + n * d + t * u + Vector((0, 0, z))
    npl = max(3, round(depth / 0.24))
    for i in range(npl):                             # плахи вдоль стены
        col = g.mixs(light, dark, rng.uniform(0.15, 0.45))
        board(P(depth * (i + 0.5) / npl, rng.uniform(-0.03, 0.03), z_deck - 0.03), t, n, (0, 0, 1),
              width / 2 + rng.uniform(-0.02, 0.04), depth / npl / 2 * 0.97, 0.03, 0.012, col, g.mixs(col, dark, 0.4))
    rb = 0.11
    zb = z_deck - 0.06 - rb                          # прогоны под плахами — вдоль n
    nb = max(2, math.ceil(width / 1.4) + 1)
    us = [-width / 2 + 0.15 + (width - 0.30) * i / (nb - 1) for i in range(nb)]
    for u in us:
        log(P(0.05, u, zb), P(depth - 0.05, u, zb), rb, rng.uniform(0.0, 0.35), segs, sag=0.0)
    h = zb - rb - oz
    if h > 0.25:                                     # высокая площадка: стулья под концами прогонов
        for u in us:
            for d in (0.20, depth - 0.20):
                log(P(d, u, oz - 0.35), P(d, u, zb - rb * 0.6), 0.12 * rng.uniform(0.92, 1.08),
                    rng.uniform(0.2, 0.5), segs, sag=0.0)
    else:                                            # низкая: нижний ярус срубца поперёк, полуврыт
        for d in (0.22, depth - 0.20):
            log(P(d, -width / 2 + 0.02, zb - 0.20), P(d, width / 2 - 0.02, zb - 0.20), 0.13,
                rng.uniform(0.0, 0.35), segs, sag=0.0)
    nst = max(1, round((z_deck - oz) / 0.20) - 1)    # ступени-колоды: шаг по высоте около 0,2 м
    rise = (z_deck - oz) / (nst + 1)
    for i in range(nst):
        zt = z_deck - rise * (i + 1)
        rs = min(0.14, max(0.08, zt - oz + 0.02) / 2 + 0.02)
        hl = stair_w / 2 - 0.04 * i
        log(P(depth + 0.13 + 0.26 * i, -hl, zt - rs), P(depth + 0.13 + 0.26 * i, hl, zt - rs), rs,
            rng.uniform(0.0, 0.35), segs, sag=0.0)
    info["porch"] = dict(deck_m=round(z_deck - oz, 3), steps=nst, out_m=round(depth + 0.26 * nst + 0.1, 2))
    return info["porch"]


def shegla(rng, mb, info, geom, wall, c, z_top, origin=(0.0, 0.0, 0.0), reach=0.95):
    """Шегла — бревно с зарубками вместо крыльца (у служб, разведка 7 — 01): от земли в reach м от стены до
    порога z_top. Зарубки с камеры не видны — бревно с рёбрами-кольцами."""
    log, board, light, dark, end = _kit(rng, mb, info, (0.0, 0.0, 0.0), 10)
    info["_role"] = "porch"
    n, t, face = _wall_frame(geom, wall, origin)
    oz = origin[2]
    p0 = face + t * c + n * reach + Vector((0, 0, oz + 0.04))
    p1 = face + t * c + n * 0.05 + Vector((0, 0, z_top - 0.10))
    L = (p1 - p0).length
    log(p0, p1, 0.11, rng.uniform(0.1, 0.35), 10, mids=[L * k / 5 for k in range(1, 5)], sag=0.0)
    info["shegla_m"] = round(L, 2)


def vymostka(rng, mb, info, x0, x1, y0, y1, along="x", z=0.0, wmin=0.22, wmax=0.34, role="vymostka"):
    """Вымостка из плах на земле: прямоугольник x0…x1 × y0…y1, плахи вдоль along, с зазорами и разным тоном
    (серое, выветренное дерево) — двор Руссы XI–XII веков (разведка 7 — 01)."""
    log, board, light, dark, end = _kit(rng, mb, info, (0.0, 0.0, 0.0), 8)
    info["_role"] = role
    grey = g.mixs(g.mixs(light, dark, 0.45), (0.62, 0.60, 0.56), 0.35)
    if along == "x":
        a0, a1, b0, b1, ex, ey = x0, x1, y0, y1, (1, 0, 0), (0, 1, 0)
    else:
        a0, a1, b0, b1, ex, ey = y0, y1, x0, x1, (0, 1, 0), (-1, 0, 0)
    b = b0
    nb = 0
    while b < b1 - 0.10:
        w = min(rng.uniform(wmin, wmax), b1 - b)
        L = (a1 - a0) * rng.uniform(0.92, 1.0)
        am = (a0 + a1) / 2 + rng.uniform(-0.04, 0.04)
        col = g.mixs(grey, dark, rng.uniform(0.0, 0.35))
        cm = (b + w / 2)
        ctr = (am, cm, z + 0.03 + rng.uniform(-0.008, 0.008)) if along == "x" else (cm, am, z + 0.03 + rng.uniform(-0.008, 0.008))
        board(ctr, ex, ey, (0, 0, 1), L / 2, w / 2 - 0.008, 0.03, 0.01, col, g.mixs(col, dark, 0.4))
        b += w + rng.uniform(0.008, 0.025)
        nb += 1
    info["vymostka_planks"] = info.get("vymostka_planks", 0) + nb


def dvoinya(rng, mb, Wk=3.2, D=4.4, Ws=2.4, height=2.2, courses=9, pitch=35.0, eave=0.5, gable_over=0.45,
            origin=(0.0, 0.0, 0.0), segs=12, kind="tes", inner_protrude=0.15, post_r=0.12):
    """Двойня (разведка 7 — 01, амбар Б): две клети и каркасные сени посередине под одной двускатной кровлей.
    Клети — срубы без своей кровли, фронтоны только на внешних торцах; выпуски у сеней короче. Сени — столбы
    у концов выпусков, между ними брёвна; спереди (−Y) проём нараспашку до верхнего венца, сзади глухо.
    Двери клетей — во внутренних фронтонных стенах, в сени. Возвращает сведения связки."""
    ox, oy, oz = origin
    info = dict(logs=0, boards=0, log_m=0.0, posts=0)
    xc = Wk / 2 + Ws / 2
    kw = dict(height=height, courses=courses, pitch=pitch, eave=eave, gable_over=gable_over, segs=segs,
              cover=False, roof_kind=kind)
    i1 = srub(rng, mb, Wk, D, origin=(ox - xc, oy, oz), frontons=("x-",), protrude_x=(0.30, inner_protrude),
              openings=[("x+", 0.0, 0.9, 2, 6)], **kw)
    i2 = srub(rng, mb, Wk, D, origin=(ox + xc, oy, oz), frontons=("x+",), protrude_x=(inner_protrude, 0.30),
              openings=[("x-", 0.0, 0.9, 2, 6)], **kw)
    for k in ("logs", "boards", "log_m", "vol_est"):
        info[k] = i1[k] + i2[k]
    G = i1["geom"]
    log, board, light, dark, end = _kit(rng, mb, info, origin, segs)
    roof_a, roof_b = g.mixs(dark, light, 0.08), g.mixs(dark, light, 0.28)
    z0, s, r, ay, n = G["z0"], G["s"], G["r"], G["ay"], courses
    xp = Ws / 2 - (inner_protrude + 0.10 + post_r + 0.02)     # столбы — за концами выпусков
    info["_role"] = "post"
    for sy in (-1, 1):
        for sx in (-1, 1):
            log((sx * xp, sy * ay, oz - 0.45), (sx * xp, sy * ay, G["z_top"] + 0.02), post_r, rng.uniform(0.15, 0.4),
                segs, sag=0.0)
            info["posts"] += 1
    rs = r * 0.85
    info["_role"] = "wall"
    for k in range(n):                                        # брёвна сеней между столбами
        for sy in (-1, 1):
            if sy < 0 and k < n - 1:                          # спереди проём нараспашку до верхнего венца
                continue
            log((-xp + 0.02, sy * ay, z0 + k * s), (xp - 0.02, sy * ay, z0 + k * s), rs * rng.uniform(0.96, 1.04),
                rng.uniform(0.0, 0.38), segs, sag=0.004)
    vymostka(rng, mb, info, ox - xp, ox + xp, oy - ay - r * 0.5, oy + ay, along="y", z=oz, role="floor")   # пол сеней
    x_lo = -(xc + G["ax"] + r + gable_over)
    x_hi = xc + G["ax"] + r + gable_over
    gable_roof(rng, log, board, info, x_lo, x_hi, G["y_out"], G["z_ridge_u"], math.radians(pitch), 2, segs, None,
               roof_a, roof_b, dark, kind=kind)
    info["log_m"] = round(info["log_m"], 2)
    info.update(r=round(r, 4), wall_top_m=round(G["z_top"] - oz, 3), ridge_m=round(G["z_ridge_u"] + 0.29 - oz, 3),
                length_m=round(2 * Wk + Ws, 2), roof_m=[round(x_hi - x_lo + 0.6, 2), round(2 * G["y_out"], 2)],
                seni_clear_m=round(2 * (xp - post_r), 2),
                seni_open_h_m=round(z0 + (n - 1) * s - rs - oz, 2), geom=dict(G, kleti_x=(-xc, xc), ox=ox, oy=oy))
    return info


def move_from(mb, n0, dx, dy, dz=0.0):
    """Сдвинуть вершины mb с номера n0 — собрать постройку у начала координат, повернуть и поставить."""
    for v in mb.V[n0:]:
        v.x += dx
        v.y += dy
        v.z += dz
