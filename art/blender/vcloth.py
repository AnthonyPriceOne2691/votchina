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
