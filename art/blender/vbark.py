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
С 02.12 у листа есть альфа (RGBA): вблизи лиственные кроны были комьями, теперь у берёзы, рябины, куста и дуба —
листовые карточки «ветка с листьями» с вырезом по альфе (план — docs/sessions/2026-11-29-техарт.md, «Стоп 30.11»).
У полос коры, листвы и хвои альфа 255 вместе с полями: шейдер игры режет только карточки (метка в CUSTOM0.w), у
коры дыр нет.
Раскладка: W × H = 2048 × 2560 точек. По ширине — вдоль ствола (повтор по всей ширине: T_BARK = 6,1 м коры),
по высоте — полосы сверху вниз (высота без полей в точках -> метры по кругу ствола):
  birch       216 -> 0,65 м  берёза: белая береста, отслойки поперёк, чечевички — чёрные чёрточки поперёк ствола
  birch_base  104 -> 0,31 м  берёза у комля: чёрные трещины вдоль ствола, грубые пластины между ними
  pine_low    168 -> 0,50 м  сосна внизу: толстые пластины, глубокие борозды, края пластин выветрены
  pine_high   104 -> 0,31 м  сосна вверху: тонкая кора чешуйками, светлые края, тонкие щели
  spruce       56 -> 0,17 м  ель: мелкая чешуя
  oak         192 -> 0,58 м  дуб: толстая серо-бурая кора, глубокие продольные борозды, гребни рвутся поперёк
  leaf        240 -> 0,72 м  листва для тёмных комьев в глубине кроны (и для старой кроны без карточек)
  needle      264 -> 0,79 м  хвоя для лап ели и сосны: побеги внахлёст (около 12 см) — штрихи хвоинок
                             крест-накрест, тёмные просветы между побегами
  cards      1024 строк      блок карточек: 12 плиток «ветка с листьями» (TILES), поля пустые
Полосы листвы и хвои высокие, чтобы лапа и ком ложились на них проекцией по своим осям без швов.
Блок карточек (с 02.12): плитки рисуются кодом — ветка от середины нижнего края (там крепление карточки), веточки,
листья по породе: берёза — ромбический двоякопильчатый 4,5–6,5 см; дуб — лопастной 8–12 см розетками на концах
веточек; рябина — сложный лист, 5–7 пар листочков; куст — округлый 6–9 см; у берёзы ещё висячие пряди. Листья —
внахлёст, у каждого свой наклон (нормали), тон и оттенок, жилка темнее. Плитка вырезана шестиугольником HEX (у
карточки 2×3 вершины, перерисовки на 18 % меньше квадрата), вокруг — пустое поле MARGIN: мипмапы до 4-го не берут
соседа. Под просветами — цвет соседних листьев (иначе вдали тёмная кайма). Вдали покрытие держит поправка шейдера:
альфа × (1 + k·уровень мипмапа); k подбирается здесь по породе — доля закрытого на мипмапах 1–4 та же, что на
нулевом, ±12 % (K_TOL), видимый край — VIS (порог 0,3 + мягкий край 0,2 в окне). k идёт в материал tree_<порода>.tres.
Проверка листа (check_sheet) с подсадками (self_test): дыра 6×6 в коре, пустая плитка, k с обратным знаком.
Толстый ствол полоса обходит по кругу несколько раз (vtrees: число повторов делит число граней по кругу), вдоль
ствола точек на метр столько же, сколько по кругу — рисунок не тянется.
Запуск (лист — в art/out/tex/, в git не идёт, пересобирается; пробу trees_look.py он собирает сам; печатает числа и
проверку листа, ошибка — код 1):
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
W, H = 2048, 2560                # точки листа (с 02.12 — с блоком карточек внизу)
MM = 3.0                         # мм коры на точку листа
T_BARK = W * MM / 1000.0         # м вдоль ствола на ширину листа
GUT = 12                         # поле у полосы, точки
MEAN = wt.MEAN                   # 0,80 — как у дерева
STRIPS = (("birch", 216), ("birch_base", 104), ("pine_low", 168), ("pine_high", 104), ("spruce", 56),
          ("oak", 192), ("leaf", 240), ("needle", 264))
# сила рисунка K, средний наклон нормалей (рад), оттенок тёмного по каналам (тёмное чуть теплее)
LOOK = {"birch": (0.38, 0.10, (1.0, 1.04, 1.10)), "birch_base": (0.30, 0.40, (1.0, 1.04, 1.10)),
        "pine_low": (0.30, 0.45, (1.0, 1.05, 1.12)), "pine_high": (0.32, 0.22, (1.0, 1.05, 1.12)),
        "spruce": (0.26, 0.28, (1.0, 1.04, 1.10)), "oak": (0.36, 0.48, (1.0, 1.05, 1.12)),
        "leaf": (0.32, 0.22, (1.0, 1.0, 1.02)),
        "needle": (0.34, 0.20, (1.0, 1.0, 1.02))}
# у листвы и хвои рельеф заметный (с 30.11): розетки гладкие, граней нет — лист и побег ловят свет порознь


