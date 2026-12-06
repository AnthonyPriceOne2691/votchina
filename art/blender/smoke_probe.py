"""Проба дыма по ветру (техарт, 30.11.2026): изба bld_izba_s1 топится по-чёрному (слово владельца 30.11) — дым
из двух волоковых окон и двери (поле smoke json стадий, vsmoke.izba_smoke) при трёх ветрах — штиль, лёгкий и
сильный (по умолчанию 0,5, 3 и 8 м/с полевого ветра — у окна 0,13, 0,8 и 2,1 м/с) с запада на восток; камера игры
с 28 и 14 м, свет «день». Наветренный проём в сильный ветер не дымит (ветер дует внутрь) — так и пишется.
Утро (--look morning, 06.12): крышка инверсии и пелена под ней (vsmoke, LID_*), камера с 70 и 40 м — пелена в кадре.

blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/smoke_probe.py -- --out art/out/smoke --previews art/previews
  --winds 0.5,3,8   полевой ветер, м/с;  --sheet smoke_probe.png   имя листа (для «до и после»)
  --look day|morning|evening|winter   свет и дым (по умолчанию day);  --views 28,14   расстояния камеры игры, м
  утро: --look morning --views 70,40 --sheet smoke_morning.png --out art/out/smoke_morning

Изба — GLB главной команды izba.py (art/out/bld_izba_s1.glb), материал — цвет вершин × лист фактуры, как в
density_probe. Свес кровли и стены — по кускам стадий из json (UV «Piece»).
Лист — <previews>/<sheet>: сверху 28 м, снизу 14 м; слева направо штиль, лёгкий, сильный.
Числа — <out>/smoke_probe.json: время рендера кадра с дымом и без, высота и длина шлейфа, доля кадра под дымом.
Проверки («мимо» — выход 1): дым виден в каждом кадре; одно зерно — тот же дым, другое зерно — другой; лист не
больше 1,5 МБ. С ветром (wind_problems) дым из двери ниже, наклон не убывает (дрожь вихрей — до LEAN_JITTER), без
крышки инверсии шлейф и длиннее. Под крышкой (vsmoke.LID_LOOKS) длина не мера (07.12): в лёгкий ветер дым тянется
под ней лентой (у двери 11 м при 3 м/с), в сильный мешается и короче (7 м при 8 м/с); мера — пелена: в сильный ветер
её у двери нет (VEIL_STRONG_MAX; без гашения ветром LID_U было 6 с и шлейф 30 м). Днём — наклон у двери: столбом
в штиль, стелется в сильный ветер. Утром, вечером и зимой — пелена у двери в штиль: под крышкой видна не меньше
VEIL_MIN_S и шире VEIL_MIN_W; подсадка — старое старение (без пелены: LID_AGE, LID_SLOW, LID_TMAX = 1) обязана дать
«мимо». Пары у порогов — числами решения, записанными прямо (pin_plants, судят те же lean_problems, veil_problems и
wind_problems): наклон в штиль 19,5° — в порядке, 20,5° — мимо; в сильный ветер 50,5° — в порядке, 49,5° — мимо;
пелена 5,1 / 4,9 с и 4,1 / 3,9 м; с ветром наклон убыл на 0,9° — в порядке, на 1,1° — мимо; высоты 3; 2; 2 — мимо;
без крышки длины 1; 3; 2 и 1; 2; 2 — мимо, под крышкой 1; 3; 2 — в порядке; пелена в сильный ветер 0 с — в порядке,
0,01 с — мимо.
"""
import argparse
import json
import os
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import numpy as np            # noqa: E402
from mathutils import Vector  # noqa: E402

import vgeo as g              # noqa: E402
import vlook                  # noqa: E402
import vsmoke                 # noqa: E402

WINDS = (0.5, 3.0, 8.0)                     # м/с полевого ветра (10 м, как Wind.Speed), с запада на восток (+x):
                                            # штиль, обычный день, сильный; у окна это 0,13 / 0,8 / 2,1 м/с (vsmoke.wind_at)
