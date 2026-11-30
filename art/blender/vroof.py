"""Объём постройки для дыма: низ кровли гранями и стены рамками (техарт, 30.11.2026; слово владельца по кадрам дыма
из окна: «Главное избежать дефекта, где дым идет через крышу»).

Одни и те же числа идут в json стадий (поля roof и walls, оси Godot) для окна игры и в превью Blender (vsmoke):
комок дыма радиуса r не входит ни в кровлю, ни в сруб. Правило дыма — визуальный стиль §12: из окна дым поднимается
по стене, течёт под стрехой и встаёт только за её краем; дверной так же уходит под свесом или кровлей крыльца.
- Кровля — грани: плоские выпуклые многоугольники по низу досок кровли (тёс, дрань, навес, кровля крыльца).
  Грани ищутся по самой сетке, а не по словам строителя. Доска кровли — кусок «доска» выше ROOF_MIN_Z с наклоном
  TILT. Нормаль доски — ось её толщины, где разброс вершин наименьший. Доски с одной нормалью, в одной плоскости
  и рядом в плане образуют одну грань. Так любая новая кровля попадает в объём сама.
- Стены — рамки срубов в плане по наружным плоскостям брёвен: брёвна, что касаются друг друга, — один сруб.
  Выпуски на углах в рамку не входят: дым у стены идёт вдоль её плоскости, а не по концам брёвен.
Body — тело постройки в осях Blender: ceiling (низ кровли над точкой), push_out (вытолкнуть шар наружу), hit
(насколько шар вошёл; для проверок). to_json и from_json переводят в оси Godot и обратно: x, вверх, на зрителя.
"""
import math

import numpy as np
from mathutils import Matrix, Vector

ROOF_MIN_Z = 1.5     # м: ниже — не кровля (ступени, лавки, полки)
TILT = (6.0, 70.0)   # наклон доски кровли от горизонта, градусы: пол и ступени — плашмя, двери и причелины — стоймя
SAME_COS = 0.985     # доски одной грани: нормали почти параллельны (до 10°)
SAME_D = 0.15        # м: и плоскости ближе 0,15 (тёс через доску с подъёмом 0,03, толщина 0,06)
NEAR_PLAN = 0.35     # м: и в плане ближе 0,35 — иначе это две кровли (навес и сруб рядом)
R_YOUNG = 0.25       # м: радиус молодого комка (vsmoke.R_P[0]; у клиента SmokeAir.YoungRadius)
R_OUT = R_YOUNG + 0.03   # середина источника дыма — на столько снаружи наружной плоскости стены
TOUCH = 0.85         # доля радиуса, с которой клуб уже касается: край у него мягкий
MAX_THICK = 0.25     # м: толщина грани не больше (охлупень и слеги в грань не входят)


def _pca_normal(pts):
    a = np.array([tuple(p) for p in pts], dtype=np.float64)
    a -= a.mean(axis=0)
    w, v = np.linalg.eigh(a.T @ a)
    n = Vector(tuple(v[:, 0]))
    n.normalize()
    return n if n.z >= 0 else -n


def _hull2(pts):
    """Выпуклая оболочка точек (u, v), против часовой; почти лежащие на прямой (до 1 см) выкинуты."""
    P = sorted(set((round(p[0], 4), round(p[1], 4)) for p in pts))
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
    h = lo[:-1] + hi[:-1]
    out, changed = list(h), True
    while changed and len(out) > 3:          # почти на прямой — выкинуть: меньше чисел в json
        changed = False
        for i in range(len(out)):
            a, b, c = out[i - 1], out[i], out[(i + 1) % len(out)]
            ab = math.hypot(c[0] - a[0], c[1] - a[1])
            if ab > 1e-9 and abs(cross(a, b, c)) / ab < 0.01:
                out.pop(i)
                changed = True
                break
    return out