def _layout():
    out, top = {}, 0
    for name, n in STRIPS:
        out[name] = (top + GUT, n)       # первая строка без поля, высота без полей
        top += n + 2 * GUT
    assert top == H - 1024, top          # ниже полос — блок карточек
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


def _oak(rng, Hs, Ws):
    """Дуб: гребни коры 4–6 см по кругу и 15–40 см вдоль, между ними глубокие тёмные борозды; гребни рвутся
    поперёк ствола, края гребней выветрены светлее."""
    F1, F2, ID = _cells(rng, Hs, Ws, 11, 22, jit=0.8, warp=0.25)   # 5 см по кругу, 28 см вдоль
    rnd = rng.random(11 * 22)[ID]
    e = _edge(F1, F2)
    furrow = np.exp(-(e / 3.2) ** 2)
    deep = np.exp(-(e / 5.5) ** 2) * (rnd > 0.45)                   # где-то борозда шире и глубже
    furrow = np.maximum(furrow, deep)
    ridge = np.exp(-((e - 6.0) / 2.6) ** 2)
    cross = np.exp(-(wt._noise(rng, Hs, Ws, 110.0, 3.0) / 0.16) ** 2)   # поперечные трещины гребней
    fine = wt._noise(rng, Hs, Ws, 200.0, 40.0)
    lichen = np.clip(wt._noise(rng, Hs, Ws, 12.0, 3.0) - 1.1, 0.0, 1.0)  # светлые пятна лишайника
    tone = (0.30 * (rnd - 0.5) + 0.10 * fine + 0.22 * ridge - 0.45 * cross * (1 - furrow) - 2.3 * furrow
            + 0.35 * lichen)
    hgt = np.minimum(e, 9.0) / 9.0 + 0.10 * fine - 0.35 * cross
    return tone, hgt


BANDS = {"birch": _birch, "birch_base": _birch_base, "pine_low": _pine_low, "pine_high": _pine_high,
         "spruce": _spruce, "oak": _oak, "leaf": _leaf, "needle": _needle}


# ---------------------------------------------------------------- блок карточек: ветки с листьями
CARD_ROW0 = H - 1024             # первая строка блока карточек (1536)
MARGIN = 12                      # пустое поле внутри плитки, точки: мипмапы до 4-го не берут соседа
HEX = (0.25, 0.55, 0.40)         # шестиугольник: полуширина низа, высота среднего ряда, полуширина верха (доли)
HEX_AREA = 0.5 * HEX[1] * (2 * HEX[0] + 1.0) + 0.5 * (1.0 - HEX[1]) * (1.0 + 2 * HEX[2])   # доля квадрата
VIS = 0.5                        # видимый край в окне: порог выреза 0,3 + мягкий край 0,2 (tree_wind.gdshader)
K_TOL = 0.12                     # доля закрытого на мипмапах 1–4 — как на нулевом, ±12 %
MIPS = 4
COVER = (0.30, 0.80)             # доля закрытого внутри шестиугольника у годной плитки
# плитка: x, y от верха блока, ширина, высота (точки), порода, вид
TILES = {"birch_a": (0, 0, 512, 512, "birch", "spray"), "birch_b": (512, 0, 512, 512, "birch", "spray"),
         "birch_c": (1024, 0, 512, 512, "birch", "spray"), "oak_a": (1536, 0, 512, 512, "oak", "spray"),
         "oak_b": (0, 512, 512, 512, "oak", "spray"), "oak_c": (512, 512, 512, 512, "oak", "spray"),
         "birch_s1": (1024, 512, 256, 512, "birch", "strand"), "birch_s2": (1280, 512, 256, 512, "birch", "strand"),
         "rowan_a": (1536, 512, 256, 256, "rowan", "spray"), "rowan_b": (1792, 512, 256, 256, "rowan", "spray"),
         "bush_a": (1536, 768, 256, 256, "bush", "spray"), "bush_b": (1792, 768, 256, 256, "bush", "spray")}
TILE_M = {"birch": 0.9, "oak": 1.4, "rowan": 0.7, "bush": 0.5, "strand": 0.5}   # метры на ширину плитки
KINDS = ("birch", "oak", "rowan", "bush")
# лист породы: длина, см; черешок, см; форма
LEAVES = {"birch": dict(len_cm=(4.5, 6.5), pet_cm=(1.2, 2.2)), "oak": dict(len_cm=(8.0, 12.0), pet_cm=(0.2, 0.6)),
          "rowan": dict(len_cm=(4.0, 6.0), pet_cm=(0.0, 0.1)), "bush": dict(len_cm=(6.0, 9.0), pet_cm=(0.6, 1.2))}
WMAX = {"birch": 0.40, "oak": 0.47, "rowan": 0.19, "bush": 0.49}       # наибольшая полуширина, доля длины
# ветка: доля высоты под стебель, веточек, где они (доли стебля), длина веточки у основания и у конца (доли
# ширины), угол к стеблю, шаг листьев по веточке (см), листьев в узле, угол листа к веточке, розетка на конце
SPRAY = {"birch": dict(stem=0.88, side=9, t=(0.06, 0.86), side_l=(0.46, 0.16), ang=(38, 62), node_cm=3.0,
                       per_node=2, leaf_ang=(28, 70), rosette=None),
         "oak": dict(stem=0.80, side=5, t=(0.10, 0.80), side_l=(0.40, 0.20), ang=(35, 65), node_cm=6.0,
                     per_node=1, leaf_ang=(30, 75), rosette=(5, 8)),
         "bush": dict(stem=0.86, side=5, t=(0.08, 0.80), side_l=(0.42, 0.18), ang=(35, 60), node_cm=4.2,
                      per_node=1, leaf_ang=(35, 75), rosette=None)}