LEAN_CALM_MAX, LEAN_STRONG_MIN = 20.0, 50.0  # наклон первых 2 м у двери: столб в штиль, стелется в сильный ветер (разведка)
VIEWS = ((28.0, 1.99), (14.0, 2.5))         # расстояние камеры игры и высота точки взгляда (как density_probe)
VIEW_Z = {28.0: 1.99, 14.0: 2.5}             # другие расстояния — взгляд на 6 м: пелена утра в кадре
VEIL_MIN_S, VEIL_MIN_W = 5.0, 4.0           # пелена у двери в штиль: видна, с; ширина, м
VEIL_STRONG_MAX = 0.0                       # с: пелена у двери в сильный ветер — её нет (ветер мешает воздух; LID_U)
LEAN_JITTER = 1.0                           # °: на столько наклон с ветром может убыть — дрожь вихрей
RES = (640, 360)
SAMPLES = 32
SEED = 1
SHEET_MAX = 1.5e6
KEYS = ("height_m", "top_m", "length_m", "path_m", "visible_s", "width_end_m", "lean_deg", "life_s", "puffs",
        "lid_m", "veil_s", "veil_width_m")


def rel(p):
    return os.path.relpath(os.path.abspath(p)).replace(os.sep, "/")


def render(path, cam, res=RES, samples=SAMPLES):
    t0 = time.perf_counter()
    g.render_png(path, res=res, engine="eevee", samples=samples, game=cam)
    return time.perf_counter() - t0


def smoke_share(path, bare_path):
    """Доля кадра, где дым заметно меняет картинку (разница с кадром без дыма больше 3 % по любому каналу),
    и средний цвет этих пикселей (sRGB)."""
    a = g.load_png(path)[..., :3]
    b = g.load_png(bare_path)[..., :3]
    mask = np.abs(a - b).max(axis=-1) > 0.03
    col = a[mask].mean(axis=0) if mask.any() else np.zeros(3)
    return float(mask.mean()), "#%02X%02X%02X" % tuple(int(round(x * 255)) for x in col)


def _n(v):
    """Число для текста: 0,6, а не 0.6."""
    return ("%g" % v).replace(".", ",")


def lean_problems(calm_deg, strong_deg):
    """Наклон первых 2 м дыма из двери (разведка): в штиль — столбом, не больше LEAN_CALM_MAX; в сильный ветер —
    стелется, не меньше LEAN_STRONG_MIN. Пусто — в порядке."""
    bad = []
    if calm_deg > LEAN_CALM_MAX:
        bad.append("в штиль дым из двери наклонён на %s° — не столбом, предел %s°" % (_n(round(calm_deg, 1)),
                                                                                     _n(LEAN_CALM_MAX)))
    if strong_deg < LEAN_STRONG_MIN:
        bad.append("в сильный ветер дым из двери наклонён на %s° — не стелется, нужно %s°" % (_n(round(strong_deg, 1)),
                                                                                             _n(LEAN_STRONG_MIN)))
    return bad


def veil_problems(veil_s, width_m):
    """Пелена у двери в штиль под крышкой инверсии: видна не меньше VEIL_MIN_S и шире VEIL_MIN_W. Пусто — в порядке."""
    if veil_s >= VEIL_MIN_S and width_m >= VEIL_MIN_W:
        return []
    return ["пелены у двери в штиль нет: %s с, %s м — нужно %s с и %s м" % (
        _n(round(veil_s, 1)), _n(round(width_m, 1)), _n(VEIL_MIN_S), _n(VEIL_MIN_W))]


def _ns(xs):
    """Ряд чисел для текста: 9,66; 6,06; 2,67."""
    return "; ".join(_n(round(x, 2)) for x in xs)


def wind_problems(lid, hs, ls, lean, veils):
    """Дым из двери с ветром (штиль → обычный → сильный): ниже; наклон не убывает больше чем на LEAN_JITTER (дрожь
    вихрей); без крышки инверсии шлейф и длиннее. Под крышкой (lid) длина не мера: в лёгкий ветер дым тянется под ней
    лентой, в сильный мешается и короче; мера — пелена: в сильный ветер её нет (не дольше VEIL_STRONG_MAX).
    Пусто — в порядке."""
    bad = []
    if not all(a > b for a, b in zip(hs, hs[1:])):
        bad.append("с ветром шлейф не ниже: высоты %s м" % _ns(hs))
    if not all(a <= b + LEAN_JITTER for a, b in zip(lean, lean[1:])):
        bad.append("с ветром наклон не растёт: %s°" % _ns(lean))
    if not lid and not all(a < b for a, b in zip(ls, ls[1:])):
        bad.append("с ветром шлейф не длиннее: длины %s м" % _ns(ls))
    if lid and veils[-1] > VEIL_STRONG_MAX:
        bad.append("в сильный ветер у двери пелена %s с — её быть не должно" % _n(round(veils[-1], 2)))
    return bad


