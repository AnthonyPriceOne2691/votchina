"""Сруб общего вида для облика построек (техарт, 30.11.2026) — изба из izba.py, обобщённая на прямоугольный план.

Правила те же, что у избы (визуальный стиль §12): венцы «в обло» с выпусками на углах, фронтоны из брёвен со
стёсом концов по скату, слеги, тёс по скатам (тёмный, доски с подъёмом через одну), охлупень по коньку; цвета —
палитра, торец бревна, сбег и лёгкая кривизна, как у избы. Конёк — вдоль X. Стены вдоль X (y = ±ay) — под стрехой,
стены вдоль Y (x = ±ax) — фронтонные, на полвенца ниже. W × D — внешний размер стен, м.
Проёмы — списком (стена, середина, ширина, первый венец, последний венец); стены: "x-", "x+" — фронтонные,
"y-", "y+" — под стрехой. Нижний венец (0) не режется: он порог. Дверь — три плахи в проёме (door=True).
Номера кусков стройки здесь не ведутся: стройку по кускам делают только для выбранного варианта (заявка).
"""
import math

from mathutils import Vector

import vgeo as g

PROFILE = ((0.0, 0.84), (0.07, 1.0))


def srub(rng, mb, W, D, height=2.4, courses=8, pitch=40.0, eave=0.5, gable_over=0.5, protrude=0.30,
         overlap=1.16, openings=(), nboards=None, segs=12, origin=(0.0, 0.0, 0.0), roof=True, slegi=2):
    """Сруб с кровлей в mb. Возвращает сведения: брёвна, доски, высоты, габарит кровли."""
    light, dark, end = g.hexs(g.PAL["wood_light"]), g.hexs(g.PAL["wood_dark"]), g.hexs(g.PAL["end_grain"])
    roof_a, roof_b = g.mixs(dark, light, 0.08), g.mixs(dark, light, 0.28)   # тёс тёмный, как у избы
    ox, oy, oz = origin
    n = courses
    s = height / n
    r = 0.5 * s * overlap
    ax, ay = W / 2 - r, D / 2 - r
    z0 = oz + r - 0.02
    p = math.radians(pitch)
    tp, cp, sp = math.tan(p), math.cos(p), math.sin(p)
    y_out = ay + r + eave
    z_top = z0 + (n - 1) * s + r
    z_eave = z_top + 0.03 - (r + eave) * tp
    z_ridge_u = z_eave + y_out * tp
    Lx = 2 * (ax + r + gable_over)
    info = dict(logs=0, boards=0, log_m=0.0, r=round(r, 4), wall_top_m=round(z_top - oz, 3),
                ridge_m=round(z_ridge_u + 0.29 - oz, 3) if roof else None)

    def log(p0, p1, rr, tint, segs_=segs, mids=(), profile=PROFILE, sag=0.008):
        p0 = (p0[0] + ox, p0[1] + oy, p0[2])
        p1 = (p1[0] + ox, p1[1] + oy, p1[2])
        g.add_log(mb, p0, p1, rr, rng, segs=segs_, profile=profile, mids=mids, wobble=0.012, lump=0.025,
                  taper=0.05, sag=sag, col_side=g.mixs(light, dark, tint), col_end=end,
                  col_heart=g.mixs(dark, end, 0.45), col_ring=g.mixs(dark, end, 0.35), cap_rings=0, dome=0.012)
        info["logs"] += 1
        info["log_m"] += (Vector(p1) - Vector(p0)).length

    def board(center, ex, ey, ez, hx, hy, hz, c, col, side_col, nw=1):
        c0 = Vector(center) + Vector((ox, oy, 0.0))
        g.add_board(mb, c0, ex, ey, ez, hx, hy, hz, c, col, side_col, nw=nw)
        info["boards"] += 1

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
                seg("x", sy * ay, z0 + k * s, lo, hi, rr, segs, tint, ax)
    # ---- фронтонные стены (вдоль Y) и фронтоны: выше стрехи брёвна короче, концы стёсаны по скату
    ymax = (lambda zc: y_out - (zc + 0.86 * r - z_eave) / tp + 0.04) if roof else (lambda zc: 1e9)
    ylim = lambda z: y_out - (z - z_eave) / tp + 0.04
    for wall, sx in (("x-", -1), ("x+", +1)):
        j = 0
        while True:
            zc = z0 + (j - 0.5) * s
            if not roof and j >= n:
                break
            half = min(ay + r + protrude, ymax(zc))
            if half < 0.40:
                break
            full = half >= ay + r + protrude - 0.01
            if not full:
                half = min(ay + r + protrude, ymax(zc - 1.8 * r))
            e0 = half + (rng.uniform(-0.06, 0.10) if full else 0.0)
            e1 = half + (rng.uniform(-0.06, 0.10) if full else 0.0)
            rr = r * rng.uniform(0.96, 1.04)
            tint = rng.uniform(0.0, 0.38)
            n0 = len(mb.V)
            if j == 0:                       # нижний венец наполовину в земле: дешёвый
                seg("y", sx * ax, zc, -e0, e1, rr, 8, tint, ay, profile=((0.0, 0.90), (0.05, 1.0)), sag=0.0)
            else:
                for lo, hi in cut(-e0, e1, gaps_for(wall, j)):
                    seg("y", sx * ax, zc, lo, hi, rr, max(8, segs - 2) if j > n else segs, tint, ay)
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
    if not roof:
        info["log_m"] = round(info["log_m"], 2)
        return info
    # ---- кровля: тёс вдоль ската, через одну доску с подъёмом, нижний край неровный
    Ls = y_out / cp
    nb = nboards or max(4, round(Lx / 0.875))
    bw = Lx / nb
    for side in (+1, -1):
        dvec = Vector((0, side * cp, -sp))
        ex = Vector((side * 1.0, 0, 0))
        nrm = ex.cross(dvec)
        for i in range(nb):
            lift = 0.0 if i % 2 == 0 else 0.028 + rng.uniform(-0.006, 0.006)
            ls = Ls * (1 - rng.uniform(0.0, 0.045))
            s0, s1, hz = -0.05, ls, 0.032
            ctr = (Vector((-Lx / 2 + bw * (i + 0.5), 0, z_ridge_u)) + dvec * ((s0 + s1) / 2) + nrm * (hz + lift))
            col = g.mixs(roof_a, roof_b, rng.uniform(0.0, 1.0))
            board(ctr, ex, dvec, nrm, bw / 2 * 1.04, (s1 - s0) / 2, hz, 0.016, col, g.mixs(col, dark, 0.5), nw=3)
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
    info["log_m"] = round(info["log_m"], 2)
    info["roof_m"] = [round(Lx + 0.6, 2), round(2 * y_out, 2)]
    return info
