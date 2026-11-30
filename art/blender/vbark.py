"""Лист фактуры деревьев «Вотчины»: кора и листва кодом, без скачиваний (numpy и стандартная библиотека Python).

Слово владельца 30.11: «можно текстуры повыше разрешением взять» — с 14 м кора и листва без мыла. Точка экрана
с 14 м — 4,5–7 мм, поэтому на точку листа здесь 3 мм (у листа дерева art/blender/woodtex.py — 2,4 м на 1024
точки, 2,3 мм). Готовых фотофактур нет: всё своё, кодом. Устроен, как лист дерева:
- цвет — множитель (в файле sRGB), среднее в каждой полосе — MEAN = 0,80 (линейно). Тон даёт цвет вершин
  (палитра визуального стиля §4), его заранее делят на MEAN — в среднем палитра та же, лист добавляет только
  рисунок; насыщенность малая (тёмное чуть теплее);
- карта нормалей в касательном пространстве (как в glTF и Godot: зелёный — вверх по листу);
- полосы бесшовны по ширине и по высоте: шум строится в частотах (БПФ), ячейки и метки — по кругу; поля GUT
  сверху и снизу полосы — продолжение того же повтора, чтобы фильтр и мипмапы не брали соседа;
- свой кодировщик PNG без метаданных (woodtex.write_png): одно зерно — побайтно тот же файл.
Раскладка: W × H = 2048 × 1536 точек. По ширине — вдоль ствола (повтор по всей ширине: T_BARK = 6,1 м коры),
по высоте — полосы сверху вниз (высота без полей в точках -> метры по кругу ствола):
  birch       216 -> 0,65 м  берёза: белая береста, отслойки поперёк, чечевички — чёрные чёрточки поперёк ствола
  birch_base  104 -> 0,31 м  берёза у комля: чёрные трещины вдоль ствола, грубые пластины между ними
  pine_low    168 -> 0,50 м  сосна внизу: толстые пластины, глубокие борозды, края пластин выветрены
  pine_high   104 -> 0,31 м  сосна вверху: тонкая кора чешуйками, светлые края, тонкие щели
  spruce       56 -> 0,17 м  ель: мелкая чешуя
  leaf        456 -> 1,37 м  листва для розеток и комьев: листья внахлёст (4–6 см, свой поворот и свет),
                             тёмные просветы
  needle      264 -> 0,79 м  хвоя для лап ели и сосны: побеги внахлёст (около 12 см) — штрихи хвоинок
                             крест-накрест, тёмные просветы между побегами
Полосы листвы и хвои высокие, чтобы розетка, прядь и лапа ложились на них одной плоской проекцией по своим осям
(без швов), а ком — проекцией сверху, сбоку, спереди. С 30.11 хвоя выше, листва ниже: лапы ели и звёзды хвои
сосны шире старых пучков. Рельеф листвы и хвои сильнее: у розетки нет граней, лист и побег ловят свет порознь.
Толстый ствол полоса обходит по кругу несколько раз (vtrees: число повторов делит число граней по кругу), вдоль
ствола точек на метр столько же, сколько по кругу — рисунок не тянется.
Запуск (лист — в art/out/tex/, в git не идёт, пересобирается; пробу trees_look.py он собирает сам):
  blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/vbark.py -- --out art/out/tex
"""
import math
import os
import sys
import time

import numpy as np

sys.dont_write_bytecode = True   # не писать __pycache__ в art/blender
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import woodtex as wt  # noqa: E402  шум в частотах, наклон поля, свой PNG

TAU = 2.0 * math.pi
SEED = 3011                      # зерно листа: один лист на все деревья
W, H = 2048, 1536                # точки листа
MM = 3.0                         # мм коры на точку листа
T_BARK = W * MM / 1000.0         # м вдоль ствола на ширину листа
GUT = 12                         # поле у полосы, точки
MEAN = wt.MEAN                   # 0,80 — как у дерева
STRIPS = (("birch", 216), ("birch_base", 104), ("pine_low", 168), ("pine_high", 104), ("spruce", 56),
          ("leaf", 456), ("needle", 264))