class Face:
    """Грань кровли: многоугольник pts (Vector, на плоскости низа), нормаль n вверх (n.z > 0), низ dot(n, x) = d,
    толщина t. Слой досок — многоугольник, вытянутый по n на t; расстояние до него — точно, в осях самой грани."""

    def __init__(self, pts, n, d, t):
        self.pts, self.n, self.d, self.t = [Vector(p) for p in pts], Vector(n).normalized(), float(d), float(t)
        P = [(p.x, p.y) for p in self.pts]
        self.plan = P if _area(P) > 0 else P[::-1]
        self.edges = _edges(self.plan)
        e1 = Vector((1.0, 0.0, 0.0)) - self.n * self.n.x
        if e1.length < 1e-3:
            e1 = Vector((0.0, 1.0, 0.0)) - self.n * self.n.y
        self.e1 = e1.normalized()
        self.e2 = self.n.cross(self.e1)
        Q = [(self.e1.dot(p), self.e2.dot(p)) for p in self.pts]
        self.poly = Q if _area(Q) > 0 else Q[::-1]
        self.pedges = _edges(self.poly)

    def outside(self, x, y):
        """Насколько точка в плане (сверху) вне многоугольника, м (0 — внутри; у углов — «митрой»)."""
        return max(0.0, max(-((x - ax) * nx + (y - ay) * ny) for ax, ay, nx, ny in self.edges))

    def z_under(self, x, y):
        return (self.d - self.n.x * x - self.n.y * y) / self.n.z

    def height(self, c):
        """Высота точки над плоскостью низа по нормали, м."""
        return self.n.dot(Vector(c)) - self.d

    def offset(self, c):
        """От ближней точки слоя досок до c: (вектор, l — вдоль плоскости за краем, h — высота над низом).
        Внутри слоя вектор нулевой."""
        c = Vector(c)
        u, v = self.e1.dot(c), self.e2.dot(c)
        h = self.n.dot(c) - self.d
        if all((u - ax) * nx + (v - ay) * ny >= 0.0 for ax, ay, nx, ny in self.pedges):
            du = dv = 0.0
        else:
            best = None
            for i in range(len(self.poly)):
                (ax, ay), (bx, by) = self.poly[i - 1], self.poly[i]
                ex, ey = bx - ax, by - ay
                L2 = ex * ex + ey * ey
                k = 0.0 if L2 < 1e-12 else min(1.0, max(0.0, ((u - ax) * ex + (v - ay) * ey) / L2))
                qx, qy = ax + ex * k, ay + ey * k
                dd = (u - qx) ** 2 + (v - qy) ** 2
                if best is None or dd < best[0]:
                    best = (dd, u - qx, v - qy)
            du, dv = best[1], best[2]
        dh = h - min(max(h, 0.0), self.t)
        return self.e1 * du + self.e2 * dv + self.n * dh, math.hypot(du, dv), h


def _area(P):
    return sum(P[i - 1][0] * P[i][1] - P[i][0] * P[i - 1][1] for i in range(len(P)))


def _edges(P):
    """Рёбра выпуклого многоугольника против часовой: точка и внутренняя нормаль."""
    out = []
    for i in range(len(P)):
        (ax, ay), (bx, by) = P[i - 1], P[i]
        L = math.hypot(bx - ax, by - ay)
        if L > 1e-6:
            out.append((ax, ay, -(by - ay) / L, (bx - ax) / L))
    return out


class Box:
    """Сруб в плане: x0…x1, y0…y1 по наружным плоскостям стен, z0…z1 — низ и верх брёвен."""

    def __init__(self, x0, x1, y0, y1, z0, z1):
        self.x0, self.x1, self.y0, self.y1, self.z0, self.z1 = (float(v) for v in (x0, x1, y0, y1, z0, z1))

    def outside(self, x, y):
        dx = max(self.x0 - x, 0.0, x - self.x1)
        dy = max(self.y0 - y, 0.0, y - self.y1)
        return math.hypot(dx, dy)

    def depth(self, x, y):
        """Насколько точка в плане внутри рамки, м (0 — на краю или снаружи)."""
        return max(0.0, min(x - self.x0, self.x1 - x, y - self.y0, self.y1 - y))


