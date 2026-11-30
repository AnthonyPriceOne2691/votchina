"""Дым у стрехи (техарт, 30.11.2026; слово владельца по кадрам дыма из окна: «Главное избежать дефекта, где дым идет
через крышу»). Изба bld_izba_s1 топится по-чёрному: дым из двух волоковых окон и двери (vsmoke.izba_smoke) в штиль
и в обычный день, ветер с запада. Тело постройки — vroof: грани низа кровли и срубы из json стадий (поля roof
и walls), а у старого json без них — по сетке. Два вида: камера игры вблизи юго-западного угла (окно под стрехой
на западной стене, окно и дверь на передней) и низкий вид с юга, где край западной стрехи и свес фронтона —
силуэтом: видно, выходит ли дым из-под стрехи и встаёт ли за её краем. Лист: сверху вид игры, снизу низкий;
слева штиль, справа обычный день.
Числа — сколько клубов вошло в кровлю или в сруб (vroof.Body.hit, касание с 0,85 r) и на сколько; у каждого
проёма отдельно. Подсадка — клуб, нарочно поставленный в кровлю, и клуб в срубе: оба обязаны попасться.
Проверки — «мимо», выход 1 (с --before — только числа): клуб в кровле или в срубе; подсадка не поймана; у избы
нет граней кровли или сруба.

blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/smoke_eave.py -- [--sheet smoke_eave.png] [--before] [--no-render] [--izba art/out]

Обобщено 30.11 на любую топленую постройку: --model bld_woodcutters_s1,bld_mill_s1,… (по умолчанию bld_izba_s1) — та же
проверка по json стадий каждой модели (поля smoke, roof, walls), числа — в <out>/smoke_eave_<модель>.json; кадры и лист —
только у избы. --turns лист.png --turn-model bld_woodcutters_s1 — четыре кадра камерой игры с 28 м при поворотах
−20°, 70°, 160°, 250°, с дымом в обычный день: виден ли признак жилья (окна и дым) при любом угле.
"""
import argparse
import json
import os
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from mathutils import Vector  # noqa: E402

import vgeo as g              # noqa: E402
import vlook                  # noqa: E402
import vroof                  # noqa: E402
import vsmoke                 # noqa: E402

WINDS = (0.5, 3.0)                                        # м/с полевого ветра: штиль и обычный день, с запада (+x)
VIEWS = (dict(target=(-1.9, -2.3, 2.1), dist=10.0, yaw=-40.0),            # камера игры: юго-запад, сверху
         dict(target=(-1.6, -1.8, 2.7), dist=11.0, yaw=-14.0, pitch=10.0))  # низко с юга: край стрехи — силуэтом
RES = (640, 360)
SAMPLES = 32
SEED = 1


def rel(p):
    return os.path.relpath(os.path.abspath(p), os.path.join(HERE, "..", ".."))


def puffs_of(objs):
    """Клубы струи: (середина, радиус) — у пустышки струи сетки нет; размер коробки — BOXR·r по y."""
    return [(Vector(o.location), o.scale.y / vsmoke.BOXR) for o in objs if o.type == "MESH"]


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--izba", default=os.path.join(HERE, "..", "out"))
    ap.add_argument("--out", default=os.path.join(HERE, "..", "out", "smoke"))
    ap.add_argument("--previews", default=os.path.join(HERE, "..", "previews"))
    ap.add_argument("--sheet", default="smoke_eave.png")
    ap.add_argument("--before", action="store_true", help="снимок «до»: только числа, без «мимо»")
    ap.add_argument("--no-render", dest="render", action="store_false")
    ap.add_argument("--model", default="bld_izba_s1", help="модели через запятую (GLB и json стадий в --izba)")
    ap.add_argument("--turns", default="", help="лист поворотов камеры с дымом (art/previews/…)")
    ap.add_argument("--turn-model", dest="turn_model", default="bld_woodcutters_s1")
    A = ap.parse_args(argv)
    os.makedirs(A.out, exist_ok=True)
    bad_all = []
    for model in [m for m in A.model.split(",") if m]:
        bad_all += check_model(A, model, A.render and model == "bld_izba_s1")
    if A.turns:
        turns(A)
    verdict = "в порядке" if not bad_all else "мимо: " + "; ".join(bad_all)
    print("VERDICT", verdict)
    if bad_all and not A.before:
        raise SystemExit(1)


def load(A, model):
    sc = g.fresh_scene()
    tex = os.path.join(A.izba, "tex")
    wood = g.make_material_tex("mat_wood_grain", os.path.join(tex, "wood_g050_col.png"),
                               os.path.join(tex, "wood_g050_nrm.png"))
    meshes = g.import_model(os.path.abspath(os.path.join(A.izba, model + ".glb")), base_mat=wood, finished=True)
    with open(os.path.join(A.izba, model + "_stages.json"), encoding="utf-8") as fh:
        st = json.load(fh)
    return sc, meshes, st