TWIG_HUE = np.array([1.30, 0.92, 0.70], np.float32)    # веточки бурее листа (множитель к цвету листвы)
HUES = np.array([[1.0, 1.0, 1.0], [1.0, 1.0, 1.0], [1.07, 1.03, 0.84], [0.93, 0.98, 1.08], [1.04, 1.04, 0.98]],
                np.float32)
LOOK_CARD = (0.34, 0.40)         # сила рисунка, средний наклон нормалей листьев (рад)
FILL = {"birch": 0.52, "oak": 0.56, "rowan": 0.44, "bush": 0.56, "strand": 0.40}   # добор листьев до доли закрытого


def tile_uv(name, a, s):
    """Точка плитки -> UV развёртки Blender (v снизу вверх). a — доля ширины слева направо, s — доля высоты от
    нижнего края (крепление карточки — a = 0,5, s = 0); край плитки — внутри поля MARGIN."""
    x, y, w, h = TILES[name][:4]
    px = x + MARGIN + a * (w - 2 * MARGIN)
    row = CARD_ROW0 + y + h - MARGIN - s * (h - 2 * MARGIN)
    return (px / W, 1.0 - row / H)


def _saw(x):
    return x - np.floor(x) - 0.5


def _hw(kind, u):
    """Полуширина листа (доля длины) от доли длины u (0 — у черешка, 1 — кончик)."""
    u = np.clip(u, 0.0, 1.0)
    if kind == "birch":       # ромбический: широкое клиновидное основание, оттянутый кончик, двоякопильчатый край
        w = np.where(u < 0.32, 0.36 * np.sqrt(u / 0.32), 0.36 * ((1.0 - u) / 0.68) ** 1.25)
        return w * (1.0 + (u > 0.15) * (0.10 * np.abs(_saw(u * 11.0)) + 0.04 * np.abs(_saw(u * 29.0)) - 0.07))
    if kind == "oak":         # обратнояйцевидный, 4–5 пар округлых лопастей, ушки у основания
        env = 0.36 * np.maximum(np.sin(np.pi * u ** 0.75), 0.0) ** 0.8
        return env * (0.56 + 0.44 * np.abs(np.cos(np.pi * 4.5 * u)) ** 0.5) + 0.10 * np.exp(-((u - 0.05) / 0.05) ** 2)
    if kind == "rowan":       # ланцетный листочек, пильчатый в верхней части
        return 0.17 * np.maximum(np.sin(np.pi * u), 0.0) ** 0.7 * (1.0 + (u > 0.35) * (0.10 * np.abs(_saw(u * 14.0)) - 0.05))
    return 0.46 * np.maximum(np.sin(np.pi * u ** 0.85), 0.0) ** 0.55 * (1.0 + 0.05 * np.abs(_saw(u * 17.0)) - 0.025)   # куст


def _hex_mask(w, h, S=1):
    """Внутри шестиугольника карточки (с полем MARGIN): маска точек плитки w×h, нарисованной в S раз крупнее."""
    m = MARGIN * S
    Y, X = np.mgrid[0:h * S, 0:w * S].astype(np.float32) + 0.5
    a = (X - m) / (w * S - 2 * m)
    s = 1.0 - (Y - m) / (h * S - 2 * m)
    hb, ms, ht = HEX
    hw = np.where(s <= ms, hb + (0.5 - hb) * s / ms, 0.5 - (0.5 - ht) * (s - ms) / (1.0 - ms))
    return (s >= 0.0) & (s <= 1.0) & (np.abs(a - 0.5) <= hw)