class Body:
    """Тело постройки для дыма в осях Blender: грани кровли и срубы."""

    def __init__(self, faces, boxes):
        self.faces, self.boxes = list(faces), list(boxes)

    def ceiling(self, x, y, m=0.0):
        """Низ кровли над точкой (с запасом m в плане) или None."""
        zs = [f.z_under(x, y) for f in self.faces if f.outside(x, y) <= m]
        return min(zs) if zs else None

    def _roof_over(self, c, b):
        """Выше этого внутри рамки сруба — уже не дом: низ кровли над точкой или верх брёвен."""
        z = self.ceiling(c.x, c.y)
        return b.z1 if z is None else min(z, b.z1 + 3.0)

    def hit_roof(self, c, r):
        """Насколько шар (c, r) вошёл в кровлю, м; не больше 0 — не вошёл. Касание — с TOUCH·r."""
        rr = r * TOUCH
        worst = -1e9
        for f in self.faces:
            if f.outside(c[0], c[1]) >= rr + 1.0:
                continue
            off, l, h = f.offset(c)
            inside = l == 0.0 and 0.0 <= h <= f.t
            worst = max(worst, rr + min(h, f.t - h) if inside else rr - off.length)
        return worst

    def hit_house(self, c, r):
        """Насколько шар вошёл в сруб (ниже кровли), м; не больше 0 — не вошёл."""
        c = Vector(c)
        rr = r * TOUCH
        worst = -1e9
        for b in self.boxes:
            if not (b.z0 - rr < c.z < self._roof_over(c, b)):
                continue
            ln = b.outside(c.x, c.y)
            if ln < rr:
                worst = max(worst, rr - ln + b.depth(c.x, c.y))
        return worst

    def hit(self, c, r):
        """Насколько шар (c, r) вошёл в кровлю или в сруб, м; не больше 0 — не вошёл."""
        return max(self.hit_roof(c, r), self.hit_house(c, r))

    def under(self, c, r, step=0.25):
        """Клуб под кровлей: поднимись он на step — заденет кровлю. За краем свеса, когда до торца досок уже r,
        он свободен и встаёт."""
        return self.hit_roof(Vector(c) + Vector((0.0, 0.0, step)), r) > 0.0

    def push_out(self, c, r, hint=None):
        """Шар (c, r) наружу из кровли и срубов. Под кровлей — вниз (комок у стрехи ниже её края), над ней —
        вверх; у края свеса — прочь от торца досок по прямой: дым обтекает стреху, а не ныряет под неё. Из сруба —
        к ближней стене (или в сторону hint, если она не дальше 0,3 м от ближней). Возвращает новое место."""
        c = Vector(c)
        rr = r * TOUCH
        for _ in range(4):
            moved = False
            for b in self.boxes:
                if not (b.z0 - rr < c.z < self._roof_over(c, b)):
                    continue
                if b.outside(c.x, c.y) >= rr:
                    continue
                cand = [(c.x - b.x0 + rr, Vector((-1.0, 0.0, 0.0))), (b.x1 - c.x + rr, Vector((1.0, 0.0, 0.0))),
                        (c.y - b.y0 + rr, Vector((0.0, -1.0, 0.0))), (b.y1 - c.y + rr, Vector((0.0, 1.0, 0.0)))]
                cand.sort(key=lambda k: k[0])
                dist, dv = cand[0]
                if hint is not None:
                    hv = Vector((hint[0], hint[1], 0.0))
                    for dd, vv in cand:
                        if vv.dot(hv) > 0.7 and dd <= cand[0][0] + 0.3:
                            dist, dv = dd, vv
                            break
                c = c + dv * (dist + 0.005)
                moved = True
            for f in self.faces:
                if f.outside(c.x, c.y) >= rr + 1.0:
                    continue
                off, l, h = f.offset(c)
                if l == 0.0:                                  # над гранью или под ней: по вертикали, до касания
                    if -rr < h < 0.5 * f.t:
                        c.z += (-rr - 0.005 - h) / f.n.z
                    elif 0.5 * f.t <= h < f.t + rr:
                        c.z += (f.t + rr + 0.005 - h) / f.n.z
                    else:
                        continue
                else:                                         # за краем: прочь от торца или кромки
                    dist = off.length
                    if dist >= rr:
                        continue
                    c = c + off * ((rr - dist + 0.005) / max(dist, 1e-6))
                moved = True
            if not moved:
                break
        return c


ROOF_STAGES = ("roof", "roof_left", "roof_right", "ridge", "smoke", "canopy_roof")   # кровля и то, что на ней
UNDER_ROOF = 0.015   # м: бревно и доска не кровли — ниже низа кровли над ними на столько (правило построителя)


