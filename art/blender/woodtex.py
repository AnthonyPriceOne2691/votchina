"""Лист фактуры дерева «Вотчины» — кодом, без скачиваний (numpy и стандартная библиотека Python).

Один общий лист на все деревянные постройки (визуальный стиль §5, §9): бока брёвен, доски (тёс, дверь,
крыльцо, причелины) и торцы. Три файла:
  wood_gNNN_col.png  цвет-множитель (sRGB): волокна светлее и темнее, трещины, сучки. Среднее в каждой
                     области листа — MEAN (линейно). Цвет вершин модели заранее делится на MEAN, поэтому
                     в среднем палитра не меняется: лист только добавляет узор. NNN — сила × 100.
  wood_gNNN_nrm.png  карта нормалей (касательное пространство, как в glTF и Godot: зелёный — вверх по листу).
  wood_flow.png      направление и сила анизотропии (Godot: anisotropy_flowmap): R,G — вдоль U, A — сила
                     (B — та же сила, как ждёт KHR_materials_anisotropy). На торцах 0: блика вдоль волокна нет.
Раскладка (доли стороны листа, строки сверху вниз — как в PNG и glTF):
  0 … 1/2    полоса A, бока брёвен: U — вдоль оси (повтор по всей ширине, T_LOG м на ширину листа),
             V — по окружности (окружность = высота полосы без полей)
  1/2 … 3/4  полоса B, доски: U — вдоль доски (T_BOARD м на ширину), V — поперёк (W_BOARD м на высоту полосы)
  3/4 … 1    четыре круга торцов: годичные кольца, ядро, трещины усушки, грани топора (бревно рубили)
Полосы бесшовны и по ширине, и по высоте: шум строится в частотах (БПФ), трещины и сучки — по кругу.
Поля по 1/64 стороны сверху и снизу полосы — продолжение того же повтора, чтобы фильтр и мипмапы не брали соседа.
Один размер, одна сила и одно зерно дают побайтно тот же PNG: кодировщик PNG свой, без метаданных.
"""
import math
import os
import struct
import time
import zlib

import numpy as np

SEED = 2911                      # зерно листа: один лист на всю игру
GUT = 1.0 / 64                   # поле у полосы, доля стороны
A_TOP, A_BOT = 0.0, 0.5          # полоса брёвен
B_TOP, B_BOT = 0.5, 0.75         # полоса досок
C_TOP = 0.75                     # круги торцов
R_DISC = 0.125 - GUT             # радиус круга торца, доля стороны
T_LOG = 2.4                      # м вдоль бревна на ширину листа
T_BOARD = 2.4                    # м вдоль доски на ширину листа
W_BOARD = 1.1                    # м поперёк доски на высоту полосы B (самая широкая доска — тёс, 1,05 м)
MEAN = 0.80                      # среднее множителя, линейно
LEVELS = {"weak": 0.25, "medium": 0.5, "strong": 1.0}
TINT = np.array([1.0, 1.07, 1.18])   # тёмное волокно чуть теплее и гуще, светлое — бледнее
FLOW_N = 256                     # сторона карты анизотропии


def log_v(q):
    """Доля окружности бревна q (0..1) -> строка листа сверху (доля стороны), полоса A без полей."""
    return A_TOP + GUT + q * (A_BOT - A_TOP - 2 * GUT)


def board_v(m):
    """Метры поперёк доски m (0..W_BOARD) -> строка листа сверху, полоса B без полей."""
    return B_TOP + GUT + (m / W_BOARD) * (B_BOT - B_TOP - 2 * GUT)


def disc_center(k):
    """Центр круга торца k (0..3): (доля по ширине, доля сверху)."""
    return ((k % 4) / 4.0 + 0.125, C_TOP + 0.125)


