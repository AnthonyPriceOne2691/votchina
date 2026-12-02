"""Лесорубы — три варианта по разведке 7 — 01 (§2 «Лесорубы», сводка): участок 2×2 клетки, 6×6 м.

Признак с камеры у всех: колода с топором и штабель брёвен у входа, светлая щепа на бурой земле; у изб — волоковые окна
во фронтоне к камере или на запад: топили по-чёрному, дым выходил через окна (слово владельца 30.11). Лес на избу лесоруба тоньше, чем на избу-образец (9–10 венцов вместо 8 на ту же высоту).
- А — изба в один сруб с поленницей (вывод разведки): малая изба 5×4,4 м, крыльцо со ступенями-колодами,
  поленница у передней стены, штабель брёвен на подкладках;
- Б — изба с клетью для снасти (реконструкция): изба, сени-проход и клеть под одной кровлей, короткий тын сбоку;
  под участок 2×2 изба и клеть уже, чем в разведке, сени — посередине;
- В — лесная избушка у вырубки (поздняя аналогия): сруб 3×3 м фронтоном к камере, низкая кровля из драни, пни.
Здесь же общее для служб волны 1 (плотницкий двор и гумно берут отсюда): бревно и доска со счётом объёма, штабель
брёвен, поленница, колода с топором, щепа, пни, тын, волоковое окно, дымник (не зовём), тёмный проём, створки, тело вращения (снопы, ток).
"""
import math

from mathutils import Vector

import vgeo as g
import vpiles
import vsrub
import woodtex as wt

NAME = "лесорубы"
LOT = (9.0, 6.0)      # 3×2 клетки (механика 12, «Размеры по физике», 30.11): штабель до 20 брёвен по 6 м с проходом
CHOSEN = 1            # выбран владельцем 30.11; по умолчанию для стройки (bld_game.py)

TAU = 2 * math.pi
LIGHT, DARK, END = g.hexs(g.PAL["wood_light"]), g.hexs(g.PAL["wood_dark"]), g.hexs(g.PAL["end_grain"])
INTER = g.hexs(g.PAL["interior"])
BARK = g.mixs(DARK, (0.38, 0.33, 0.28), 0.40)       # кора сосны и ели: серо-бурая, темнее тёсаного бревна
FRESH = g.mixs(END, LIGHT, 0.30)                    # свежее колотое и тёсаное дерево — светлее брёвен
GREY = g.mixs(g.mixs(LIGHT, DARK, 0.45), (0.62, 0.60, 0.56), 0.35)   # выветренные жерди и колья
CHIP = g.mixs(END, (0.90, 0.84, 0.70), 0.35)        # щепа
IRON = g.hexs("#47433F")


# ---------------------------------------------------------------- общее для служб волны 1
def new_info():
    return dict(logs=0, boards=0, log_m=0.0, vol_est=0.0)


def merge(dst, *srcs):
    """Сложить счёт кусков и оценку объёма (для сверки объёма у сборщика)."""
    for s in srcs:
        for k in ("logs", "boards", "log_m", "vol_est", "posts", "stulya", "vymostka_planks"):
            if s.get(k):
                dst[k] = dst.get(k, 0) + s[k]
    dst["log_m"] = round(dst.get("log_m", 0.0), 2)
    return dst


def _start(mb):
    """Стройка по кускам (bld_game.py, buildings.py): у сетки со списком mb.rec каждое бревно и доска — свой кусок."""
    rec = getattr(mb, "rec", None)
    if rec is not None:
        mb.cur = len(rec)
    return len(mb.V)


def _note(mb, info, kind, n0, **kw):
    rec = getattr(mb, "rec", None)
    if rec is not None and len(mb.V) > n0:
        rec.append(dict(role=info.get("_role", "?"), kind=kind, v0=n0, v1=len(mb.V), **kw))


def role(info, name):
    """Стадия стройки для следующих кусков (как info["_role"] у vsrub)."""
    info["_role"] = name
    return info


def goods(props, wood):
    """Сетка вещей двора — штабели, поленницы, щепа, снопы, колоды: они видны у готовой постройки, это не стройка.
    В превью (buildings.py) props.wood — сама сетка дерева, в игре (bld_game.py) — дерево предметов (props GLB)."""
    w = getattr(props, "wood", None)
    return w if w is not None else wood


def blog(mb, info, rng, p0, p1, r, side=None, end=None, segs=10, mids=(), sag=0.0, taper=0.05, lump=0.025,
         rings=0, wobble=0.012):
    """Бревно в mb со счётом в info, как у сруба: брёвна, погонные метры, объём по многограннику сечения (как vsrub._kit)."""
    side = side if side is not None else g.mixs(LIGHT, DARK, rng.uniform(0.1, 0.4))
    end = end if end is not None else END
    n0 = _start(mb)
    g.add_log(mb, p0, p1, r, rng, segs=segs, profile=vsrub.PROFILE, mids=mids, wobble=wobble, lump=lump,
              taper=taper, sag=sag, col_side=side, col_end=end, col_heart=g.mixs(DARK, end, 0.45),
              col_ring=g.mixs(DARK, end, 0.35), cap_rings=rings, dome=0.012)
    L = (Vector(p1) - Vector(p0)).length
    info["logs"] += 1
    info["log_m"] += L
    info["vol_est"] += 0.5 * segs * math.sin(TAU / segs) * r * r * L
    _note(mb, info, "log", n0, L=L, r=r)
    return L


