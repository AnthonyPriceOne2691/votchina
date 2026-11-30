"""Атлас лиц фигуры (техарт, 30.11.2026). Кодом, numpy, без скачиваний.

6 столбцов — люди из art/people/people.json (face.column), 3 строки — настроение: 0 спокойное, 1 довольное,
2 голодное — хмурое. Клетка 256×256, атлас 1536×768 (game/art/models/tex/faces_atlas.png).
Как нарисованное на игрушке (визуальный стиль §10): глаза точками или короткими штрихами, брови, рот, у кого-то
румянец, веснушки, родинка или морщинки у глаз. Все взрослые.
Картинка — множитель к цвету кожи (sRGB; шейдер берёт её с source_color): белый — кожа как есть (цвет вершин),
черты темнее, румянец красноватый. Брови — цвет волос человека, делённый на его кожу: на голове выходит цвет волос.
Края клетки уходят в чистый белый к кругу радиусом 0,45: граница лица на голове — круг 0,5, шва нет.
Развёртка — договор аниматора (art/anim/cloth.py, face_uv): прямая проекция спереди, u = 0,5 + x/(2·rx),
v = 0,5 + (y − cy)/(2·ry); голова мужчины 1,70 — центр (0; 1,592; 0,008) м, радиусы (0,083; 0,108; 0,096) м;
глаза на v = 0,551, нос — 0,43, рот — 0,32. У женщины пропорции те же.
Экспорт Blender переворачивает v (в GLB 1 − v), поэтому в картинке верх клетки — макушка: глаза на 0,449 от верха
клетки, нос — на 0,57, рот — на 0,68. Если в GLB v не перевёрнут — в материале face_v_up = true.
+x головы (левая сторона человека) — вправо в картинке: смотрящему спереди лицо не зеркальное.
Черты задаются в метрах на голове: клетка ложится на 16,6 × 21,6 см, и точка выходит круглой на голове.
build_atlas(people_path, out_path) -> dict. Одни данные — те же байты.
"""
import json
import time

import numpy as np

import woodtex as wt

CELL = 256
COLS, ROWS = 6, 3
SS = 4                                    # рисуем вчетверо крупнее и сводим — края без лесенки
MOODS = ("спокойное", "довольное", "голодное")
HEAD_R = (0.083, 0.108)                   # rx, ry головы мужчины, м (art/anim/body.py, head_center)
V_EYE, V_NOSE, V_MOUTH = 0.551, 0.43, 0.32
FADE = (0.36, 0.45)                       # радиус в клетке, где черты уходят в белый
EYE = (0.035, 0.030, 0.030)               # множители, линейные: глаз почти чёрный
MOUTH = (0.50, 0.27, 0.25)
LIPS = (0.56, 0.24, 0.22)
LINE = (0.70, 0.56, 0.53)                 # морщинки, складка между бровей
BLUSH = (1.0, 0.70, 0.68)
FRECKLE = (0.80, 0.60, 0.50)
NOSE = (0.78, 0.64, 0.60)
TIRED = (0.80, 0.72, 0.80)                # тень под глазами у голодного


def y_of_v(v):
    return (v - 0.5) * 2.0 * HEAD_R[1]


def s2l(hexs):
    c = np.array([int(hexs[i:i + 2], 16) / 255.0 for i in (1, 3, 5)])
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def arc(x0, y0, x1, y1, bend, n=18):
    """Точки дуги от (x0, y0) до (x1, y1), м; bend — сдвиг середины по вертикали, + вверх."""
    t = np.linspace(0.0, 1.0, n)
    return np.stack([x0 + (x1 - x0) * t, y0 + (y1 - y0) * t + bend * 4.0 * t * (1.0 - t)], -1)