# сила рисунка K, средний наклон нормалей (рад), оттенок тёмного по каналам (тёмное чуть теплее)
LOOK = {"birch": (0.38, 0.10, (1.0, 1.04, 1.10)), "birch_base": (0.30, 0.40, (1.0, 1.04, 1.10)),
        "pine_low": (0.30, 0.45, (1.0, 1.05, 1.12)), "pine_high": (0.32, 0.22, (1.0, 1.05, 1.12)),
        "spruce": (0.26, 0.28, (1.0, 1.04, 1.10)), "leaf": (0.32, 0.22, (1.0, 1.0, 1.02)),
        "needle": (0.34, 0.20, (1.0, 1.0, 1.02))}
# у листвы и хвои рельеф заметный (с 30.11): розетки гладкие, граней нет — лист и побег ловят свет порознь


def _layout():
    out, top = {}, 0
    for name, n in STRIPS:
        out[name] = (top + GUT, n)       # первая строка без поля, высота без полей
        top += n + 2 * GUT
    assert top == H, top
    return out


LAYOUT = _layout()


def period(name):
    """Метры по кругу ствола (или поперёк куска листвы) на полосу без полей."""
    return LAYOUT[name][1] * MM / 1000.0


def rows(name):
    """(первая строка без поля, высота без полей) — в точках листа, строки сверху."""
    return LAYOUT[name]


def v_uv(name, q):
    """Доля полосы q (0..1 по кругу ствола) -> V развёртки Blender (снизу вверх; glTF перевернёт сам)."""
    r0, n = LAYOUT[name]
    return 1.0 - (r0 + q * n) / H


# ---------------------------------------------------------------- поля
def _cells(rng, Hs, Ws, gh, gw, jit=0.85, warp=0.0):
    """Ячейки — пластины коры, чешуйки: F1 и F2 — расстояния до ближайшей и второй точки (в долях ячейки),
    ID — номер ближайшей ячейки. Сетка gh × gw ячеек на полосу, по точке в ячейке; бесшовно по обеим осям.
    warp — изгиб границ (доля ячейки): края пластин не прямые, а волной, как у настоящей коры."""
    ch, cw = Hs / gh, Ws / gw
    py = (np.arange(gh)[:, None] + 0.5 + jit * (rng.random((gh, gw)) - 0.5)) * ch
    px = (np.arange(gw)[None, :] + 0.5 + jit * (rng.random((gh, gw)) - 0.5)) * cw
    Y, X = np.mgrid[0:Hs, 0:Ws].astype(np.float64) + 0.5
    if warp > 0.0:
        Y = Y + warp * ch * wt._noise(rng, Hs, Ws, 1.5 * gw, 1.5 * gh)
        X = X + warp * cw * wt._noise(rng, Hs, Ws, 1.5 * gw, 1.5 * gh)
    cy = np.floor(Y / ch).astype(np.int64) % gh
    cx = np.floor(X / cw).astype(np.int64) % gw
    F1 = np.full((Hs, Ws), 1e9)
    F2 = np.full((Hs, Ws), 1e9)
    ID = np.zeros((Hs, Ws), np.int64)
    for oy in (-1, 0, 1):
        for ox in (-1, 0, 1):
            ny, nx = (cy + oy) % gh, (cx + ox) % gw
            dy = wt._wrap(Y - py[ny, nx], Hs) / ch
            dx = wt._wrap(X - px[ny, nx], Ws) / cw
            d = np.sqrt(dx * dx + dy * dy)
            m = d < F1
            F2 = np.where(m, F1, np.minimum(F2, d))
            ID = np.where(m, ny * gw + nx, ID)
            F1 = np.where(m, d, F1)
    return F1, F2, ID


def _edge(F1, F2):
    """Расстояние до края ячейки в точках листа (примерно): разность F2 − F1, делённая на её наклон."""
    D = F2 - F1
    gx, gy = wt._grad(D, True)
    gm = np.sqrt(gx * gx + gy * gy)
    return D / np.maximum(gm, 0.3 * float(np.median(gm)) + 1e-9)


