"""Тын (частокол двора) и деревянная мостовая: сетка кодом для диорам «Вотчины».

Подключение (в скрипте-входе первой строкой sys.dont_write_bytecode = True, потом импорт):
    import vgeo as g, vfence as vf
    mb = g.MB(salt)
    vf.add_tyn(mb, [(0, 8), (0, 0), (12, 0)], random.Random(1), gate=(1, 0.4, 2.6))
    vf.add_mostovaya(mb, [(x0, y0), (x1, y1), ...], random.Random(2), width=2.2)
Оси Blender: Z вверх, метры, земля z = 0. Одно зерно и одни параметры дают побайтно ту же сетку.

Факты — разведка 09 и 4 — 01, art/scale.json (строки tyn, mostovaya):
  тын — брёвна 14–17 см вплотную, вкопаны на 60–70 см, над землёй 2–2,5 м (допущение игры);
  жердь 8–10 см около верха (в раскопе — сквозь отверстия в 30–40 см от острия);
  мостовая X–XII вв. — три лаги вдоль улицы (брёвна 18–22 см), поперёк плахи — половинки брёвен
  плоской стороной вверх, во всю ширину 2–2,5 м, вплотную, без гвоздей; верх настила 15–20 см.
Что решено в модели (допущения):
  - в земле только 10 см кола (bury): глубже не видно, а сетка замкнута;
  - верх кола — затёс на конус с тупым кончиком (tip, blunt); у столбов ворот затёс короче, почти купол;
  - жердь лежит вплотную к кольям со стороны rail_side, на треть в них: сквозь середину кольев её не видно;
  - колья наклонены плавно вдоль тына (волна в 23 м) и чуть-чуть каждый сам: жердь идёт за ними, не висит;
  - на кривой улице плахи идут веером: у внутреннего края вплотную, у внешнего щели клином.
Цвет — в вершинах (палитра vgeo.PAL): тын старше изб — темнее и серее светлого дерева; мостовая
затоптана — темнее, в щелях земля. Затенение (vgeo.bake_ao) делает вызывающий.
Развёртка — по листу фактуры woodtex, как у избы: бока брёвен и низ плах — полоса брёвен, верх плах —
полоса досок, торцы — круги. Каждый кол, столб, жердь, лага и плаха — свой кусок: mb.cur растёт на 1.
"""
import bisect
import math
import os
import sys

sys.dont_write_bytecode = True        # не писать __pycache__ в art/blender
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vgeo as g  # noqa: E402
import woodtex as wt  # noqa: E402
from mathutils import Vector  # noqa: E402

TAU = g.TAU
GRAY = g.hexs("#8C8579")      # выветренное серое дерево (серый тёс избы)
EARTH = g.hexs("#9C7C58")     # земля (vground)
MUD = g.hexs("#5F4936")       # грязь (vground)
LOG_PROFILE = ((0.0, 0.84), (0.07, 1.0))   # скруглённый торец, как у брёвен избы


def _wood():
    return g.hexs(g.PAL["wood_light"]), g.hexs(g.PAL["wood_dark"]), g.hexs(g.PAL["end_grain"])


def _left(t):
    return Vector((-t.y, t.x, 0.0))


def _orient(mb, f0):
    """Грани куска с номера f0 — наружу: если объём вышел отрицательным, обход переворачивается.
    Объём — от первой вершины куска (двойная точность Python). Возвращает объём, м³."""
    o = mb.V[mb.F[f0][0]]
    ox, oy, oz = o.x, o.y, o.z
    vol = 0.0
    for f in mb.F[f0:]:
        P = [(mb.V[i].x - ox, mb.V[i].y - oy, mb.V[i].z - oz) for i in f]
        a = P[0]
        for i in range(1, len(P) - 1):
            b, c = P[i], P[i + 1]
            vol += (a[0] * (b[1] * c[2] - b[2] * c[1]) + a[1] * (b[2] * c[0] - b[0] * c[2])
                    + a[2] * (b[0] * c[1] - b[1] * c[0]))
    if vol < 0:
        for i in range(f0, len(mb.F)):
            mb.F[i] = tuple(reversed(mb.F[i]))
            mb.UV[i] = tuple(reversed(mb.UV[i]))
    return abs(vol) / 6.0


