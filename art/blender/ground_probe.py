"""Проба земли «Вотчины» (крыло моделей, 29.11.2026).

Слово владельца 29.11: «проработай почву, чтобы это было не просто плоское зелёное, а фактуры,
глубина, следы от обуви, колёс должны оставаться». Визуальный стиль §13.

Участок 22×22 м (в кадре игры — около 15×11 м посередине): бугорки, ложбинка с лужицей, тропа
в обход лужицы, полевая дорога с колеями и копытами, край пашни с бороздами и межой.
Три силы детализации (мягко, средне, богато), крупный план среднего и зима.

Свет — как у изб (vgeo.render_png: солнце слева спереди, 48° над землёй); для проверки следов
ещё кадр «средне» при солнце сбоку, 40°. Числа в art/out/ground_probe.json:
  - contrast: заметность шагов — (светлота рядом − светлота в следе) / разброс светлоты рядом,
    по альбедо и по готовой картинке (только шаги на траве; у зимы — на снегу);
  - palette: светлота L* середины каждого слоя на картинке против палитры §4 (допуск ±10); свежий шаг (поршни, 1 ч)
    на траве «средне» по картинке — не ниже 1,5. «Мимо» у палитры или шага — выход 1 (после записи отчёта);
    пары подсадок числами решения (verdict_plants): 9,5 L* — в порядке, 10,5 — мимо; шаг 1,55 — в порядке, 1,45 и
    «не измерен» — мимо; судят те же palette_problems и fresh_problems, что и замер;
  - sole: ровная мягкая подошва (справка, «Обувь») по следу, напечатанному Trails.stamp: пятка и носок одной
    глубины (до 3 %), дно без рисунка по всей подошве (до 1 %), вдоль стопы три перегиба; подсадки — парами у
    порогов числами решения и порча рисунком (vground.sole_guard; «мимо» — выход 1). Проверку зовёт сама карта
    следов (Trails.__init__): после первой карты пустой vground.SOLE_REPORT — «мимо»;
  - previews: хэш пикселей, вес файла, уменьшенная копия для сверки снимков с допуском.

Запуск из корня проекта:
  blender -b --python-exit-code 1 -P art/blender/ground_probe.py -- --seed 1 --out art/out --previews art/previews
Ключи: --seed N; --out папка; --previews папка; --only summer|winter|all; --no-render (только
массивы, хэши и числа по альбедо); --tex 2816 (пикселей на сторону); --size 22 (м); --samples 32;
--compare <старый ground_probe.json> — сверить снимки с прошлым прогоном с допуском 2/255.
"""
import json
import math
import os
import sys
import time

sys.dont_write_bytecode = True   # не писать __pycache__ в art/blender
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np  # noqa: E402
import bpy  # noqa: E402
from bpy_extras.object_utils import world_to_camera_view  # noqa: E402
from mathutils import Vector  # noqa: E402

import vgeo  # noqa: E402
import vground as vg  # noqa: E402

GAME = dict(az=15.0, el=55.0, hw=7.0, target=(-0.6, 0.6), res=(640, 480))     # камера игры, ближний план
CLOSE = dict(az=-28.0, el=26.0, hw=2.1, target=(2.2, -0.8), res=(960, 540))   # крупно и низко: колеи и шаги
WCLOSE = dict(az=-28.0, el=28.0, hw=2.3, target=(2.2, -0.8), res=(640, 480))
SUN_HOUSE = (-0.45, -0.5, 0.75)   # как у изб (vgeo.render_png): один свет на все превью крыла
SUN_SIDE = (-0.75, 0.10, 0.62)    # сбоку слева, ~40° — проверка следов при другом солнце
WINTER_SUN_COL = (1.0, 0.96, 0.9)
PALETTE_L_TOL = 10.0              # допуск светлоты середины слоя к палитре, L*
CNR_MIN_FRESH = 1.5               # свежий шаг (1 ч) на траве «средне» должен читаться
PANEL_TOL = 2.0 / 255.0           # сверка снимков между прогонами