class _Canvas:
    """Плитка, нарисованная в S раз крупнее: покрытие, глубина, тон, наклоны (по x вправо и по строкам вниз),
    оттенок. Всё рисуется в своей рамке — быстро."""

    def __init__(self, w, h, S=2):
        self.S, self.w2, self.h2 = S, w * S, h * S
        self.mask = _hex_mask(w, h, S)
        e = self.mask.copy()
        for _ in range(3):              # для вписывания листьев: шестиугольник, ужатый на 3 точки
            e &= np.roll(e, 1, 0) & np.roll(e, -1, 0) & np.roll(e, 1, 1) & np.roll(e, -1, 1)
        self.fit = e
        self.cov = np.zeros((h * S, w * S), np.float32)
        self.dep = np.full((h * S, w * S), -1e9, np.float32)
        self.tone = np.zeros((h * S, w * S), np.float32)
        self.sx = np.zeros((h * S, w * S), np.float32)
        self.sy = np.zeros((h * S, w * S), np.float32)
        self.hue = np.ones((h * S, w * S, 3), np.float32)
        self.leaves = 0

    def inside(self, x, y):
        xi, yi = int(math.floor(x)), int(math.floor(y))
        return 0 <= xi < self.w2 and 0 <= yi < self.h2 and bool(self.fit[yi, xi])

    def _box(self, cx, cy, R):
        y0, y1 = max(0, int(cy - R)), min(self.h2, int(cy + R) + 2)
        x0, x1 = max(0, int(cx - R)), min(self.w2, int(cx + R) + 2)
        if y0 >= y1 or x0 >= x1:
            return None
        Y, X = np.mgrid[y0:y1, x0:x1].astype(np.float32) + 0.5
        return (slice(y0, y1), slice(x0, x1)), X, Y

    def _put(self, sl, m, dep, tone, sx, sy, hue):
        if not m.any():
            return False
        self.cov[sl][m] = 1.0
        self.dep[sl][m] = dep
        self.tone[sl][m] = tone[m]
        self.sx[sl][m] = sx[m]
        self.sy[sl][m] = sy[m]
        self.hue[sl][m] = hue
        return True

    def line(self, ax, ay, bx, by, r0, r1, tone, dep):
        """Веточка, черешок, ось сложного листа: отрезок толщиной от r0 до r1 (точки), круглый в сечении."""
        box = self._box(0.5 * (ax + bx), 0.5 * (ay + by), 0.5 * math.hypot(bx - ax, by - ay) + max(r0, r1) + 1.0)
        if box is None:
            return
        sl, X, Y = box
        dx, dy = bx - ax, by - ay
        t = np.clip(((X - ax) * dx + (Y - ay) * dy) / (dx * dx + dy * dy + 1e-9), 0.0, 1.0)
        px, py = X - (ax + t * dx), Y - (ay + t * dy)
        d = np.sqrt(px * px + py * py)
        r = np.maximum(r0 + (r1 - r0) * t, 0.5)
        q = np.minimum(d / r, 0.97)
        m = (d < r) & self.mask[sl] & (dep > self.dep[sl])
        k = q / np.sqrt(1.0 - q * q)
        nd = np.maximum(d, 1e-6)
        self._put(sl, m, dep, tone - 0.35 * q * q, -k * px / nd, -k * py / nd, TWIG_HUE)

    def path(self, pts, r0, r1, tone, dep):
        n = len(pts) - 1
        for i in range(n):
            self.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], r0 + (r1 - r0) * i / n,
                      r0 + (r1 - r0) * (i + 1) / n, tone, dep)

    def leaf(self, kind, x0, y0, ang, ln, dep, tone0, hue, tilt, cup):
        """Лист от точки (x0, y0) под углом ang (x вправо, y вниз) длиной ln точек: форма _hw, светлее середина,
        жилка темнее, боковые жилки ёлочкой; наклоны — свой наклон листа, «лодочка» поперёк, кончик вниз."""
        ca, sa = math.cos(ang), math.sin(ang)
        box = self._box(x0 + 0.5 * ca * ln, y0 + 0.5 * sa * ln, (0.5 + WMAX[kind]) * ln + 1.0)
        if box is None:
            return
        sl, X, Y = box
        dx, dy = X - x0, Y - y0
        u = (dx * ca + dy * sa) / ln
        v = (-dx * sa + dy * ca) / ln
        hw = _hw(kind, u)
        m = (u >= 0.0) & (u <= 1.0) & (np.abs(v) <= hw) & self.mask[sl] & (dep > self.dep[sl])
        r = np.abs(v) / np.maximum(hw, 1e-4)
        rib = np.exp(-(v * ln / (0.9 * self.S)) ** 2) * (u < 0.93)
        vein = np.cos(TAU * (u * 7.0 - np.abs(v) * 5.0))
        tone = tone0 - 0.22 * (1.0 - u) ** 2 - 0.55 * rib + 0.06 * vein * (r < 0.85) - 0.25 * r ** 6
        su = tilt[0] - 0.35 * u
        sv = tilt[1] + cup * np.sign(v) * r + 0.5 * np.sign(v) * rib
        if self._put(sl, m, dep, tone, su * ca - sv * sa, su * sa + sv * ca, hue):
            self.leaves += 1

    def finish(self):
        """Ужать в S раз: покрытие — доля закрытых точек, тон, наклоны и оттенок — средние по закрытым."""
        S, h, w = self.S, self.h2 // self.S, self.w2 // self.S

        def ds(a):
            return a.reshape(h, S, w, S, *a.shape[2:]).mean((1, 3))
        cov = ds(self.cov)
        q = np.maximum(cov, 1e-6)
        return (cov, ds(self.tone * self.cov) / q, ds(self.sx * self.cov) / q, ds(self.sy * self.cov) / q,
                ds(self.hue * self.cov[..., None]) / q[..., None])


def _curve(p0, ang, L, bend, n=10):
    """Дуга от p0 под углом ang длиной L: середина отходит вбок на bend·L/2 (положительное — вправо от хода)."""
    ca, sa = math.cos(ang), math.sin(ang)
    p2 = (p0[0] + ca * L, p0[1] + sa * L)
    p1 = (p0[0] + 0.5 * ca * L - sa * bend * 0.5 * L, p0[1] + 0.5 * sa * L + ca * bend * 0.5 * L)
    out = []
    for i in range(n + 1):
        t = i / n
        out.append(((1 - t) ** 2 * p0[0] + 2 * t * (1 - t) * p1[0] + t * t * p2[0],
                    (1 - t) ** 2 * p0[1] + 2 * t * (1 - t) * p1[1] + t * t * p2[1]))
    return out