class Cell:
    """Клетка с запасом SS; множитель линейный. Координаты — метры на голове: x вправо (влево у человека), y вверх."""

    def __init__(self):
        S = CELL * SS
        self.S = S
        self.m = np.ones((S, S, 3))
        t = (np.arange(S) + 0.5) / S
        self.xs = (t - 0.5) * 2.0 * HEAD_R[0]
        self.ys = (0.5 - t) * 2.0 * HEAD_R[1]

    def _win(self, x0, x1, y0, y1):
        S = self.S
        c0 = max(0, int((x0 / (2 * HEAD_R[0]) + 0.5) * S) - 2)
        c1 = min(S, int((x1 / (2 * HEAD_R[0]) + 0.5) * S) + 3)
        r0 = max(0, int((0.5 - y1 / (2 * HEAD_R[1])) * S) - 2)
        r1 = min(S, int((0.5 - y0 / (2 * HEAD_R[1])) * S) + 3)
        X, Y = np.meshgrid(self.xs[c0:c1], self.ys[r0:r1])
        return (slice(r0, r1), slice(c0, c1)), X, Y

    def paint(self, sl, cov, mult, alpha=1.0):
        a = (np.clip(cov, 0.0, 1.0) * alpha)[..., None]
        self.m[sl] *= 1.0 - a + a * np.asarray(mult, float)

    def ellipse(self, cx, cy, a, b, mult, alpha=1.0):
        r = max(a, b)
        sl, X, Y = self._win(cx - r, cx + r, cy - r, cy + r)
        self.paint(sl, (((X - cx) / a) ** 2 + ((Y - cy) / b) ** 2 <= 1.0).astype(float), mult, alpha)

    def stroke(self, pts, w, mult, alpha=1.0):
        pts = np.asarray(pts, float)
        sl, X, Y = self._win(pts[:, 0].min() - w, pts[:, 0].max() + w, pts[:, 1].min() - w, pts[:, 1].max() + w)
        d = np.full(X.shape, 1e9)
        for (ax, ay), (bx, by) in zip(pts[:-1], pts[1:]):
            vx, vy = bx - ax, by - ay
            t = np.clip(((X - ax) * vx + (Y - ay) * vy) / (vx * vx + vy * vy + 1e-12), 0.0, 1.0)
            d = np.minimum(d, np.hypot(X - ax - t * vx, Y - ay - t * vy))
        self.paint(sl, (d <= w / 2).astype(float), mult, alpha)

    def soft(self, cx, cy, sx, sy, mult, alpha=1.0):
        sl, X, Y = self._win(cx - 3 * sx, cx + 3 * sx, cy - 3 * sy, cy + 3 * sy)
        self.paint(sl, np.exp(-0.5 * (((X - cx) / sx) ** 2 + ((Y - cy) / sy) ** 2)), mult, alpha)

    def done(self):
        m = self.m.reshape(CELL, SS, CELL, SS, 3).mean((1, 3))
        t = (np.arange(CELL) + 0.5) / CELL - 0.5
        R = np.hypot(t[None, :], t[:, None])
        q = np.clip((R - FADE[0]) / (FADE[1] - FADE[0]), 0.0, 1.0)
        keep = 1.0 - q * q * (3.0 - 2.0 * q)
        return 1.0 - (1.0 - m) * keep[..., None]