def bboard(mb, info, center, ex, ey, ez, hx, hy, hz, col, c=0.012, side=None, nw=1):
    """Доска (ex × ey = ez) со счётом в info."""
    n0 = _start(mb)
    g.add_board(mb, Vector(center), ex, ey, ez, hx, hy, hz, c, col,
                side if side is not None else g.mixs(col, DARK, 0.4), nw=nw)
    info["boards"] += 1
    info["vol_est"] += 8 * hx * hy * hz
    _note(mb, info, "board", n0, area=4 * hx * hy, t=2 * hz)


def plate(mb, info, center, n, hw, hh, col, th=0.02):
    """Тонкая пластина лицом по n: тёмный проём за створками или окном. hw — полуширина, hh — полувысота."""
    n = Vector(n).normalized()
    up = Vector((0.0, 0.0, 1.0))
    bboard(mb, info, center, up.cross(n), up, n, hw, hh, th, col, c=0.004, side=col)


def lathe(mb, rng, base, axis, prof, cols, segs=10, bump=0.0):
    """Тело вращения (сноп, кладь, ток): prof — [(радиус, высота по оси)] снизу вверх, радиус 0 — вершина;
    cols — цвет каждого кольца; bump — неровность края. Сетка замкнута, грани наружу; развёртка как у бревна
    (U — вдоль оси, V — по кругу): в сетке дерева лист даёт волокна вдоль стеблей. Возвращает оценку объёма."""
    a = Vector(axis).normalized()
    ref = Vector((0, 0, 1)) if abs(a.z) < 0.9 else Vector((1, 0, 0))
    u = ref.cross(a).normalized()
    v = a.cross(u)
    ph = [rng.uniform(0, TAU) for _ in range(2)]
    b = Vector(base)
    u0 = mb.r()
    vq = [1.0 - wt.log_v(j / segs) for j in range(segs + 1)]
    U = [u0 + h / wt.T_LOG for _, h in prof]
    rings = []
    for i, ((rr, h), col) in enumerate(zip(prof, cols)):
        c = b + a * h
        if rr <= 1e-6:
            rings.append([mb.v(c, col)])
            continue
        ring = []
        for j in range(segs):
            th = TAU * j / segs
            f = 1 + bump * (math.sin(3 * th + ph[0] + 1.3 * i) + 0.5 * math.sin(5 * th + ph[1] + 0.7 * i)) / 1.5
            ring.append(mb.v(c + (u * math.cos(th) + v * math.sin(th)) * (rr * f), col))
        rings.append(ring)
    if len(rings[0]) > 1:
        cv = mb.v(b, cols[0])
        for j in range(segs):
            mb.f(cv, rings[0][(j + 1) % segs], rings[0][j], uv=((U[0], 0.5), (U[0] + 0.02, vq[j + 1]), (U[0] + 0.02, vq[j])))
    for i, (A, B) in enumerate(zip(rings, rings[1:])):
        ua, ub = U[i], U[i + 1]
        for j in range(segs):
            k = (j + 1) % segs
            vm = (vq[j] + vq[j + 1]) / 2
            if len(A) == 1:
                mb.f(A[0], B[k], B[j], uv=((ua, vm), (ub, vq[j + 1]), (ub, vq[j])))
            elif len(B) == 1:
                mb.f(A[j], A[k], B[0], uv=((ua, vq[j]), (ua, vq[j + 1]), (ub, vm)))
            else:
                mb.f(A[j], A[k], B[k], B[j], uv=((ua, vq[j]), (ua, vq[j + 1]), (ub, vq[j + 1]), (ub, vq[j])))
    if len(rings[-1]) > 1:
        cv = mb.v(b + a * prof[-1][1], cols[-1])
        for j in range(segs):
            mb.f(cv, rings[-1][j], rings[-1][(j + 1) % segs], uv=((U[-1], 0.5), (U[-1] - 0.02, vq[j]), (U[-1] - 0.02, vq[j + 1])))
    fac = segs / TAU * math.sin(TAU / segs)
    return fac * sum(math.pi / 3 * (h1 - h0) * (r0 * r0 + r0 * r1 + r1 * r1)
                     for (r0, h0), (r1, h1) in zip(prof, prof[1:]))


def wlathe(wood, info, rng, base, axis, prof, cols, segs=10, bump=0.0):
    """Тело вращения в сетке дерева (лист даёт рисунок стеблей) со счётом объёма по профилю."""
    n0 = _start(wood)
    info["vol_est"] += lathe(wood, rng, base, axis, prof, cols, segs, bump)
    _note(wood, info, "board", n0, area=0.0, t=0.0)


def patch(mb, rng, cx, cy, rx, ry, col, z0=-0.01, h=0.022, segs=20, bump=0.10):
    """Плоское пятно на земле (щепа, ток, насыпь): неровный овал rx × ry."""
    n0 = len(mb.V)
    lathe(mb, rng, (0.0, 0.0, z0), (0, 0, 1), [(1.0, 0.0), (0.97, h)], [col, col], segs=segs, bump=bump)
    for p in mb.V[n0:]:
        p.x, p.y = cx + p.x * rx, cy + p.y * ry