def parse():
    a = vgeo.script_args()
    o = dict(seed=1, out="art/out", previews="art/previews", only="all", render=True,
             tex=2816, size=22.0, samples=32, compare="")
    conv = dict(seed=int, out=str, previews=str, only=str, tex=int, size=float, samples=int, compare=str)
    i = 0
    while i < len(a):
        k = a[i]
        if k == "--no-render":
            o["render"] = False
            i += 1
            continue
        key = k.lstrip("-")
        if key not in conv or i + 1 >= len(a):
            raise SystemExit("неизвестный ключ " + k)
        o[key] = conv[key](a[i + 1])
        i += 2
    return o


_WARM = {"done": False}


def shot(path, G, comp, view, samples):
    x, y = view["target"]
    z = float(G.at(comp["Hm"], x, y))
    if not _WARM["done"]:      # первый рендер сессии иногда расходится на пиксель — прогреваем
        vgeo.render_png(path, target=(x, y, z), half_width=view["hw"], az=view["az"], el=view["el"],
                        fov=30.0, res=view["res"], engine="eevee", samples=samples)
        _WARM["done"] = True
    vgeo.render_png(path, target=(x, y, z), half_width=view["hw"], az=view["az"], el=view["el"],
                    fov=30.0, res=view["res"], engine="eevee", samples=samples)


def secs(t):
    return round(time.perf_counter() - t, 2)


# ---------------------------------------------------------------- светлота и заметность следов
def lstar_srgb(rgb):
    c = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    return lstar_lin(c)


def lstar_lin(c):
    Y = 0.2126 * c[..., 0] + 0.7152 * c[..., 1] + 0.0722 * c[..., 2]
    e = (6 / 29) ** 3
    f = np.where(Y > e, np.cbrt(np.maximum(Y, e)), Y / (3 * (6 / 29) ** 2) + 4 / 29)
    return 116 * f - 16


def hex_l(h):
    return float(lstar_srgb(np.array(vgeo.hexs(h), np.float64)))