class Path:
    """Линия на земле по точкам (x, y). smooth — гладкая кривая Катмулла — Рома через точки (шаг step, м).
    at(s) — точка на расстоянии s по линии (за концами — по касательной), tan(s) — направление,
    kappa(s) — кривизна, 1/м."""

    def __init__(self, pts, closed=False, smooth=False, step=0.1):
        P = [Vector((float(x), float(y), 0.0)) for x, y in pts]
        if closed and len(P) > 2 and (P[0] - P[-1]).length < 1e-6:
            P = P[:-1]
        n = len(P)
        if smooth and n > 2:
            D = []
            for i in range(n if closed else n - 1):
                p1, p2 = P[i], P[(i + 1) % n]
                p0 = P[(i - 1) % n] if (closed or i > 0) else p1 * 2.0 - p2
                p3 = P[(i + 2) % n] if (closed or i + 2 < n) else p2 * 2.0 - p1
                k = max(1, int(math.ceil((p2 - p1).length / step)))
                for j in range(k):
                    t = j / k
                    D.append((p1 * 2.0 + (p2 - p0) * t + (p0 * 2.0 - p1 * 5.0 + p2 * 4.0 - p3) * (t * t)
                              + (p1 * 3.0 - p0 - p2 * 3.0 + p3) * (t * t * t)) * 0.5)
            D.append(P[0].copy() if closed else P[-1].copy())
        else:
            D = [p.copy() for p in P] + ([P[0].copy()] if closed else [])
        self.D = D
        self.S = [0.0]
        for i in range(1, len(D)):
            self.S.append(self.S[-1] + (D[i] - D[i - 1]).length)
        self.L = self.S[-1]

    def at(self, s):
        D, S = self.D, self.S
        if s <= 0.0:
            return D[0] + (D[1] - D[0]).normalized() * s
        if s >= self.L:
            return D[-1] + (D[-1] - D[-2]).normalized() * (s - self.L)
        i = bisect.bisect_right(S, s)
        t = (s - S[i - 1]) / max(S[i] - S[i - 1], 1e-12)
        return D[i - 1].lerp(D[i], t)

    def tan(self, s, h=0.15):
        return (self.at(s + h) - self.at(s - h)).normalized()

    def kappa(self, s, h=0.6):
        a, b = self.tan(s - h), self.tan(s + h)
        return abs(math.atan2(a.x * b.y - a.y * b.x, a.x * b.x + a.y * b.y)) / (2 * h)


# ---------------------------------------------------------------- тын
def _stake(mb, x, y, r, h, lean, rng, segs, side, cut, dirt, tip=0.8, blunt=0.32, bury=0.10,
           dirt_z=0.30, lump=0.03, crook=(0.0, 0.0)):
    """Кол (или столб ворот): ствол от z = −bury до плеча, выше — затёс на конус высотой tip·d с тупым
    кончиком (последнее кольцо — blunt·r, над ним вершина). lean = (lx, ly) — сдвиг оси на метр высоты,
    crook = (cx, cy) — изгиб: середина ствола сдвинута на столько, м. Цвета: side — бок, cut — затёс,
    dirt — низ у земли. Низ (в земле) — веер треугольников: касательные glTF считаются. Возвращает объём, м³."""
    f0 = len(mb.F)
    rot = rng.uniform(0.0, TAU)
    ph0, ph1 = rng.uniform(0.0, TAU), rng.uniform(0.0, TAU)
    ch = tip * 2.0 * r
    zm = 0.5 * (dirt_z + h - ch)
    prof = ((-bury, 1.0, dirt), (dirt_z, 1.0, g.mixs(side, dirt, 0.22)), (zm, 0.99, side), (h - ch, 0.97, side),
            (h - 0.22 * ch, blunt, cut))
    rings = []
    for z, f, col in prof:
        bend = math.sin(math.pi * min(1.0, max(0.0, (z - dirt_z) / (h - ch - dirt_z))))
        cx = x + lean[0] * (z + bury) + crook[0] * bend
        cy = y + lean[1] * (z + bury) + crook[1] * bend
        ring = []
        for j in range(segs):
            th = rot + TAU * j / segs
            lf = 1.0 + lump * (math.sin(2 * th + ph0 + 1.7 * z) + 0.6 * math.sin(3 * th + ph1 + 2.3 * z)) / 1.6
            ring.append(mb.v((cx + r * f * lf * math.cos(th), cy + r * f * lf * math.sin(th), z), col))
        rings.append(ring)
    apex = mb.v((x + lean[0] * (h + bury), y + lean[1] * (h + bury), h), g.mixs(cut, g.hexs(g.PAL["end_grain"]), 0.12))
    # развёртка: бок и затёс — полоса брёвен (U вдоль оси), низ — круг торца
    u0 = mb.r()
    vq = [1.0 - wt.log_v(j / segs) for j in range(segs + 1)]
    for i in range(len(rings) - 1):
        A, B = rings[i], rings[i + 1]
        ua, ub = u0 + (prof[i][0] + bury) / wt.T_LOG, u0 + (prof[i + 1][0] + bury) / wt.T_LOG
        for j in range(segs):
            k = (j + 1) % segs
            mb.f(A[j], A[k], B[k], B[j], uv=((ua, vq[j]), (ua, vq[j + 1]), (ub, vq[j + 1]), (ub, vq[j])))
    T = rings[-1]
    ua, ub = u0 + (prof[-1][0] + bury) / wt.T_LOG, u0 + (h + bury) / wt.T_LOG
    for j in range(segs):
        k = (j + 1) % segs
        mb.f(T[j], T[k], apex, uv=((ua, vq[j]), (ua, vq[j + 1]), (ub, 0.5 * (vq[j] + vq[j + 1]))))
    dk = int(mb.r() * 4) % 4
    dcx, dcy = wt.disc_center(dk)
    bot = list(reversed(rings[0]))
    rref = r * 1.12
    buv = {i: (dcx + (mb.V[i].x - x) / rref * wt.R_DISC, 1.0 - (dcy + (mb.V[i].y - y) / rref * wt.R_DISC)) for i in bot}
    for k in range(1, segs - 1):
        tri = (bot[0], bot[k], bot[k + 1])
        mb.f(*tri, smooth=False, uv=[buv[i] for i in tri])
    return _orient(mb, f0)


