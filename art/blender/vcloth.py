"""Лист фактуры ткани для предметов — кули, рогожа, мешки (техарт, 30.11.2026; отзыв владельца об общем виде:
«добавить фактуры и рисунка мелким деталям типа мешков»). Кодом, numpy, без скачиваний.

Раскладка — как у листа дерева (woodtex.py), поэтому развёртку дают сами add_log (бока — полоса A, торцы — круги)
и add_board (полоса B). Рисунок бесшовный по всему листу: его период делит 512 и 1024 точки, значит полосы A, B и
круги — одна и та же ткань, швов на окружности нет.
- kind="bast" — рогожа: полотняное переплетение лыковых лент шириной около 1,9 см (8 точек при 2,4 м на лист),
  ленты разной ширины и тона, вдоль ленты — разлохмаченные волокна, на перекрёстках — тень;
- kind="linen" — холст: мелкое полотно (нити тоньше точки), утолщения нитей полосами, лёгкая пятнистость.
Плотность — 2,3 мм на точку: точка экрана с 14 м — 4,5–7 мм, рисунок не растянут.
Цвет — множитель со средним MEAN (как у дерева): цвет вершин заранее делится на MEAN, палитра в среднем та же.
build_sheet(out_dir, kind, N=1024) -> dict(пути, байты, среднее, видеопамять). Одно зерно — те же байты.
"""
import os
import time

import numpy as np

import woodtex as wt

MEAN = wt.MEAN
SEED = {"bast": 3301, "linen": 3302}


def _pnoise(rng, N, fx, fy, power=1.0):
    """Периодический шум N×N: полоса частот вокруг (fx, fy) периодов на лист, нормирован к std 1."""
    f = np.fft.fftfreq(N) * N
    FX, FY = np.meshgrid(f, f)
    amp = np.exp(-((FX / max(fx, 0.5)) ** 2 + (FY / max(fy, 0.5)) ** 2)) * (1 + np.hypot(FX, FY)) ** (-power * 0.5)
    amp[0, 0] = 0.0
    spec = amp * (rng.normal(size=(N, N)) + 1j * rng.normal(size=(N, N)))
    a = np.real(np.fft.ifft2(spec))
    return (a - a.mean()) / (a.std() + 1e-9)


def _normals(h, k):
    """Нормали из высоты h (периодической): касательное пространство, зелёный — вверх по листу (как woodtex)."""
    gx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * 0.5
    gy = (np.roll(h, 1, 0) - np.roll(h, -1, 0)) * 0.5          # строка 0 — верх листа
    n = np.stack([-gx * k, -gy * k, np.ones_like(h)], -1)
    return n / np.linalg.norm(n, axis=-1, keepdims=True)


