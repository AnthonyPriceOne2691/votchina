"""Амбар — три варианта по разведке 7 — 01 (§1 «Амбар», сводка): участок 3×2 клетки, 9×6 м.

Признак с камеры у всех: кровля без дымника и без дыма — «не изба»; у входа кули с зерном на рогоже и кадь.
- А — клеть на лагах (из раскопок): один сруб из тонкого леса, под нижним венцом тёмная щель, дрань рядами,
  вместо крыльца шегла — бревно с зарубками, вымостка из плах у двери;
- Б — двойня (реконструкция; вывод разведки — лучший для игры): две клети и каркасные сени под одной кровлей,
  длинный конёк и тёмный проём сеней посередине, тёс в два ряда;
- В — амбары на стульях с рундуками (поздняя аналогия): два малых сруба кучкой, фронтоны к камере, большой
  свес над дверью, рундук — площадка у двери, полоса тени под срубом.
Варианты собирает buildings.py: build(rng, wood, props) кладёт дерево в wood (фактура дерева), предметы — в props
(цвет вершин) и возвращает сведения: числа, место фигурки.
"""
import vprops
import vsrub

NAME = "амбар"
LOT = (9.0, 6.0)
CHOSEN = 2          # выбран владельцем 30.11: «амбар выбираю второй вариант» — двойня; по умолчанию для стройки


def v_kleti_na_lagah(rng, wood, props):
    W, D, oy = 6.0, 4.4, 0.6                  # сруб сдвинут назад: перед дверью — место для двора
    door_x = 0.0                              # дверь посередине передней стены (геймдизайнер, 30.11)
    info = vsrub.srub(rng, wood, W, D, height=2.1, courses=8, pitch=38.0, eave=0.45, gable_over=0.40, lift=0.14,
                      stulya_r=0.15, stulya_span=2.0, roof_kind="dran", openings=[("y-", door_x, 0.9, 1, 6)],
                      origin=(0.0, oy, 0.0))
    G = info["geom"]
    z_sill = G["z0"] + G["r"] - 0.01                                # низ двери — верх венца 0
    face_y = oy - (G["ay"] + G["r"])
    vsrub.vymostka(rng, wood, info, door_x - 1.05, door_x + 1.05, face_y - 1.55, face_y - 0.05, along="x")
    vsrub.shegla(rng, wood, info, G, "y-", door_x, z_sill, origin=(0.0, oy, 0.0), reach=1.0)
    vprops.sacks(props, rng, (-2.05, face_y - 0.95), n=5, yaw_deg=4.0)
    vprops.kad(props, rng, (1.85, face_y - 0.75, 0.0), info=info)
    info["facts"] = "сруб 6×4,4 м, тонкий лес — 8 венцов на 2,1 м, конёк %.1f м, дрань" % info["ridge_m"]
    info["figure"] = (1.15, face_y - 1.45, -25.0)
    return info


def v_dvoinya(rng, wood, props):
    D, oy = 4.4, 0.6
    info = vsrub.dvoinya(rng, wood, Wk=3.2, D=D, Ws=2.4, height=2.2, courses=9, pitch=35.0, eave=0.5,
                         gable_over=0.45, kind="tes", origin=(0.0, oy, 0.0))
    G = info["geom"]
    face_y = oy - (G["ay"] + G["r"])
    vsrub.vymostka(rng, wood, info, -1.05, 1.05, face_y - 1.35, face_y - 0.05, along="y")
    vprops.sacks(props, rng, (-2.55, face_y - 0.9), n=6, yaw_deg=-3.0)
    vprops.kad(props, rng, (2.35, face_y - 0.7, 0.0), info=info)
    info["facts"] = ("клети 3,2×4,4 м и сени 2,4 м — всего %.1f м, конёк %.1f м, тёс; проём сеней %.1f×%.1f м"
                     % (info["length_m"], info["ridge_m"], info["seni_clear_m"], info["seni_open_h_m"]))
    info["figure"] = (1.25, face_y - 1.6, -25.0)
    return info


def v_ambary_na_stulyah(rng, wood, props):
    Wl, Dl = 3.6, 3.4                         # вдоль конька (к камере после поворота) и ширина фронтона
    info_all = dict(logs=0, boards=0, log_m=0.0, vol_est=0.0, stulya=0)
    front = None
    for k, cx in enumerate((-2.3, 2.3)):
        n0 = len(wood.V)
        info = vsrub.srub(rng, wood, Wl, Dl, height=2.0, courses=8, pitch=42.0, eave=0.45, gable_over=(1.2, 0.40),
                          lift=0.6, stulya_r=0.17, stulya_span=2.0, openings=[("x-", 0.0, 0.85, 1, 6)],
                          ridge_over=(0.08, 0.30))                  # к камере охлупень почти вровень с тёсом
        G = info["geom"]
        z_deck = G["z0"] + (1 - 1.5) * G["s"] + G["r"] - 0.01      # порог двери во фронтоне
        vsrub.porch(rng, wood, info, G, "x-", 0.0, Dl + 0.1, 1.0, z_deck, stair_w=1.0)
        vsrub.rotate_from(wood, n0, 90.0)                           # фронтон x− — лицом на юг, к камере
        vsrub.move_from(wood, n0, cx, 0.75)
        for key in info_all:
            info_all[key] += info.get(key, 0)
        front = 0.75 - (G["ax"] + G["r"]) - 0.9                    # край рундука, y
        ridge = info["ridge_m"]
        deck = z_deck
    vprops.sacks(props, rng, (-2.75, front + 0.5), n=3, yaw_deg=0.0, mat=False, z=deck)   # кули на рундуке
    vprops.kad(props, rng, (3.55, front - 0.55, 0.0), info=info_all)
    vprops.sacks(props, rng, (0.0, front - 0.6), n=4, yaw_deg=90.0)
    info_all["log_m"] = round(info_all["log_m"], 2)
    info_all.update(ridge_m=ridge, deck_m=info["porch"]["deck_m"], steps=info["porch"]["steps"])
    info_all["facts"] = ("два амбара 3,6×3,4 м на стульях 0,6 м, фронтоны к камере, свес над дверью 1,2 м, "
                         "рундук %.2f м над землёй, конёк %.1f м" % (info_all["deck_m"], ridge))
    info_all["figure"] = (0.0, front - 1.55, -25.0)
    return info_all


VARIANTS = [
    dict(title="Клеть на лагах", src="из раскопок: служба на лагах, шегла у служб, вымостка (разведка 7 — 01, Ф10, НС)",
         build=v_kleti_na_lagah),
    dict(title="Двойня: две клети и сени", src="реконструкция: клеть за сенями, каркасные сени, двойни конца XII века "
         "(разведка 7 — 01, АР, НС, Ф10); вывод разведки — лучший для игры", build=v_dvoinya),
    dict(title="Амбары на стульях с рундуками", src="поздняя аналогия: амбары на стульях Витославлиц и Кижей, "
         "рундук у двери (разведка 7 — 01, Вт, Ам, Лк5)", build=v_ambary_na_stulyah),
]