def chips(mb, info, rng, cx, cy, rx, ry, n=10):
    """Щепки поверх пятна щепы: мелкие светлые пластины враскид, в сетке дерева — с волокном."""
    pi = role(info, "chips")
    for _ in range(n):
        a, q = rng.uniform(0, TAU), math.sqrt(rng.random())
        yaw = rng.uniform(0, TAU)
        ex, ey = (math.cos(yaw), math.sin(yaw), 0.0), (-math.sin(yaw), math.cos(yaw), 0.0)
        col = g.mixs(CHIP, DARK, rng.uniform(0.0, 0.25))
        bboard(mb, pi, (cx + rx * q * math.cos(a), cy + ry * q * math.sin(a), 0.021), ex, ey, (0, 0, 1),
               rng.uniform(0.05, 0.11), rng.uniform(0.025, 0.045), 0.008, col, c=0.003)


def koloda(wood, props, info, rng, x, y, r=0.24, h=0.55):
    """Колода для колки дров, в торце — топор: лезвие в дереве, топорище наружу и вверх."""
    role(info, "koloda")
    blog(wood, info, rng, (x, y, -0.05), (x, y, h), r, side=g.mixs(BARK, DARK, rng.uniform(0.0, 0.3)), segs=12,
         rings=2, taper=0.02, lump=0.03)
    pi = new_info()
    d = Vector((0.55, -0.35, 0.76)).normalized()
    hd = Vector((d.x, d.y, 0.0)).normalized()
    head = Vector((x + 0.03, y - 0.02, h + 0.03))
    up = Vector((0.0, 0.0, 1.0))
    bboard(props, pi, head, hd, up, hd.cross(up), 0.09, 0.055, 0.016, IRON, c=0.004)
    blog(wood, info, rng, head + d * 0.03, head + d * 0.62, 0.02, side=g.mixs(LIGHT, END, 0.3), segs=6, taper=0.0,
         lump=0.0, wobble=0.0)


def log_stack(wood, info, rng, c, L, along=(1.0, 0.0), rows=(4, 3, 2), r=0.13, jit=0.12, parts=None):
    """Штабель брёвен на подкладках: брёвна в коре вдоль along длиной L, ряды пирамидой, торцы светлые; jit — разброс
    концов брёвен, м (у штабеля во весь участок — малый: концы не выходят за участок)."""
    role(info, "stack")
    ax = Vector((along[0], along[1], 0.0)).normalized()
    cr = Vector((-ax.y, ax.x, 0.0))
    c = Vector((c[0], c[1], 0.0))
    rs = 0.08
    wdt = rows[0] * 2 * r * 1.04 + 0.3
    for t in (-L / 2 + 0.45, L / 2 - 0.45):
        p = c + ax * t + Vector((0, 0, rs - 0.04))
        blog(wood, info, rng, p - cr * (wdt / 2), p + cr * (wdt / 2), rs, side=g.mixs(GREY, DARK, 0.3), segs=8)
    zs = 2 * rs - 0.04
    for i, nrow in enumerate(rows):
        z = zs + r + i * 2 * r * 0.87
        for k in range(nrow):
            off = (k - (nrow - 1) / 2) * 2 * r * 1.04
            j0, j1 = rng.uniform(-jit, jit), rng.uniform(-jit, jit)
            p0 = c + cr * off + ax * (-L / 2 + j0)
            p1 = c + cr * off + ax * (L / 2 + j1)
            v0 = len(wood.V)
            blog(wood, info, rng, (p0.x, p0.y, z), (p1.x, p1.y, z), r * rng.uniform(0.9, 1.08),
                 side=g.mixs(BARK, DARK, rng.uniform(0.0, 0.35)), segs=10, mids=[L / 2])
            if parts is not None:                                     # куски для vpiles.load_check (ноша по данным)
                parts.append(dict(kind="log", slot=0, v0=v0, v1=len(wood.V)))
    return zs + (len(rows) - 1) * 2 * r * 0.87 + 2 * r


def polennitsa(wood, info, rng, x0, x1, y0, depth=0.5, h=0.95, r=0.085):
    """Поленница вдоль X: поленья осью по Y (торцы к камере), ряды вперевязку, по концам колья."""
    role(info, "woodpile")
    rows = int((h - r) / (2 * r * 0.87)) + 1
    for i in range(rows):
        z = r + i * 2 * r * 0.87
        x = x0 + r + (r if i % 2 else 0.0)
        while x < x1 - r * 0.8:
            dl = rng.uniform(-0.05, 0.05)
            blog(wood, info, rng, (x, y0 + dl, z), (x, y0 + depth + dl, z), r * rng.uniform(0.85, 1.1),
                 side=g.mixs(BARK, LIGHT, rng.uniform(0.0, 0.35)), segs=6, taper=0.0, lump=0.04)
            x += 2 * r * 1.02
    for x in (x0 - 0.03, x1 + 0.03):
        blog(wood, info, rng, (x, y0 + depth / 2, -0.3), (x, y0 + depth / 2 + 0.02, h + 0.15), 0.045, side=GREY,
             segs=6)