# ---------------------------------------------------------------- поля
def _noise(rng, H, W, fx, fy):
    """Бесшовный шум H×W: белый шум, отфильтрованный в частотах. fx, fy — сколько волн на ширину и на высоту."""
    F = np.fft.rfft2(rng.standard_normal((H, W)))
    ky = np.fft.fftfreq(H)[:, None] * H
    kx = np.fft.rfftfreq(W)[None, :] * W
    F *= np.exp(-0.5 * ((kx / fx) ** 2 + (ky / fy) ** 2))
    F[0, 0] = 0.0
    out = np.fft.irfft2(F, s=(H, W))
    return out / (out.std() + 1e-12)


def _wrap(d, P):
    return (d + 0.5 * P) % P - 0.5 * P


def _sig(x):
    return 1.0 / (1.0 + np.exp(-np.clip(x, -60.0, 60.0)))


def _cracks(rng, H, W, n, sc):
    """Трещины усушки вдоль волокна: тонкие, длиной в четверть-половину ширины, концы сходят на нет."""
    Y, X = np.mgrid[0:H, 0:W].astype(np.float64)
    out = np.zeros((H, W))
    for _ in range(n):
        y0, x0 = rng.uniform(0, H), rng.uniform(0, W)
        k, ph, amp = int(rng.integers(1, 3)), rng.uniform(0, 2 * np.pi), rng.uniform(1.5, 5.0) * sc
        half = rng.uniform(0.14, 0.28) * W
        dy = _wrap(Y - (y0 + amp * np.sin(2 * np.pi * k * X / W + ph)), H)
        t = _wrap(X - x0, W) / half
        win = np.clip(1.0 - t * t, 0.0, 1.0)
        wid = (0.7 + 1.5 * win) * sc + 1e-3
        out += np.exp(-(dy / wid) ** 2) * win
    return np.minimum(out, 1.0)


def _knots(rng, H, W, n, sc, rx=(8.0, 13.0), ry=(6.0, 9.0)):
    """Сучки: тёмная сердцевина и светлое кольцо вокруг."""
    Y, X = np.mgrid[0:H, 0:W].astype(np.float64)
    core, ring = np.zeros((H, W)), np.zeros((H, W))
    for _ in range(n):
        x0, y0 = rng.uniform(0, W), rng.uniform(0, H)
        a, b = rng.uniform(*rx) * sc, rng.uniform(*ry) * sc
        rr = np.sqrt((_wrap(X - x0, W) / a) ** 2 + (_wrap(Y - y0, H) / b) ** 2)
        core += np.exp(-2.2 * rr * rr)
        ring += np.exp(-((rr - 1.25) / 0.22) ** 2)
    return np.minimum(core, 1.0), np.minimum(ring, 1.0)


def _band_logs(rng, H, W, sc):
    """Бок окорённого бревна: пятна, пряди, тонкие бороздки волокон, пологие грани обтёски, трещины, сучки."""
    big = _noise(rng, H, W, 2.0, 5.0)        # пятна: ≈20 см поперёк, ≈1 м вдоль
    mid = _noise(rng, H, W, 5.0, 26.0)       # пряди: ≈4 см поперёк, ≈50 см вдоль
    fine = _noise(rng, H, W, 10.0, 70.0)     # волокна: ≈1,5 см, ≈25 см
    facet = _noise(rng, H, W, 3.0, 12.0)     # обтёска: пологие грани ≈9 см
    crease = np.exp(-(fine / 0.30) ** 2)
    cr = _cracks(rng, H, W, 4, sc)
    kc, kr = _knots(rng, H, W, 3, sc)
    base = 0.55 * big + 0.40 * mid
    base /= base.std()
    tone = 0.6 * base - 0.5 * (crease - crease.mean()) - 1.6 * cr - 1.3 * kc + 0.25 * kr
    hgt = 0.8 * facet + 0.3 * mid - 0.35 * crease + 0.5 * kc
    return tone, hgt, cr, None