def draw_face(f, mood, skin_hex, hair_hex, seed):
    """Одна клетка: f — блок face человека из people.json, mood 0–2. -> массив 256×256×3, линейный множитель."""
    c = Cell()
    gap, es = f.get("eye_gap", 0.031), f.get("eye_size", 0.0056)
    ye, yn, ym = y_of_v(V_EYE), y_of_v(V_NOSE), y_of_v(V_MOUTH)
    brow = np.clip(s2l(hair_hex) * 0.8 / s2l(skin_hex), 0.02, 0.9)
    # румянец: у довольного ярче, у голодного почти сходит
    blush = f.get("blush", 0.0) + (0.35 if mood == 1 else 0.0)
    if mood == 2:
        blush *= 0.35
    if blush > 0.01:
        for sx in (1, -1):
            c.soft(sx * 0.041, ym + 0.016, 0.011, 0.0085, BLUSH, min(1.0, blush))
    # веснушки — по носу и щекам, свои у каждого лица (одни на все настроения)
    n_fr = int(round(46 * f.get("freckles", 0.0)))
    fr = np.random.default_rng(seed // 10).uniform(size=(n_fr, 3))
    for a, b, k in fr:
        x = (0.006 + 0.044 * a) * (1 if k > 0.5 else -1)
        y = ym + 0.010 + (ye - 0.007 - ym - 0.010) * b
        c.ellipse(x, y, 0.0017, 0.0017 * 0.9, FRECKLE, 0.45 + 0.35 * (k * 2 % 1))
    if f.get("mole"):
        c.ellipse(f["mole"][0], f["mole"][1], 0.0022, 0.0022, (0.42, 0.30, 0.27), 0.9)
    # нос — мягкая тень под кончиком
    c.soft(0.0, yn - 0.004, 0.0055, 0.0028, NOSE, 0.55)
    # глаза
    kind = f.get("eyes", "dot")
    for sx in (1, -1):
        ex = sx * gap
        if kind == "stroke":
            bend = {0: -0.0010, 1: 0.0035, 2: 0.0}[mood]
            yy = ye - (0.0008 if mood == 2 else 0.0)
            c.stroke(arc(ex - es, yy, ex + es, yy, bend), 0.0034, EYE)
        elif mood == 1:
            c.stroke(arc(ex - es * 1.2, ye - 0.0012, ex + es * 1.2, ye - 0.0012, 0.0048), 0.0032, EYE)
        else:
            b = es * (1.28 if kind == "oval" else 1.02)
            if mood == 2:
                b *= 0.62
                c.stroke(arc(ex - es * 1.25, ye + b + 0.0016, ex + es * 1.25, ye + b + 0.0016, 0.0012), 0.0016,
                         EYE, 0.55)                                         # тяжёлое веко
            c.ellipse(ex, ye, es, b, EYE)
        if f.get("smile_lines"):
            a = 1.0 if mood == 1 else 0.65
            x0 = sx * (gap + es + 0.0035)
            for dy, dx2 in ((0.0022, 0.0055), (-0.0006, 0.0062), (-0.0034, 0.0050)):
                c.stroke([(x0, ye + dy * 0.4), (x0 + sx * dx2, ye + dy)], 0.0013, LINE, a)
        if mood == 2:
            c.soft(ex, ye - 0.0105, 0.0075, 0.0030, TIRED, 0.65)
    # брови: у довольного выше и круглее, у голодного ниже и внутренними концами вниз
    shape = f.get("brows", "straight")
    bw = f.get("brow_w", 0.0035)
    by = ye + 0.0165 + (0.0022 if mood == 1 else 0.0) - (0.0014 if mood == 2 else 0.0)
    for sx in (1, -1):
        xi, xo = sx * (gap - 0.0085), sx * (gap + 0.0115)
        yi, yo = by, by
        bend = {"straight": 0.0006, "arch": 0.0032, "slant": 0.0012}.get(shape, 0.001)
        if shape == "slant":
            yi -= 0.0022
            yo += 0.0008
        if mood == 1:
            bend += 0.0012
        if mood == 2:
            yi -= 0.0042
            bend *= 0.4
        c.stroke(arc(xi, yi, xo, yo, bend), bw, brow)
    if mood == 2:
        c.stroke([(-0.0016, by - 0.0075), (-0.0010, by + 0.0005)], 0.0012, LINE, 0.7)   # складка между бровей
    # рот: спокойный — чуть улыбается, довольный — улыбка, голодный — уголки вниз
    mw = f.get("mouth", 0.012)
    bend = {0: -0.0012, 1: -0.0058, 2: 0.0034}[mood]
    w = 0.0034 if f.get("lips") else 0.0030
    c.stroke(arc(-mw, ym, mw, ym, bend), w, LIPS if f.get("lips") else MOUTH)
    if mood == 1:
        for sx in (1, -1):
            c.stroke([(sx * (mw - 0.0005), ym + 0.0022), (sx * (mw + 0.0022), ym + 0.0040)], 0.0013, LINE, 0.6)
    return c.done()


def build_atlas(people_path, out_path):
    t0 = time.perf_counter()
    with open(people_path, encoding="utf-8") as fh:
        P = json.load(fh)
    tones = P["skin_tones"]
    atlas = np.ones((ROWS * CELL, COLS * CELL, 3))
    cols = {}
    for k, p in enumerate(P["people"]):
        f = p["face"]
        col = int(f["column"])
        if col in cols or not 0 <= col < COLS:
            raise ValueError("столбец атласа %r занят или вне 0–%d" % (col, COLS - 1))
        cols[col] = p["name"]
        for mood in range(ROWS):
            cell = draw_face(f, mood, tones[p["skin"]]["hex"], p["hair"]["color"], 7100 + 10 * col + mood)
            atlas[mood * CELL:(mood + 1) * CELL, col * CELL:(col + 1) * CELL] = cell
    img = wt.to8(wt.l2s(np.clip(atlas, 0.0, 1.0)))
    nbytes = wt.write_png(out_path, img)
    edge = np.concatenate([img[:, ::CELL].reshape(-1, 3), img[:, CELL - 1::CELL].reshape(-1, 3),
                           img[::CELL].reshape(-1, 3), img[CELL - 1::CELL].reshape(-1, 3)])
    m = 4.0 / 3.0
    return dict(size=[COLS * CELL, ROWS * CELL], cell=CELL, columns=cols, moods=list(MOODS), bytes=nbytes,
                edge_white=bool((edge == 255).all()), vram_bc7_mib=round(COLS * CELL * ROWS * CELL * m / 2 ** 20, 2),
                seconds=round(time.perf_counter() - t0, 1), linear=atlas)