def stump(wood, info, rng, x, y, r=None, h=None):
    """Пень: короткий кругляк в коре, торец светлый с кольцами."""
    role(info, "stump")
    r = r or rng.uniform(0.15, 0.24)
    h = h or rng.uniform(0.22, 0.42)
    blog(wood, info, rng, (x, y, -0.08), (x + rng.uniform(-0.03, 0.03), y + rng.uniform(-0.03, 0.03), h), r,
         side=g.mixs(BARK, DARK, rng.uniform(0.1, 0.4)), end=g.mixs(END, LIGHT, 0.25), segs=10, rings=2, taper=0.12,
         lump=0.05)


def tyn(wood, info, rng, p0, p1, h=1.9, r=0.08, pole_side=1):
    """Тын: брёвна 14–17 см стоймя вплотную, вкопаны на 0,6 м, поверху жердь (разведка 7 — 01, НС)."""
    role(info, "fence")
    a, b = Vector((p0[0], p0[1], 0.0)), Vector((p1[0], p1[1], 0.0))
    L = (b - a).length
    d = (b - a) / L
    n = max(2, int(L / (2 * r * 1.02)))
    for i in range(n):
        p = a + d * ((i + 0.5) * L / n)
        blog(wood, info, rng, (p.x, p.y, -0.6), (p.x, p.y, h + rng.uniform(-0.08, 0.08)), r * rng.uniform(0.88, 1.06),
             side=g.mixs(GREY, DARK, rng.uniform(0.0, 0.4)), segs=8, taper=0.08)
    nn = Vector((-d.y, d.x, 0.0)) * pole_side * (r + 0.04)
    q0, q1 = a + nn - d * 0.1, b + nn + d * 0.1
    blog(wood, info, rng, (q0.x, q0.y, h - 0.25), (q1.x, q1.y, h - 0.25), 0.045, side=GREY, segs=8, sag=0.01)


def dymnik(wood, props, info, rng, G, x, side=-1, ox=0.0, oy=0.0):
    """Дымник — короб из досок на скате у конька, внутри тёмно (изба курная). G — info["geom"] сруба, x — вдоль
    конька от середины сруба, side — скат (−1 — к −Y). Дым геометрией не делаем."""
    p = math.radians(G["pitch"])
    tp, cp = math.tan(p), math.cos(p)
    dcs, hb, th = 0.62, 0.21, 0.035
    zl = lambda d: G["z_ridge_u"] - d * tp      # noqa: E731
    z_bot = zl(dcs + hb) - 0.05
    z_top = zl(dcs - hb) + 0.064 / cp + 0.50
    zc, hzz = (z_bot + z_top) / 2, (z_top - z_bot) / 2
    xs, ys = ox + x, oy + side * dcs
    colb = g.mixs(DARK, LIGHT, rng.uniform(0.15, 0.35))
    for sg in (-1, 1):
        bboard(wood, info, (xs, ys + sg * (hb - th), zc), (-sg, 0, 0), (0, 0, 1), (0, sg, 0), hb, hzz, th, colb, c=0.01)
        bboard(wood, info, (xs + sg * (hb - th), ys, zc), (0, sg, 0), (0, 0, 1), (sg, 0, 0), hb - 2 * th, hzz, th,
               colb, c=0.01)
    bboard(props, new_info(), (xs, ys, z_top - 0.10), (1, 0, 0), (0, 1, 0), (0, 0, 1), hb - 2 * th + 0.005,
           hb - 2 * th + 0.005, 0.01, INTER, c=0.004, side=INTER)


SOOT = g.hexs("#2E2721")


def volok(wood, props, info, rng, G, wall, c, j, w=0.45):
    """Волоковое окно — тёмная щель в одно бревно под потолком, заслонка сдвинута вбок (как окошко izba.py): топили
    по-чёрному, дым шёл через окна (слово владельца 30.11), над окном — копоть на брёвнах. Проём даёт сам сруб:
    в openings — (wall, c, w, j, j, "open"). wall: "x-", "x+" — фронтонная стена, j — её венец; "y-", "y+" — стена
    под стрехой (с камеры её верх закрыт свесом), j — венец. c — от середины сруба вдоль стены; оси — сруба."""
    ox, oy, s, r, ax, ay = G["ox"], G["oy"], G["s"], G["r"], G["ax"], G["ay"]
    if wall.startswith("x"):
        sg = -1.0 if wall == "x-" else 1.0
        n, A = Vector((sg, 0.0, 0.0)), Vector((ox + sg * ax, oy + c, G["z0"] + (j - 0.5) * s))
    else:
        sg = -1.0 if wall == "y-" else 1.0
        n, A = Vector((0.0, sg, 0.0)), Vector((ox + c, oy + sg * ay, G["z0"] + j * s))
    up = Vector((0.0, 0.0, 1.0))
    t = up.cross(n)
    role(info, "window")
    plate(wood, info, A - n * 0.10, n, w / 2 + 0.06, s * 0.46, INTER)   # тёмный проём — кусок окна в сетке дерева
    if getattr(wood, "rec", None):
        wood.rec[-1].update(kind="hole", hole=True)                 # проём, не материал; середина — источник дыма
    col = g.mixs(DARK, LIGHT, rng.uniform(0.2, 0.35))
    bboard(wood, info, A + n * 0.04 - t * (w * 0.30), t, up, n, w * 0.33, s * 0.44, 0.03, col, c=0.01)
    F, soot = A + n * r, g.lin(SOOT)               # копоть: брёвна над окном темнее, кверху слабее
    for i, p in enumerate(wood.V):
        d = p - F
        a, h = abs(d.dot(t)), d.z
        if a < 0.55 and -0.12 < h < 1.2 and abs(d.dot(n)) < 0.35:
            f = 0.55 * (1 - a / 0.55) * (1 - max(h, 0.0) / 1.2)
            wood.C[i] = tuple(x * (1 - f) + y * f for x, y in zip(wood.C[i], soot))