def box_mean(L, r):
    k = 2 * r + 1
    p = np.pad(L, r, mode="edge")
    c = np.cumsum(np.cumsum(np.pad(p, ((1, 0), (1, 0))), 0), 1)
    return (c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / (k * k)


def sample_sets(G, comp, chains, mask, rng):
    """Для каждой цепочки: центры шагов на нужной земле (mask > 0.8) и точки фона вокруг них
    (30 и 45 см в 8 сторон, не ближе 18 см к любому шагу)."""
    allp = np.concatenate([np.array(p) for _, p in chains])
    out = {}
    for lab, pts in chains:
        p = np.array(pts)
        keep = G.at(mask, p[:, 0], p[:, 1]) > 0.8
        p = p[keep]
        if len(p) < 4:
            continue
        bg = []
        for q in p:
            for r in (0.30, 0.45):
                for a in np.arange(8) * (math.pi / 4) + rng.uniform(0, 0.7):
                    bg.append((q[0] + r * math.cos(a), q[1] + r * math.sin(a)))
        bg = np.array(bg)
        d = np.sqrt(((bg[:, None, :] - allp[None, :, :]) ** 2).sum(-1)).min(1)
        bg = bg[(d > 0.18) & (G.at(mask, bg[:, 0], bg[:, 1]) > 0.8)]
        out[lab] = (p, bg)
    return out


def cnr(Lt, Lb):
    if len(Lt) < 4 or len(Lb) < 8:
        return None
    return round(float((np.mean(Lb) - np.mean(Lt)) / max(np.std(Lb), 0.5)), 2)


def contrast_albedo(G, comp, sets):
    L = box_mean(lstar_lin(comp["alb"].astype(np.float64)), 3)      # окно 7 пикселей ≈ 5,5 см
    out = {}
    for lab, (p, bg) in sets.items():
        out[lab] = dict(cnr=cnr(G.at(L, p[:, 0], p[:, 1]), G.at(L, bg[:, 0], bg[:, 1])), steps=len(p))
    return out


def project(G, comp, xy):
    sc = bpy.context.scene
    cam = sc.camera
    W, H = sc.render.resolution_x, sc.render.resolution_y
    z = G.at(comp["Hm"], xy[:, 0], xy[:, 1])
    uv = np.array([tuple(world_to_camera_view(sc, cam, Vector((float(x), float(y), float(zz)))))
                   for (x, y), zz in zip(xy, z)])
    ok = (uv[:, 0] > 0.01) & (uv[:, 0] < 0.99) & (uv[:, 1] > 0.01) & (uv[:, 1] < 0.99) & (uv[:, 2] > 0)
    col = np.clip((uv[:, 0] * W).astype(int), 0, W - 1)
    row = np.clip((uv[:, 1] * H).astype(int), 0, H - 1)
    return row, col, ok


def contrast_render(G, comp, sets, png):
    L = box_mean(lstar_srgb(vg.load_png(png).astype(np.float64)), 2)
    out = {}
    for lab, (p, bg) in sets.items():
        r1, c1, k1 = project(G, comp, p)
        r2, c2, k2 = project(G, comp, bg)
        out[lab] = dict(cnr=cnr(L[r1[k1], c1[k1]], L[r2[k2], c2[k2]]), steps=int(k1.sum()))
    return out


def palette_problems(name, diff):
    """Светлота середины слоя на картинке против палитры: не дальше PALETTE_L_TOL. Пусто — в порядке."""
    if abs(diff) <= PALETTE_L_TOL:
        return []
    return [("палитра: %s на %+.1f L* от палитры, допуск ±%g" % (name, diff, PALETTE_L_TOL)).replace(".", ",")]


def fresh_problems(c):
    """Свежий шаг (поршни, 1 ч) на траве «средне» читается: заметность по картинке не ниже CNR_MIN_FRESH.
    None — шагов в кадре нет, не измерено. Пусто — в порядке."""
    if c is None:
        return ["свежий шаг: заметность не измерена — шагов в кадре нет"]
    if c >= CNR_MIN_FRESH:
        return []
    return [("свежий шаг: заметность %.2f, нужно не ниже %g" % (c, CNR_MIN_FRESH)).replace(".", ",")]


def verdict_plants():
    """Пары подсадок палитры и свежего шага — числами решения (визуальный стиль: палитра ±10 L*, свежий шаг 1,5),
    записанными прямо, а не от констант; судят те же palette_problems и fresh_problems, что и замер.
    Возвращает {подсадка: повела себя как надо}."""
    out = {}
    for d, caught in ((9.5, False), (-9.5, False), (10.5, True), (-10.5, True)):
        out["палитра %s L* — %s" % (("%+g" % d).replace(".", ","), "мимо" if caught else "в порядке")] = \
            bool(palette_problems("подсадка", d)) == caught
    for c, caught in ((1.55, False), (1.45, True), (None, True)):
        out["свежий шаг %s — %s" % ("не измерен" if c is None else ("%g" % c).replace(".", ","),
                                     "мимо" if caught else "в порядке")] = bool(fresh_problems(c)) == caught
    return out


def palette_render(G, comp, png, layers, rng, quiet):
    """Середина каждого слоя на картинке (медиана L* в точках, где слой почти один и следов нет)
    против светлоты цвета слоя в палитре."""
    L = box_mean(lstar_srgb(vg.load_png(png).astype(np.float64)), 1)
    xy = rng.uniform(-G.S / 2 + 0.5, G.S / 2 - 0.5, (20000, 2))
    out = {}
    for name, (w, hexcol) in layers.items():
        sel = (G.at(w, xy[:, 0], xy[:, 1]) > 0.85) & (G.at(quiet, xy[:, 0], xy[:, 1]) > 0.5)
        pts = xy[sel][:1500]
        if len(pts) < 30:
            continue
        r, c, k = project(G, comp, pts)
        if k.sum() < 30:
            continue
        med = float(np.median(L[r[k], c[k]]))
        ref = hex_l(hexcol)
        bad = palette_problems(name, med - ref)
        out[name] = dict(render_L=round(med, 1), palette_L=round(ref, 1), diff=round(med - ref, 1),
                         points=int(k.sum()), verdict="мимо" if bad else "ok", problems=bad)
    return out


def quiet_mask(tr):
    return ((tr.dent < 0.002) & (tr.press < 0.05)).astype(np.float32)


# ---------------------------------------------------------------- лето и зима
def summer(o, G, plot, base, cands, rep, tmp):
    t = time.perf_counter()
    tr = vg.summer_trails(G, plot, base, o["seed"])
    rep["time_s"]["trails_summer"] = secs(t)
    rep["summer"] = dict(events=tr.events, trails=tr.stats(), chain_depth_cm=tr.chain_cm, levels={})
    rep["hashes"]["trails_summer"] = vg.qhash(tr.dent, tr.rim, tr.press, tr.wear, q=1e-5)
    vg.save_trailmap(G, tr, os.path.join(o["out"], "ground_trailmap_summer.png"))
    quiet = quiet_mask(tr)
    panels, side = [], None
    for lv in ("soft", "medium", "rich"):
        t = time.perf_counter()
        vgeo.fresh_scene()
        P = vg.LEVELS[lv]
        comp = vg.compose_summer(G, base, tr, P)
        sets = sample_sets(G, comp, tr.chains, comp["b"][0], np.random.default_rng([o["seed"], 7]))
        info = dict(params=P, compose_s=secs(t), contrast_albedo=contrast_albedo(G, comp, sets))
        t1 = time.perf_counter()
        info["ground"] = vg.ground_object(G, comp, vg.ground_material(G, comp))
        info["water"] = vg.water_object(G, base, comp["Hm"])
        tf = vg.summer_tufts(G, base, tr, comp, cands, P, o["seed"])
        if tf:
            V, F, C, n = tf
            vg.np_object("tufts", V, F, C, mat=vg.vcol_material("mat_vcol_grass", 0.8))
            info["tufts"], info["tuft_tris"] = n, len(F)
        pb = vg.pebbles(G, base, tr, comp, P["pebbles"], o["seed"])
        if pb:
            V, F, C, n = pb
            vg.np_object("pebbles", V, F, C, mat=vg.vcol_material("mat_vcol_stone", 0.7))
            info["pebbles"], info["pebble_tris"] = n, len(F)
        info["build_s"] = secs(t1)
        rep["hashes"]["summer_" + lv] = vg.qhash(comp["alb"], comp["Hg"], comp["rough"])
        if o["render"]:
            sun = vg.lights(SUN_HOUSE)
            t2 = time.perf_counter()
            p = os.path.join(tmp, "game_%s.png" % lv)
            shot(p, G, comp, GAME, o["samples"])
            info["render_game_s"] = secs(t2)
            info["contrast_render"] = contrast_render(G, comp, sets, p)
            layers = {"трава": (comp["b"][0], "#759A52"), "земля": (comp["b"][1], "#9C7C58"),
                      "пашня": (comp["b"][3], "#6B5140")}
            info["palette"] = palette_render(G, comp, p, layers, np.random.default_rng([o["seed"], 9]), quiet)
            panels.append(p)
            if lv == "medium":
                vg.aim_sun(sun, SUN_SIDE)
                side = os.path.join(tmp, "game_medium_side.png")
                shot(side, G, comp, GAME, o["samples"])
                info["contrast_render_side_sun"] = contrast_render(G, comp, sets, side)
                vg.aim_sun(sun, SUN_HOUSE)
                t2 = time.perf_counter()
                pc = os.path.join(tmp, "closeup.png")
                shot(pc, G, comp, CLOSE, o["samples"])
                info["render_closeup_s"] = secs(t2)
                h, w, hh, fi, th = vg.stitch([pc], os.path.join(o["previews"], "ground_closeup.png"))
                rep["previews"]["ground_closeup.png"] = dict(pixels_sha=h, size=[w, hh], file=fi, thumb=th)
                fr = info["contrast_render"].get("поршни, 1 ч", {}).get("cnr")
                info["fresh_step_problems"] = fresh_problems(fr)
                info["fresh_step_verdict"] = "мимо" if info["fresh_step_problems"] else "ok"
        info["seconds"] = secs(t)
        rep["summer"]["levels"][lv] = info
        comp = None
    if panels:
        h, w, hh, fi, th = vg.stitch(panels + ([side] if side else []),
                                     os.path.join(o["previews"], "ground_game_3.png"), cols=2)
        rep["previews"]["ground_game_3.png"] = dict(
            pixels_sha=h, size=[w, hh], file=fi, thumb=th,
            order="1 мягко | 2 средне | 3 богато (свет как у изб) | 4 средне, солнце сбоку")


def winter(o, G, plot, base, cands, rep, tmp):
    t = time.perf_counter()
    new, old = vg.winter_trails(G, plot, base, o["seed"])
    rep["time_s"]["trails_winter"] = secs(t)
    rep["winter"] = dict(events=new.events, trails_new=new.stats(), trails_old=old.stats(),
                         chain_depth_cm=new.chain_cm)
    rep["hashes"]["trails_winter"] = vg.qhash(new.dent, new.rim, new.press, new.wear, old.dent, old.rim, q=1e-5)
    t = time.perf_counter()
    vgeo.fresh_scene()
    P = vg.LEVELS["medium"]
    comp = vg.compose_winter(G, base, new, old, P)
    info = dict(compose_s=secs(t))
    t1 = time.perf_counter()
    info["ground"] = vg.ground_object(G, comp, vg.ground_material(G, comp))
    px, py, hx, hy = base.water_rect
    vg.quad_object("ice", px, py, hx, hy, base.zw + 0.004, vg.flat_material("mat_ice", vg.col("ice"), 0.15))
    st = vg.winter_stalks(G, base, new.wear, comp, cands, o["seed"], 320)
    if st:
        V, F, C, n = st
        vg.np_object("stalks", V, F, C, mat=vg.vcol_material("mat_vcol_straw", 0.8))
        info["stalks"], info["stalk_tris"] = n, len(F)
    info["build_s"] = secs(t1)
    info["snow_depth_cm"] = [round(float(np.percentile(comp["depth"], q)) * 100, 1) for q in (5, 50, 95)]
    rep["hashes"]["winter"] = vg.qhash(comp["alb"], comp["Hg"], comp["rough"])
    if o["render"]:
        sun = vg.lights(SUN_HOUSE, sun_col=WINTER_SUN_COL)
        t2 = time.perf_counter()
        p1 = os.path.join(tmp, "winter_game.png")
        shot(p1, G, comp, GAME, o["samples"])
        snow = (1 - comp["ice"]).astype(np.float32)
        quiet = ((new.dent < 0.002) & (old.dent < 0.002) & (new.wear < 0.1)).astype(np.float32)
        info["palette"] = palette_render(G, comp, p1, {"снег": (snow, "#EEF3F7")},
                                         np.random.default_rng([o["seed"], 9]), quiet)
        chains = [(lab, pts) for lab, pts in getattr(new, "chains", [])]
        if chains:
            sets = sample_sets(G, comp, chains, snow, np.random.default_rng([o["seed"], 7]))
            info["contrast_render"] = contrast_render(G, comp, sets, p1)
        vg.aim_sun(sun, SUN_SIDE)
        p2 = os.path.join(tmp, "winter_close.png")
        shot(p2, G, comp, WCLOSE, o["samples"])
        info["render_s"] = secs(t2)
        h, w, hh, fi, th = vg.stitch([p1, p2], os.path.join(o["previews"], "ground_winter.png"))
        rep["previews"]["ground_winter.png"] = dict(pixels_sha=h, size=[w, hh], file=fi, thumb=th,
                                                    order="1 камера игры (свет как у изб) | 2 крупно, солнце сбоку")
    rep["winter"]["build"] = info


def compare(rep, path):
    """Сверка снимков с прошлым прогоном: наибольшая разница уменьшенных копий (0..1)."""
    with open(path, encoding="utf-8") as fh:
        old = json.load(fh)
    out = {}
    for name, cur in rep["previews"].items():
        prev = old.get("previews", {}).get(name, {})
        if "thumb" not in prev:
            out[name] = "нет в прошлом прогоне"
            continue
        d = float(np.abs(np.array(cur["thumb"]) - np.array(prev["thumb"])).max())
        out[name] = dict(max_diff=round(d, 4), verdict="ok" if d <= PANEL_TOL else "мимо",
                         same_pixels=cur["pixels_sha"] == prev.get("pixels_sha"))
    out["hashes_same"] = {k: rep["hashes"][k] == old.get("hashes", {}).get(k) for k in rep["hashes"]}
    return out


def main():
    o = parse()
    T0 = time.perf_counter()
    for d in (o["out"], o["previews"]):
        os.makedirs(d, exist_ok=True)
    tmp = os.path.join(o["out"], "ground_tmp")
    os.makedirs(tmp, exist_ok=True)
    G = vg.Grid(o["size"], o["tex"])
    plot = vg.Plot()
    rep = dict(seed=o["seed"], blender=bpy.app.version_string, numpy=np.__version__,
               grid=dict(size_m=G.S, tex_px=G.T, px_per_m=round(G.px, 2), cm_per_px=round(100 / G.px, 3)),
               checks=dict(palette_L_tol=PALETTE_L_TOL, cnr_min_fresh=CNR_MIN_FRESH, panel_tol=round(PANEL_TOL, 4),
                           sole_even=vg.SOLE_EVEN, sole_flat=vg.SOLE_FLAT, sole_bends=vg.SOLE_BENDS),
               time_s={}, hashes={}, previews={})
    vg.Trails(vg.Grid(0.5, 4))          # первая карта следов сама зовёт проверку подошвы (Trails.__init__)
    if not vg.SOLE_REPORT:              # пришпилено: без вызова в Trails пробы города остались бы без проверки
        raise SystemExit("мимо: подошва не проверена — Trails.__init__ не зовёт vground.sole_guard")
    rep["sole"] = vg.SOLE_REPORT
    t = time.perf_counter()
    base = vg.base_fields(G, plot, o["seed"])
    rep["time_s"]["base"] = secs(t)
    rep["water_level_m"] = round(base.zw, 3)
    rep["relief_cm"] = [round(float(np.percentile(base.H, q)) * 100, 1) for q in (1, 50, 99)]
    rep["hashes"]["base"] = vg.qhash(base.H, base.wet, base.field)
    cands = vg.tuft_cands(G, o["seed"])
    if o["only"] in ("all", "summer"):
        summer(o, G, plot, base, cands, rep, tmp)
    if o["only"] in ("all", "winter"):
        winter(o, G, plot, base, cands, rep, tmp)
    if o["compare"]:
        rep["compare"] = compare(rep, o["compare"])
    rep["verdict_plants"] = plants = verdict_plants()
    bad = []
    for lv, info in rep.get("summer", {}).get("levels", {}).items():
        bad += ["лето, %s: %s" % (lv, m) for v in info.get("palette", {}).values() for m in v["problems"]]
        bad += ["лето, %s: %s" % (lv, m) for m in info.get("fresh_step_problems", [])]
    bad += ["зима: %s" % m for v in rep.get("winter", {}).get("build", {}).get("palette", {}).values()
            for m in v["problems"]]
    failed = [k for k, ok in plants.items() if not ok]
    if failed:
        bad.append("подсадки палитры и свежего шага повели себя не так: " + "; ".join(failed))
    rep["problems"] = bad
    rep["time_s"]["total"] = secs(T0)
    path = os.path.join(o["out"], "ground_probe.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(rep, fh, ensure_ascii=False, indent=1, default=float)
    print("GROUND_PROBE", json.dumps(dict(time=rep["time_s"], hashes=rep["hashes"], problems=bad,
                                          plants="%d/%d" % (len(plants) - len(failed), len(plants))),
                                     ensure_ascii=False))
    if bad:                             # пробы зовут Blender с --python-exit-code 1: «мимо» — выход 1
        raise SystemExit("мимо: " + "; ".join(bad))


main()