def turns(A):
    """Четыре поворота камеры игры с 28 м, дым в обычный день (3 м/с с запада): лист для владельца."""
    sc, meshes, st = load(A, A.turn_model)
    g.render_png(os.path.join(A.out, "_warm.png"), res=(64, 36), engine="eevee", samples=1,
                 game=dict(target=(0.0, 0.0, 2.0), dist=28.0, yaw=-20.0))
    vlook.apply("day")
    vsmoke.set_wind(WINDS[1], 0.0)
    vsmoke.izba_smoke("turn", meshes, st, seed=SEED)
    shots = []
    for yaw in (-20.0, 70.0, 160.0, 250.0):
        vsmoke.eevee_volumes(sc, 28.0)
        pth = os.path.join(A.out, "turn_%d.png" % int(yaw))
        g.render_png(pth, res=(800, 450), engine="eevee", samples=SAMPLES,
                     game=dict(target=(0.0, 0.0, 2.0), dist=28.0, yaw=yaw))
        shots.append(pth)
    os.makedirs(os.path.dirname(os.path.abspath(A.turns)), exist_ok=True)
    g.compose_png(shots, 2, A.turns, full=True)
    print("TURNS", rel(A.turns), os.path.getsize(A.turns))


def check_model(A, model, render):
    sc, meshes, st = load(A, model)
    mw = next(o.matrix_world for o in meshes if len(o.data.uv_layers) > 1)
    body_src = "json" if st.get("roof") else "сетка"
    body = vroof.from_json(st, mw) if st.get("roof") else vroof.from_meshes(meshes, st)
    bad = []
    if not body.faces or not body.boxes:
        bad.append("у избы нет граней кровли или сруба: граней %d, срубов %d" % (len(body.faces), len(body.boxes)))
    shape = dict(faces=[dict(n=[round(x, 3) for x in f.n], zmin=round(min(p.z for p in f.pts), 3),
                             zmax=round(max(p.z for p in f.pts), 3), corners=len(f.pts), thick=round(f.t, 3))
                        for f in body.faces],
                 boxes=[[round(v, 3) for v in (b.x0, b.x1, b.y0, b.y1, b.z0, b.z1)] for b in body.boxes])
    print("BODY", model, body_src, json.dumps(shape, ensure_ascii=False))
    # подсадка: клуб в толще кровли над серединой грани и клуб посреди сруба — оба обязаны попасться
    plant = {}
    if body.faces and body.boxes:
        f = body.faces[0]
        c = sum(f.pts, Vector((0.0, 0.0, 0.0))) / len(f.pts) + f.n * (0.5 * f.t)
        b = body.boxes[0]
        inside = Vector(((b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2, 1.2))
        plant = dict(roof=round(body.hit(c, vroof.R_YOUNG), 3), house=round(body.hit(inside, vroof.R_YOUNG), 3))
        if plant["roof"] <= 0.0 or plant["house"] <= 0.0:
            bad.append("подсадка не поймана: %s" % plant)
    if render:
        g.render_png(os.path.join(A.out, "_warm.png"), res=(64, 36), engine="eevee", samples=1,
                     game=dict(target=VIEWS[0]["target"], dist=VIEWS[0]["dist"], yaw=VIEWS[0]["yaw"]))
        vlook.apply("day")
    rows, shots = [], {}
    for wi, u in enumerate(WINDS):
        vsmoke.set_wind(u, 0.0)
        srcs = vsmoke.izba_smoke("eave_%d" % wi, meshes, st, seed=SEED)
        row = dict(wind_ms=u, sources=[])
        for kind, at, objs in srcs:
            ps = puffs_of(objs)
            hits = [body.hit(c, r) for c, r in ps]
            deep = [h for h in hits if h > 0.0]
            jet = {k: objs[0][k] for k in ("height_m", "length_m", "path_m", "visible_s", "life_s", "lean_deg")
                   if objs and k in objs[0]}
            row["sources"].append(dict(kind=kind, at=[round(x, 2) for x in at], puffs=len(ps), inside=len(deep),
                                       deepest_m=round(max(deep), 3) if deep else 0.0, jet=jet))
            if deep and not A.before:
                bad.append("%s, %g м/с, %s: %d клубов из %d вошли в кровлю или сруб, глубже всех на %.2f м"
                           % (model, u, kind, len(deep), len(ps), max(deep)))
        print("WIND", model, u, json.dumps(row, ensure_ascii=False))
        if render:
            for vi, cam in enumerate(VIEWS):
                vsmoke.eevee_volumes(sc, cam["dist"])
                pth = os.path.join(A.out, "eave_v%d_u%s.png" % (vi, ("%g" % u).replace(".", ",")))
                g.render_png(pth, res=RES, engine="eevee", samples=SAMPLES, game=cam)
                shots[(vi, u)] = pth
        vsmoke.remove([o for _, _, ob in srcs for o in ob])
        rows.append(row)
    sheet = None
    if render:
        os.makedirs(A.previews, exist_ok=True)
        sheet = os.path.join(A.previews, A.sheet)
        g.compose_png([shots[(vi, u)] for vi in range(len(VIEWS)) for u in WINDS], len(WINDS), sheet, full=True)
    verdict = "в порядке" if not bad else "мимо: " + "; ".join(bad)
    out = dict(what="дым у стрехи: %s по-чёрному, клубы против тела постройки (vroof)" % model, model=model,
               body_from=body_src, body=shape, plant=plant, winds=rows, before=A.before,
               views=list(VIEWS), sheet=rel(sheet) if sheet else None, verdict=verdict)
    tail = "" if model == "bld_izba_s1" else "_" + model
    with open(os.path.join(A.out, "smoke_eave%s%s.json" % (tail, "_before" if A.before else "")), "w",
              encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print("MODEL", model, verdict)
    return bad


if __name__ == "__main__":
    main()
