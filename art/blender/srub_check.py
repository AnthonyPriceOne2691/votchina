"""Проверка общего сруба и навеса (vsrub.py) числами — без картинок, за секунды.

blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/srub_check.py

Для каждого образца: нет плохих рёбер (каждое ребро — ровно у двух граней, сетки замкнуты), объём сетки —
0,75…1,05 от оценки по брёвнам и доскам (π·r²·L, 8·hx·hy·hz; меньше — вывернутые грани или дыры), повтор
даёт ту же сетку, у навеса просвет под передним прогоном не ниже 1,80 м (фигурка 1,70 м проходит).
Отпечатки образцов сверяются с REF: правка vsrub.py, меняющая готовые постройки, видна сразу; если так и
задумано — посмотреть кадры глазами и переписать REF. Подсадка: проём стены под стрехой, заходящий в повал,
должен остановить сборку. Итог — строка VERDICT; «мимо» — выход с кодом 1.
Здесь же общая проверка проходов у дверей построек door_problems() (физика, слово владельца 30.11: «проходы
впускают тело с ношей»): просвет не меньше 1,40 м (низкая дверь курной избы — вход с поклоном), ширина не
меньше 0,70 м, порог выше 0,25 м — крыльцо или ступени: верх площадки в 5 см от порога, каждая ступень и шаг
с земли не выше 0,25 м, ступени на опоре. Её зовёт bld_game.py; подсадки — дверь с порогом 0,5 м без ступени,
низкая и узкая двери, ступень 0,4 м — обязаны дать «мимо».
"""
import hashlib
import json
import os
import random
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import vgeo as g     # noqa: E402
import vsrub         # noqa: E402

CASES = (
    ("square6", "srub", 6.0, 6.0, dict(openings=[("x-", 0.0, 1.0, 2, 6)])),
    ("barn9x6", "srub", 9.0, 6.0, dict(openings=[("x-", 0.0, 1.1, 2, 6)], courses=7, height=2.1, pitch=35.0)),
    ("long_door", "srub", 9.0, 6.0, dict(openings=[("y-", 0.0, 1.2, 1, 5)], courses=8)),
    ("noroof", "srub", 6.0, 4.0, dict(roof=False, courses=5, height=1.5)),
    ("barn_stulya_poval", "srub", 9.0, 6.0, dict(openings=[("x-", 0.0, 1.1, 2, 6)], courses=7, height=2.1,
                                                   pitch=35.0, lift=0.6, poval=(5, 0.09))),
    ("small_stulya", "srub", 3.4, 3.4, dict(openings=[("y-", 0.0, 0.9, 1, 4)], courses=6, height=1.8, pitch=38.0,
                                             lift=0.45)),
    ("noroof_lift", "srub", 6.0, 4.0, dict(roof=False, courses=5, height=1.5, lift=0.5)),
    ("canopy_shed", "canopy", 4.0, 2.6, dict()),
    ("canopy_gable", "canopy", 6.0, 4.0, dict(kind="gable", pitch=30.0)),
    ("canopy_long", "canopy", 9.0, 3.0, dict(h_eave=2.3)),
    ("dran_small", "srub", 4.0, 3.2, dict(openings=[("y-", 0.0, 0.85, 1, 5)], courses=8, height=2.0, pitch=38.0,
                                          roof_kind="dran")),   # дрань: 30.11 — пластины вдоль ската, без «шахматки»
)
REF = {}   # заполняется ниже строкой REF_JSON


DOOR_MIN_CLEAR, DOOR_MIN_W = 1.40, 0.70   # м: просвет и ширина двери (тело с ношей)
SILL_FREE, STEP_MAX, DECK_TOL = 0.25, 0.25, 0.05   # м: порог без ступеней, наибольшая ступень, площадка у порога
CANOPY_MIN_CLEAR = 1.80   # м: просвет под передним прогоном навеса — ниже 1,8 м свес считается стеной (механика §12)