def _band_boards(rng, H, W, sc):
    """Тёс и доски: слои вдоль доски (поздняя древесина темнее и выступает — доска выветрена), пряди, трещины."""
    Y = np.mgrid[0:H, 0:W][0].astype(np.float64)
    warp = 1.1 * _noise(rng, H, W, 1.5, 2.0) + 0.25 * _noise(rng, H, W, 5.0, 8.0)
    late = (0.5 + 0.5 * np.cos(2 * np.pi * (22 * Y / H + warp))) ** 4
    big = _noise(rng, H, W, 1.5, 3.0)
    mid = _noise(rng, H, W, 4.0, 14.0)
    fine = _noise(rng, H, W, 10.0, 60.0)
    crease = np.exp(-(fine / 0.30) ** 2)
    cr = _cracks(rng, H, W, 2, sc)
    kc, kr = _knots(rng, H, W, 1, sc, rx=(7.0, 10.0), ry=(5.0, 7.0))
    base = 0.5 * big + 0.35 * mid
    base /= base.std()
    tone = (0.55 * base - 0.6 * (late - late.mean()) - 0.4 * (crease - crease.mean())
            - 1.5 * cr - 1.2 * kc + 0.2 * kr)
    hgt = 0.9 * late + 0.35 * mid - 0.4 * crease + 0.4 * kc
    return tone, hgt, cr, None


def _disc(rng, S, R, sc):
    """Торец: кольца вокруг сердцевины (чуть смещена), ядро темнее, тёмная кромка, трещины усушки от края
    внутрь, пологие грани топора — в Древней Руси брёвна рубили, а не пилили."""
    Y, X = np.mgrid[0:S, 0:S].astype(np.float64)
    cx = S / 2 + rng.uniform(-0.08, 0.08) * R
    cy = S / 2 + rng.uniform(-0.08, 0.08) * R
    dx, dy = X - cx, Y - cy
    r = np.hypot(dx, dy)
    th = np.arctan2(dy, dx)
    w = _noise(rng, S, S, 3.0, 3.0)
    sp = rng.uniform(6.5, 9.0) * sc
    rr = (r * (1 + 0.035 * np.sin(3 * th + rng.uniform(0, 2 * np.pi)) + 0.02 * np.sin(5 * th + rng.uniform(0, 2 * np.pi)))
          + 2.0 * sc * w)
    late = (0.5 + 0.5 * np.cos(2 * np.pi * rr / sp)) ** 2
    heart = _sig((0.55 * R - r) / (0.05 * R))
    rim = _sig((r - 0.96 * R) / (0.02 * R))
    cr = np.zeros((S, S))
    for _ in range(int(rng.integers(1, 4))):
        d = th - rng.uniform(-np.pi, np.pi)
        along, across = r * np.cos(d), np.abs(r * np.sin(d))
        r_in = rng.uniform(0.05, 0.45) * R
        wid = (0.6 + 1.9 * np.clip(along / R, 0.0, 1.0)) * sc
        cr += np.exp(-(across / wid) ** 2) * np.clip((along - r_in) / (0.08 * R), 0.0, 1.0)
    cr = np.minimum(cr, 1.0)
    ax, ay = rng.uniform(-0.25, 0.25, 2) * R
    angs = rng.uniform(0, 2 * np.pi) + np.arange(4) * np.pi / 2 + rng.uniform(-0.3, 0.3, 4)
    fac = -np.max(np.stack([(dx - ax) * np.cos(q) + (dy - ay) * np.sin(q) for q in angs]), axis=0)
    tone = -0.6 * (late - late.mean()) - 0.2 * heart - 0.5 * rim - 1.6 * cr + 0.15 * w
    hgt = -0.5 * late + 0.2 * w
    return tone, hgt, cr, fac


def _grad(h, wrap):
    """Наклон поля: по X — вправо, по Y — вверх по листу (к меньшему номеру строки)."""
    if wrap:
        gx = 0.5 * (np.roll(h, -1, 1) - np.roll(h, 1, 1))
        gy = 0.5 * (np.roll(h, 1, 0) - np.roll(h, -1, 0))
    else:
        gr, gx = np.gradient(h)
        gy = -gr
    return gx, gy


