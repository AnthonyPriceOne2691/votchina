"""Свободная кисть не входит в своё тело — общий страж для клипов, где руки висят, а тело под ними поворачивается или
сгибается (производство §16: «ничто не проходит сквозь другое»; проверка hands_body в men_check.py).

Класс ошибок (30.11): рука висит в осях груди. Грудь доворачивается к встречному или оглядывается назад, корпус
наклоняется к бревну, нога шагает вбок — а полы рубахи, бёдра и голени под рукой остаются, и кисть входит в них на
10–55 мм. Ключи рук по клипам такое не ловят: поворот у каждого клипа свой.

Как: по каждому кадру — кожа тела (линейное смешивание, как в Godot), вершины кисти (роль hand_v) и грани туловища,
бёдер, голеней и головы (роли *_f — те же, что у проверки). Если кисть ближе GAP к поверхности или внутри, рука
целиком (плечо, предплечье, кисть) поворачивается в плечевом суставе так, что худшая точка кисти уходит по наружной
нормали на нужное расстояние; так до десяти раз. Поворот хранится в осях груди. По кадрам он расширяется на ±3 кадра
по наибольшему и сглаживается по Гауссу (у петли — по кругу), потом каждый кадр проверяется заново. Где запаса всё ещё
не хватает, добавка идёт в следующий круг; кругов — до шести, и ещё до трёх узких (±1 кадр, Гаусс в 1 кадр),
чтобы добрать остаток там, где широкое сглаживание срезало пик.

Кисть, что держит ношу или бревно, страж не трогает: free[f] — стороны со свободной рукой в кадре f. На шве с соседним
клипом (pins: начало и конец уступки — ходьба, ожидание и подъём бревна — друг с другом) поворот ровно ноль.
"""
import math

import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

import skel as S

GAP = 0.006          # кисть не ближе 6 мм к телу: у проверки «мимо» — глубже 5 мм внутрь (men_check.HAND_MM)
GROUPS = ("torso_f", "thigh_f", "shin_f", "head_f")
ARM = ("UpperArm", "LowerArm", "Hand")
RAY = Vector((0.21, 0.93, 0.30)).normalized()      # луч чётности, как в men_check: косо, чтобы не скользить по граням
NEAR = 0.03          # кисть проверяется у части тела, только если она в рамке части с этим запасом
DILATE, SIGMA = 3, 2.0
TAPER = 6            # у шва с соседним клипом (pins) поворот сходит к нулю за столько кадров


def _parity(bvh, p, reach=3.0):
    o, hits = Vector(p), 0
    for _ in range(64):
        loc, _, _, _ = bvh.ray_cast(o, RAY, reach)
        if loc is None:
            break
        hits += 1
        o = loc + RAY * 1e-6
    return hits % 2 == 1


def _gauss(a, sigma, loop):
    """Гаусс по кадрам (ось 0); петля — по кругу."""
    r = int(math.ceil(3 * sigma))
    w = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    w /= w.sum()
    n = len(a)
    out = np.zeros_like(a)
    for k, wk in zip(range(-r, r + 1), w):
        idx = np.arange(n) + k
        idx = idx % n if loop else np.clip(idx, 0, n - 1)
        out += wk * a[idx]
    return out


def _dilate(a, r, loop):
    """На каждом кадре — вектор наибольшей длины из окна ±r."""
    n = len(a)
    mag = np.linalg.norm(a, axis=1)
    out = a.copy()
    for f in range(n):
        idx = np.arange(f - r, f + r + 1)
        idx = idx % n if loop else idx[(idx >= 0) & (idx < n)]
        out[f] = a[idx[int(np.argmax(mag[idx]))]]
    return out