def add_tyn(mb, pts, rng, closed=False, height=2.2, gate=None, r=(0.07, 0.085), dh=0.07, lean=1.0,
            post_r=(0.10, 0.11), post_up=0.30, rail=True, rail_r=(0.04, 0.05), rail_drop=0.35, rail_side=1,
            rail_off=1.05, rail_len=(3.6, 5.2), tip=0.8, blunt=0.32, bury=0.10, segs=8, post_segs=10,
            crook=0.018):
    """Тын вдоль ломаной pts [(x, y), ...] (closed — замкнуть). Колья вплотную, радиусы r, над землёй
    height ± dh; на углах — общий кол. gate = (номер отрезка, доля по отрезку, ширина проёма, м) — проём
    на двух столбах радиуса post_r, выше кольев на post_up. Жердь — на rail_drop ниже верха, со стороны
    rail_side (+1 — слева по ходу линии, −1 — справа), ось в rail_off·r от линии кольев.
    crook — изгиб ствола до ±crook м поперёк тына (вдоль — до 0,4 от него).
    Возвращает dict(stakes, posts, rails, length_m, gate_m, tops_m, min_volume_m3)."""
    light, dark, end = _wood()
    P = [Vector((float(x), float(y), 0.0)) for x, y in pts]
    if closed and len(P) > 2 and (P[0] - P[-1]).length < 1e-6:
        P = P[:-1]
    nP = len(P)
    nseg = nP if closed else nP - 1
    ph = [rng.uniform(0.0, TAU) for _ in range(4)]
    rc = [rng.uniform(*r) for _ in range(nP)]          # кол на каждом углу (и на концах)
    rmean = 0.5 * (r[0] + r[1])
    z_rail = height - rail_drop
    out = dict(stakes=0, posts=0, rails=0, length_m=0.0, gate_m=0.0)
    tops, vols = [], []

    def lean_perp(s):                                   # плавный наклон поперёк тына, рад
        return math.radians(lean) * math.sin(s / 3.7 + ph[0])

    def put(a, t, n, sp, sg, rr, kind="stake"):
        """Кол (или столб) на отрезке a + t·sp; sg — расстояние вдоль всего тына."""
        lp = lean_perp(sg) + math.radians(rng.uniform(-0.25, 0.25))
        la = math.radians(0.5) * math.sin(sg / 2.9 + ph[1]) + math.radians(rng.uniform(-0.2, 0.2))
        lv = t * math.tan(la) + n * math.tan(lp)
        p = a + t * sp
        if kind == "post":
            h = height + post_up + rng.uniform(-0.03, 0.03)
            side = g.mixs(g.mixs(light, dark, rng.uniform(0.30, 0.45)), GRAY, 0.30)
        else:
            h = height + 0.025 * math.sin(sg / 2.3 + ph[2]) + rng.uniform(-dh, dh)
            side = g.mixs(g.mixs(light, dark, rng.uniform(0.05, 0.55)), GRAY, rng.uniform(0.15, 0.45))
        cut = g.mixs(g.mixs(end, GRAY, 0.30), side, 0.25)               # затёс светлее бока
        dirt = g.mixs(side, MUD, 0.55)
        cr = n * rng.uniform(-crook, crook) + t * rng.uniform(-0.4 * crook, 0.4 * crook)
        if kind == "post":
            vols.append(_stake(mb, p.x, p.y, rr, h, (lv.x, lv.y), rng, post_segs, side, cut, dirt,
                               tip=0.42, blunt=0.55, bury=bury, crook=(0.4 * cr.x, 0.4 * cr.y)))
            out["posts"] += 1
        else:
            vols.append(_stake(mb, p.x, p.y, rr, h, (lv.x, lv.y), rng, segs, side, cut, dirt,
                               tip=tip, blunt=blunt, bury=bury, crook=(cr.x, cr.y)))
            out["stakes"] += 1
        tops.append(h)
        mb.cur += 1

    def fill(lo, hi):
        """Колья вплотную от края lo до края hi (м по отрезку): (середина, радиус)."""
        Lr = hi - lo
        if Lr < 0.10:
            return []
        rs, tot = [], 0.0
        while tot < Lr:
            rs.append(rng.uniform(*r))
            tot += 2 * rs[-1]
        alt = tot - 2 * rs[-1]
        if len(rs) > 1 and abs(Lr / alt - 0.985) < abs(Lr / tot - 0.985):
            rs.pop()
            tot = alt
        k = Lr / tot                                    # чуть меньше 1 — колья плотно, без просветов
        res, x = [], lo
        for rr in rs:
            res.append((x + rr * k, rr))
            x += 2 * rr * k
        return res

    def corner_param(t0, n0, t1, n1, d, along_first):
        """Где жердь отрезка упирается в жердь соседнего: точка пересечения линий, сдвинутых на d."""
        cr = t0.x * t1.y - t0.y * t1.x
        if abs(cr) < 1e-6:
            return 0.0
        w = (n1 - n0) * d
        if along_first:                                 # параметр по t0 от угла (конец отрезка)
            return (w.x * t1.y - w.y * t1.x) / cr
        return (w.x * t0.y - w.y * t0.x) / cr           # параметр по t1 от угла (начало отрезка)

    s_acc = 0.0
    d_rail = rail_side * rail_off * rmean
    for i in range(nseg):
        a, b = P[i], P[(i + 1) % nP]
        Ls = (b - a).length
        t = (b - a) / Ls
        n = _left(t)
        put(a, t, n, 0.0, s_acc, rc[i])                  # кол на начальном углу
        r_end = rc[(i + 1) % nP]
        runs = [(rc[i], Ls - r_end)]
        gate_cut = None
        if gate is not None and int(gate[0]) == i:
            c, gw = float(gate[1]) * Ls, float(gate[2])
            pr = (rng.uniform(*post_r), rng.uniform(*post_r))
            c = min(max(c, rc[i] + 2 * pr[0] + gw / 2), Ls - r_end - 2 * pr[1] - gw / 2)   # столбы — в пределах отрезка
            runs = [(rc[i], c - gw / 2 - 2 * pr[0]), (c + gw / 2 + 2 * pr[1], Ls - r_end)]
            gate_cut = (c - gw / 2 - pr[0], c + gw / 2 + pr[1])
            out["gate_m"] = gw
        for k_run, (lo, hi) in enumerate(runs):
            for sp, rr in fill(lo, hi):
                put(a, t, n, sp, s_acc + sp, rr)
            if gate_cut is not None and k_run == 0:      # столбы ворот — между отрезками кольев
                put(a, t, n, gate_cut[0], s_acc + gate_cut[0], pr[0], "post")
                put(a, t, n, gate_cut[1], s_acc + gate_cut[1], pr[1], "post")
        if not closed and i == nseg - 1:
            put(a, t, n, Ls, s_acc + Ls, rc[-1])         # кол на конце тына
        if rail:                                         # жердь: куски по 3,6–5,2 м внахлёст
            s0, s1 = 0.0, Ls
            if closed or i > 0:
                tp = (a - P[(i - 1) % nP]).normalized()
                s0 = corner_param(tp, _left(tp), t, n, d_rail, False) - 0.05
            if closed or i < nseg - 1:
                tn = (P[(i + 2) % nP] - b).normalized()
                s1 = Ls + corner_param(t, n, tn, _left(tn), d_rail, True) + 0.05
            spans = [(s0, s1)] if gate_cut is None else [(s0, gate_cut[0]), (gate_cut[1], s1)]
            for q0, q1 in spans:
                Lr = q1 - q0
                if Lr < 0.4:
                    continue
                npc = max(1, int(round(Lr / rng.uniform(*rail_len))))
                edges = [q0 + Lr * k / npc for k in range(npc + 1)]
                for k in range(npc):
                    pa = edges[k] - (0.14 if k > 0 else 0.0)
                    pb = edges[k + 1] + (0.14 if k < npc - 1 else 0.0)
                    z = z_rail + (0.022 if k % 2 else -0.022) * (npc > 1) + rng.uniform(-0.01, 0.01)
                    ends = []
                    for sp in (pa, pb):                  # жердь идёт за плавным наклоном кольев
                        off = d_rail + (0.008 if k % 2 else 0.0) * rail_side \
                            + (z + bury) * math.tan(lean_perp(s_acc + sp))
                        q = a + t * sp + n * off
                        ends.append((q.x, q.y, z))
                    side = g.mixs(g.mixs(light, dark, rng.uniform(0.25, 0.5)), GRAY, 0.30)
                    f0 = len(mb.F)
                    g.add_log(mb, ends[0], ends[1], rng.uniform(*rail_r), rng, segs=8, profile=LOG_PROFILE,
                              mids=((pb - pa) / 2,), taper=0.06, wobble=0.01, sag=0.012, lump=0.025,
                              col_side=side, col_end=g.mixs(g.mixs(end, GRAY, 0.3), side, 0.3),
                              col_heart=g.mixs(dark, end, 0.45), col_ring=g.mixs(dark, end, 0.35),
                              cap_rings=0, dome=0.01)
                    vols.append(_orient(mb, f0))
                    out["rails"] += 1
                    mb.cur += 1
        s_acc += Ls
    out["length_m"] = round(s_acc, 3)
    out["tops_m"] = [round(min(tops), 3), round(max(tops), 3)]
    out["min_volume_m3"] = round(min(vols), 6)
    return out