def _at(pts, t):
    """Точка и угол хода ломаной на доле t (по номерам точек)."""
    f = min(max(t, 0.0), 1.0) * (len(pts) - 1)
    i = min(int(f), len(pts) - 2)
    g = f - i
    a, b = pts[i], pts[i + 1]
    return (a[0] + (b[0] - a[0]) * g, a[1] + (b[1] - a[1]) * g), math.atan2(b[1] - a[1], b[0] - a[0])


def _leaves(cv, rng, kind, anchors, pc):
    """Листья по местам (x, y, угол, доля размера): черешок, потом лист; не влез в шестиугольник — повернуть к
    верху и ужать, опять нет — пропустить. Порядок и глубина вразброс: листья внахлёст."""
    lv = LEAVES[kind]
    for i in rng.permutation(len(anchors)):
        x, y, a, f = anchors[i]
        ln = rng.uniform(*lv["len_cm"]) * pc * f
        pet = rng.uniform(*lv["pet_cm"]) * pc
        for _ in range(3):
            ca, sa = math.cos(a), math.sin(a)
            bx, by = x + ca * pet, y + sa * pet
            pts = [(bx + ca * ln, by + sa * ln)]
            for uu, ww in ((0.35, 0.9), (0.7, 0.6)):
                wm = ww * WMAX[kind] * ln
                pts += [(bx + ca * uu * ln - sa * wm, by + sa * uu * ln + ca * wm),
                        (bx + ca * uu * ln + sa * wm, by + sa * uu * ln - ca * wm)]
            if all(cv.inside(px, py) for px, py in pts):
                break
            up = -0.5 * math.pi
            a = a + 0.35 * math.atan2(math.sin(up - a), math.cos(up - a))
            ln *= 0.8
            pet *= 0.8
        else:
            continue
        dep = float(rng.random())
        if pet > 0.5:
            cv.line(x, y, bx, by, 0.05 * pc, 0.05 * pc, -1.2, dep - 1e-3)
        cv.leaf(kind, bx, by, a, ln, dep, float(rng.normal(0.0, 0.33)), HUES[rng.integers(len(HUES))],
                rng.normal(0.0, 0.45, 2), float(rng.uniform(0.15, 0.45)))