def _stamp(F, y0, x0, ly, lx, amp, power=2.0):
    """Метка-эллипс на поле F (бесшовно, берётся большее из двух): полуоси ly по строкам и lx по столбцам, точки."""
    Hs, Ws = F.shape
    ry, rx = int(math.ceil(ly)) + 1, int(math.ceil(lx)) + 1
    ys = np.arange(int(math.floor(y0)) - ry, int(math.floor(y0)) + ry + 2)
    xs = np.arange(int(math.floor(x0)) - rx, int(math.floor(x0)) + rx + 2)
    r = np.sqrt(((ys[:, None] + 0.5 - y0) / ly) ** 2 + ((xs[None, :] + 0.5 - x0) / lx) ** 2)
    v = amp * np.clip(1.0 - r ** power, 0.0, 1.0)
    ix = np.ix_(ys % Hs, xs % Ws)
    F[ix] = np.maximum(F[ix], v)


def _streaks(rng, Hs, Ws, ang, len_px, wid_px):
    """Бесшовные штрихи под углом ang к оси вдоль листа: длина и толщина штриха — в точках."""
    F = np.fft.rfft2(rng.standard_normal((Hs, Ws)))
    fy = np.fft.fftfreq(Hs)[:, None]
    fx = np.fft.rfftfreq(Ws)[None, :]
    a = fx * math.cos(ang) + fy * math.sin(ang)
    b = -fx * math.sin(ang) + fy * math.cos(ang)
    F *= np.exp(-0.5 * ((a * TAU * len_px) ** 2 + (b * TAU * wid_px) ** 2))
    F[0, 0] = 0.0
    out = np.fft.irfft2(F, s=(Hs, Ws))
    return out / (out.std() + 1e-12)



# ---------------------------------------------------------------- полосы: тон (рисунок) и высота (для нормалей)
def _birch(rng, Hs, Ws):
    big = wt._noise(rng, Hs, Ws, 3.0, 1.5)           # пятна: около 2 м вдоль, 40 см по кругу
    peel = wt._noise(rng, Hs, Ws, 60.0, 1.5)         # ленты бересты поперёк ствола: 10 см вдоль
    fine = wt._noise(rng, Hs, Ws, 180.0, 30.0)       # шероховатость
    dark = np.zeros((Hs, Ws))
    for _ in range(int(Hs * Ws / 1250)):             # чечевички: по кругу 5–13 см (редкие до 35), вдоль 1–2 см
        y0, x0 = rng.uniform(0, Hs), rng.uniform(0, Ws)
        ly = rng.uniform(8.0, 22.0) * (1.0 + 1.7 * rng.random() ** 8)
        _stamp(dark, y0, x0, ly, rng.uniform(1.6, 3.2), rng.uniform(0.8, 1.0), power=3.0)
    specks = np.clip(wt._noise(rng, Hs, Ws, 260.0, 90.0) - 2.0, 0.0, 1.0)     # тонкие тёмные штрихи
    tone = 0.12 * big + 0.14 * peel + 0.05 * fine - 2.8 * dark - 0.9 * specks
    hgt = 0.35 * peel + 0.12 * fine - 0.5 * dark
    return tone, hgt


def _birch_base(rng, Hs, Ws):
    F1, F2, ID = _cells(rng, Hs, Ws, 4, 24, warp=0.22)  # пластины: 8 см по кругу, 26 см вдоль
    rnd = rng.random(4 * 24)[ID]
    e = _edge(F1, F2)
    crack = np.exp(-(e / 3.6) ** 2)
    fine = wt._noise(rng, Hs, Ws, 140.0, 24.0)
    big = wt._noise(rng, Hs, Ws, 5.0, 1.5)
    tone = 0.40 * (rnd - 0.5) + 0.14 * fine + 0.12 * big - 2.2 * crack
    hgt = np.minimum(e, 7.0) / 7.0 + 0.25 * fine + 0.3 * rnd
    return tone, hgt


def _pine_low(rng, Hs, Ws):
    F1, F2, ID = _cells(rng, Hs, Ws, 5, 16, jit=0.9, warp=0.15)  # пластины: 10 см по кругу, 38 см вдоль
    rnd = rng.random(5 * 16)[ID]
    e = _edge(F1, F2)
    furrow = np.exp(-(e / 4.0) ** 2)
    ridge = np.exp(-((e - 6.5) / 3.0) ** 2)
    fine = wt._noise(rng, Hs, Ws, 160.0, 40.0)
    flake = wt._noise(rng, Hs, Ws, 45.0, 9.0)
    layer = np.exp(-(wt._noise(rng, Hs, Ws, 150.0, 4.0) / 0.18) ** 2)      # слои чешуи поперёк ствола
    furrow = np.maximum(furrow, np.exp(-(e / 5.0) ** 2) * (rnd > 0.55))      # где-то борозда шире и глубже
    tone = (0.32 * (rnd - 0.5) + 0.10 * fine + 0.14 * flake + 0.20 * ridge - 0.30 * layer * (1 - furrow)
            - 2.1 * furrow)
    hgt = np.minimum(e, 11.0) / 11.0 + 0.18 * flake + 0.08 * fine - 0.15 * layer
    return tone, hgt