# ---------------------------------------------------------------- мостовая
def _plaha(mb, cen, ax, ex, R, cc, zc, us, jit, cols, heart, slants, ch=0.014, dome=0.01):
    """Плаха — половинка бревна радиуса R плоской стороной вверх; раскол на cc выше оси бревна (zc),
    cc < 0 — чуть тоньше половины. cen — середина на земле, ax — ось плахи (поперёк улицы), ex — поперёк
    плахи (вдоль улицы). us — места колец вдоль оси (крайние — торцы, ужаты: торец скруглён), jit — (dw, dx, dz)
    каждого кольца (неровный край), cols — (верх, торец) каждого кольца, slants — косина двух торцов.
    Сечение: два угла верха с фаской ch, плечи, три точки дуги. Возвращает объём, м³."""
    f0 = len(mb.F)
    thr = math.asin(max(-0.8, min(0.8, cc / R)))
    hw = R * math.cos(thr)
    zt = zc + cc
    d = ch / R
    span = math.pi + 2 * thr - 2 * d
    angs = [thr - d - k * span / 4 for k in range(5)]
    base = [(hw - ch, zt), (-(hw - ch), zt)] + [(R * math.cos(q), zc + R * math.sin(q)) for q in reversed(angs)]
    qv = [(math.pi + 2 * thr) / TAU, 0.0] + [(d + k * span / 4) / TAU for k in range(5)]
    zmid = 0.5 * (zt + zc - R)
    m, n = len(base), len(us)
    rings, E = [], []
    for i, u in enumerate(us):
        dw, dx, dz = jit[i]
        top, endc = cols[i]
        sl = slants[0] if i <= 1 else (slants[1] if i >= n - 2 else 0.0)
        ring, ee = [], []
        for j, (e, z) in enumerate(base):
            e, z = e * (1 + dw) + dx, z + dz
            if i in (0, n - 1):
                e, z = e * 0.86, zmid + (z - zmid) * 0.86
                col = endc
            else:
                col = top if j < 2 else g.mixs(top, MUD, 0.65 if j in (2, m - 1) else 0.75)   # в щелях земля
            ring.append(mb.v(cen + ax * (u + sl * e) + ex * e + Vector((0.0, 0.0, z)), col))
            ee.append(e)
        rings.append(ring)
        E.append(ee)
    u0, offb = mb.r(), 0.8 * mb.r()
    Ub = lambda u: u0 + u / wt.T_BOARD                                     # noqa: E731
    Vb = lambda e: 1.0 - wt.board_v(min(wt.W_BOARD, max(0.0, e + hw + offb)))  # noqa: E731
    Ul = lambda u: u0 + u / wt.T_LOG                                       # noqa: E731
    Vl = lambda q: 1.0 - wt.log_v(q)                                       # noqa: E731
    for i in range(n - 1):
        A, B = rings[i], rings[i + 1]
        ua, ub = us[i], us[i + 1]
        for j in range(m):
            k = (j + 1) % m
            if j == 0:      # верх — плоский, полоса досок: волокно вдоль плахи
                mb.f(A[0], A[1], B[1], B[0], smooth=False,
                     uv=((Ub(ua), Vb(E[i][0])), (Ub(ua), Vb(E[i][1])), (Ub(ub), Vb(E[i + 1][1])), (Ub(ub), Vb(E[i + 1][0]))))
            else:           # фаски и дуга — гладкие, полоса брёвен
                mb.f(A[j], A[k], B[k], B[j],
                     uv=((Ul(ua), Vl(qv[j])), (Ul(ua), Vl(qv[j + 1] if k else qv[0])),
                         (Ul(ub), Vl(qv[j + 1] if k else qv[0])), (Ul(ub), Vl(qv[j]))))

    def cap(ri, sign):
        Rg = rings[ri]
        c = Vector((0.0, 0.0, 0.0))
        for vi in Rg:
            c += mb.V[vi]
        c = c / len(Rg) + ax * (sign * dome)
        cv = mb.v(c, heart)
        dk, rot = int(mb.r() * 4) % 4, mb.r() * TAU
        cr_, sr_ = math.cos(rot), math.sin(rot)
        dcx, dcy = wt.disc_center(dk)
        rref = R * 1.12

        def tuv(idx):
            res = []
            for vi in idx:
                dv = mb.V[vi] - c
                x, y = dv.dot(ex), dv.z
                res.append((dcx + (x * cr_ - y * sr_) / rref * wt.R_DISC,
                            1.0 - (dcy + (x * sr_ + y * cr_) / rref * wt.R_DISC)))
            return res

        for j in range(m):
            k = (j + 1) % m
            tri = (cv, Rg[k], Rg[j]) if sign < 0 else (cv, Rg[j], Rg[k])
            mb.f(*tri, uv=tuv(tri))

    cap(0, -1)
    cap(n - 1, +1)
    return _orient(mb, f0)