def canopy_problems(clear_m, name="навес"):
    """Просвет под передним прогоном навеса: фигурка 1,70 проходит, ниже 1,8 м — стена (механика §12)."""
    if clear_m >= CANOPY_MIN_CLEAR:
        return []
    return [("%s: просвет под прогоном %.2f м меньше %.2f" % (name, clear_m, CANOPY_MIN_CLEAR)).replace(".", ",")]


def door_problems(d):
    """Проход у двери: d = dict(name, sill_m — верх порога над землёй, clear_m — просвет, width_m — ширина в свету,
    deck_m — верх площадки крыльца или None, steps — верхи ступеней сверху вниз, steps_ok — ступени на опоре).
    Возвращает список «мимо» по-русски; пусто — в порядке."""
    bad, nm = [], d.get("name", "дверь")
    if d["clear_m"] < DOOR_MIN_CLEAR:
        bad.append("%s: просвет %.2f м меньше %.2f" % (nm, d["clear_m"], DOOR_MIN_CLEAR))
    if d["width_m"] < DOOR_MIN_W:
        bad.append("%s: ширина %.2f м меньше %.2f" % (nm, d["width_m"], DOOR_MIN_W))
    sill = d["sill_m"]
    if sill <= SILL_FREE:
        return bad
    deck, steps = d.get("deck_m"), list(d.get("steps") or [])
    if deck is None and not steps:
        bad.append("%s: порог %.2f м над землёй — ни крыльца, ни ступеней" % (nm, sill))
        return bad
    top = sill
    if deck is not None:
        if abs(deck - sill) > DECK_TOL:
            bad.append("%s: площадка %.2f м, порог %.2f — не в %.2f м" % (nm, deck, sill, DECK_TOL))
        top = deck
    for z in steps + [0.0]:
        if top - z > STEP_MAX + 1e-6:
            bad.append("%s: ступень %.2f м — с %.2f на %.2f" % (nm, top - z, top, z))
        top = z
    if not d.get("steps_ok", True):
        bad.append("%s: ступень без опоры" % nm)
    return bad


def door_plants():
    """Подсадки проверки проходов. У каждого порога пара числами, записанными прямо, а не от констант (досмотр
    ведущего 06.12): чуть внутри — door_problems молчит, чуть снаружи — «мимо»; образцовая дверь — «в порядке».
    Просвет под навесом — так же, через canopy_problems."""
    ok = dict(name="образец", sill_m=0.47, clear_m=1.45, width_m=0.9, deck_m=0.45, steps=[0.23], steps_ok=True)
    low = dict(ok, deck_m=None, steps=[])                    # дверь низко: порог без крыльца и ступеней
    plants = [(dict(ok, name="просвет 1,41 — в порядке", clear_m=1.41), False),
              (dict(ok, name="просвет 1,39 — мимо", clear_m=1.39), True),
              (dict(ok, name="ширина 0,71 — в порядке", width_m=0.71), False),
              (dict(ok, name="ширина 0,69 — мимо", width_m=0.69), True),
              (dict(low, name="порог 0,24 без ступеней — в порядке", sill_m=0.24), False),
              (dict(low, name="порог 0,26 без ступеней — мимо", sill_m=0.26), True),
              (dict(ok, name="ступень 0,24 — в порядке", deck_m=None, sill_m=0.48, steps=[0.24]), False),
              (dict(ok, name="ступень 0,26 — мимо", deck_m=None, sill_m=0.5, steps=[0.24]), True),
              (dict(ok, name="площадка на 0,04 ниже порога — в порядке", deck_m=0.43), False),
              (dict(ok, name="площадка на 0,06 ниже порога — мимо", deck_m=0.41), True),
              (dict(ok, name="ступень на весу", steps_ok=False), True)]
    bad = ["подсадка «%s» повела себя не так" % p["name"] for p, caught in plants if bool(door_problems(p)) != caught]
    if door_problems(ok):
        bad.append("образцовая дверь дала «мимо»: %s" % door_problems(ok))
    for clear, caught in ((1.82, False), (1.78, True)):
        if bool(canopy_problems(clear)) != caught:
            bad.append("подсадка «просвет под навесом %s — %s» повела себя не так"
                       % (("%g" % clear).replace(".", ","), "мимо" if caught else "в порядке"))
    return bad