def _pine_high(rng, Hs, Ws):
    F1, F2, ID = _cells(rng, Hs, Ws, 7, 200)         # чешуйки: 4,5 см по кругу, 3 см вдоль
    rnd = rng.random(7 * 200)[ID]
    e = _edge(F1, F2)
    gap = np.exp(-(e / 1.1) ** 2)
    rim = np.exp(-((e - 2.2) / 1.1) ** 2)
    fine = wt._noise(rng, Hs, Ws, 220.0, 30.0)
    big = wt._noise(rng, Hs, Ws, 4.0, 1.5)
    tone = 0.20 * (rnd - 0.5) + 0.06 * fine + 0.10 * big + 0.16 * rim - 1.0 * gap
    hgt = 0.6 * rnd + 0.4 * np.minimum(e, 4.0) / 4.0
    return tone, hgt


def _spruce(rng, Hs, Ws):
    F1, F2, ID = _cells(rng, Hs, Ws, 4, 146)         # чешуйки около 4 см
    rnd = rng.random(4 * 146)[ID]
    e = _edge(F1, F2)
    border = np.exp(-(e / 1.4) ** 2)
    dome = np.clip(1.0 - F1, 0.0, 1.0)
    fine = wt._noise(rng, Hs, Ws, 200.0, 14.0)
    tone = 0.24 * (rnd - 0.5) + 0.16 * dome + 0.06 * fine - 1.2 * border
    hgt = dome + 0.25 * rnd + 0.1 * fine
    return tone, hgt


def _leaf(rng, Hs, Ws):
    """Листва: листья внахлёст — эллипсы 4–6 см со своим поворотом, глубиной и светом (верхний лист закрывает
    нижний), у листа светлее середина и тёмная жилка; между листьями тёмные просветы в глубину кома."""
    top = np.full((Hs, Ws), -1.0)
    tone = np.full((Hs, Ws), -2.0)
    hgt = np.full((Hs, Ws), -0.6)
    for _ in range(int(1.3 * Hs * Ws / 88.0)):
        y0, x0 = rng.uniform(0, Hs), rng.uniform(0, Ws)
        a, b = rng.uniform(6.0, 10.0), rng.uniform(3.5, 5.5)
        th = rng.uniform(0.0, TAU)
        d, lit = rng.random(), rng.random()
        R = int(math.ceil(a)) + 1
        ys = np.arange(int(y0) - R, int(y0) + R + 2)
        xs = np.arange(int(x0) - R, int(x0) + R + 2)
        dy, dx = ys[:, None] + 0.5 - y0, xs[None, :] + 0.5 - x0
        u = dx * math.cos(th) + dy * math.sin(th)
        v = -dx * math.sin(th) + dy * math.cos(th)
        r2 = (u / a) ** 2 + (v / (b * (1.0 - 0.25 * u / a))) ** 2
        ix = np.ix_(ys % Hs, xs % Ws)
        m = (r2 < 1.0) & (d > top[ix])
        vt = 0.7 * (lit - 0.5) + 0.5 * (d - 0.5) - 0.35 * r2 - 0.5 * np.exp(-(v / 0.6) ** 2) * (np.abs(u) < 0.8 * a)
        vt = vt + 0.5 * (lit > 0.9)
        top[ix] = np.where(m, d, top[ix])
        tone[ix] = np.where(m, vt, tone[ix])
        hgt[ix] = np.where(m, 0.6 * d + 0.4 * (1.0 - r2), hgt[ix])
    return tone, hgt