def _bast(N, rng):
    """Рогожа: ленты основы вдоль V (по столбцам), утка вдоль U (по строкам), полотняное переплетение."""
    S = 8                                       # ширина ленты, точек (1,9 см)
    nu, nv = N // S, (N // 2) // S              # по V период 512: полоса A — вся окружность
    jit_u = rng.uniform(-1.2, 1.2, nu)          # граница ленты чуть гуляет
    jit_v = rng.uniform(-1.2, 1.2, nv)
    tone_u = rng.normal(0, 1, nu)
    tone_v = rng.normal(0, 1, nv)
    hue_u = rng.normal(0, 1, nu)
    hue_v = rng.normal(0, 1, nv)
    x = np.arange(N)
    y = np.arange(N)
    iu = (x // S) % nu
    iv = (y // S) % nv
    fu = (x % S + 0.5 + jit_u[iu] * 0.3) / S                 # место поперёк ленты 0…1
    fv = (y % S + 0.5 + jit_v[iv] * 0.3) / S
    FU, FV = np.meshgrid(fu, fv)
    IU, IV = np.meshgrid(iu, iv)
    warp_top = ((IU + IV) % 2) == 0                           # какая лента сверху на этом перекрёстке
    prof_u = np.sin(np.clip(FU, 0, 1) * np.pi) ** 0.6         # выпуклость ленты основы поперёк
    prof_v = np.sin(np.clip(FV, 0, 1) * np.pi) ** 0.6
    # волокна вдоль лент: основа — вдоль V (частый шум по столбцам), уток — вдоль U
    fib_u = _pnoise(rng, N, 3.0, 160.0)                       # основа: вдоль V медленно, поперёк быстро
    fib_v = _pnoise(rng, N, 160.0, 3.0)
    fray = _pnoise(rng, N, 90.0, 90.0, 0.5)
    # высота: верхняя на перекрёстке лента выпуклая поперёк себя и выгибается вдоль — ныряет под соседнюю
    h = np.where(warp_top, 0.35 + 0.65 * prof_u * (0.7 + 0.3 * prof_v), 0.35 + 0.65 * prof_v * (0.7 + 0.3 * prof_u))
    edge = np.where(warp_top, prof_u, prof_v)                 # к краю ленты темнее — щель между лентами
    tone = np.where(warp_top, tone_u[IU] + 0.35 * fib_u, tone_v[IV] + 0.35 * fib_v)
    hue = np.where(warp_top, hue_u[IU], hue_v[IV])
    lum = 1.0 + 0.10 * tone + 0.05 * fray - 0.30 * (1 - edge) ** 2
    col = np.stack([lum * (1 + 0.035 * hue), lum, lum * (1 - 0.06 * hue)], -1)
    hgt = h + 0.08 * fray + 0.05 * np.where(warp_top, fib_u, fib_v)
    return col, hgt, 1.6


def _linen(N, rng):
    """Холст: нити тоньше точки — ровный тон, полосы утолщений по основе и утку, мягкие пятна."""
    slub_u = _pnoise(rng, N, 1.0, 200.0)                      # полосы вдоль V
    slub_v = _pnoise(rng, N, 200.0, 1.0)
    blot = _pnoise(rng, N, 6.0, 6.0, 1.5)
    fine = _pnoise(rng, N, 300.0, 300.0, 0.2)
    lum = 1.0 + 0.035 * slub_u + 0.035 * slub_v + 0.045 * blot + 0.02 * fine
    col = np.stack([lum * 1.0, lum * 0.995, lum * 0.985], -1)
    hgt = 0.5 + 0.10 * slub_u + 0.10 * slub_v + 0.15 * fine
    return col, hgt, 1.0


def build_sheet(out_dir, kind="bast", N=1024):
    t0 = time.perf_counter()
    rng = np.random.default_rng(SEED[kind])
    col, hgt, k = (_bast if kind == "bast" else _linen)(N, rng)
    col = col * (MEAN / col.reshape(-1, 3).mean(0))             # среднее по каждому каналу — MEAN
    col = np.clip(col, 0.0, 1.0)
    nrm = _normals(hgt, k)
    os.makedirs(out_dir, exist_ok=True)
    tag = "cloth_" + kind
    paths = dict(col=os.path.join(out_dir, tag + "_col.png"), nrm=os.path.join(out_dir, tag + "_nrm.png"))
    nbytes = dict(col=wt.write_png(paths["col"], wt.to8(wt.l2s(col))),
                  nrm=wt.write_png(paths["nrm"], wt.to8(nrm * 0.5 + 0.5)))
    m = 4.0 / 3.0
    return dict(tag=tag, N=N, **paths, bytes=nbytes, mean=[round(float(x), 4) for x in col.reshape(-1, 3).mean(0)],
                contrast=round(float(col[..., 1].std()), 4), mm_per_px=round(wt.T_LOG / N * 1000, 2),
                vram_kib=dict(col_bc1=round(N * N * 0.5 * m / 1024), nrm_bc5=round(N * N * 1.0 * m / 1024)),
                seconds=round(time.perf_counter() - t0, 2))


# =====================================================================================================================
# Ткани фигуры (техарт, 30.11.2026; слово владельца: «проработать модельки крестьян носильщиков… глубину, фактуру на
# одежду, что-то поинтереснее»). Договор с сеткой — art/anim/cloth.py (его правит аниматор): номер ткани — в альфе
# цвета вершин (номер / 7), TEXCOORD_0 — метры (u — по окружности части, шов сзади; v — вдоль её оси).
# Шесть слоёв — номера 1–6; кожа (0) и лицо (7) листа не берут. Плитка TILE_M = 0,5 м на 1024 точки (0,49 мм).
# Лист — стопка 1024 × 1024·6 для Texture2DArray Godot, цвет и нормали отдельно (cloth_layers_col.jpg — JPEG 92,
# cloth_layers_nrm.jpg — JPEG 95, без прореживания цвета 4:4:4 — см. save_jpg); слой k стопки — ткань номер k + 1.
# Сборщик пишет JPEG, читает его обратно и меряет, сколько отняло сжатие (числа «jpg» у слоя).
# Цвет — множитель со средним 1 по каждому каналу, цвет крашения не меняет. Хранится ЛИНЕЙНО и пополам (среднее
# CLOTH_MEAN = 0,5, без кривой sRGB): шейдер берёт его без source_color и умножает на cloth_gain = 2. Линейно —
# потому что Godot считает мипмапы по байтам: у клетки понёвы и щелей между нитями перепады резкие, в sRGB даль
# темнела бы. Запас до 2 — блики на толстых нитях и кончиках завитков не обрезаются.
# Понёва — исключение: её слой — доли трёх нитей клетки (R — фон, G — красная, B — светлая) с тенью переплетения;
# цвета нитей — раскраска в шейдере (PONEVA ниже, те же числа), RGB вершин даёт только тон; доли — с подставкой
# PONEVA_BIAS.
# Нити считаются на двойной сетке (2048) и сводятся 2×2: края нитей без лесенки. Всё периодично: число нитей,
# ячеек и завитков на плитку целое, шум — через БПФ; плитка бесшовна по u и по v. Одно зерно — те же байты.
# Что читается издали (точка экрана с 14 м — около 4,7 мм при угле обзора 30° и 1600 строках): тон, полосы
# утолщений, рубчик сукна (4 нити саржи — 16,7 мм), клетка понёвы (5 см), завитки овчины (1–1,5 см). Нити льна
# (1,6–2 мм) — только вблизи: 2 м и лупа.
# =====================================================================================================================

TILE_M = 0.5
LAYERS = ("linen", "linen_white", "wool", "poneva", "leather", "fur")     # номера 1–6 — имена FABRIC из art/anim/cloth.py
LAYER_TITLE = dict(linen="лён небелёный", linen_white="лён белёный", wool="сукно", poneva="понёва",
                   leather="кожа обуви", fur="овчина")
ROUGH = dict(linen=0.85, linen_white=0.85, wool=0.95, poneva=0.95, leather=0.6, fur=1.0)   # шейдер держит те же
CLOTH_MEAN = 0.5
# доли нитей понёвы лежат с подставкой 16/255 (шейдер вычитает poneva_bias): у нуля JPEG обрезал бы звон вверх и
# подмешивал светлую нить в тёмное поле — без подставки клетка теряла 8 % контраста на мипмапе 3 (замер 30.11)
PONEVA_BIAS = 16.0 / 255.0
SEED_LAYER = {name: 3311 + i for i, name in enumerate(LAYERS)}
# понёва: раппорт 20 нитей по 2,5 мм = 5 см, основа и уток одинаковы (клетка квадратная): 0 — фон, 1 — красная,
# 2 — светлая. Тёмное поле 13 нитей (3,25 см), красная полоса 3 нити, светлая нить, красная полоса 3 нити.
PONEVA_SETT = (0,) * 13 + (1, 1, 1, 2, 1, 1, 1)
# раскраски понёвы, sRGB: фон, красная нить, светлая нить (прикидка: тёмно-синяя или чёрная с красной и белой нитью)
PONEVA = (("синяя", "#1F2D4F", "#A33A2C", "#E3DCCB"),
          ("чёрная", "#1C1A1D", "#A8382B", "#DCD3C0"),
          ("тёмная", "#182238", "#8A2A2E", "#D8CFBA"))


def _down2(a):
    """Двойная сетка -> обычная: среднее 2×2 по первым двум осям."""
    return 0.25 * (a[0::2, 0::2] + a[1::2, 0::2] + a[0::2, 1::2] + a[1::2, 1::2])


def _up2(a):
    """Обычная сетка -> двойная повтором точек (только для плавных полей)."""
    return np.repeat(np.repeat(a, 2, 0), 2, 1)


def _rows(rng, n, M, f, power=1.0):
    """n периодических рядов длиной M: шум около f периодов на ряд, у каждого ряда std 1."""
    fr = np.fft.rfftfreq(M) * M
    amp = np.exp(-(fr / max(f, 0.5)) ** 2) * (1.0 + fr) ** (-0.5 * power)
    amp[0] = 0.0
    spec = amp * (rng.normal(size=(n, fr.size)) + 1j * rng.normal(size=(n, fr.size)))
    a = np.fft.irfft(spec, n=M, axis=1)
    return (a - a.mean(1, keepdims=True)) / (a.std(1, keepdims=True) + 1e-9)


def _pdir(rng, N, f_along, f_across, ang):
    """Периодический шум N×N, вытянутый под углом ang: вдоль — f_along периодов на лист, поперёк — f_across."""
    f = np.fft.fftfreq(N) * N
    FX, FY = np.meshgrid(f, f)
    ka = FX * np.cos(ang) + FY * np.sin(ang)
    kc = -FX * np.sin(ang) + FY * np.cos(ang)
    amp = np.exp(-(ka / max(f_along, 0.5)) ** 2 - (kc / max(f_across, 0.5)) ** 2)
    amp[0, 0] = 0.0
    a = np.real(np.fft.ifft2(amp * (rng.normal(size=(N, N)) + 1j * rng.normal(size=(N, N)))))
    return (a - a.mean()) / (a.std() + 1e-9)


def _blur(a, sigma):
    """Размытие Гаусса по тору (через БПФ), sigma — в точках."""
    f = np.fft.fftfreq(a.shape[0])
    g = np.exp(-2.0 * (np.pi * sigma) ** 2 * (f[:, None] ** 2 + f[None, :] ** 2))
    return np.real(np.fft.ifft2(np.fft.fft2(a) * g))


def _edges(rng, n, M, jit):
    """Границы n нитей на M точек: ширина нити гуляет на ±jit, сумма ровно M — плитка бесшовна."""
    e = np.concatenate([[0.0], np.cumsum(1.0 + rng.uniform(-jit, jit, n))])
    return e * (M / e[-1])


def _thread_at(X, e):
    """Координата X (точки, любая) -> номер нити и место поперёк неё 0…1."""
    Xm = np.mod(X, e[-1])
    i = np.clip(np.searchsorted(e, Xm, side="right") - 1, 0, len(e) - 2).astype(np.int32)
    return i, (Xm - e[i]) / (e[i + 1] - e[i])


def _prof(f, th):
    """Сечение нити: 1 посередине, к краям 0; толстая нить (th > 1) закрывает щель, тонкая — открывает."""
    q = (f - 0.5) / (0.5 * th)
    return np.sqrt(np.clip(1.0 - q * q, 0.0, 1.0))


def _thickness(rng, n, M, band, along, slub, thr, slub_f=24.0, corr=6.0):
    """Толщина n нитей вдоль их длины (n × M): полосами по соседним нитям (band), плавно вдоль (along) и редкие
    утолщения длиной 1–2 см (slub, порог thr в сигмах). -> (толщина, утолщения)."""
    per = _rows(rng, 1, n, n / corr, 0.0)[0]                   # соседние нити похожи: полосы около corr нитей
    own = rng.normal(0.0, 1.0, n)
    knots = np.clip(_rows(rng, n, M, slub_f, 0.0) - thr, 0.0, None) * slub
    th = 1.0 + band * (0.7 * per + 0.3 * own)[:, None] + along * _rows(rng, n, M, 6.0) + knots
    return th, knots


def _weave(rng, M, nu, nv, twill, jit, wob, thu, thv):
    """Переплетение на сетке M×M: основа — столбцы (идёт вдоль v), уток — строки (вдоль u). twill — саржа 2/2,
    иначе полотно. wob — как гуляют нити, точек. -> dict массивов M×M."""
    eu, ev = _edges(rng, nu, M, jit), _edges(rng, nv, M, jit)
    dx = _up2(_pnoise(rng, M // 2, 5.0, 5.0, 2.0)) * wob
    dy = _up2(_pnoise(rng, M // 2, 5.0, 5.0, 2.0)) * wob
    yy, xx = np.mgrid[0:M, 0:M]
    ou, ov = rng.uniform(0.0, M, 2)                             # край плитки — не край нити
    iu, fu = _thread_at(xx + 0.5 + dx - ou, eu)
    iv, fv = _thread_at(yy + 0.5 + dy - ov, ev)
    tu, tv = thu[iu, yy], thv[iv, xx]
    pu, pv = _prof(fu, tu), _prof(fv, tv)
    warp = ((iu + iv) % 4) < 2 if twill else ((iu + iv) % 2) == 0
    au, av = np.sin(np.pi * fu), np.sin(np.pi * fv)             # нить сверху выгибается над нитью снизу
    h = np.where(warp, pu * (0.72 + 0.28 * av) * tu, pv * (0.72 + 0.28 * au) * tv)
    return dict(warp=warp, iu=iu, iv=iv, fu=fu, fv=fv, yy=yy, xx=xx, vis=np.where(warp, pu, pv), h=h)


def _warp(a, wx, wy):
    """Сдвиг поля a на (wx, wy) точек по тору, билинейно."""
    N = a.shape[0]
    yy, xx = np.mgrid[0:N, 0:N]
    X, Y = xx + wx, yy + wy
    x0, y0 = np.floor(X).astype(np.int64), np.floor(Y).astype(np.int64)
    fx, fy = X - x0, Y - y0
    x0, y0, x1, y1 = x0 % N, y0 % N, (x0 + 1) % N, (y0 + 1) % N
    return (a[y0, x0] * (1 - fx) * (1 - fy) + a[y0, x1] * fx * (1 - fy) + a[y1, x0] * (1 - fx) * fy
            + a[y1, x1] * fx * fy)


def _wrinkles(rng, N, f_soft, f_line, n_lines=3, width=0.7, along=0.12, wavy=0.0):
    """Мелкая складка: плавные волны (f_soft периодов на лист) и заломы в n_lines направлениях; width — ширина
    залома (у ткани мягкая складка 0,7, у кожи острый залом 0,28)."""
    soft = _pnoise(rng, N, f_soft, f_soft, 2.0)
    lines = np.zeros((N, N))
    for k in range(n_lines):
        ang = rng.uniform(0.0, np.pi)
        z = _pdir(rng, N, f_line * along, f_line, ang)           # вытянут вдоль ang: нули — линии заломов
        if wavy:
            z = _warp(z, wavy * _pnoise(rng, N, 6.0, 6.0, 2.0), wavy * _pnoise(rng, N, 6.0, 6.0, 2.0))
        fade = np.clip(0.5 + 0.6 * _pnoise(rng, N, 3.0, 3.0, 2.0), 0.0, 1.0)
        lines += np.exp(-(z / width) ** 2) * fade
    return soft, lines


def _linen_layer(rng, N, white):
    """Холст: полотно, нити 2 мм (небелёный) или 1,6 мм (белёный); утолщения полосами и узелками; мелкая складка."""
    M = 2 * N
    nu, nv = (320, 304) if white else (256, 240)
    band, along, slub, thr, corr = (0.06, 0.04, 0.30, 2.1, 8.0) if white else (0.12, 0.06, 0.45, 1.6, 9.0)
    thu, ku = _thickness(rng, nu, M, band, along, slub, thr, corr=corr)
    thv, kv = _thickness(rng, nv, M, band, along, slub, thr, corr=corr)
    w = _weave(rng, M, nu, nv, False, 0.12 if white else 0.24, 0.8 if white else 1.5, thu, thv)
    iu, iv, yy, xx, warp = w["iu"], w["iv"], w["yy"], w["xx"], w["warp"]
    tone_k, hue_k = (0.03, 0.006) if white else (0.06, 0.018)
    tone_u = tone_k * (0.7 * _rows(rng, 1, nu, nu / corr, 0.0)[0] + 0.3 * rng.normal(0, 1, nu))
    tone_v = tone_k * (0.7 * _rows(rng, 1, nv, nv / corr, 0.0)[0] + 0.3 * rng.normal(0, 1, nv)) - 0.01
    hue_u, hue_v = rng.normal(0, 1, nu), rng.normal(0, 1, nv)
    fib_u, fib_v = _rows(rng, nu, M, 160.0, 0.0), _rows(rng, nv, M, 160.0, 0.0)
    tone = np.where(warp, tone_u[iu] + 0.03 * fib_u[iu, yy], tone_v[iv] + 0.03 * fib_v[iv, xx])
    knot = np.where(warp, ku[iu, yy], kv[iv, xx])
    hue = np.where(warp, hue_u[iu], hue_v[iv])
    lum = (1.0 + tone + 0.30 * knot) * (1.0 - (0.32 if white else 0.42) * (1.0 - w["vis"]) ** 1.5)
    col = np.stack([lum * (1 + hue_k * hue), lum, lum * (1 - 1.4 * hue_k * hue)], -1)
    col, h = _down2(col), _down2(w["h"]) * (0.8 if white else 1.0)
    blot = _pnoise(rng, N, 6.0, 6.0, 1.5)
    col *= (1.0 + (0.02 if white else 0.035) * blot)[..., None]
    soft, lines = _wrinkles(rng, N, 9.0, 26.0)
    hgt = 1.6 * h + 2.2 * soft - 1.4 * lines                    # высота в точках листа
    return col, hgt, 0.8 if white else 0.85


def _wool_layer(rng, N):
    """Сукно: саржа 2/2 из толстой шерсти (нить 5,7 мм), косой рубчик через 16 мм, валяный пушок поверх нитей."""
    M = 2 * N
    n = 88
    thu, _ = _thickness(rng, n, M, 0.06, 0.07, 0.15, 2.0, 10.0)
    thv, _ = _thickness(rng, n, M, 0.06, 0.07, 0.15, 2.0, 10.0)
    w = _weave(rng, M, n, n, True, 0.10, 2.6, thu * 1.08, thv * 1.08)
    iu, iv, warp = w["iu"], w["iv"], w["warp"]
    tone_u = 0.035 * (0.5 * _rows(rng, 1, n, n / 4.0, 0.0)[0] + 0.5 * rng.normal(0, 1, n))
    tone_v = 0.035 * (0.5 * _rows(rng, 1, n, n / 4.0, 0.0)[0] + 0.5 * rng.normal(0, 1, n))
    # косой рубчик: координата вдоль диагонали саржи в нитях; гребень — середина перекрытия основы
    diag = (iu + w["fu"] + iv + w["fv"] - 1.5) / 4.0
    rib = np.cos(2.0 * np.pi * diag)
    lum = (1.0 + np.where(warp, tone_u[iu], tone_v[iv]) + 0.11 * rib) * (1.0 - 0.18 * (1.0 - w["vis"]) ** 2)
    h = w["h"] + 0.6 * rib
    lum, h = _down2(lum), _down2(h)
    h = 0.45 * h + 0.55 * _blur(h, 2.2)                         # валяние сглаживает нити, рубчик остаётся
    fuzz = _pnoise(rng, N, 220.0, 220.0, 0.0)                   # пушок — отдельные волоски
    felt = _pnoise(rng, N, 40.0, 40.0, 1.0)                     # комки валяния 5–10 мм
    blot = _pnoise(rng, N, 5.0, 5.0, 1.5)
    lum = lum * (1.0 + 0.04 * fuzz + 0.03 * felt + 0.03 * blot)
    col = np.stack([lum * 1.004, lum, lum * 0.992], -1)
    soft, lines = _wrinkles(rng, N, 7.0, 18.0, 2)
    hgt = 4.5 * h + 0.35 * fuzz + 0.5 * felt + 2.6 * soft - 0.9 * lines
    return col, hgt, 0.6


def _poneva_layer(rng, N):
    """Понёва: шерстяная клетка 5 см, полотно из нитей 2,5 мм. Цвет — доли нитей (R фон, G красная, B светлая)."""
    M = 2 * N
    n = 200
    thu, _ = _thickness(rng, n, M, 0.05, 0.05, 0.2, 2.0, 14.0)
    thv, _ = _thickness(rng, n, M, 0.05, 0.05, 0.2, 2.0, 14.0)
    w = _weave(rng, M, n, n, False, 0.08, 1.2, thu * 1.04, thv * 1.04)
    iu, iv, warp = w["iu"], w["iv"], w["warp"]
    sett = np.array(PONEVA_SETT, np.int32)
    cid = np.where(warp, sett[iu % sett.size], sett[iv % sett.size])
    tone = np.where(warp, 0.03 * rng.normal(0, 1, n)[iu], 0.03 * rng.normal(0, 1, n)[iv])
    shade = (1.0 + tone) * (1.0 - 0.22 * (1.0 - w["vis"]) ** 1.5)
    col = (cid[..., None] == np.arange(3)[None, None, :]) * shade[..., None]
    col, h = _down2(col), _down2(w["h"])
    fuzz = _pnoise(rng, N, 200.0, 200.0, 0.0)
    col *= (1.0 + 0.035 * fuzz + 0.02 * _pnoise(rng, N, 6.0, 6.0, 1.5))[..., None]
    soft, lines = _wrinkles(rng, N, 8.0, 20.0, 2)
    hgt = 2.2 * h + 0.25 * fuzz + 2.4 * soft - 1.0 * lines
    return col, hgt, 0.5


def _cells(rng, N, cell, jit=0.8):
    """Ячейки на торе: точки по одной в клетке cell×cell со сдвигом; -> F1, F2 (расстояния до двух ближних, точки),
    номер ближней ячейки (строка, столбец)."""
    g = N // cell
    off = rng.uniform(0.5 - jit / 2, 0.5 + jit / 2, (g, g, 2))
    yy, xx = np.mgrid[0:N, 0:N] + 0.5 + rng.uniform(0.0, cell, 2)[:, None, None]   # сетка ячеек — не по краю плитки
    cy, cx = (yy // cell).astype(np.int32), (xx // cell).astype(np.int32)
    F1 = np.full((N, N), 1e9)
    F2 = np.full((N, N), 1e9)
    near = np.zeros((N, N, 2), np.int32)
    for oy in (-1, 0, 1):
        for ox in (-1, 0, 1):
            ny, nx = cy + oy, cx + ox
            my, mx = ny % g, nx % g
            py = (ny + off[my, mx, 0]) * cell
            px = (nx + off[my, mx, 1]) * cell
            d = np.hypot(yy - py, xx - px)
            closer = d < F1
            F2 = np.where(closer, F1, np.minimum(F2, d))
            F1 = np.where(closer, d, F1)
            near[closer] = np.stack([my, mx], -1)[closer]
    return F1, F2, near


def _leather_layer(rng, N):
    """Кожа обуви: мерея — бугорки 2 мм с бороздками, заломы 2–6 см в три стороны, пятна выделки."""
    F1, F2, near = _cells(rng, N, 4, 0.85)
    grain = np.sqrt(np.clip((F2 - F1) / 1.6, 0.0, 1.0))         # бугорок мереи, у границы ячейки — бороздка
    cell_tone = rng.normal(0, 1, (N // 4, N // 4))[near[..., 0], near[..., 1]]
    soft, lines = _wrinkles(rng, N, 6.0, 30.0, 3, 0.30, along=0.35, wavy=14.0)
    blot = _pnoise(rng, N, 5.0, 5.0, 1.0)
    spots = _pnoise(rng, N, 24.0, 24.0, 1.0)
    lum = (1.0 + 0.09 * blot + 0.03 * spots + 0.025 * cell_tone) * (1.0 - 0.24 * (1.0 - grain)) \
        * (1.0 - 0.24 * np.clip(lines, 0.0, 1.0)) * (1.0 + 0.05 * np.clip(soft, 0.0, None))
    col = np.stack([lum * 1.01, lum, lum * 0.985], -1)
    hgt = 0.9 * grain + 3.0 * soft - 1.8 * lines
    return col, hgt, 1.0


def _fur_layer(rng, N):
    """Овчина: завитки-локоны 1–1,5 см (спираль на куполе), под ними мелкие завитки 5 мм; щели между локонами
    тёмные, кончики светлее. Для покрывала спящего (мех вверх), опушки и меха шапки."""
    yy, xx = np.mgrid[0:N, 0:N] + 0.5
    H = np.full((N, N), -1e9)
    T = np.zeros((N, N))
    S = np.zeros((N, N))                                         # спираль завитка: бороздка между прядями темнее
    twist = 1.8 * _pnoise(rng, N, 28.0, 28.0, 1.0)              # завиток не циркульный: фаза гуляет
    for cell, rmin, rmax, lift, amp in ((16, 0.62, 0.98, 0.35, 1.0), (8, 0.55, 0.95, 0.0, 0.55)):
        g = N // cell
        off = rng.uniform(0.15, 0.85, (g, g, 2))
        R = rng.uniform(rmin, rmax, (g, g)) * cell
        rot = rng.uniform(0.0, 2 * np.pi, (g, g))
        chir = rng.choice((-1.0, 1.0), (g, g))
        pitch = rng.uniform(0.26, 0.48, (g, g))
        base = rng.uniform(0.0, lift, (g, g)) * cell
        tone = rng.normal(0, 1, (g, g))
        sy, sx = rng.uniform(0.0, cell, 2)                       # сетка завитков — не по краю плитки
        Y, X = yy + sy, xx + sx
        cy, cx = (Y // cell).astype(np.int32), (X // cell).astype(np.int32)
        for oy in (-1, 0, 1):
            for ox in (-1, 0, 1):
                ny, nx = cy + oy, cx + ox
                my, mx = ny % g, nx % g
                dy = Y - (ny + off[my, mx, 0]) * cell
                dx = X - (nx + off[my, mx, 1]) * cell
                Rk = R[my, mx]
                r = np.hypot(dx, dy) / Rk
                th = np.arctan2(dy, dx) * chir[my, mx] + rot[my, mx]
                dome = np.clip(1.0 - r * r, 0.0, 1.0) ** 0.38
                spiral = np.cos(th + 2.0 * np.pi * r / pitch[my, mx] + twist)
                curl = spiral * np.clip(r * 3.0, 0.0, 1.0) * dome
                hk = base[my, mx] + Rk * amp * (dome * 0.91 + 0.09 * curl)
                hk = np.where(r < 1.0, hk, -1e9)
                win = hk > H
                H = np.where(win, hk, H)
                T = np.where(win, tone[my, mx], T)
                S = np.where(win, curl, S)
    gap = H < -1e8
    H = np.where(gap, -2.0, H)
    hn = (H - H[~gap].mean()) / (H[~gap].std() + 1e-9)
    fiber = _pnoise(rng, N, 260.0, 260.0, 0.0)
    lum = (1.0 + 0.07 * T + 0.13 * np.clip(hn, -2.5, 2.0) + 0.04 * fiber + 0.07 * S) * np.where(gap, 0.5, 1.0)
    lum *= 1.0 + 0.04 * _pnoise(rng, N, 5.0, 5.0, 1.5)
    col = np.stack([lum * 1.006, lum, lum * 0.985], -1)
    hgt = H + 0.25 * fiber
    return col, hgt, 0.6


_LAYER_FN = dict(linen=lambda r, N: _linen_layer(r, N, False), linen_white=lambda r, N: _linen_layer(r, N, True),
                 wool=_wool_layer, poneva=_poneva_layer, leather=_leather_layer, fur=_fur_layer)


def _box(a, k):
    """Среднее k×k — грубо, как мипмап уровня log2(k)."""
    n = a.shape[0] // k
    return a[:n * k, :n * k].reshape(n, k, n, k, *a.shape[2:]).mean((1, 3))


def layer_stats(col, nrm):
    """Числа слоя: контраст тона (std яркости множителя) на мипмапах 0, 3, 4 — что остаётся с 2 и с 14 м;
    шов — ранг пары точек через край плитки среди обычных пар соседей (0,99 и выше — шов виден); наклон нормалей."""
    lum = col.mean(-1)
    seam_u = (np.abs(np.diff(lum, axis=1)).mean(0) < np.abs(lum[:, 0] - lum[:, -1]).mean()).mean()
    seam_v = (np.abs(np.diff(lum, axis=0)).mean(1) < np.abs(lum[0] - lum[-1]).mean()).mean()
    rel = lum / lum.mean()
    tilt = np.degrees(np.arccos(np.clip(nrm[..., 2], -1, 1)))
    return dict(contrast_mip0=round(float(rel.std()), 4), contrast_mip3=round(float(_box(rel, 8).std()), 4),
                contrast_mip4=round(float(_box(rel, 16).std()), 4), seam_u=round(float(seam_u), 2),
                seam_v=round(float(seam_v), 2), tilt_mean_deg=round(float(tilt.mean()), 1),
                tilt_mip3_deg=round(float(np.degrees(np.arccos(np.clip(
                    _box(nrm, 8)[..., 2] / np.linalg.norm(_box(nrm, 8), axis=-1), -1, 1))).mean()), 1))


JPG_Q = dict(col=92, nrm=95)


def save_jpg(path, rgb, quality):
    """JPEG без прореживания цвета (4:4:4) через OpenImageIO из поставки Blender; строки сверху вниз, 0…1 как есть.
    Не save_render, как у земли (art/blender/ground_tex.py): Blender пишет 4:2:0, цветовые каналы — вполовину,
    а у понёвы доли нитей и у нормалей x и y лежат как раз в цвете. Замер 30.11 с 4:2:0: клетка понёвы на мипмапе 3
    теряла 17 % контраста, нормали ошибались в среднем на 4–9°, до 75° у овчины."""
    import OpenImageIO as oiio
    a = np.ascontiguousarray(np.clip(np.round(rgb * 255.0), 0, 255).astype(np.uint8))
    h, w = a.shape[:2]
    spec = oiio.ImageSpec(w, h, 3, "uint8")
    spec.attribute("Compression", "jpeg:%d" % quality)
    spec.attribute("jpeg:subsampling", "4:4:4")
    out = oiio.ImageOutput.create(path)
    if out is None or not out.open(path, spec) or not out.write_image(a):
        raise RuntimeError("JPEG не записан: %s" % oiio.geterror())
    out.close()
    return os.path.getsize(path)


def load_rgb(path):
    """Картинка через Blender -> массив строк сверху вниз, 0…1 как в файле."""
    import bpy
    im = bpy.data.images.load(path)
    w, h = im.size
    buf = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(buf)
    bpy.data.images.remove(im)
    return buf.reshape(h, w, 4)[::-1, :, :3].astype(np.float64)


def _unpack_nrm(a8):
    """Нормаль из байтов так, как её берёт Godot: x и y из R и G, z достроен (синий канал не нужен)."""
    xy = a8[..., :2] / 255.0 * 2.0 - 1.0
    z = np.sqrt(np.clip(1.0 - (xy ** 2).sum(-1), 0.0, 1.0))
    return np.concatenate([xy, z[..., None]], -1)


def _check(col, k=8):
    """Контраст клетки понёвы (синяя раскраска) на мипмапе log2(k): std яркости к среднему."""
    col = col - PONEVA_BIAS
    g, r, w = (wt.s2l(np.array([int(h[i:i + 2], 16) / 255.0 for i in (1, 3, 5)])) for h in PONEVA[0][1:])
    lum = (col[..., 0:1] * g + col[..., 1:2] * r + col[..., 2:3] * w) @ np.array([0.2126, 0.7152, 0.0722])
    b = _box(lum, k) if k > 1 else lum
    return round(float((b / lum.mean()).std()), 4)


def build_layers(out_dir, N=1024, only=None):
    """Шесть слоёв ткани фигуры стопкой: out_dir/cloth_layers_col.jpg (линейный множитель / 2) и
    cloth_layers_nrm.jpg. Нужен Blender (JPEG пишет он). -> dict(имена файлов, байты, числа слоёв с разницей
    JPEG и исходника, видеопамять, время). Массивы — в «arrays»: прочитанные из JPEG, как их возьмёт Godot."""
    t0 = time.perf_counter()
    cols, nrms, stats = [], [], {}
    for name in LAYERS if only is None else only:
        t1 = time.perf_counter()
        rng = np.random.default_rng(SEED_LAYER[name])
        col, hgt, k = _LAYER_FN[name](rng, N)
        if name == "poneva":
            col = col / col.sum(-1).mean()                      # доли нитей: в среднем тень 1
        else:
            col = col / col.reshape(-1, 3).mean(0)              # множитель со средним 1 по каждому каналу
        col = np.clip(col * CLOTH_MEAN + (PONEVA_BIAS if name == "poneva" else 0.0), 0.0, 1.0)
        nrm = _normals(hgt, k)
        cols.append(col)
        nrms.append(nrm)
        stats[name] = dict(layer=len(cols) - 1, fabric=len(cols), title=LAYER_TITLE[name],
                           mean=[round(float(x), 4) for x in col.reshape(-1, 3).mean(0)],
                           clip_share=round(float((col >= 0.999).mean()), 5),
                           seconds=round(time.perf_counter() - t1, 1), **layer_stats(col, nrm))
    os.makedirs(out_dir, exist_ok=True)
    col_all = np.concatenate(cols, 0)
    nrm_all = np.concatenate(nrms, 0)
    names = dict(col="cloth_layers_col.jpg", nrm="cloth_layers_nrm.jpg")
    src = dict(col=wt.to8(col_all), nrm=wt.to8(nrm_all * 0.5 + 0.5))
    paths = {k: os.path.join(out_dir, v) for k, v in names.items()}
    nbytes = {k: save_jpg(paths[k], src[k] / 255.0, JPG_Q[k]) for k in names}
    got = {k: np.round(load_rgb(paths[k]) * 255.0) for k in names}
    cols, nrms = [], []
    for k, name in enumerate(stats):
        sl = slice(k * N, (k + 1) * N)
        c0, c1 = src["col"][sl].astype(np.float64), got["col"][sl]
        m0, m1 = src["nrm"][sl].astype(np.float64), got["nrm"][sl]
        n0, n1 = _unpack_nrm(m0), _unpack_nrm(m1)
        ang = np.degrees(np.arccos(np.clip((n0 * n1).sum(-1) / np.linalg.norm(n0, axis=-1)
                                           / np.linalg.norm(n1, axis=-1), -1.0, 1.0)))
        jpg = dict(col_mean=round(float(np.abs(c1 - c0).mean()), 2), col_max=int(np.abs(c1 - c0).max()),
                   nrm_mean=round(float(np.abs(m1 - m0).mean()), 2), nrm_max=int(np.abs(m1 - m0).max()),
                   nrm_deg_mean=round(float(ang.mean()), 2), nrm_deg_max=round(float(ang.max()), 1))
        if name == "poneva":
            jpg["check_mip3_png_jpg"] = [_check(c0 / 255.0), _check(c1 / 255.0)]
            jpg["check_mip0_png_jpg"] = [_check(c0 / 255.0, 1), _check(c1 / 255.0, 1)]
        else:
            jpg["contrast_mip3_png_jpg"] = [stats[name]["contrast_mip3"], layer_stats(c1 / 255.0, n1)["contrast_mip3"]]
        stats[name]["jpg"] = jpg
        cols.append(c1 / 255.0)
        nrms.append(n1)
    mip = sum((N >> i) ** 2 for i in range(int(np.log2(N)) + 1)) / (N * N)
    L = len(cols)
    vram = dict(col_bc7_mib=round(L * N * N * 1.0 * mip / 2 ** 20, 2), nrm_bc5_mib=round(L * N * N * 1.0 * mip / 2 ** 20, 2))
    return dict(files=names, N=N, layers=L, tile_m=TILE_M, mm_per_px=round(TILE_M / N * 1000, 3), bytes=nbytes,
                stats=stats, vram=vram, seconds=round(time.perf_counter() - t0, 1),
                arrays=dict(col=cols, nrm=nrms))
