"""Проверка общего сруба и навеса (vsrub.py) числами — без картинок, за секунды.

blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/srub_check.py

Для каждого образца: нет плохих рёбер (каждое ребро — ровно у двух граней, сетки замкнуты), объём сетки —
0,75…1,05 от оценки по брёвнам и доскам (π·r²·L, 8·hx·hy·hz; меньше — вывернутые грани или дыры), повтор
даёт ту же сетку, у навеса просвет под передним прогоном не ниже 1,80 м (фигурка 1,70 м проходит).
Отпечатки образцов сверяются с REF: правка vsrub.py, меняющая готовые постройки, видна сразу; если так и
задумано — посмотреть кадры глазами и переписать REF. Подсадка: проём стены под стрехой, заходящий в повал,
должен остановить сборку. Итог — строка VERDICT; «мимо» — выход с кодом 1.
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
        if fn == "canopy" and info["clear_front_m"] < 1.80:
            bad.append(f"{name}: просвет под прогоном {info['clear_front_m']} м")
        if digest(build(fn, W, D, kw)[0]) != st["digest"]:
            bad.append(f"{name}: повтор даёт другую сетку")
        if REF and REF.get(name) != st["digest"]:
            bad.append(f"{name}: образец изменился ({REF.get(name)} → {st['digest']})")
    try:
        vsrub.srub(random.Random(1), g.MB(salt=7), 6.0, 6.0, openings=[("y-", 0.0, 1.0, 1, 6)], poval=(5, 0.1))
        bad.append("подсадка: проём в повале не остановлен")
    except AssertionError:
        pass
    mb = g.MB(salt=7)                                  # подсадка: другая случайность — другой отпечаток
    vsrub.canopy(random.Random(12), mb, 4.0, 2.6)
    if digest(mb) == REF.get("canopy_shed"):
        bad.append("подсадка: отпечаток не заметил другую сетку")
    print("REF_JSON", json.dumps({k: v["digest"] for k, v in out.items()}))
    print("VERDICT", "в порядке" if not bad else "мимо: " + "; ".join(bad))
    if bad:
        raise SystemExit(1)


REF.update(json.loads('{"square6": "6c5121acbaaa", "barn9x6": "e4c9ed0b6907", "long_door": "b875c214971e", "noroof": "a4e517831568", "barn_stulya_poval": "35b2d0a5e4dd", "small_stulya": "d81745a7edbb", "noroof_lift": "dde3628de8b9", "canopy_shed": "698f233bf333", "canopy_gable": "289f37400a11", "canopy_long": "2dede6da3d78", "dran_small": "fcf6bcfd7055"}'))   # 30.11.2026, первые четыре — как до стульев и навеса; дрань — после правки 30.11 (пластины вдоль ската)
if __name__ == "__main__":
    main()