def _paint(rng, w, h, kind, form):
    """Плитка «ветка с листьями» w×h: стебель от середины нижнего края вверх, веточки, листья породы. Сначала
    каркас (стебель, веточки, листья по узлам), потом добор: побеги с листьями по случайным местам веточек, пока
    закрыто меньше FILL (доля шестиугольника) — так плотность плитки не зависит от случая."""
    cv = _Canvas(w, h)
    S, m = cv.S, MARGIN * cv.S
    iw, ih = cv.w2 - 2 * m, cv.h2 - 2 * m
    pc = iw / (TILE_M["strand" if form == "strand" else kind] * 100.0)      # точек (крупных) на см
    base = (0.5 * cv.w2, cv.h2 - m - 0.5)
    up = -0.5 * math.pi
    twigs, anchors = [], []
    leaf_kind = "birch" if form == "strand" else kind

    def shoot(qx, qy, a, n_leaves, ln_cm, spread, f=(0.85, 1.0)):
        """Короткий побег от (qx, qy) под углом a длиной ln_cm с n_leaves листьями на конце."""
        ln = ln_cm * pc
        ex, ey = qx + math.cos(a) * ln, qy + math.sin(a) * ln
        if ln > 1.0:
            cv.line(qx, qy, ex, ey, 0.07 * pc, 0.05 * pc, -1.3, -0.5)
        return [(ex, ey, a + rng.uniform(-spread, spread), rng.uniform(*f)) for _ in range(n_leaves)]

    def compound(px, py, a):
        """Сложный лист рябины: ось и 5–7 пар листочков, листочек на конце."""
        rach = _curve((px, py), a, rng.uniform(0.24, 0.34) * iw, rng.uniform(-0.25, 0.25), 8)
        cv.path(rach, 0.07 * pc, 0.035 * pc, -1.0, -0.4)
        pairs = int(rng.integers(5, 8))
        out = []
        for k in range(pairs):
            (qx, qy), ar = _at(rach, (k + 0.6) / (pairs + 0.4))
            for sg in (-1, 1):
                out.append((qx, qy, ar + sg * math.radians(rng.uniform(55, 80)), 0.75 + 0.3 * k / pairs))
        (qx, qy), ar = _at(rach, 1.0)
        out.append((qx, qy, ar, 1.0))
        return out

    if form == "strand":                       # висячая прядь берёзы: пучок тонких побегов веером, короткие веточки
        for da in (-0.13, 0.0, 0.13):
            stem = _curve(base, up + da + rng.uniform(-0.04, 0.04), rng.uniform(0.80, 0.94) * ih,
                          rng.uniform(-0.15, 0.15), 16)
            cv.path(stem, 0.13 * pc, 0.05 * pc, -1.3, -0.5)
            twigs.append(stem)
            n = int(0.6 * ih / (3.2 * pc))
            for j in range(n):
                (qx, qy), a = _at(stem, (j + rng.uniform(0.3, 0.7)) / n)
                anchors += shoot(qx, qy, a + (1 if j % 2 else -1) * math.radians(rng.uniform(20, 45)),
                                 2 + int(rng.random() < 0.4), rng.uniform(0.6, 1.8), 0.6, (0.7, 0.9))

        def unit(gx, gy, qx, qy, d):
            return shoot(qx, qy, math.atan2(gy - qy, gx - qx), 2, min(d / pc - 2.5, 2.5), 0.6, (0.7, 0.9))
    elif kind == "rowan":                      # рябина: сложные листья вдоль стебля и на конце
        stem = _curve(base, up + rng.uniform(-0.1, 0.1), 0.84 * ih, rng.uniform(-0.2, 0.2))
        cv.path(stem, 0.22 * pc, 0.10 * pc, -1.3, -0.5)
        twigs.append(stem)
        nc = int(rng.integers(5, 7))
        for i in range(nc):
            (px, py), a0 = _at(stem, 0.12 + 0.8 * (i + rng.uniform(0.2, 0.8)) / nc)
            anchors += compound(px, py, a0 + (1 if i % 2 else -1) * math.radians(rng.uniform(35, 62)))
        (px, py), a0 = _at(stem, 1.0)
        anchors += compound(px, py, a0)

        def unit(gx, gy, qx, qy, d):
            return compound(qx, qy, math.atan2(gy - qy, gx - qx))
    else:
        P = SPRAY[kind]
        stem = _curve(base, up + rng.uniform(-0.12, 0.12), P["stem"] * ih, rng.uniform(-0.25, 0.25), 12)
        cv.path(stem, 0.28 * pc, 0.12 * pc, -1.3, -0.5)
        twigs.append(stem)
        n_side = P["side"]
        for i in range(n_side):
            t = P["t"][0] + (P["t"][1] - P["t"][0]) * (i + rng.uniform(0.2, 0.8)) / n_side
            (px, py), a_st = _at(stem, t)
            sg = 1 if i % 2 == 0 else -1
            a = a_st + sg * math.radians(rng.uniform(*P["ang"]))
            Ls = iw * (P["side_l"][0] + (P["side_l"][1] - P["side_l"][0]) * t) * rng.uniform(0.85, 1.1)
            tw = _curve((px, py), a, Ls, -sg * rng.uniform(0.1, 0.35), 8)
            cv.path(tw, 0.15 * pc, 0.07 * pc, -1.3, -0.5)
            twigs.append(tw)
            nodes = max(1, int(Ls / (P["node_cm"] * pc)))
            for j in range(nodes):
                (qx, qy), a_tw = _at(tw, (j + rng.uniform(0.3, 0.7)) / nodes)
                sj = 1 if j % 2 == 0 else -1
                for q in range(P["per_node"]):
                    anchors.append((qx, qy, a_tw + sj * math.radians(rng.uniform(*P["leaf_ang"]))
                                    + q * rng.uniform(-0.5, 0.5), rng.uniform(0.85, 1.0)))
            if P["rosette"]:
                (ex, ey), a_e = _at(tw, 1.0)
                anchors += [(ex, ey, a_e + rng.uniform(-1.4, 1.4), rng.uniform(0.85, 1.05))
                            for _ in range(int(rng.integers(*P["rosette"])))]
        (ex, ey), a_e = _at(stem, 1.0)
        anchors += [(ex, ey, a_e + rng.uniform(-1.2, 1.2), rng.uniform(0.85, 1.05))
                    for _ in range(int(rng.integers(*(P["rosette"] or (2, 4)))))]

        def unit(gx, gy, qx, qy, d):
            a = math.atan2(gy - qy, gx - qx)
            reach = d / pc - 0.5 * LEAVES[kind]["len_cm"][1]
            if P["rosette"]:                   # дуб: побег с розеткой листьев на конце
                return shoot(qx, qy, a, int(rng.integers(*P["rosette"])) - 1, min(max(reach, 2.0), 14.0), 1.3)
            return shoot(qx, qy, a, P["per_node"] + int(rng.random() < 0.5), min(max(reach, 0.3), 8.0), 0.9)
    _leaves(cv, rng, leaf_kind, anchors, pc)
    # добор: побег от ближайшей точки веточек к случайному просвету шестиугольника, листья — в просвет
    target = FILL["strand" if form == "strand" else kind]
    tw_pts = np.array([q for tw in twigs for q in tw], np.float32)
    my, mx = np.nonzero(cv.mask)
    for it in range(600):
        if it % 4 == 0 and float(cv.cov[cv.mask].mean()) >= target:
            break
        for _ in range(30):
            i = int(rng.integers(len(my)))
            if cv.cov[my[i], mx[i]] == 0.0:
                break
        gx, gy = float(mx[i]) + 0.5, float(my[i]) + 0.5
        dd = np.hypot(tw_pts[:, 0] - gx, tw_pts[:, 1] - gy)
        j = int(np.argmin(dd))
        qx, qy = float(tw_pts[j, 0]), float(tw_pts[j, 1])
        _leaves(cv, rng, leaf_kind, unit(gx, gy, qx, qy, float(dd[j])), pc)
        tw_pts = np.vstack([tw_pts, [[0.5 * (qx + gx), 0.5 * (qy + gy)]]]).astype(np.float32)
    return cv