def _needle(rng, Hs, Ws):
    """Хвоя: штрихи хвоинок крест-накрест (около 2 см, с 14 м — щетина, а не муть), побеги внахлёст (пятна
    около 12 см светлее и темнее), между побегами тёмные просветы в глубину лапы."""
    s1 = _streaks(rng, Hs, Ws, 0.6, 7.0, 0.9)
    s2 = _streaks(rng, Hs, Ws, -0.6, 7.0, 0.9)
    shoot = wt._noise(rng, Hs, Ws, Ws * MM / 120.0, Hs * MM / 120.0)
    deep = wt._noise(rng, Hs, Ws, 40.0, 2.0)
    s = np.maximum(s1, s2)
    tone = (0.45 * s + 0.2 * deep + 0.25 * shoot - 1.1 * np.clip(-shoot - 0.7, 0.0, 2.0)
            - 0.6 * np.clip(-s - 0.6, 0.0, 2.0))
    return tone, s + 0.6 * shoot


BANDS = {"birch": _birch, "birch_base": _birch_base, "pine_low": _pine_low, "pine_high": _pine_high,
         "spruce": _spruce, "leaf": _leaf, "needle": _needle}


def _mult(tone, K, tint):
    """Множитель цвета (линейный): среднее MEAN по каждому каналу, не выше 1."""
    t = np.clip(MEAN * (1.0 + (K * tone)[..., None] * np.array(tint)), 0.0, 1.0)
    for _ in range(8):
        t = np.clip(t * (MEAN / t.reshape(-1, 3).mean(0)), 0.0, 1.0)
    return t


def _nrm(h, slope):
    """Нормали из поля высоты: средний наклон — slope (рад), бесшовно."""
    gx, gy = wt._grad(h, True)
    k = slope / (math.sqrt(float((gx * gx + gy * gy).mean())) + 1e-12)
    n = np.stack([-k * gx, -k * gy, np.ones_like(gx)], -1)
    return n / np.linalg.norm(n, axis=-1, keepdims=True)


def vram_kib():
    """Память в видеокарте с мипмапами (×4/3), КиБ: на маке с Apple M Godot сжимает в BC (S3TC/BPTC)."""
    m = 4.0 / 3.0
    return dict(col_bc7=round(W * H * 1.0 * m / 1024), col_bc1=round(W * H * 0.5 * m / 1024),
                nrm_bc5=round(W * H * 1.0 * m / 1024), each_uncompressed_rgba8=round(W * H * 4 * m / 1024))


def build_sheet(out_dir, seed=SEED):
    """Лист в out_dir: bark_col.png (множитель) и bark_nrm.png (нормали). Возвращает пути и числа."""
    t0 = time.perf_counter()
    rng = np.random.default_rng(seed)
    col = np.empty((H, W, 3))
    nrm = np.empty((H, W, 3))
    strips = {}
    for name, n in STRIPS:
        tone, hgt = BANDS[name](rng, n, W)
        K, slope, tint = LOOK[name]
        m, nv = _mult(tone, K, tint), _nrm(hgt, slope)
        r0 = LAYOUT[name][0]
        idx = np.arange(-GUT, n + GUT) % n
        col[r0 - GUT:r0 + n + GUT] = m[idx]
        nrm[r0 - GUT:r0 + n + GUT] = nv[idx]
        lum = m.mean(-1)
        strips[name] = dict(rows=[int(r0), int(n)], period_m=round(period(name), 3),
                            mean_lin=round(float(m.mean()), 4), contrast=round(float(lum.std() / MEAN), 3),
                            dark_share=round(float((lum < 0.35 * MEAN).mean()), 3))
    t1 = time.perf_counter()
    os.makedirs(out_dir, exist_ok=True)
    paths = dict(col=os.path.join(out_dir, "bark_col.png"), nrm=os.path.join(out_dir, "bark_nrm.png"))
    nb = dict(col=wt.write_png(paths["col"], wt.to8(wt.l2s(col))),
              nrm=wt.write_png(paths["nrm"], wt.to8(nrm * 0.5 + 0.5)))
    return dict(**paths, size=[W, H], mm_per_texel=MM, t_bark_m=round(T_BARK, 3), bytes=nb, vram_kib=vram_kib(),
                strips=strips, seed=seed,
                seconds=dict(make=round(t1 - t0, 2), png=round(time.perf_counter() - t1, 2)))


if __name__ == "__main__":
    import argparse
    import json
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="art/out/tex")
    A = ap.parse_args(argv)
    print(json.dumps(build_sheet(A.out), ensure_ascii=False))