def digest(mb):
    h = hashlib.sha1()
    h.update(repr([tuple(round(c, 6) for c in v) for v in mb.V]).encode())
    h.update(repr(mb.F).encode())
    h.update(repr([tuple(round(c, 6) for c in col) for col in mb.C]).encode())
    return h.hexdigest()[:12]


def build(fn, W, D, kw):
    mb = g.MB(salt=7)
    info = getattr(vsrub, fn)(random.Random(11), mb, W, D, **kw)
    return mb, info


def main():
    bad, out = [], {}
    for name, fn, W, D, kw in CASES:
        mb, info = build(fn, W, D, kw)
        vol = g.signed_volume(mb)
        zs = [v[2] for v in mb.V]
        st = dict(tris=mb.tris(), bad_edges=g.manifold_errors(mb), vol_m3=round(vol, 3),
                  vol_ratio=round(vol / info["vol_est"], 3), z=[round(min(zs), 2), round(max(zs), 2)],
                  digest=digest(mb))
        for k in ("logs", "boards", "log_m", "stulya", "posts", "ridge_m", "clear_front_m", "top_m"):
            if info.get(k) is not None:
                st[k] = info[k]
        out[name] = st
        print("SRUB", name, json.dumps(st, ensure_ascii=False))
        if st["bad_edges"]:
            bad.append(f"{name}: плохих рёбер {st['bad_edges']}")
        if not 0.75 <= st["vol_ratio"] <= 1.05:
            bad.append(f"{name}: объём {st['vol_ratio']} от оценки")
        if fn == "canopy":
            bad += canopy_problems(info["clear_front_m"], name)
        if digest(build(fn, W, D, kw)[0]) != st["digest"]:
            bad.append(f"{name}: повтор даёт другую сетку")
        if REF and REF.get(name) != st["digest"]:
            bad.append(f"{name}: образец изменился ({REF.get(name)} → {st['digest']})")
    try:
        vsrub.srub(random.Random(1), g.MB(salt=7), 6.0, 6.0, openings=[("y-", 0.0, 1.0, 1, 6)], poval=(5, 0.1))
        bad.append("подсадка: проём в повале не остановлен")
    except AssertionError:
        pass
    bad += door_plants()                               # проходы у дверей построек: подсадки
    mb = g.MB(salt=7)                                  # подсадка: другая случайность — другой отпечаток
    vsrub.canopy(random.Random(12), mb, 4.0, 2.6)
    if digest(mb) == REF.get("canopy_shed"):
        bad.append("подсадка: отпечаток не заметил другую сетку")
    print("REF_JSON", json.dumps({k: v["digest"] for k, v in out.items()}))
    print("VERDICT", "в порядке" if not bad else "мимо: " + "; ".join(bad))
    if bad:
        raise SystemExit(1)


REF.update(json.loads('{"square6": "6c5121acbaaa", "barn9x6": "e4c9ed0b6907", "long_door": "b875c214971e", "noroof": "a4e517831568", "barn_stulya_poval": "35b2d0a5e4dd", "small_stulya": "d81745a7edbb", "noroof_lift": "dde3628de8b9", "canopy_shed": "698f233bf333", "canopy_gable": "289f37400a11", "canopy_long": "2dede6da3d78", "dran_small": "5d2fb5667ba2"}'))   # 30.11.2026, первые четыре — как до стульев и навеса; дрань — после правки 30.11 (пластины вдоль ската; подъём пластин 0,4–1,2 см — лежат на слегах после правила построителя)
if __name__ == "__main__":
    main()