def _over(faces, v):
    """Самый низкий низ кровли над вершиной v (в плане — внутри грани) или None."""
    zs = [f.z_under(v.x, v.y) for f in faces if f.outside(v.x, v.y) <= 0.0]
    return min(zs) if zs else None


def trim_under_roof(V, P, skip, faces, margin=UNDER_ROOF):
    """Правило построителя (физика, слово владельца 30.11: «ничто не проходит сквозь другое»): вершины кусков не
    кровли, что выше низа кровли над ними, опускаются до низа − margin — конец бревна под свесом стёсан по скату,
    как у плотников. V — вершины (Vector, меняются на месте), P — номер куска каждой вершины, skip — номера кусков
    кровли и того, что лежит на ней (охлупень). Возвращает (сколько вершин опущено, наибольшая глубина, м)."""
    n, deep = 0, 0.0
    for v, p in zip(V, P):
        if p in skip:
            continue
        z = _over(faces, v)
        if z is not None and v.z > z - margin:
            deep = max(deep, v.z - (z - margin))
            v.z = z - margin
            n += 1
    return n, deep


def through_roof(V, P, skip, faces, margin=0.01):
    """Проверка «сквозь кровлю»: куски не кровли, у которых вершина выше низа кровли над ней минус margin.
    Возвращает {кусок: наибольшая глубина, м}; пусто — в порядке."""
    bad = {}
    for v, p in zip(V, P):
        if p in skip:
            continue
        z = _over(faces, v)
        if z is not None and v.z > z - margin:
            bad[p] = max(bad.get(p, 0.0), round(v.z - (z - margin), 4))
    return bad


def source_point(body, c, n, out=R_OUT):
    """Середина источника дыма у проёма c (Vector или тройка, оси Blender) со стороны n = (x, y): на out снаружи
    наружной плоскости той стены сруба, что ближе к проёму по n; высота и место вдоль стены — как у проёма.
    Срубов рядом нет — out от самого проёма."""
    c = Vector(c)
    nv = Vector((n[0], n[1], 0.0)).normalized()
    best = None
    for b in body.boxes:
        if b.outside(c.x, c.y) > 0.6:
            continue
        if abs(nv.x) >= abs(nv.y):
            face = b.x1 if nv.x > 0 else b.x0
            ahead = (face - c.x) * (1.0 if nv.x > 0 else -1.0)
        else:
            face = b.y1 if nv.y > 0 else b.y0
            ahead = (face - c.y) * (1.0 if nv.y > 0 else -1.0)
        if best is None or abs(ahead) < abs(best):
            best = ahead
    return c + nv * ((best if best is not None else 0.0) + out)


def faces_from_pieces(pieces):
    """Грани кровли по кускам стройки. pieces — список dict(pts=[Vector], what="доска"|"бревно"|…) в осях Blender.
    Берутся доски выше ROOF_MIN_Z с наклоном TILT; доски одной плоскости, рядом в плане — одна грань."""
    lo, hi = math.cos(math.radians(TILT[1])), math.cos(math.radians(TILT[0]))
    boards = []
    for pc in pieces:
        if pc.get("what") != "доска" or len(pc["pts"]) < 4:
            continue
        if min(p.z for p in pc["pts"]) < ROOF_MIN_Z:
            continue
        n = _pca_normal(pc["pts"])
        if not lo <= n.z <= hi:
            continue
        xs, ys = [p.x for p in pc["pts"]], [p.y for p in pc["pts"]]
        boards.append(dict(n=n, pts=pc["pts"], box=(min(xs), max(xs), min(ys), max(ys))))
    groups = []
    for b in boards:
        for gr in groups:
            if gr["n"].dot(b["n"]) < SAME_COS:
                continue
            d_b = min(gr["n"].dot(p) for p in b["pts"])
            if abs(d_b - gr["d"]) > SAME_D:
                continue
            gx0, gx1, gy0, gy1 = gr["box"]
            bx0, bx1, by0, by1 = b["box"]
            if bx0 > gx1 + NEAR_PLAN or gx0 > bx1 + NEAR_PLAN or by0 > gy1 + NEAR_PLAN or gy0 > by1 + NEAR_PLAN:
                continue
            gr["items"].append(b)
            gr["box"] = (min(gx0, bx0), max(gx1, bx1), min(gy0, by0), max(gy1, by1))
            gr["d"] = min(gr["d"], d_b)
            break
        else:
            groups.append(dict(n=b["n"], items=[b], box=b["box"], d=min(b["n"].dot(p) for p in b["pts"])))
    faces = []
    for gr in groups:
        n = Vector((0.0, 0.0, 0.0))
        for b in gr["items"]:
            n += b["n"]
        n.normalize()
        pts = [p for b in gr["items"] for p in b["pts"]]
        dots = [n.dot(p) for p in pts]
        d, t = min(dots), min(MAX_THICK, max(dots) - min(dots))
        e1 = Vector((1.0, 0.0, 0.0)) - n * n.x
        if e1.length < 1e-3:
            e1 = Vector((0.0, 1.0, 0.0)) - n * n.y
        e1.normalize()
        e2 = n.cross(e1)
        hull = _hull2([(e1.dot(p), e2.dot(p)) for p in pts])
        faces.append(Face([n * d + e1 * u + e2 * v for u, v in hull], n, d, t))
    return faces