WORN = (0.70, 0.66, 0.60)             # вытертое дерево посередине мостовой: светлее и серее


def add_mostovaya(mb, pts, rng, width=2.2, smooth=True, closed=False, deck=0.18, plaha_r=(0.095, 0.12),
                  dl=0.08, yaw=1.2, lag_r=(0.09, 0.11), lag_len=(3.2, 4.8), lag_in=0.32, lag_out=0.12,
                  ch=0.014, segs=8):
    """Мостовая по осевой линии pts [(x, y), ...] (smooth — гладкая кривая через точки, иначе ломаная).
    Три лаги вдоль (брёвна радиуса lag_r встык, крайние в lag_in от края настила, концы выходят на lag_out);
    поперёк — плахи из брёвен радиуса plaha_r, длиной width ± dl, вплотную, с поворотом до ±yaw°.
    deck — верх настила над землёй у средней плахи, м. Возвращает dict(lags, plahi, length_m, width_m,
    deck_top_m, min_volume_m3)."""
    light, dark, end = _wood()
    path = Path(pts, closed=closed, smooth=smooth)
    L, hw = path.L, width / 2
    seat = 0.012                                       # плаха чуть просела на лагах
    r_mid = 0.5 * (plaha_r[0] + plaha_r[1])
    lag_top = deck - r_mid + seat                      # верх лаг: настил кладут на выровненные лаги
    vols, out = [], dict(lags=0, plahi=0)
    for off in (-(hw - lag_in), 0.0, hw - lag_in):     # лаги: брёвна по 3,2–4,8 м встык, стыки вразбежку
        s, first = -lag_out, True
        while s < L + lag_out - 0.3:
            ln = rng.uniform(*lag_len) * (rng.uniform(0.35, 1.0) if first else 1.0)
            first = False
            s1 = s + ln
            if s1 > L + lag_out - 0.8:
                s1 = L + lag_out
            rl = rng.uniform(*lag_r)
            ends = []
            for sp in (s, s1):
                q = path.at(sp) + _left(path.tan(sp)) * off
                ends.append((q.x, q.y, lag_top - rl))
            side = g.mixs(g.mixs(g.mixs(light, dark, rng.uniform(0.45, 0.75)), GRAY, 0.2), MUD, 0.25)
            f0 = len(mb.F)
            g.add_log(mb, ends[0], ends[1], rl, rng, segs=segs, profile=LOG_PROFILE, mids=(), taper=0.05,
                      wobble=0.008, sag=0.0, lump=0.025, col_side=side,
                      col_end=g.mixs(g.mixs(end, dark, 0.4), MUD, 0.2), col_heart=g.mixs(dark, end, 0.3),
                      col_ring=g.mixs(dark, end, 0.25), cap_rings=0, dome=0.01)
            vols.append(_orient(mb, f0))
            out["lags"] += 1
            mb.cur += 1
            s = s1 + 0.02
    # плахи: вдоль линии, у внутреннего края кривой вплотную
    tops, s_prev, w_prev = [], None, 0.0
    while True:
        R = rng.uniform(*plaha_r)
        cc = R * rng.uniform(-0.14, 0.04)
        w = 2 * R * (math.cos(math.asin(cc / R)) if cc <= 0 else 1.0)
        if s_prev is None:
            sc = 0.004 + w / 2
        else:
            sc = s_prev + (w_prev / 2 + w / 2) / max(0.75, 1.0 - hw * path.kappa(s_prev)) + rng.uniform(0.004, 0.016)
        if sc + w / 2 > L - 0.002:
            break
        t = path.tan(sc)
        nn = _left(t)
        yw = math.radians(rng.uniform(-yaw, yaw))
        ax = nn * math.cos(yw) + t * math.sin(yw)
        ex = t * math.cos(yw) - nn * math.sin(yw)
        Lt = width + rng.uniform(-dl, dl)
        shift = rng.uniform(-0.035, 0.035)
        cen = path.at(sc) + nn * shift
        zc = lag_top - seat + R + rng.uniform(-0.008, 0.006)      # плахи легли не вровень — стыки видны
        us = [-Lt / 2, -Lt / 2 + 0.05, -width / 4, 0.0, width / 4, Lt / 2 - 0.05, Lt / 2]
        jit = [(rng.uniform(-0.03, 0.03), rng.uniform(-0.004, 0.004), rng.uniform(-0.003, 0.003)) for _ in us]
        jit[0], jit[-1] = jit[1], jit[-2]               # торец — по соседнему кольцу
        top = g.mixs(g.mixs(light, dark, rng.uniform(0.25, 0.70)), GRAY, rng.uniform(0.15, 0.38))
        top = g.mixs(top, EARTH, rng.uniform(0.0, 0.25))            # земля въелась
        endc = g.mixs(g.mixs(end, dark, rng.uniform(0.3, 0.5)), GRAY, 0.2)
        cols = []
        for u in us:
            ue = min(1.0, abs(u + shift) / hw)
            c = g.mixs(top, EARTH, 0.28 * ue ** 3)                 # у краёв улицы грязнее
            wear = math.exp(-((u + shift) / (0.28 * width)) ** 2)  # посередине ходят и ездят: вытерто до серого
            c = g.mixs(c, WORN, 0.34 * wear)
            cols.append((c, endc))
        vols.append(_plaha(mb, cen, ax, ex, R, cc, zc, us, jit, cols, g.mixs(endc, dark, 0.35),
                           (rng.uniform(-0.15, 0.15), rng.uniform(-0.15, 0.15)), ch=ch))
        tops.append(zc + cc)
        out["plahi"] += 1
        mb.cur += 1
        s_prev, w_prev = sc, w
    out.update(length_m=round(L, 3), width_m=width,
               deck_top_m=[round(min(tops), 3), round(max(tops), 3)] if tops else None,
               min_volume_m3=round(min(vols), 6))
    return out