class Guard:
    def __init__(self, body_mb, height=S.REF_H, gap=GAP):
        idx = {b: i for i, b in enumerate(S.NAMES)}
        V = np.array([tuple(p) for p in body_mb.V])
        self.Vh = np.concatenate([V, np.ones((len(V), 1))], 1)
        self.I = np.array([[idx[b] for b, _ in w] + [0] * (4 - len(w)) for w in body_mb.W])
        self.Wt = np.array([[x for _, x in w] + [0.0] * (4 - len(w)) for w in body_mb.W])
        RW = S.rest_world(height)
        self.RWi = [np.array(RW[b].inverted()) for b in S.NAMES]
        hv = [int(i) for i in body_mb._rv["hand_v"]]
        self.hand = {+1: np.array([i for i in hv if V[i, 0] > 0]), -1: np.array([i for i in hv if V[i, 0] <= 0])}
        self.groups = []
        for t in GROUPS:
            faces = [tuple(int(i) for i in body_mb.F[j]) for j in body_mb._rf.get(t, [])]
            split = ([[f for f in faces if V[f[0], 0] > 0], [f for f in faces if V[f[0], 0] <= 0]]
                     if t in ("thigh_f", "shin_f") else [faces])
            for fs in split:
                if fs:
                    ids = sorted({i for f in fs for i in f})
                    rm = {i: k for k, i in enumerate(ids)}
                    self.groups.append((t, np.array(ids), [tuple(rm[i] for i in f) for f in fs]))
        self.gap = gap

    def points(self, ps):
        Wm = ps.world()
        Sm = np.stack([np.array(Wm[b]) @ self.RWi[i] for i, b in enumerate(S.NAMES)])
        out = np.zeros((len(self.Vh), 3))
        for c in range(4):
            out += self.Wt[:, c:c + 1] * np.einsum("nij,nj->ni", Sm[self.I[:, c]], self.Vh)[:, :3]
        return out

    def _bvhs(self, P, H):
        """Части тела, у рамки которых кисть: (имя, дерево)."""
        out = []
        for name, ids, faces in self.groups:
            Q = P[ids]
            lo, hi = Q.min(0) - NEAR, Q.max(0) + NEAR
            if np.any(np.all((H > lo) & (H < hi), axis=1)):
                out.append((name, Q, BVHTree.FromPolygons([tuple(q) for q in Q], faces)))
        return out

    def clearance(self, bvhs, H):
        """Худшая точка кисти: (запас, м — минус внутри; точка; наружная нормаль; часть тела)."""
        worst = (9.0, None, None, None)
        for name, Q, bvh in bvhs:
            lo, hi = Q.min(0) - NEAR, Q.max(0) + NEAR
            for p in H[np.all((H > lo) & (H < hi), axis=1)]:
                loc, nor, _, dist = bvh.find_nearest(Vector(p), 0.10)
                if loc is None or -dist >= worst[0]:      # даже внутри эта точка не хуже найденной
                    continue
                v = Vector(p) - loc
                inside = v.dot(nor) < 0 and _parity(bvh, p)
                s = -dist if inside else dist
                if s < worst[0]:
                    n = nor.normalized() if (inside or dist < 1e-6) else v.normalized()
                    worst = (s, Vector(p), n, name)
        return worst

    def need(self, ps, side, P):
        """Поворот руки в плече (мир), после которого кисть снаружи тела не ближе gap; запас до и после (м)."""
        sfx = "Left" if side > 0 else "Right"
        J = Vector(ps.pos(sfx + "UpperArm"))
        H0 = P[self.hand[side]]
        Jn = np.array(J)
        Rt = Matrix.Identity(3)
        bvhs = self._bvhs(P, H0)
        if not bvhs:
            return Rt, 9.0, 9.0, None
        first, where = None, None
        s = 9.0
        for _ in range(10):
            H = Jn + (H0 - Jn) @ np.array(Rt).T
            s, p, n, nm = self.clearance(bvhs, H)
            if first is None:
                first, where = s, nm
            if p is None or s >= self.gap - 1e-4:
                break
            push = n * (self.gap - s + 0.0005)
            r = p - J
            push_t = push - r * (push.dot(r) / r.length_squared)     # поворотом точка уходит только поперёк плеча
            ax = r.cross(push_t)
            if ax.length < 1e-9:
                break
            Rt = Matrix.Rotation(push_t.length / r.length, 3, ax.normalized()) @ Rt
        return Rt, first, s, where

    @staticmethod
    def apply(ps, side, Rw):
        sfx = "Left" if side > 0 else "Right"
        for b in ARM:
            ps.G[sfx + b] = Rw @ ps.G[sfx + b]

    def solve(self, poses, free, loop=False, rounds=6, fine=3, pins=()):
        """Правит позы клипа на месте. poses — кадры (у петли последний может быть тем же объектом, что первый);
        free[f] — стороны со свободной рукой; pins — кадры шва с соседним клипом: там поворот ровно ноль и к ним сходит
        плавно (TAPER кадров), чтобы стык с ходьбой и соседним клипом не разошёлся.
        -> числа: худший запас до и после (мм), наибольший поворот (°)."""
        n = len(poses)
        uniq = [f for f in range(n) if not any(poses[f] is poses[g] for g in range(f))]
        m = len(uniq) if loop else n
        frames = uniq if loop else list(range(n))
        rv = {+1: np.zeros((m, 3)), -1: np.zeros((m, 3))}
        taper = np.ones(m)
        for pf in pins:
            k0 = frames.index(pf) if pf in frames else None
            if k0 is None:
                continue
            d = np.abs(np.arange(m) - k0)
            if loop:
                d = np.minimum(d, m - d)
            x = np.clip(d / float(TAPER), 0.0, 1.0)
            taper = np.minimum(taper, x * x * (3 - 2 * x))
        base = {}
        for k, f in enumerate(frames):                    # исходные повороты рук — чтобы круги считали от них
            base[k] = {sd: [poses[f].G[("Left" if sd > 0 else "Right") + b].copy() for b in ARM] for sd in (+1, -1)}
        stats = dict(before_mm=9000.0, after_mm=9000.0, swing_max_deg=0.0, where=None, frames_fixed=0)
        add = {+1: np.zeros((m, 3)), -1: np.zeros((m, 3))}
        total = rounds + fine
        for rnd in range(total + 1):
            worst = 9.0
            for k, f in enumerate(frames):
                ps = poses[f]
                Guc = ps.G["UpperChest"]
                for sd in (+1, -1):
                    sfx = "Left" if sd > 0 else "Right"
                    for b, Gb in zip(ARM, base[k][sd]):
                        ps.G[sfx + b] = Gb.copy()
                    v = rv[sd][k]
                    if np.linalg.norm(v) > 1e-9 and sd in free[f]:
                        self.apply(ps, sd, Matrix.Rotation(float(np.linalg.norm(v)), 3, Guc @ Vector(v / np.linalg.norm(v))))
                if rnd == total:
                    break
                P = self.points(ps)
                for sd in free[f]:
                    Rt, s0, s1, nm = self.need(ps, sd, P)
                    if rnd == 0 and s0 < stats["before_mm"] / 1000.0:
                        stats["before_mm"], stats["where"] = 1000.0 * s0, "%s, кадр %d" % (nm, f)
                    worst = min(worst, s0)
                    q = Rt.to_quaternion()
                    if q.angle > 1e-6:
                        add[sd][k] = np.array(Guc.transposed() @ (q.axis * q.angle))
                    else:
                        add[sd][k] = 0.0
            if rnd == total:
                break
            if worst >= self.gap - 5e-4 and rnd > 0:
                break
            dil, sig = (DILATE, SIGMA) if rnd < rounds else (1, 1.0)     # последние круги — узко: добрать остаток
            for sd in (+1, -1):
                tot = rv[sd] + add[sd]
                rv[sd] = _gauss(_dilate(tot, dil, loop), sig, loop) * taper[:, None]
                for k, f in enumerate(frames):              # рука, что держит, — без поворота
                    if sd not in free[f]:
                        rv[sd][k] = 0.0
                add[sd][:] = 0.0
        after = 9.0
        for k, f in enumerate(frames):
            ps = poses[f]
            P = self.points(ps)
            for sd in free[f]:
                sfx = "Left" if sd > 0 else "Right"
                s, _, _, nm = self.clearance(self._bvhs(P, P[self.hand[sd]]), P[self.hand[sd]])
                after = min(after, s)
                if s < 0.0:
                    stats.setdefault("left_inside", []).append((f, sd, round(1000.0 * s, 1), nm))
                ang = math.degrees(float(np.linalg.norm(rv[sd][k])))
                stats["swing_max_deg"] = max(stats["swing_max_deg"], ang)
                if ang > 0.05:
                    stats["frames_fixed"] += 1
        stats["after_mm"] = 1000.0 * after
        stats = {k: (round(v, 2) if isinstance(v, float) else v) for k, v in stats.items()}
        return stats