def leaf(wood, info, rng, hinge, d, w, z_lo, z_hi, th=0.04):
    """Створка двери или ворот нараспашку: три плахи от петли по горизонтали d."""
    role(info, "door")
    d = Vector((d[0], d[1], 0.0)).normalized()
    up = Vector((0.0, 0.0, 1.0))
    pw = w / 3
    for i in range(3):
        col = g.mixs(DARK, LIGHT, rng.uniform(0.22, 0.42))
        ctr = Vector(hinge) + d * (pw * (i + 0.5))
        ctr.z = (z_lo + z_hi) / 2
        bboard(wood, info, ctr, d, up, d.cross(up), pw / 2 * 1.02, (z_hi - z_lo) / 2, th, col, c=0.012)


def kozly(wood, info, rng, c, L=2.2, along=(1.0, 0.0), h=0.75, spread=0.42):
    """Козлы для тески: две крестовины из жердей по концам, бревно ложится в развилку; верх жердей — h + 0,18."""
    role(info, "kozly")
    ax = Vector((along[0], along[1], 0.0)).normalized()
    cr = Vector((-ax.y, ax.x, 0.0))
    c = Vector((c[0], c[1], 0.0))
    for t in (-L / 2 + 0.35, L / 2 - 0.35):
        p = c + ax * t
        for s in (-1, 1):
            blog(wood, info, rng, p + cr * (s * spread) + Vector((0, 0, -0.10)), p - cr * (s * 0.20) + Vector((0, 0, h + 0.18)),
                 0.05, side=g.mixs(GREY, DARK, rng.uniform(0.0, 0.3)), segs=8)
    return h + 0.18


def half_log(wood, info, rng, p0, p1, r, za, face=None, up=True, mids=()):
    """Половина бревна, колотая вдоль: плоскость раскола на высоте za, светлая (свежее дерево); up=False — половина
    перевёрнута корой вверх, плоскостью лежит на za."""
    n0 = len(wood.V)
    L = blog(wood, info, rng, (p0[0], p0[1], za), (p1[0], p1[1], za), r, side=g.mixs(BARK, DARK, rng.uniform(0.0, 0.3)),
             segs=12, lump=0.015, wobble=0.0, mids=mids)
    cf = g.lin(face or FRESH)
    for i in range(n0, len(wood.V)):
        if (wood.V[i].z > za - 0.004) if up else (wood.V[i].z < za + 0.004):
            wood.V[i].z = za
            wood.C[i] = cf
    info["vol_est"] -= 0.25 * 12 * math.sin(TAU / 12) * r * r * L


def tes_stack(wood, info, rng, c, L=2.5, along=(1.0, 0.0), n=4, layers=4, w=0.27, t=0.05):
    """Штабель тёса: доски свежие, светлее брёвен, слоями на прокладках, снизу подкладки."""
    role(info, "stack")
    ax = Vector((along[0], along[1], 0.0)).normalized()
    cr = Vector((-ax.y, ax.x, 0.0))
    up = Vector((0.0, 0.0, 1.0))
    c = Vector((c[0], c[1], 0.0))
    half = n * (w + 0.025) / 2
    for tt in (-L / 2 + 0.35, L / 2 - 0.35):
        p = c + ax * tt + Vector((0, 0, 0.05))
        blog(wood, info, rng, p - cr * (half + 0.12), p + cr * (half + 0.12), 0.075, side=g.mixs(GREY, DARK, 0.3),
             segs=8)
    z = 0.12
    for k in range(layers):
        for i in range(n):
            off = (i - (n - 1) / 2) * (w + 0.025)
            q = c + cr * off + ax * rng.uniform(-0.06, 0.06)
            bboard(wood, info, (q.x, q.y, z + t / 2), ax, cr, up, L / 2 * rng.uniform(0.95, 1.0), w / 2, t / 2,
                   g.mixs(FRESH, LIGHT, rng.uniform(0.0, 0.45)), c=0.01)
        z += t
        if k < layers - 1:
            for tt in (-L / 2 + 0.35, 0.0, L / 2 - 0.35):
                p = c + ax * tt
                bboard(wood, info, (p.x, p.y, z + 0.012), cr, -ax, up, half, 0.025, 0.012, g.mixs(GREY, DARK, 0.2),
                       c=0.004)
            z += 0.024
    return z