def pin_plants():
    """Пары подсадок у порогов наклона, пелены и хода с ветром — числами решения, записанными прямо, а не от констант
    (досмотр ведущего 06.12): наклон 20° в штиль и 50° в сильный ветер (разведка дыма), пелена 5 с и 4 м (своё, 06.12),
    дрожь наклона 1°, пелены в сильный ветер нет — 0 с (07.12). Судят те же lean_problems, veil_problems и
    wind_problems, что и дым. Возвращает {подсадка: повела себя как надо}."""
    out = {}
    def verdict(caught):
        return "мимо" if caught else "в порядке"
    def wind(lid=False, hs=(3.0, 2.0, 1.0), ls=(1.0, 2.0, 3.0), lean=(0.0, 30.0, 60.0), veils=(9.0, 1.0, 0.0)):
        return bool(wind_problems(lid, hs, ls, lean, veils))
    out["с ветром высоты 3; 2; 2 — мимо"] = wind(hs=(3.0, 2.0, 2.0))
    for d, caught in ((0.9, False), (1.1, True)):
        out["с ветром наклон убыл на %s° — %s" % (_n(d), verdict(caught))] = wind(lean=(0.0, 30.0, 30.0 - d)) == caught
    out["без крышки: длины 1; 3; 2 — мимо"] = wind(ls=(1.0, 3.0, 2.0))
    out["без крышки: длины 1; 2; 2 — мимо"] = wind(ls=(1.0, 2.0, 2.0))
    out["под крышкой: длины 1; 3; 2 — в порядке"] = not wind(lid=True, ls=(1.0, 3.0, 2.0))
    for v, caught in ((0.0, False), (0.01, True)):
        out["под крышкой: пелена в сильный ветер %s с — %s" % (_n(v), verdict(caught))] = \
            wind(lid=True, veils=(9.0, 1.0, v)) == caught
    for c, caught in ((19.5, False), (20.5, True)):
        out["штиль: наклон %s° — %s" % (_n(c), verdict(caught))] = bool(lean_problems(c, 90.0)) == caught
    for w, caught in ((50.5, False), (49.5, True)):
        out["сильный ветер: наклон %s° — %s" % (_n(w), verdict(caught))] = bool(lean_problems(0.0, w)) == caught
    for t, caught in ((5.1, False), (4.9, True)):
        out["пелена видна %s с — %s" % (_n(t), verdict(caught))] = bool(veil_problems(t, 99.0)) == caught
    for m, caught in ((4.1, False), (3.9, True)):
        out["пелена шириной %s м — %s" % (_n(m), verdict(caught))] = bool(veil_problems(99.0, m)) == caught
    return out