def _normals(hgt, cr, fac, grain, target, wrap):
    """Нормали: мелкий рельеф со средним наклоном grain×target (рад), трещины — бороздки, грани топора."""
    gx, gy = _grad(hgt, wrap)
    k = grain * target / (math.sqrt(float((gx * gx + gy * gy).mean())) + 1e-12)
    cx, cy = _grad(cr, wrap)
    sx, sy = k * gx - 0.9 * grain * cx, k * gy - 0.9 * grain * cy
    if fac is not None:
        fx, fy = _grad(fac, False)
        sx, sy = sx + 0.07 * grain * fx, sy + 0.07 * grain * fy
    n = np.stack([-sx, -sy, np.ones_like(sx)], -1)
    return n / np.linalg.norm(n, axis=-1, keepdims=True)


def _mult(tone, grain, K):
    """Множитель цвета (линейный): среднее MEAN по каждому каналу, не выше 1."""
    t = np.clip(MEAN * (1.0 + (grain * K * tone)[..., None] * TINT), 0.0, 1.0)
    for _ in range(3):
        t = np.clip(t * (MEAN / t.reshape(-1, 3).mean(0)), 0.0, 1.0)
    return t


_FIELDS = {}


def _fields(N, seed):
    if (N, seed) not in _FIELDS:
        rng = np.random.default_rng(seed)
        sc, g = N / 1024.0, int(round(N * GUT))
        A = _band_logs(rng, N // 2 - 2 * g, N, sc)
        B = _band_boards(rng, N // 4 - 2 * g, N, sc)
        D = [_disc(rng, N // 4, N // 8 - g, sc) for _ in range(4)]
        _FIELDS[(N, seed)] = (A, B, D, g)
    return _FIELDS[(N, seed)]


# ---------------------------------------------------------------- цвет, PNG
def l2s(x):
    x = np.asarray(x, dtype=np.float64)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(np.maximum(x, 0.0), 1 / 2.4) - 0.055)


def s2l(x):
    x = np.asarray(x, dtype=np.float64)
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def to8(x):
    return np.clip(np.round(np.asarray(x) * 255.0), 0, 255).astype(np.uint8)


def write_png(path, a):
    """PNG без метаданных (фильтр Sub, zlib 6): одинаковый массив — одинаковые байты. Возвращает размер."""
    a = np.ascontiguousarray(a, dtype=np.uint8)
    H, W, C = a.shape
    rows = a.reshape(H, W * C).astype(np.int16)
    f = rows.copy()
    f[:, C:] = (rows[:, C:] - rows[:, :-C]) & 0xFF
    raw = np.empty((H, W * C + 1), np.uint8)
    raw[:, 0] = 1
    raw[:, 1:] = f

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, {3: 2, 4: 6}[C], 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw.tobytes(), 6)) + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def write_jpg(path, rgb, quality):
    """JPEG без прореживания цвета (4:4:4) через OpenImageIO из поставки Blender; rgb — строки сверху вниз, 0…1 как
    есть. Возвращает размер. Общий для всех листов игры, где в цвете лежат данные: нормали (x и y — в цвете), доли
    нитей тканей. Не save_render: Blender пишет JPEG 4:2:0, цветовые каналы — вполовину. Замер 30.11: нормали тканей
    ошибались в среднем на 4–9°, до 75° у овчины; клетка понёвы на мипмапе 3 теряла 17 % контраста.
    Окно ловит это в game/art/tools/check_materials.gd (заголовок JPEG: прореживание — «мимо»)."""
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


def flow_map(n):
    """Карта анизотропии: брёвна и доски — вдоль U, полная сила; круги торцов — без анизотропии."""
    f = np.empty((n, n, 4), np.uint8)
    f[:] = (255, 128, 255, 255)
    f[int(round(n * C_TOP)):] = (128, 128, 0, 0)
    return f


def vram_kib(N, n_flow=FLOW_N):
    """Память в видеокарте с мипмапами (×4/3), КиБ. На маке с Apple M Godot сжимает в S3TC/BPTC (BC)."""
    m = 4.0 / 3.0
    return dict(col_bc1=round(N * N * 0.5 * m / 1024), col_bc7=round(N * N * 1.0 * m / 1024),
                nrm_bc5=round(N * N * 1.0 * m / 1024), flow_rgba8=round(n_flow * n_flow * 4 * m / 1024),
                each_uncompressed_rgba8=round(N * N * 4 * m / 1024))


def build_sheet(out_dir, N=1024, grain=0.5, seed=SEED):
    """Лист силы grain (0..1): PNG в out_dir. Возвращает пути, числа и массивы (для превью листа)."""
    t0 = time.perf_counter()
    A, B, D, g = _fields(N, seed)
    col = np.empty((N, N, 3))
    nrm = np.empty((N, N, 3))
    for top, (tone, hgt, cr, fac), K in ((0, A, 0.16), (N // 2, B, 0.17)):
        P = tone.shape[0]
        idx = np.arange(-g, P + g) % P
        col[top:top + P + 2 * g] = _mult(tone, grain, K)[idx]
        nrm[top:top + P + 2 * g] = _normals(hgt, cr, fac, grain, 0.20, True)[idx]
    S = N // 4
    for k, (tone, hgt, cr, fac) in enumerate(D):
        col[3 * S:, k * S:(k + 1) * S] = _mult(tone, grain, 0.18)
        nrm[3 * S:, k * S:(k + 1) * S] = _normals(hgt, cr, fac, grain, 0.15, False)
    t1 = time.perf_counter()
    os.makedirs(out_dir, exist_ok=True)
    tag = "wood_g%03d" % int(round(grain * 100))
    paths = dict(col=os.path.join(out_dir, tag + "_col.png"), nrm=os.path.join(out_dir, tag + "_nrm.png"),
                 flow=os.path.join(out_dir, "wood_flow.png"))
    c8 = to8(l2s(col))
    nbytes = dict(col=write_png(paths["col"], c8), nrm=write_png(paths["nrm"], to8(nrm * 0.5 + 0.5)),
                  flow=write_png(paths["flow"], flow_map(FLOW_N)))
    t2 = time.perf_counter()
    dec = s2l(c8 / 255.0)
    regs = (dec[:N // 2], dec[N // 2:3 * S], dec[3 * S:])
    nz = (nrm[:N // 2, :, 2], nrm[N // 2:3 * S, :, 2], nrm[3 * S:, :, 2])
    return dict(tag=tag, N=N, grain=grain, seed=seed, **paths, bytes=nbytes,
                seconds=dict(make=round(t1 - t0, 2), png=round(t2 - t1, 2)),
                mean=[round(float(rg.mean()), 4) for rg in regs],
                contrast=[round(float(rg.mean(-1).std() / MEAN), 4) for rg in regs],
                slope_deg=[round(math.degrees(float(np.arccos(np.clip(z, -1, 1)).mean())), 2) for z in nz],
                vram=vram_kib(N), col_lin=col, nrm_vec=nrm)


def sheet_preview(info, path, colors):
    """Лист для глаз, вдвое меньше: слева множитель на цветах палитры (брёвна, доски, торцы), справа нормали."""
    N = info["N"]
    pal = np.empty((N, N, 3))
    pal[:N // 2] = s2l(colors["log"])
    pal[N // 2:3 * N // 4] = s2l(colors["board"])
    pal[3 * N // 4:] = s2l(colors["end"])
    h = N // 2
    a = (pal / MEAN * info["col_lin"]).reshape(h, 2, h, 2, 3).mean((1, 3))
    b = (info["nrm_vec"] * 0.5 + 0.5).reshape(h, 2, h, 2, 3).mean((1, 3))
    gap = 8
    out = np.empty((h + 2 * gap, 2 * h + 3 * gap, 3))
    out[:] = (0.93, 0.90, 0.85)
    out[gap:gap + h, gap:gap + h] = l2s(np.clip(a, 0.0, 1.0))
    out[gap:gap + h, 2 * gap + h:2 * gap + 2 * h] = b
    return write_png(path, to8(out))