def porch(rng, mb, info, geom, wall, c, width, depth, z_deck, origin=(0.0, 0.0, 0.0), stair_w=1.0, segs=10, inset=0.0):
    """Крыльцо у двери, как vsrub.porch (площадка из плах вровень с порогом, прогоны, срубец или стулья), но ступени по
    физике (слово владельца 30.11: «всё стоит на опоре»): колода-ступень лежит на земле (низ на 3 см в земле),
    колоды не заходят одна в другую и в площадку; подъём на ступень не выше 0,25 м. Возвращает высоту и выход."""
    log, board, light, dark, end = vsrub._kit(rng, mb, info, (0.0, 0.0, 0.0), segs)
    info["_role"] = "porch"
    n, t, face = vsrub._wall_frame(geom, wall, origin)
    oz = origin[2]
    base = face + t * c - n * inset          # площадка от лица стены: плахи не входят в порог (у vsrub.porch — на 0,1 м)
    P = lambda d, u, z: base + n * d + t * u + Vector((0, 0, z))      # noqa: E731
    npl = max(3, round(depth / 0.24))
    for i in range(npl):
        col = g.mixs(light, dark, rng.uniform(0.15, 0.45))
        board(P(depth * (i + 0.5) / npl, rng.uniform(-0.03, 0.03), z_deck - 0.03), t, n, (0, 0, 1),
              width / 2 + rng.uniform(-0.02, 0.04), depth / npl / 2 * 0.97, 0.03, 0.012, col, g.mixs(col, dark, 0.4))
    rb = 0.11
    zb = z_deck - 0.06 - rb
    nb = max(2, math.ceil(width / 1.4) + 1)
    us = [-width / 2 + 0.15 + (width - 0.30) * i / (nb - 1) for i in range(nb)]
    for u in us:
        log(P(0.05, u, zb), P(depth - 0.05, u, zb), rb, rng.uniform(0.0, 0.35), segs, sag=0.0)
    if zb - rb - oz > 0.25:
        for u in us:
            for d in (0.20, depth - 0.20):
                log(P(d, u, oz - 0.35), P(d, u, zb - rb * 0.6), 0.12 * rng.uniform(0.92, 1.08),
                    rng.uniform(0.2, 0.5), segs, sag=0.0)
    else:
        for d in (0.22, depth - 0.20):
            log(P(d, -width / 2 + 0.02, zb - 0.20), P(d, width / 2 - 0.02, zb - 0.20), 0.13,
                rng.uniform(0.0, 0.35), segs, sag=0.0)
    nst = max(1, math.ceil((z_deck - oz) / 0.25) - 1)
    rise = (z_deck - oz) / (nst + 1)
    d, prev, tops = depth, 0.0, []
    for i in range(nst):
        zt = z_deck - rise * (i + 1)
        rs = (zt - oz + 0.03) / 2                     # низ колоды — на 3 см в земле: лежит на земле
        d += prev + rs + 0.01
        hl = stair_w / 2 - 0.04 * i
        log(P(d, -hl, zt - rs), P(d, hl, zt - rs), rs, rng.uniform(0.0, 0.35), segs, profile=((0.0, 0.92), (0.05, 1.0)),
            sag=0.0)
        prev = rs
        tops.append(round(zt - oz, 3))
    info["porch"] = dict(deck_m=round(z_deck - oz, 3), steps=nst, step_tops=tops, out_m=round(d + prev + 0.1, 2))
    return info["porch"]


def trestles(wood, info, rng, pts, along=(1.0, 0.0), R=0.17, alpha=30.0, zc=0.55, rl=0.05):
    """Козлы-крестовины по точкам pts на линии бревна (along): две жерди скрещены на высоте zc, бревно радиуса R
    лежит в развилке и касается обеих жердей (физика: «всё стоит на опоре», «ничто не проходит сквозь другое»).
    Возвращает высоту оси бревна — у половины бревна это плоскость раскола."""
    role(info, "kozly")
    ax = Vector((along[0], along[1], 0.0)).normalized()
    cr = Vector((-ax.y, ax.x, 0.0))
    a = math.radians(alpha)
    spread = (zc + 0.10) * math.tan(a)
    lt = (R + rl) / math.tan(a) + 0.10               # жердь выше касания на 10 см
    top_z, top_o = zc + lt * math.cos(a), lt * math.sin(a)
    for (x, y) in pts:
        p = Vector((x, y, 0.0))
        for s in (-1, 1):
            blog(wood, info, rng, p + cr * (s * spread) + Vector((0, 0, -0.10)),
                 p - cr * (s * top_o) + Vector((0, 0, top_z)), rl, side=g.mixs(GREY, DARK, rng.uniform(0.0, 0.3)),
                 segs=8, taper=0.0, lump=0.0, wobble=0.0)
    return zc + (R + rl) / math.sin(a)