def veil_plant(look, u):
    """Подсадка пелены: дверь избы (SOURCE_LOOK) без тела постройки при старом старении — до крышки не доходит."""
    src = vsmoke.SOURCE_LOOK["дверь"]
    keep = (vsmoke.LID_AGE, vsmoke.LID_SLOW, vsmoke.LID_TMAX)
    vsmoke.LID_AGE = vsmoke.LID_SLOW = vsmoke.LID_TMAX = 1.0
    try:
        pts, _ = vsmoke.plume_path((0.0, 0.0, 1.7), (u, 0.0), 1.0, src["height"], seed=SEED, look=look,
                                   sig0=src["sig0"], w0=src.get("w0", vsmoke.W0), v0=(0.0, -src["push"], 0.0))
    finally:
        vsmoke.LID_AGE, vsmoke.LID_SLOW, vsmoke.LID_TMAX = keep
    return vsmoke.path_stats(pts, (0.0, 0.0, 1.7), (u, 0.0), look, tau0=vsmoke.TAU0 * src["tau_k"])


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--izba", default=os.path.join(HERE, "..", "out"), help="папка с bld_izba_s1.glb, json стадий и tex/")
    ap.add_argument("--out", default=os.path.join(HERE, "..", "out", "smoke"))
    ap.add_argument("--previews", default=os.path.join(HERE, "..", "previews"))
    ap.add_argument("--winds", default=",".join("%g" % u for u in WINDS))
    ap.add_argument("--sheet", default="smoke_probe.png")
    ap.add_argument("--look", default="day", choices=tuple(vlook.LOOKS))
    ap.add_argument("--views", default=",".join("%g" % d for d, _ in VIEWS))
    A = ap.parse_args(argv)
    winds = tuple(float(x) for x in A.winds.split(","))
    views = tuple((float(x), VIEW_Z.get(float(x), 6.0)) for x in A.views.split(","))
    os.makedirs(A.out, exist_ok=True)
    os.makedirs(A.previews, exist_ok=True)
    bad = []

    # одно зерно — тот же дым, другое — другой (по оси струи, без сцены)
    p1, _ = vsmoke.plume_path((0.0, 0.0, 5.0), (3.0, 0.0), seed=SEED)
    p2, _ = vsmoke.plume_path((0.0, 0.0, 5.0), (3.0, 0.0), seed=SEED)
    p3, _ = vsmoke.plume_path((0.0, 0.0, 5.0), (3.0, 0.0), seed=SEED + 1)
    same = all(tuple(a["p"]) == tuple(b["p"]) for a, b in zip(p1, p2))
    other = max((a["p"] - b["p"]).length for a, b in zip(p1, p3))
    if not same:
        bad.append("одно зерно дало разный дым")
    if other < 0.05:
        bad.append("другое зерно дало тот же дым")

    sc = g.fresh_scene()
    tex = os.path.join(A.izba, "tex")
    wood = g.make_material_tex("mat_wood_grain", os.path.join(tex, "wood_g050_col.png"),
                               os.path.join(tex, "wood_g050_nrm.png"))
    meshes = g.import_model(os.path.abspath(os.path.join(A.izba, "bld_izba_s1.glb")), base_mat=wood, finished=True)
    with open(os.path.join(A.izba, "bld_izba_s1_stages.json"), encoding="utf-8") as fh:
        st = json.load(fh)
    # земля, небо и солнце — крошечным кадром (как density_probe), потом свет «день»
    g.render_png(os.path.join(A.out, "_warm.png"), res=(64, 36), engine="eevee", samples=1,
                 game=dict(target=(0.0, 0.0, 2.0), dist=28.0))
    vlook.apply(A.look)
    vol_cfg, bare = {}, {}
    for dist, tz in views:
        vol_cfg["%d" % dist] = vsmoke.eevee_volumes(sc, dist)
        cam = dict(target=(0.0, 0.0, tz), dist=dist)
        pth = os.path.join(A.out, "bare_d%d.png" % dist)
        render(pth, cam)                                        # прогрев: шейдеры, тени
        bare[dist] = (pth, render(pth, cam))
        print("BARE", dist, round(bare[dist][1], 2), "с")

    rows, shots = [], {}
    for wi, u in enumerate(winds):
        vsmoke.set_wind(u, 0.0)
        tag = ("%.1f" % u).replace(".", ",")
        srcs = vsmoke.izba_smoke("smoke_%d" % wi, meshes, st, seed=SEED, look=A.look)
        objs = [o for _, _, ob in srcs for o in ob]
        row = dict(wind_ms=u, wind_at_window_ms=round(u * vsmoke.wind_at(2.0), 2),
                   sources=[dict(kind=k, at=[round(c, 2) for c in at], **{key: ob[0][key] for key in KEYS})
                            for k, at, ob in srcs if ob],
                   silent=[k for k, _, ob in srcs if not ob], frames={})
        for dist, tz in views:
            vsmoke.eevee_volumes(sc, dist)
            cam = dict(target=(0.0, 0.0, tz), dist=dist)
            pth = os.path.join(A.out, "smoke_u%s_d%d.png" % (tag, dist))
            render(pth, cam, res=(64, 36), samples=1)            # прогрев: шейдер объёма новой струи
            dt_ = render(pth, cam)
            share, col = smoke_share(pth, bare[dist][0])
            # тот же кадр без тени дыма на сам дым: сколько она стоит и насколько меняет картинку
            sc.eevee.use_volumetric_shadows = False
            pns = os.path.join(A.out, "noshadow_u%s_d%d.png" % (tag, dist))
            dns = render(pns, cam)
            sc.eevee.use_volumetric_shadows = True
            a, b = g.load_png(pth)[..., :3], g.load_png(pns)[..., :3]
            mask = np.abs(a - g.load_png(bare[dist][0])[..., :3]).max(axis=-1) > 0.03
            sh_diff = float(np.abs(a - b)[mask].mean() * 255) if mask.any() else 0.0
            row["frames"]["%d" % dist] = dict(render_s=round(dt_, 2), bare_s=round(bare[dist][1], 2),
                                              no_self_shadow_s=round(dns, 2),
                                              self_shadow_diff_8bit=round(sh_diff, 2),
                                              smoke_share=round(share, 4), smoke_color=col)
            shots[(u, dist)] = pth
            if share < 0.002:
                bad.append("%s м/с, %d м: дыма в кадре не видно" % (tag, dist))
            print("SMOKE", tag, dist, round(dt_, 2), "с", "доля", round(share, 4), col)
        for sr in row["sources"]:
            print("SOURCE", tag, json.dumps(sr, ensure_ascii=False))
        vsmoke.remove(objs)
        rows.append(row)

    door = [next(x for x in r["sources"] if x["kind"] == "дверь") for r in rows]   # ровнее всего — дым из двери
    hs = [d["height_m"] for d in door]
    ls = [d["length_m"] for d in door]
    lean = [d["lean_deg"] for d in door]
    veils = [d["veil_s"] for d in door]
    lid = A.look in vsmoke.LID_LOOKS                        # крышка инверсии — по тому же списку, что у дыма
    if A.look == "day":                                     # пороги наклона — по дневному ветру у окна
        bad += lean_problems(lean[0], lean[-1])
    bad += wind_problems(lid, hs, ls, lean, veils)
    veil = None
    if lid:                                                 # пелена под крышкой инверсии
        d0 = door[0]
        plant = veil_plant(A.look, winds[0])
        veil = dict(door_calm=dict(lid_m=d0["lid_m"], veil_s=d0["veil_s"], veil_width_m=d0["veil_width_m"]),
                    plant_old_aging=dict(veil_s=plant["veil_s"], veil_width_m=plant["veil_width_m"]),
                    min_s=VEIL_MIN_S, min_width_m=VEIL_MIN_W,
                    door_strong=dict(veil_s=door[-1]["veil_s"], max_s=VEIL_STRONG_MAX))
        bad += veil_problems(d0["veil_s"], d0["veil_width_m"])
        if not veil_problems(plant["veil_s"], plant["veil_width_m"]):     # та же мера, что у дыма
            bad.append("подсадка «старое старение» не поймана: пелена %s с" % _n(round(plant["veil_s"], 1)))
    pins = pin_plants()
    if not all(pins.values()):
        bad.append("подсадки порогов дыма повели себя не так: %s" % [k for k, v in pins.items() if not v])

    sheet = os.path.join(A.previews, A.sheet)
    info = g.compose_png([shots[(u, d)] for d, _ in views for u in winds], len(winds), sheet, full=True)
    size = os.path.getsize(sheet)
    if size > SHEET_MAX:
        bad.append("лист %d байт — больше 1,5 МБ" % size)
    verdict = "в порядке" if not bad else "мимо: " + "; ".join(bad)
    out = dict(
        what="дым по ветру: изба bld_izba_s1 по-чёрному — волоковые окна и дверь, art/blender/vsmoke.py",
        izba=rel(os.path.join(A.izba, "bld_izba_s1.glb")), light=A.look, res=list(RES), taa_samples=SAMPLES,
        seed=SEED, wind_dir="с запада на восток (+x)", sources_json=st.get("smoke", []),
        eevee_volume=vol_cfg, bare_render_s={"%d" % d: round(bare[d][1], 2) for d, _ in views},
        winds=rows, seed_check=dict(same=same, other_seed_max_m=round(other, 2)), veil=veil, pins=pins,
        numbers=("height_m — подъём оси видимой струи над проёмом; top_m — верхнего края (1,5 сигмы); "
                 "length_m — как далеко по ветру видно дым; видна, пока поперёк оси гасит не меньше %d %% света; "
                 "smoke_share — доля кадра, где дым меняет цвет больше чем на 3 %%" % round(vsmoke.VIS_TAU * 100)),
        sheet=dict(path=rel(sheet), bytes=size, layout="строки — %s м; слева направо %s м/с" % (
            ", ".join("%g" % d for d, _ in views), ", ".join("%g" % u for u in winds)),
                   info=info if isinstance(info, dict) else None),
        verdict=verdict)
    with open(os.path.join(A.out, "smoke_probe.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print("SHEET", rel(sheet), size)
    print("VERDICT", verdict)
    if bad:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