def _fill(arr, valid, iters=48):
    """Цвет под просветами — от соседних листьев (по шагу за проход), дальше — среднее плитки."""
    a, v = arr.copy(), valid.copy()
    for _ in range(iters):
        if v.all():
            break
        s = np.zeros_like(a)
        c = np.zeros(v.shape, np.float32)
        for sh in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            sv = np.roll(v, sh, (0, 1))
            s += np.roll(a, sh, (0, 1)) * sv[..., None]
            c += sv
        new = (~v) & (c > 0)
        a[new] = s[new] / c[new][:, None]
        v = v | new
    if not v.all():
        a[~v] = a[v].mean(0)
    return a


def _tile(rng, w, h, kind, form):
    """Плитка: множитель цвета (линейный, среднее MEAN по закрытому), альфа, нормали; числа."""
    cv = _paint(rng, w, h, kind, form)
    cov, tone, sx, sy, hue = cv.finish()
    wgt = cov / max(float(cov.sum()), 1e-6)
    K, slope = LOOK_CARD
    t = np.clip(MEAN * (1.0 + K * tone)[..., None] * hue, 0.0, 1.0)
    for _ in range(8):
        t = np.clip(t * (MEAN / np.maximum((t * wgt[..., None]).reshape(-1, 3).sum(0), 1e-6)), 0.0, 1.0)
    k = slope / (math.sqrt(float((wgt * (sx * sx + sy * sy)).sum())) + 1e-9)
    n = np.stack([-k * sx, k * sy, np.ones_like(sx)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    both = _fill(np.concatenate([t, n], -1), cov > 0.02)
    nn = both[..., 3:] / np.linalg.norm(both[..., 3:], axis=-1, keepdims=True)
    hexm = _hex_mask(w, h)
    return both[..., :3], cov, nn, dict(kind=kind, form=form, leaves=cv.leaves,
                                        cover=round(float((cov >= VIS)[hexm].mean()), 3))


def _mips(a, n=MIPS):
    out = [a]
    for _ in range(n):
        b = out[-1]
        b = b[:b.shape[0] // 2 * 2, :b.shape[1] // 2 * 2]
        out.append(0.25 * (b[0::2, 0::2] + b[1::2, 0::2] + b[0::2, 1::2] + b[1::2, 1::2]))
    return out


def tile_alpha(alp, name):
    x, y, w, h = TILES[name][:4]
    return alp[CARD_ROW0 + y:CARD_ROW0 + y + h, x:x + w]


def _levels(alp):
    """Мипмапы альфы каждой плитки (как у окна: среднее 2×2)."""
    return {name: _mips(tile_alpha(alp, name)) for name in TILES}


def _covers(lv, kind, k):
    """Доля закрытого по уровням мипмапа 0…MIPS у плиток породы (сумма по плиткам): альфа × (1 + k·уровень)
    не ниже VIS."""
    acc = np.zeros(MIPS + 1)
    for name, tl in TILES.items():
        if tl[4] != kind:
            continue
        for lvl, a in enumerate(lv[name]):
            acc[lvl] += float((np.minimum(1.0, a * (1.0 + k * lvl)) >= VIS).mean())
    return acc


def _dev(c):
    return max(abs(c[m] / max(c[0], 1e-9) - 1.0) for m in range(1, MIPS + 1))


def tune_k(alp):
    """k по породе: наименьший уход доли закрытого на мипмапах 1–4 от нулевого (перебор с шагом 0,005)."""
    out, lv = {}, _levels(alp)
    for kind in KINDS:
        best = min((_dev(_covers(lv, kind, k)), k) for k in np.arange(0.0, 1.0001, 0.005))
        out[kind] = round(float(best[1]), 3)
    return out


def check_sheet(alp, k):
    """Что не так с альфой листа (пусто — в порядке): у коры, листвы и хвои альфа 255 вместе с полями; у плитки
    закрыто COVER внутри шестиугольника, у середины нижнего края — ветка (крепление), вне шестиугольника пусто;
    вдали доля закрытого с поправкой k — как вблизи, ±K_TOL."""
    bad = []
    top = alp[:CARD_ROW0]
    if (top < 1.0).any():
        bad.append("дыры в коре, листве или хвое: %d точек" % int((top < 1.0).sum()))
    for name, (x, y, w, h, kind, form) in TILES.items():
        a = tile_alpha(alp, name)
        hexm = _hex_mask(w, h)
        c = float((a >= VIS)[hexm].mean())
        if not COVER[0] <= c <= COVER[1]:
            bad.append("%s: закрыто %.2f шестиугольника, годно %.2f–%.2f" % (name, c, COVER[0], COVER[1]))
        yb = h - MARGIN - 1
        if a[yb - 6:yb + 1, w // 2 - 3:w // 2 + 4].max() < VIS:
            bad.append("%s: у середины нижнего края нет ветки — карточке не за что держаться" % name)
        grow = hexm | np.roll(hexm, 1, 0) | np.roll(hexm, -1, 0) | np.roll(hexm, 1, 1) | np.roll(hexm, -1, 1)
        if (a[~grow] > 0.02).any():
            bad.append("%s: лист вне шестиугольника карточки" % name)
    lv = _levels(alp)
    for kind in KINDS:
        c = _covers(lv, kind, k[kind])
        if _dev(c) > K_TOL:
            bad.append("%s: вдали доля закрытого уходит на %.0f %% (k = %.3f): %s"
                       % (kind, 100 * _dev(c), k[kind], [round(x / max(c[0], 1e-9), 2) for x in c]))
    return bad


def self_test(alp, k):
    """Подсадки: проверка листа обязана их поймать (иначе ослепла)."""
    blind = []
    ok = check_sheet(alp, k)
    if ok:
        blind.append("годный лист назван негодным: " + "; ".join(ok))
    a = alp.copy()
    r0 = rows("birch")[0] + 40
    a[r0:r0 + 6, 300:306] = 0.0
    if not any("дыры" in b for b in check_sheet(a, k)):
        blind.append("дыра 6×6 в коре не поймана")
    a = alp.copy()
    x, y, w, h = TILES["rowan_a"][:4]
    a[CARD_ROW0 + y:CARD_ROW0 + y + h, x:x + w] = 0.0
    if not any(b.startswith("rowan_a") for b in check_sheet(a, k)):
        blind.append("пустая плитка не поймана")
    bad_k = {s: (-v if abs(v) >= 0.05 else v + 0.3) for s, v in k.items()}
    if not any("вдали" in b for b in check_sheet(alp, bad_k)):
        blind.append("k с обратным знаком (при k около нуля — лишние +0,3) не пойман")
    return blind


LAST = {}                        # альфа последнего листа и k — для чисел крон (vtrees.closed_share)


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
    """Лист в out_dir: bark_col.png (множитель и альфа) и bark_nrm.png (нормали). Возвращает пути и числа:
    плитки, k по породам, доля закрытого вблизи и вдали, проверка листа и подсадки."""
    t0 = time.perf_counter()
    rng = np.random.default_rng(seed)
    col = np.empty((H, W, 3))
    nrm = np.empty((H, W, 3))
    alp = np.ones((H, W))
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
    t_strips = time.perf_counter()
    trng = np.random.default_rng([seed, 2])          # плитки — свой поток: полосы от них не зависят
    tiles = {}
    for name, (x, y, w, h, kind, form) in TILES.items():
        c, a, nv, info = _tile(trng, w, h, kind, form)
        r0 = CARD_ROW0 + y
        col[r0:r0 + h, x:x + w] = c
        alp[r0:r0 + h, x:x + w] = a
        nrm[r0:r0 + h, x:x + w] = nv
        tiles[name] = info
    alp = wt.to8(alp).astype(np.float64) / 255.0       # как в файле: проверка смотрит на те же байты
    k = tune_k(alp)
    lv = _levels(alp)
    near_far = {kind: [round(v / sum(1 for t in TILES.values() if t[4] == kind), 3)
                       for v in _covers(lv, kind, k[kind])] for kind in KINDS}
    no_fix = {kind: [round(v / sum(1 for t in TILES.values() if t[4] == kind), 3)
                     for v in _covers(lv, kind, 0.0)] for kind in KINDS}
    problems = check_sheet(alp, k)
    blind = self_test(alp, k)
    LAST.update(alpha=alp, k=k)
    t1 = time.perf_counter()
    os.makedirs(out_dir, exist_ok=True)
    paths = dict(col=os.path.join(out_dir, "bark_col.png"), nrm=os.path.join(out_dir, "bark_nrm.png"))
    rgba = np.concatenate([wt.to8(wt.l2s(col)), wt.to8(alp)[..., None]], -1)
    nb = dict(col=wt.write_png(paths["col"], rgba), nrm=wt.write_png(paths["nrm"], wt.to8(nrm * 0.5 + 0.5)))
    return dict(**paths, size=[W, H], mm_per_texel=MM, t_bark_m=round(T_BARK, 3), bytes=nb, vram_kib=vram_kib(),
                strips=strips, seed=seed, cards_row0=CARD_ROW0, tiles=tiles, k=k, vis=VIS,
                cover_by_mip=near_far, cover_by_mip_no_k=no_fix,
                check="в порядке" if not problems else problems, self_test="ловит" if not blind else blind,
                seconds=dict(strips=round(t_strips - t0, 2), cards=round(t1 - t_strips, 2),
                             png=round(time.perf_counter() - t1, 2)))


if __name__ == "__main__":
    import argparse
    import json
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="art/out/tex")
    A = ap.parse_args(argv)
    info = build_sheet(A.out)
    print(json.dumps(info, ensure_ascii=False))
    if info["check"] != "в порядке" or info["self_test"] != "ловит":
        raise SystemExit("лист листвы не в порядке: %s / %s" % (info["check"], info["self_test"]))