# ---------------------------------------------------------------- варианты
def v_izba_s_polennitsey(rng, wood, props):
    # участок 9×6 (механика 12, «Размеры по физике», 30.11): изба слева, штабель до 20 брёвен по 6 м справа вдоль
    # участка, проход между ними не уже 0,8 м
    W, D, ox, oy = 5.0, 4.4, -1.55, 0.35
    o = (ox, oy, 0.0)
    win = [("x-", c, 0.45, 7, 7, "open") for c in (-0.9, 0.9)]          # волоковые окна в западном фронтоне
    win2 = ("y-", 1.35, 0.45, 7, 7, "open")      # и под стрехой на передней стене, к камере: жильё видно при любом угле
    info = vsrub.srub(rng, wood, W, D, height=2.3, courses=9, pitch=40.0, eave=0.5, gable_over=0.45,
                      openings=[("y-", 0.0, 0.9, 2, 7)] + win + [win2], origin=o)
    G = info["geom"]
    face_y = oy - (G["ay"] + G["r"])
    z_sill = G["z0"] + G["s"] + G["r"] - 0.01                   # дверь со второго венца: пол поднят
    porch(rng, wood, info, G, "y-", 0.0, 1.5, 0.5, z_sill, origin=o, stair_w=1.1)    # вглубь 6 м с крыльцом
    ex = new_info()
    for op in win + [win2]:
        volok(wood, props, ex, rng, G, op[0], op[1], op[3], op[2])
    gw = goods(props, wood)                                     # вещи двора: у готовой постройки
    polennitsa(gw, ex, rng, ox - 2.05, ox - 0.95, face_y - 0.58, depth=0.5, h=0.95)   # не в концах брёвен фронтона
    xs, L = 3.35, vpiles.LOG_L          # бревно — ноша из goods.json (6 м): концы за участком до 7 см (выступ до 0,7)
    lparts = []
    top = log_stack(gw, ex, rng, (xs, 0.0), L, along=(0.0, 1.0), rows=(6, 5, 4, 3, 2), r=0.13, jit=0.02, parts=lparts)
    koloda(gw, props, ex, rng, -0.1, face_y - 0.62)
    patch(props, rng, 0.0, face_y - 0.6, 0.72, 0.5, CHIP)
    chips(gw, ex, rng, 0.0, face_y - 0.6, 0.66, 0.45, n=10)
    tot = merge(new_info(), info, ex)
    hw = (6 * 2 * 0.13 * 1.04 + 0.3) / 2
    tot.update(ridge_m=info["ridge_m"], wall_top_m=info["wall_top_m"], porch=info["porch"], geom=G, srubs=[G],
               yard=[dict(kind="штабель брёвен", rect=(xs - hw, xs + hw, -L / 2, L / 2), along="y")],
               loads=[dict(kind="штабель брёвен", parts=lparts)])
    tot["facts"] = ("изба 5×4,4 м, 9 венцов на 2,3 м, конёк %.1f м, тёс, волоковые окна во фронтоне и на передней "
                    "стене; поленница 1,4 м, штабель из 20 брёвен по 6 м высотой %.1f м, колода с топором"
                    % (info["ridge_m"], top))
    tot["figure"] = (ox + 1.15, face_y - 1.05, -25.0)
    return tot


def v_izba_s_kletyu(rng, wood, props):
    Wi, Ws, Wk, D, oy, xc = 2.7, 1.4, 1.9, 4.4, 0.6, 0.25     # изба, сени, клеть; сени — вход, у середины
    n, pitch, go = 10, 40.0, 0.45
    kw = dict(height=2.3, courses=n, pitch=pitch, eave=0.5, gable_over=go, segs=10, cover=False)
    xi, xk = xc - Ws / 2 - Wi / 2, xc + Ws / 2 + Wk / 2
    win = [("x-", c, 0.45, 8, 8, "open") for c in (-0.85, 0.85)]        # волоковые окна в западном фронтоне избы
    i1 = vsrub.srub(rng, wood, Wi, D, origin=(xi, oy, 0.0), frontons=("x-",), protrude_x=(0.30, 0.0),
                    openings=[("x+", 0.0, 0.8, 2, 8)] + win, **kw)
    i2 = vsrub.srub(rng, wood, Wk, D, origin=(xk, oy, 0.0), frontons=("x+",), protrude_x=(0.0, 0.30),
                    openings=[("x-", 0.0, 0.8, 2, 8)], **kw)
    G = i1["geom"]
    ex = new_info()
    log, board, light, dark, end = vsrub._kit(rng, wood, ex, (0.0, oy, 0.0), 10)
    z0, s, r, ay = G["z0"], G["s"], G["r"], G["ay"]
    post_r = 0.10
    xp = Ws / 2 - post_r - 0.02                                 # столбы сеней вплотную к срубам
    for sy in (-1, 1):
        for sx in (-1, 1):
            log((xc + sx * xp, sy * ay, -0.45), (xc + sx * xp, sy * ay, G["z_top"] + 0.02), post_r,
                rng.uniform(0.15, 0.4), 10, sag=0.0)
    for k in range(n):                                          # брёвна сеней: сзади глухо, спереди — верхний венец
        for sy in (-1, 1):
            if sy < 0 and k < n - 1:
                continue
            log((xc - xp + 0.02, sy * ay, z0 + k * s), (xc + xp - 0.02, sy * ay, z0 + k * s),
                r * 0.85 * rng.uniform(0.96, 1.04), rng.uniform(0.0, 0.38), 10, sag=0.004)
    vsrub.vymostka(rng, wood, ex, xc - xp, xc + xp, oy - ay - r * 0.5, oy + ay, along="y")
    face_y = oy - (ay + r)
    vsrub.vymostka(rng, wood, ex, xc - 0.7, xc + 0.7, face_y - 0.95, face_y - 0.08, along="y")
    x_lo, x_hi = xi - Wi / 2 - go, xk + Wk / 2 + go
    vsrub.gable_roof(rng, log, board, ex, x_lo, x_hi, G["y_out"], G["z_ridge_u"], math.radians(pitch), 2, 10, None,
                     g.mixs(dark, light, 0.08), g.mixs(dark, light, 0.28), dark, kind="tes")
    for op in win:
        volok(wood, props, ex, rng, G, op[0], op[1], op[3], op[2])
    tyn(wood, ex, rng, (-3.55, -3.55), (-3.55, -1.75), pole_side=+1)    # с запада — виден с камеры
    top = log_stack(wood, ex, rng, (2.3, face_y - 1.35), 2.2, rows=(3, 2, 1), r=0.13)
    koloda(wood, props, ex, rng, -1.25, face_y - 1.0)
    patch(props, rng, -1.15, face_y - 0.95, 0.8, 0.55, CHIP)
    chips(wood, ex, rng, -1.15, face_y - 0.95, 0.75, 0.5, n=9)
    tot = merge(new_info(), i1, i2, ex)
    ridge = round(G["z_ridge_u"] + 0.29, 3)
    tot.update(ridge_m=ridge, wall_top_m=i1["wall_top_m"], length_m=round(Wi + Ws + Wk, 2),
               seni_clear_m=round(2 * (xp - post_r), 2))
    tot["facts"] = ("изба 2,7 м, сени 1,4 м и клеть 1,9 м под одной кровлей — 6×4,4 м, 10 венцов на 2,3 м, "
                    "конёк %.1f м, тёс, волоковые окна во фронтоне избы; короткий тын, штабель брёвен высотой %.1f м" % (ridge, top))
    tot["figure"] = (-0.45, face_y - 1.6, -25.0)
    return tot