def boxes_from_logs(logs):
    """Срубы по брёвнам стен: logs — списки вершин (Vector) брёвен. Касаются в плане (до 5 см) — один сруб.
    Рамка — по наружным плоскостям: у брёвен вдоль X — по y, у брёвен вдоль Y — по x."""
    items = []
    for pts in logs:
        xs, ys, zs = [p.x for p in pts], [p.y for p in pts], [p.z for p in pts]
        if max(zs) - min(zs) > max(max(xs) - min(xs), max(ys) - min(ys)):
            continue                                      # стоячее — столб или стул, не стена
        items.append(dict(b=(min(xs), max(xs), min(ys), max(ys)), z=(min(zs), max(zs)),
                          along_x=(max(xs) - min(xs)) >= (max(ys) - min(ys))))
    par = list(range(len(items)))

    def root(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i
    for i, a in enumerate(items):
        for j in range(i + 1, len(items)):
            b = items[j]
            ax0, ax1, ay0, ay1 = a["b"]
            bx0, bx1, by0, by1 = b["b"]
            if bx0 <= ax1 + 0.05 and ax0 <= bx1 + 0.05 and by0 <= ay1 + 0.05 and ay0 <= by1 + 0.05:
                par[root(i)] = root(j)
    comps = {}
    for i in range(len(items)):
        comps.setdefault(root(i), []).append(items[i])
    boxes = []
    for its in comps.values():
        xl = [it for it in its if it["along_x"]]
        yl = [it for it in its if not it["along_x"]]
        if not xl or not yl:
            continue                                      # одна стенка или жердь — не сруб
        x0 = min(it["b"][0] for it in yl)
        x1 = max(it["b"][1] for it in yl)
        y0 = min(it["b"][2] for it in xl)
        y1 = max(it["b"][3] for it in xl)
        z0 = min(it["z"][0] for it in its)
        z1 = max(it["z"][1] for it in its)
        boxes.append(Box(x0, x1, y0, y1, z0, z1))
    return boxes


# ---------------------------------------------------------------- json: оси Godot (x, вверх, на зрителя)
def _g(v):
    return [round(v.x, 3), round(v.z, 3), round(-v.y, 3)]


def _b(a):
    return Vector((a[0], -a[2], a[1]))


def to_json(body, ridge_top=None):
    """Поля roof и walls json стадий (оси Godot) и короткие числа для простой кровли."""
    faces = []
    for f in body.faces:
        faces.append(dict(pts=[_g(p) for p in f.pts], normal=[round(f.n.x, 4), round(f.n.z, 4), round(-f.n.y, 4)],
                          thick_m=round(f.t, 3)))
    walls = [dict(min=[round(b.x0, 3), round(b.z0, 3), round(-b.y1, 3)], max=[round(b.x1, 3), round(b.z1, 3),
                                                                                 round(-b.y0, 3)])
             for b in body.boxes]
    zs = [p.z for f in body.faces for p in f.pts]
    over = {}
    if body.boxes and body.faces:
        bx0 = min(b.x0 for b in body.boxes)
        bx1 = max(b.x1 for b in body.boxes)
        by0 = min(b.y0 for b in body.boxes)
        by1 = max(b.y1 for b in body.boxes)
        fx = [p.x for f in body.faces for p in f.pts]
        fy = [p.y for f in body.faces for p in f.pts]
        over = {"+x": round(max(fx) - bx1, 3), "-x": round(bx0 - min(fx), 3),
                "+z": round(by0 - min(fy), 3), "-z": round(max(fy) - by1, 3)}   # Godot +z — Blender −y
    roof = dict(
        rule=("Объём кровли для дыма (vroof.py): faces — грани по низу досок кровли, оси Godot; pts — выпуклый "
              "многоугольник на плоскости низа, normal — вверх, thick_m — до верха досок. Комок дыма радиуса r "
              "не входит в грань: пока он над гранью в плане (с запасом r), его середина ниже низа грани на r; "
              "встаёт только за краем свеса. Касание — с 0,85 r (край мягкий). eave_m — низ стрехи (самая низкая "
              "точка граней), ridge_m — низ у конька (самая высокая), ridge_top_m — верх постройки; overhang_m — "
              "вынос края кровли от наружных плоскостей стен по сторонам."),
        eave_m=round(min(zs), 3) if zs else None, ridge_m=round(max(zs), 3) if zs else None,
        ridge_top_m=round(ridge_top, 3) if ridge_top is not None else None, overhang_m=over, faces=faces)
    wall_doc = dict(rule=("Срубы для дыма: рамки по наружным плоскостям стен (выпуски на углах не входят), оси "
                          "Godot; внутри рамки ниже кровли — дом, комок туда не входит."), boxes=walls)
    return roof, wall_doc


def from_json(st, mw=None):
    """Тело постройки из полей roof и walls json стадий; mw — где стоит модель в мире Blender (Matrix)."""
    mw = mw if mw is not None else Matrix.Identity(4)
    rot = mw.to_3x3()
    faces = []
    for fd in (st.get("roof") or {}).get("faces", []):
        pts = [mw @ _b(p) for p in fd["pts"]]
        n = (rot @ _b(fd["normal"])).normalized()
        d = n.dot(pts[0])
        faces.append(Face(pts, n, d, fd["thick_m"]))
    boxes = []
    for bd in (st.get("walls") or {}).get("boxes", []):
        a, b = mw @ _b(bd["min"]), mw @ _b(bd["max"])
        if abs(rot[0][1]) > 1e-3 or abs(rot[1][0]) > 1e-3:
            # повёрнутая модель: рамку не повернуть без потерь — берём рамку повёрнутых углов
            cs = [mw @ _b([x, 0.0, z]) for x in (bd["min"][0], bd["max"][0]) for z in (bd["min"][2], bd["max"][2])]
            boxes.append(Box(min(c.x for c in cs), max(c.x for c in cs), min(c.y for c in cs), max(c.y for c in cs),
                             a.z, b.z))
        else:
            boxes.append(Box(min(a.x, b.x), max(a.x, b.x), min(a.y, b.y), max(a.y, b.y), min(a.z, b.z), max(a.z, b.z)))
    return Body(faces, boxes)


def from_meshes(meshes, st):
    """Тело постройки по сеткам импортированного GLB (номер куска — u второго UV) и json стадий (что за кусок):
    для превью старых json без полей roof и walls и для сверки."""
    what = {pc["n"]: pc["what"] for pc in st["pieces"]}
    stage = {pc["n"]: pc["stage"] for pc in st["pieces"]}
    wall_keys = ("base", "gable")
    by = {}
    for o in meshes:
        me = o.data
        if len(me.uv_layers) < 2:
            continue
        lay = (me.uv_layers["Piece"] if "Piece" in me.uv_layers else me.uv_layers[1]).data
        mw = o.matrix_world
        for poly in me.polygons:
            k = int(round(lay[poly.loop_start].uv[0]))
            by.setdefault(k, set()).update(poly.vertices)
        cos = {i: mw @ v.co for i, v in enumerate(me.vertices)}
        for k in list(by):
            if isinstance(by[k], set):
                by[k] = [cos[i] for i in by[k]]
    pieces = [dict(pts=pts, what=what.get(k, "?")) for k, pts in by.items()]
    logs = [pts for k, pts in by.items() if what.get(k) == "бревно"
            and (stage.get(k, "") in wall_keys or stage.get(k, "").startswith("course"))]
    return Body(faces_from_pieces(pieces), boxes_from_logs(logs))