def v_izbushka(rng, wood, props):
    W = D = 3.0
    oy = 1.2
    n0, p0 = len(wood.V), len(props.V)
    info = vsrub.srub(rng, wood, W, D, height=1.8, courses=8, pitch=36.0, eave=0.4, gable_over=(0.6, 0.3),
                      roof_kind="dran", openings=[("x-", 0.0, 0.75, 1, 6), ("x-", 0.85, 0.42, 7, 7, "open")],
                      ridge_over=(0.08, 0.15))
    G = info["geom"]
    ex = new_info()
    volok(wood, props, ex, rng, G, "x-", 0.85, 7, 0.42)            # волоковое окно во фронтоне, к камере
    vsrub.rotate_from(wood, n0, 90.0)                           # фронтон с дверью — к камере
    vsrub.rotate_from(props, p0, 90.0)
    vsrub.move_from(wood, n0, 0.0, oy)
    vsrub.move_from(props, p0, 0.0, oy)
    face_y = oy - (G["ax"] + G["r"])
    koloda(wood, props, ex, rng, 1.0, face_y - 1.0)
    patch(props, rng, 0.9, face_y - 0.95, 0.85, 0.6, CHIP)
    chips(wood, ex, rng, 0.9, face_y - 0.95, 0.8, 0.55, n=10)
    top = log_stack(wood, ex, rng, (-1.55, face_y - 2.25), 2.6, rows=(3, 2), r=0.14)
    for (x, y) in ((2.35, -2.5), (2.75, -0.6), (-2.55, -0.55), (-2.45, 1.55), (2.45, 1.75), (0.55, -3.05),
                   (1.75, -3.35), (-2.9, 2.95)):
        stump(wood, ex, rng, x, y)
    tot = merge(new_info(), info, ex)
    tot.update(ridge_m=info["ridge_m"], wall_top_m=info["wall_top_m"])
    tot["facts"] = ("избушка 3×3 м фронтоном к камере, 8 венцов на 1,8 м, конёк %.1f м, дрань, волоковое окно во фронтоне; восемь пней, "
                    "штабель брёвен высотой %.1f м, колода с топором" % (info["ridge_m"], top))
    tot["figure"] = (-0.15, face_y - 1.3, -25.0)
    return tot


VARIANTS = [
    dict(title="Изба в один сруб с поленницей",
         src="из раскопок — тип дома: изба в один сруб, дома XII–XIII веков с угловой печью 20–40 м² (разведка 7 — 01, "
             "АР); назначение и размер 5×4,4 м — доп.; вывод разведки", build=v_izba_s_polennitsey),
    dict(title="Изба с клетью для снасти",
         src="реконструкция: клеть-кладовая за сенями (разведка 7 — 01, АР); изба, сени и клеть уже, чем 5 м + сени + 3 м "
             "в разведке, — доп., под участок 2×2", build=v_izba_s_kletyu),
    dict(title="Лесная избушка у вырубки",
         src="поздняя аналогия: выездные амбарчики до 4–5 м² и сезонные починки Севера XIX–XX веков (разведка 7 — 01, "
             "Ам, Св — по выдержке); размер 3×3 м — доп.", build=v_izbushka),
]
