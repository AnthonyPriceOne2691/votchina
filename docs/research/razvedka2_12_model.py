#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Бумажная экономика «Вотчины» — разведка 2, тема 12 (28.11.2026).

Что это. Пересчёт стартовых чисел из docs/механика ядра.md и ориентиров из docs/план.md
без игры: формулами и маленькими симуляциями. Прообраз самого раннего слоя стенда баланса —
статические проверки таблиц до первого прогона ядра.

Как устроен файл (вход отделён от расчёта, чтобы перенести в Tools на C#):
  1. ВХОД     — все числа одной таблицей:
                IN     — то, что записано в документах (в комментарии номер раздела механики);
                ASSUME — чего в документах нет: допущения модели, по ним считается чувствительность.
  2. РАСЧЁТ   — чистые функции от IN и ASSUME.
  3. ПРОВЕРКИ — автоматические проверки с вердиктом «в норме / на грани / мимо».
  4. ОТЧЁТ    — печать таблиц по разделам и сводки проверок.

Запуск:
  python3 razvedka2_12_model.py            всё (около минуты)
  python3 razvedka2_12_model.py --quick    меньше прогонов Монте-Карло
  python3 razvedka2_12_model.py --checks   только сводка проверок (доли секунды)
Только стандартная библиотека. Зерно случайных чисел фиксировано (ASSUME["seed"]).

Для переноса в Tools на C#: проверкам (раздел 3) нужны только IN, ASSUME и функции раздела 2
без Монте-Карло; демография (demo_run) — отдельный необязательный блок.
Отчёт с выводами: «разведка 2 — 12 бумажная экономика.md» рядом с этим файлом.
"""

import math
import random
import sys
from collections import deque

# =====================================================================
# 1. ВХОД
# =====================================================================

IN = {
    # ---------- §1 Время ----------
    "days_per_season": 5,
    "season_order": ["spring", "summer", "autumn", "winter"],
    "daylight": {"spring": (6, 20), "summer": (5, 21), "autumn": (7, 19), "winter": (9, 16)},
    "real_minutes_per_day": 4.0,
    # ---------- §5 Сытость ----------
    "sat_drain_awake": 4.0,          # в час бодрствования
    "sat_drain_sleep": 2.0,          # в час сна
    "sat_heavy_mult": 1.25,          # лесоруб, пахарь, строитель, носильщик
    "meal_gain": 50.0,               # за приём пищи, с поправкой на сытность
    "meals_per_day": 2,
    "eat_threshold": 25.0,           # §4 п.2: «сытость меньше 25 — идёт есть»
    # ---------- §8 Еда ----------
    "food_per_day": {"adult": 0.6, "child": 0.4, "elder": 0.5},   # зерновых мер
    "nutrition": {"bread": 1.0, "meat": 1.2, "fish": 0.8, "honey": 0.8,
                  "vegetables": 0.5, "forage": 0.3, "famine": 0.3},
    "ration": {"full": 1.0, "short": 0.7, "feast": 2.0},
    "pantry_days": 3,
    "leave_hunger_hours": 72,        # «двор голодает трое суток подряд…»
    "leave_content_below": 25.0,     # «…при довольстве ниже 25 — семья уходит»
    # ---------- §5 Усталость ----------
    "fat_work": 6.0, "fat_heavy_mult": 1.3, "fat_light_mult": 0.6, "fat_idle": 2.0,
    "fat_sleep_recover": 12.0, "fat_cold_sleep_mult": 0.6,
    "bath_fatigue": 30.0,
    "rest_threshold": 85.0,          # §4 п.5
    # ---------- §5 Здоровье ----------
    "health_rate": 2.0,              # в час к цели
    "hunger_level": 20.0,
    "hunger_steps": [(24, 20.0), (72, 50.0), (120, 90.0)],   # часов подряд ниже уровня -> штраф к цели
    "health_cold": 20.0, "health_overwork": 10.0, "overwork_level": 80.0,
    "health_sick": (30.0, 60.0), "health_wound": 30.0,
    "health_old": 10.0, "health_old65": 20.0, "bath_health": 5.0,
    "heal_threshold": 30.0,          # §4 п.4: «здоровье меньше 30 — лечится»
    # ---------- §5 Довольство ----------
    "cont_base": 50.0, "cont_rate": 3.0,
    "cont_fed_level": 60.0, "cont_fed": 10.0,
    "cont_hungry_level": 30.0, "cont_hungry": -20.0,
    "cont_variety": {2: 5.0, 3: 10.0, 4: 15.0},
    "cont_warm": 5.0, "cont_cold": -15.0, "cont_spacious": 5.0, "cont_cramped": -10.0,
    "cont_bath": 5.0, "cont_church": 8.0, "cont_cathedral": 12.0, "cont_feast": 15.0,
    "cont_raid": -20.0, "cont_tired": -10.0, "cont_short_ration": -10.0, "cont_elder_home": 5.0,
    "cont_expect": [(10, 0.0), (30, -5.0), (60, -10.0), (100, -15.0)],   # дворов -> поправка
    # ---------- §5 Скорость работы ----------
    "speed_sat_full": 40.0, "speed_sat_floor": 0.7,
    "speed_fat_full": 60.0, "speed_fat_floor": 0.7,
    # ---------- §6 Болезни ----------
    "sick_base": 0.01,               # шанс в сутки
    "sick_sat": {"high": 0.5, "mid": 1.0, "low": 3.0},        # >60, 30–60, <30
    "sick_cont": {"high": 0.6, "mid": 1.0, "low": 2.0},
    "sick_age": {"child": 0.8, "young": 0.5, "adult": 1.0, "elder": 2.0},
    "sick_health": {"high": 0.7, "mid": 1.0, "low": 2.0},     # >80, 50–80, <50
    "sick_season": {"summer": 0.8, "mud": 1.3, "winter": 1.5, "other": 1.0},
    "recover_young": 1.3, "recover_elder": 0.6, "recover_healer": 2.0,
    # ---------- §7 Возраст ----------
    "child_until": 14, "young_until": 36, "adult_until": 55,      # границы возрастов
    "aging_per_game_year": 4.0,
    "child_work_from": 7, "child_work_speed": 0.3, "elder_work_speed": 0.5,
    "birth_chance": 0.05, "birth_pause_days": 20, "birth_min_adults": 2,
    "death_from_age": 60, "death_coef": 0.004, "death_offset": 58,
    "immigrant_mix": {"child": 0.3, "adult": 0.6, "elder": 0.1},
    "immigrant_adult_age": (18, 45),
    "household_max": 6, "family_size": (2, 6),
    "split_when_more_than": 6,       # «если во дворе больше 6 человек… молодая пара переезжает»
    # ---------- §9 Земледелие ----------
    "klin_cells": 16, "klin_yield": 30.0, "klin_seed": 10.0,
    "klin_hours": {"plow": 4.0, "sow": 2.0, "harvest": 6.0, "thresh": 4.0},
    "late_sow_penalty": 0.10,        # за сутки опоздания
    "fertility_range": (0.4, 1.2),
    "weather": {                     # вероятность, зерно, овощи и сено
        "bumper": (0.20, 1.30, 1.2), "normal": (0.60, 1.00, 1.0),
        "poor": (0.15, 0.60, 0.7), "failure": (0.05, 0.35, 0.5)},
    "no_bad_first_years": 2, "no_two_bad_in_row": True,
    "mud_days_spring": 2, "mud_days_autumn": 2,
    "gumno_radius": 12, "gumno_workers": (2, 4),
    # ---------- §9 Дрова, лес ----------
    "firewood_per_day": {"spring": 0.5, "summer": 0.2, "autumn": 0.5, "winter": 1.2},
    "home_bread_firewood": 0.1, "home_bread_hours": 1.0,
    "bath_firewood_per_day": 1.0,
    "forest_regrow_years": 2.0,
    # ---------- §10 Постройки: брёвна, тёс, работники ----------
    "buildings": {
        "barn": (12, 6, 0), "house": (10, 2, 0), "woodcutters": (4, 1, 2), "carpenters": (6, 2, 2),
        "gumno": (6, 2, 4), "mill": (4, 2, 2), "bakery": (6, 2, 2), "fishers": (4, 1, 2),
        "hunters": (4, 1, 2), "healer": (6, 2, 1), "bath": (6, 2, 1), "church": (30, 10, 0),
        "cathedral": (40, 0, 0)},
    "tree_hours": 2.0, "tree_logs": 2.0, "tree_firewood": 3.0, "woodcutter_radius": 10,
    "log_to_planks": 2.0, "log_to_planks_hours": 3.0,
    "mill_per_worker_hour": 1.0,
    "bakery_batch": {"flour": 2.0, "firewood": 0.5, "bread": 2.0, "hours": 3.0},
    "barn_capacity": 500,
    # ---------- §11 Логистика ----------
    "road_mult": 1.6, "field_mult": 1.0, "forest_mult": 0.6, "snow_mult": 0.8, "mud_road_mult": 0.6,
    "carrier_share": (0.15, 0.25), "delay_target_hours": 2.0,
    # ---------- §13 Торговля ----------
    "visit_interval": (3, 5), "visit_interval_best": 2,
    "buy_markup": 0.30, "buy_markup_trust": 0.20,
    "saturation_step": 0.04, "saturation_floor": 0.5, "lots_per_good": 10,
    "bad_year_grain_price": (1.5, 2.0),
    # ---------- §14 Деньги ----------
    "tax_at_50": 1.0, "tax_min_content": 40.0,
    "salary_guard": 2.0, "salary_warrior": 4.0,
    "price_cow": 40.0, "price_firewood": 5.0, "cathedral_money": 500.0,
    "loan_long": {"max": 300.0, "rate_season": 0.05, "max_seasons": 8},
    "loan_short": {"rate_season": 0.10, "max_rez": 2},
    "prince_money": 200.0, "prince_grain": 100.0, "prince_period_years": 3,
    # ---------- §15 Набег ----------
    "raid_year_coef": 0.1, "raid_pop_ref": 50.0, "raid_stock_ref": 500.0, "raid_stock_pow": 0.3,
    "raid_take": 0.20,
    # ---------- §3 Карта ----------
    "cell_m": 3.0, "map_sizes": [64, 96, 128],
    "fair_radius": 20, "fair_trees": 150, "fair_arable": 300, "fair_fertility": 0.8,
    # ---------- §4 Старт (решено 28.11) ----------
    "start_builders": 2, "start_carriers": 5,
    # ---------- План, «Ориентиры» ----------
    "target_worker_share": (0.50, 0.70), "target_health": 80.0,
    "target_new_family_days": (2, 4), "target_bad_year_every": (4, 6),
    "target_failure_every": (10, 15), "target_spring_stock_left": (0.10, 0.30),
    "target_population": 400, "target_goal_households": 30,
}

ASSUME = {
    # Этих чисел в документах нет. Каждое — кандидат в таблицу «не задано».
    "seed": 1237,
    "meal_hours": 0.5,               # длительность приёма пищи, игровых часов
    "commute_hours": 1.0,            # дорога дом—работа—дом за сутки
    "base_speed": 10.0,              # клеток в игровой час по полю (множитель 1)
    "base_speed_options": [6.0, 10.0, 15.0, 20.0],
    "road_detour": 1.3,              # путь по дорогам длиннее прямой
    "handling_hours": 0.0,           # взять и положить ношу
    "empty_leg_share": 0.5,          # порожний путь до ноши как доля гружёного
    "snow_on_road": 1.28,            # 1,6 × 0,8 (мягкое чтение «по снегу ×0,8»)
    "age_mix": {"child": 0.21, "adult": 0.61, "elder": 0.18},   # сверяется с Монте-Карло
    "household_size": 4.0,
    "fertility": 1.0,                # среднее плодородие засеянной пашни
    "arable_share_of_map": 0.30,
    "trees_per_forest_cell": 1.0,
    "builder_hours_per_load": 1.0,   # человеко-часов стройки на одну ношу материалов
    "sow_window_days": 3,            # дни весны без штрафа за опоздание
    "harvest_window_days": 3,        # «конец лета»
    "disease_days": 3.0,             # длительность болезни при множителе выздоровления 1
    "grain_price": 2.0,              # кун за меру: из «200 кун или 100 мер зерна»
    "lot_measures": 1.0,             # сколько мер в лоте
    "starters_age": (18, 35),
    "urban_cells_per_resident": 3.0, # дворы, улицы, мастерские
    "max_barn_haul": 14.0,           # клеток от амбара до двора, если амбаров ставят достаточно
    "field_haul": 8.0,               # клеток от клина до гумна (радиус 12)
    "guards_per_100": 4.0,
    "houses_built_per_year": 6.7,    # при семье раз в 3 дня
}

RU = {"spring": "весна", "summer": "лето", "autumn": "осень", "winter": "зима"}
DT = 0.25                            # шаг суточной модели, игровых часов
DAYS_PER_YEAR = IN["days_per_season"] * 4

# =====================================================================
# 2. РАСЧЁТ
# =====================================================================


def clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


def speed_sat(s):
    full, floor = IN["speed_sat_full"], IN["speed_sat_floor"]
    return 1.0 if s >= full else floor + (1.0 - floor) * s / full


def speed_fat(f):
    full, floor = IN["speed_fat_full"], IN["speed_fat_floor"]
    return 1.0 if f <= full else 1.0 - (1.0 - floor) * (f - full) / (100.0 - full)


def speed_health(h):
    return 0.5 + 0.5 * h / 100.0


def speed_cont(c):
    return 0.9 + 0.2 * c / 100.0


# ---------- 2.1 Сутки жителя ----------

def simulate_days(season, role="normal", days=12, intake=1.0, food=True, cold=False,
                  extra_meal=False, sat0=100.0, fat0=0.0, meal_h=None, commute_h=None):
    """Суточный цикл: сон, утренняя еда, дорога, работа, дорога, вечерняя еда.
    intake — множитель к +50 за приём (сытность × паёк). Возвращает список суток и конечное состояние."""
    wake, bed = IN["daylight"][season]
    meal_h = ASSUME["meal_hours"] if meal_h is None else meal_h
    commute_h = ASSUME["commute_hours"] if commute_h is None else commute_h
    half = commute_h / 2.0
    w_start, w_end = wake + meal_h + half, bed - meal_h - half
    gain = IN["meal_gain"] * intake if food else 0.0
    heavy = role == "heavy"
    fat_rate = IN["fat_work"] * (IN["fat_heavy_mult"] if heavy else
                                 IN["fat_light_mult"] if role == "light" else 1.0)
    sat_work = IN["sat_drain_awake"] * (IN["sat_heavy_mult"] if heavy else 1.0)
    rec = IN["fat_sleep_recover"] * (IN["fat_cold_sleep_mult"] if cold else 1.0)
    sat, fat = sat0, fat0
    out = []
    steps = int(round(24 / DT))
    for _ in range(days):
        st = dict(awake=float(bed - wake), work=0.0, eff=0.0, sat_min=1e9, sat_sum=0.0, fat_max=0.0,
                  over80=0.0, waste=0.0, meals=0, below40=0.0, rest=0.0, pre_dinner=None,
                  fat_wake=None, fat_bed=None)
        resting = False
        busy_until = -1.0
        ate_m = ate_e = False
        for i in range(steps):
            t = i * DT
            awake = wake <= t < bed
            if not awake:
                if t >= bed and st["fat_bed"] is None:
                    st["fat_bed"] = fat
                sat -= IN["sat_drain_sleep"] * DT
                fat -= rec * DT
            else:
                if st["fat_wake"] is None:
                    st["fat_wake"] = fat
                working = False
                if t < wake + meal_h:
                    if not ate_m:
                        ate_m = True
                        st["meals"] += 1
                        st["waste"] += max(0.0, sat + gain - 100.0)
                        sat = min(100.0, sat + gain)
                elif t >= bed - meal_h:
                    if not ate_e:
                        ate_e = True
                        st["pre_dinner"] = sat
                        st["meals"] += 1
                        st["waste"] += max(0.0, sat + gain - 100.0)
                        sat = min(100.0, sat + gain)
                elif w_start <= t < w_end:
                    if extra_meal and food and sat < IN["eat_threshold"] and t >= busy_until:
                        st["meals"] += 1
                        st["waste"] += max(0.0, sat + gain - 100.0)
                        sat = min(100.0, sat + gain)
                        busy_until = t + commute_h + meal_h
                    if fat > IN["rest_threshold"]:
                        resting = True
                    working = not resting and t >= busy_until
                    if resting:
                        st["rest"] += DT
                if working:
                    st["work"] += DT
                    st["eff"] += DT * speed_sat(sat) * speed_fat(fat)
                    sat -= sat_work * DT
                    fat += fat_rate * DT
                else:
                    sat -= IN["sat_drain_awake"] * DT
                    fat += IN["fat_idle"] * DT
            sat = max(0.0, sat)
            fat = clamp(fat, 0.0, 100.0)
            st["sat_min"] = min(st["sat_min"], sat)
            st["sat_sum"] += sat
            st["fat_max"] = max(st["fat_max"], fat)
            if fat > IN["overwork_level"]:
                st["over80"] += DT
            if sat < IN["speed_sat_full"]:
                st["below40"] += DT
        st["sat_mean"] = st["sat_sum"] / steps
        out.append(st)
    return out, (sat, fat)


def year_fund(role, **kw):
    """Годовой фонд часов работы по роли: (часы, часы с учётом скорости, по сезонам)."""
    work = eff = 0.0
    per = {}
    for s in IN["season_order"]:
        days, _ = simulate_days(s, role, **kw)
        per[s] = days[-1]
        work += days[-1]["work"] * IN["days_per_season"]
        eff += days[-1]["eff"] * IN["days_per_season"]
    return work, eff, per


def daily_drain(season, role):
    """Убыль сытости за сутки без еды, если житель весь световой день занят своей работой."""
    wake, bed = IN["daylight"][season]
    awake = bed - wake
    mult = IN["sat_heavy_mult"] if role == "heavy" else 1.0
    return awake * IN["sat_drain_awake"] * mult + (24 - awake) * IN["sat_drain_sleep"]


# ---------- 2.2 Голод по шагам ----------

def hunger_run(season="spring", age_pen=0.0, cold=False, sick=0.0, cont_mods=0.0,
               sat0=100.0, cont0=70.0, hours=24 * 14):
    """Еды нет с часа 0 (сразу после ужина). Шаг — час. Возвращает события и срезы по суткам."""
    wake, bed = IN["daylight"][season]
    sat, cont = sat0, cont0
    base_target = 100.0 - age_pen - sick - (IN["health_cold"] if cold else 0.0)
    health = max(0.0, base_target)
    below = 0
    hist = deque(maxlen=24)
    ev = {}
    daily = []
    for h in range(hours):
        hod = (bed + h) % 24
        awake = wake <= hod < bed
        sat = max(0.0, sat - (IN["sat_drain_awake"] if awake else IN["sat_drain_sleep"]))
        hist.append(sat)
        below = below + 1 if sat < IN["hunger_level"] else 0
        pen = 0.0
        for hrs, p in IN["hunger_steps"]:
            if below > hrs:
                pen = p
        target_h = base_target - pen
        health = clamp(health + clamp(target_h - health, -IN["health_rate"], IN["health_rate"]), 0.0, 100.0)
        mean24 = sum(hist) / len(hist)
        ct = IN["cont_base"] + cont_mods + (IN["cont_cold"] if cold else 0.0)
        if mean24 > IN["cont_fed_level"]:
            ct += IN["cont_fed"]
        elif mean24 < IN["cont_hungry_level"]:
            ct += IN["cont_hungry"]
        cont = clamp(cont + clamp(ct - cont, -IN["cont_rate"], IN["cont_rate"]), 0.0, 100.0)
        t = (h + 1) / 24.0
        if sat < IN["eat_threshold"]:
            ev.setdefault("sat<25", t)
        if sat < IN["hunger_level"]:
            ev.setdefault("sat<20", t)
        if pen >= 20:
            ev.setdefault("цель-20", t)
        if pen >= 50:
            ev.setdefault("цель-50", t)
        if pen >= 90:
            ev.setdefault("цель-90", t)
        if cont < IN["leave_content_below"]:
            ev.setdefault("довольство<25", t)
        if below >= IN["leave_hunger_hours"] and cont < IN["leave_content_below"]:
            ev.setdefault("уход", t)
        if health <= 0.0:
            ev.setdefault("смерть", t)
        if (h + 1) % 24 == 0:
            daily.append(dict(day=(h + 1) // 24, sat=sat, health=health, cont=cont, target=ct,
                              speed=speed_sat(sat) * speed_health(health) * speed_cont(cont)))
    ev["здоровье_конец"] = health
    ev["цель_довольства"] = ct
    return ev, daily


def content_target_hungry(mods):
    """Цель довольства голодного двора при наборе поправок."""
    return IN["cont_base"] + IN["cont_hungry"] + mods


# ---------- 2.3 Еда на город ----------

def food_per_resident(mix=None):
    mix = mix or ASSUME["age_mix"]
    f = IN["food_per_day"]
    return mix["child"] * f["child"] + mix["adult"] * f["adult"] + mix["elder"] * f["elder"]


def weather_expectation():
    return sum(p * g for p, g, _ in IN["weather"].values())


def klin_net(fert, w):
    return IN["klin_yield"] * fert * w - IN["klin_seed"]


def klins_needed(residents, fert, w=None, eat=None):
    w = weather_expectation() if w is None else w
    eat = food_per_resident() if eat is None else eat
    return residents * eat * DAYS_PER_YEAR / klin_net(fert, w)


def gumno_capacity():
    """Сколько клиньев 4×4 целиком помещается в радиус гумна (перебор сдвигов сетки)."""
    r = IN["gumno_radius"]
    best = 0
    for ox in range(4):
        for oy in range(4):
            n = 0
            for bx in range(-8, 8):
                for by in range(-8, 8):
                    x0, y0 = ox + 4 * bx, oy + 4 * by
                    ok = True
                    for dx in range(4):
                        for dy in range(4):
                            x, y = x0 + dx, y0 + dy
                            if 0 <= x <= 1 and 0 <= y <= 1:
                                ok = False
                            if math.hypot(x + 0.5 - 1.0, y + 0.5 - 1.0) > r:
                                ok = False
                    n += ok
            best = max(best, n)
    return best


def weather_markov(years=400000, rng=None):
    """Частота плохих лет с правилами «первые два года без недорода» и «двух подряд не бывает»."""
    rng = rng or random.Random(ASSUME["seed"])
    names = list(IN["weather"].keys())
    probs = [IN["weather"][n][0] for n in names]
    bad = fail = 0
    prev_bad = False
    for _ in range(years):
        if prev_bad and IN["no_two_bad_in_row"]:
            kind = rng.choices(names[:2], probs[:2])[0]
        else:
            kind = rng.choices(names, probs)[0]
        prev_bad = kind in ("poor", "failure")
        bad += prev_bad
        fail += kind == "failure"
    return years / bad, years / fail, bad / years


def grain_cycle(carry_days):
    """Город только на зерне: запас в днях еды на границах сезонов (урожай в конце лета)."""
    after_harvest = carry_days + DAYS_PER_YEAR
    first_snow = after_harvest - IN["days_per_season"]
    spring_start = first_snow - IN["days_per_season"]
    spring_end = spring_start - IN["days_per_season"]
    return dict(after_harvest=after_harvest, first_snow=first_snow, spring_start=spring_start,
                spring_end=spring_end, before_harvest=carry_days,
                share_spring_start=spring_start / first_snow, share_spring_end=spring_end / first_snow)


# ---------- 2.4 Дрова и лес ----------

def firewood_household_year(home_bread=True):
    d = IN["days_per_season"]
    base = sum(IN["firewood_per_day"][s] * d for s in IN["season_order"])
    return base + (IN["home_bread_firewood"] * DAYS_PER_YEAR if home_bread else 0.0)


def trees_per_worker_year(fund_hours):
    return fund_hours / IN["tree_hours"]


def building_wood(counts):
    """Брёвна и тёс на набор построек; тёс переводится в брёвна."""
    logs = planks = 0.0
    for name, n in counts.items():
        l, p, _ = IN["buildings"][name]
        logs += l * n
        planks += p * n
    total_logs = logs + planks / IN["log_to_planks"]
    return logs, planks, total_logs, total_logs / IN["tree_logs"]


# ---------- 2.5 Логистика ----------

def adults_of(residents):
    """Семеро стартовых — взрослые, дальше приходят семьи (60 % взрослых)."""
    start = IN["start_builders"] + IN["start_carriers"]
    return float(residents) if residents <= start else start + IN["immigrant_mix"]["adult"] * (residents - start)


def eat_of(residents):
    """Средний расход на жителя в сутки с учётом семерых взрослых на старте."""
    start = IN["start_builders"] + IN["start_carriers"]
    if residents <= start:
        return IN["food_per_day"]["adult"]
    return (start * IN["food_per_day"]["adult"] + (residents - start) * food_per_resident()) / residents


def houses_of(residents):
    return max(2.0, residents / ASSUME["household_size"])


def city_radius(residents, fert):
    field_cells = klins_needed(residents, fert, eat=eat_of(residents)) * IN["klin_cells"]
    total = field_cells + residents * ASSUME["urban_cells_per_resident"]
    return math.sqrt(total / math.pi), field_cells


LOGISTIC_VARIANTS = {
    "V0": "жёсткое чтение: носильщики носят и снопы, весь обмолот за осень уходит в амбар, семена из амбара",
    "V1": "мягкое чтение: снопы носят пахари, зерно и семена лежат на гумне, двору везут прямо оттуда",
    "V2": "мягкое чтение и ноша еды в 4 меры",
    "V3": "мягкое чтение, и двор сам ходит за едой и дровами",
}


def carrier_hours():
    _, _, per = year_fund("heavy", commute_h=0.0)
    return {s: per[s]["work"] for s in per}


def logistics(residents, base=None, variant="V0", fert=None, hours=None):
    """Плечи доставки в сутки по периодам года и нужное число носильщиков (правило «одна ноша — один носильщик»)."""
    base = ASSUME["base_speed"] if base is None else base
    fert = ASSUME["fertility"] if fert is None else fert
    hours = hours or carrier_hours()
    eat = eat_of(residents)
    houses = houses_of(residents)
    radius, _ = city_radius(residents, fert)
    d_house = min(0.67 * radius, ASSUME["max_barn_haul"])
    d_wood = min(0.8 * radius, 2.0 * ASSUME["max_barn_haul"])   # от лесорубов у края до двора
    klins = klins_needed(residents, fert, eat=eat)
    gross = klins * IN["klin_yield"] * fert * weather_expectation()
    seed = klins * IN["klin_seed"]
    unit = 4.0 if variant == "V2" else 1.0
    food = 0.0 if variant == "V3" else residents * eat / unit
    fw = {s: 0.0 if variant == "V3" else
          houses * (IN["firewood_per_day"][s] + IN["home_bread_firewood"])
          for s in IN["season_order"]}
    build = ASSUME["houses_built_per_year"] * 12.0 / DAYS_PER_YEAR
    hard = variant == "V0"
    sheaves = gross / ASSUME["harvest_window_days"] if hard else 0.0
    seed_legs = seed / ASSUME["sow_window_days"] if hard else 0.0
    to_barn = gross / IN["days_per_season"] if hard else 0.0
    road, mud, snow = base * IN["road_mult"], base * IN["mud_road_mult"], base * ASSUME["snow_on_road"]
    k = (1.0 + ASSUME["empty_leg_share"]) * ASSUME["road_detour"]

    def need(parts, speed, hrs):
        t = sum(n * (d * k / speed + ASSUME["handling_hours"]) for n, d in parts)
        # (носильщиков нужно, нош в сутки, путь всех нош за сутки в клетках, путь одного носильщика за сутки)
        return t / hrs, sum(n for n, _ in parts), t * speed, hrs * speed

    base_parts = lambda s: [(food, d_house), (fw[s], d_wood), (build, d_house)]
    periods = {
        "весна, распутица": need(base_parts("spring"), mud, hours["spring"]),
        "весна, сев": need(base_parts("spring") + [(seed_legs, d_house)], road, hours["spring"]),
        "лето": need(base_parts("summer"), road, hours["summer"]),
        "лето, жатва": need(base_parts("summer") + [(sheaves, ASSUME["field_haul"])], road, hours["summer"]),
        "осень": need(base_parts("autumn") + [(to_barn, d_house)], road, hours["autumn"]),
        "осень, распутица": need(base_parts("autumn") + [(to_barn, d_house)], mud, hours["autumn"]),
        "зима": need(base_parts("winter"), snow, hours["winter"]),
    }
    adults = adults_of(residents)
    peak_name = max(periods, key=lambda n: periods[n][0])
    return dict(periods=periods, adults=adults, peak=periods[peak_name][0], peak_name=peak_name,
                summer=periods["лето"][0], winter=periods["зима"][0], mud=periods["весна, распутица"][0],
                radius=radius, d_house=d_house, leg_hours=d_house * k / road, klins=klins,
                legs_per_carrier={"лето": hours["summer"] / (d_house * k / road),
                                  "зима": hours["winter"] / (d_house * k / snow),
                                  "распутица": hours["spring"] / (d_house * k / mud)})


def logistics_smoothed(residents, base=None, variant="V1", fert=None, hours=None):
    """Сколько носильщиков нужно, если кладовые дворов так велики, что доставку можно свободно
    переносить между сезонами: годовой путь всех нош делим на годовой путь одного носильщика."""
    base = ASSUME["base_speed"] if base is None else base
    hours = hours or carrier_hours()
    lg = logistics(residents, base=base, variant=variant, fert=fert, hours=hours)
    d = IN["days_per_season"]
    days = {"весна, распутица": IN["mud_days_spring"], "весна, сев": d - IN["mud_days_spring"],
            "лето": d - ASSUME["harvest_window_days"], "лето, жатва": ASSUME["harvest_window_days"],
            "осень": d - IN["mud_days_autumn"], "осень, распутица": IN["mud_days_autumn"], "зима": d}
    path = sum(lg["periods"][name][2] * days[name] for name in days)      # клеток пути всех нош за год
    cap = sum(lg["periods"][name][3] * days[name] for name in days)       # клеток пути одного носильщика за год
    return path / cap, lg


def logistics_limit(variant, period, share, base=None):
    """Наименьшее число жителей, при котором в данный период нужно больше заданной доли взрослых."""
    for n in range(7, 801):
        lg = logistics(n, base=base, variant=variant)
        if lg["periods"][period][0] / lg["adults"] > share:
            return n
    return None


def barns_needed(residents, fert=None):
    fert = ASSUME["fertility"] if fert is None else fert
    eat = eat_of(residents)
    klins = klins_needed(residents, fert, eat=eat)
    peak = residents * eat * DAYS_PER_YEAR + klins * IN["klin_seed"]
    return peak, peak / IN["barn_capacity"]


# ---------- 2.6 Демография ----------

def survival_curve():
    """Доля доживших до возраста a (только смерть от старости), шаг — сутки."""
    step = IN["aging_per_game_year"] / DAYS_PER_YEAR
    s, a = 1.0, 0.0
    curve = []
    while s > 1e-6 and a < 120:
        curve.append((a, s))
        if a >= IN["death_from_age"]:
            s *= 1.0 - min(1.0, IN["death_coef"] * (a - IN["death_offset"]))
        a += step
    return curve


def stationary_ages():
    cur = survival_curve()
    tot = sum(s for _, s in cur)
    sh = dict(child_small=0.0, child_help=0.0, young=0.0, adult=0.0, elder=0.0, elder65=0.0)
    for a, s in cur:
        if a < IN["child_work_from"]:
            sh["child_small"] += s
        elif a < IN["child_until"]:
            sh["child_help"] += s
        elif a < IN["young_until"]:
            sh["young"] += s
        elif a < IN["adult_until"]:
            sh["adult"] += s
        elif a < 65:
            sh["elder"] += s
        else:
            sh["elder65"] += s
    for key in sh:
        sh[key] /= tot
    median = next(a for a, s in cur if s <= 0.5)
    mean = tot * IN["aging_per_game_year"] / DAYS_PER_YEAR
    return sh, median, mean


def demo_run(rng, years, variant="A", imm_interval=3.0, imm_stop_year=None, houses_cap_at_stop=False,
             imm_start_day=4):
    """Монте-Карло по §7. Пол: 0 — женщина, 1 — мужчина. Житель: [возраст, пол, в браке].
    A — буквально по документу: рождение, если во дворе меньше 6 человек и есть двое от 14 лет;
        отделения нет (условие «больше 6» недостижимо).
    B — с добавками, которых в документе нет: рожает пара (жена 16–45), взрослые дети и одиночки
        находят пару и уходят в свободный двор."""
    step = IN["aging_per_game_year"] / DAYS_PER_YEAR
    hmax = IN["household_max"]
    a0, a1 = ASSUME["starters_age"]
    starters = [[rng.uniform(a0, a1), i % 2, False] for i in range(IN["start_builders"] + IN["start_carriers"])]
    houses = [{"m": starters[:4], "lb": -999}, {"m": starters[4:], "lb": -999}]
    cap = None
    stats, marks = [], {}
    births = deaths = arrived = 0
    for day in range(years * DAYS_PER_YEAR):
        for h in houses:
            keep = []
            for p in h["m"]:
                p[0] += step
                if p[0] >= IN["death_from_age"] and rng.random() < IN["death_coef"] * (p[0] - IN["death_offset"]):
                    deaths += 1
                else:
                    keep.append(p)
            h["m"] = keep
        houses = [h for h in houses if h["m"]]
        for h in houses:
            m = h["m"]
            if len(m) >= hmax or day - h["lb"] < IN["birth_pause_days"]:
                continue
            if variant == "A":
                ok = sum(1 for p in m if p[0] >= IN["child_until"]) >= IN["birth_min_adults"]
            else:
                ok = (any(p[2] and p[1] == 0 and 16 <= p[0] <= 45 for p in m)
                      and any(p[2] and p[1] == 1 and p[0] >= 16 for p in m))
            if ok and rng.random() < IN["birth_chance"]:
                m.append([0.0, rng.randrange(2), False])
                h["lb"] = day
                births += 1
        if variant == "B" and day % 5 == 0 and (cap is None or len(houses) < cap):
            men = [(h, p) for h in houses for p in h["m"] if not p[2] and p[1] == 1 and p[0] >= 16]
            women = [(h, p) for h in houses for p in h["m"] if not p[2] and p[1] == 0 and 16 <= p[0] <= 45]
            rng.shuffle(men)
            rng.shuffle(women)
            for (hm, pm), (hw, pw) in zip(men, women):
                if cap is not None and len(houses) >= cap:
                    break
                hm["m"].remove(pm)
                hw["m"].remove(pw)
                pm[2] = pw[2] = True
                houses.append({"m": [pw, pm], "lb": -999})
            houses = [h for h in houses if h["m"]]
        immigration_on = imm_stop_year is None or day < imm_stop_year * DAYS_PER_YEAR
        if not immigration_on and houses_cap_at_stop and cap is None:
            cap = len(houses)
        if immigration_on and imm_interval and day >= imm_start_day and rng.random() < 1.0 / imm_interval:
            lo, hi = IN["immigrant_adult_age"]
            fam = [[rng.uniform(lo, hi), 0, True], [rng.uniform(lo, hi), 1, True]]
            for _ in range(rng.randint(*IN["family_size"]) - 2):
                r = rng.random()
                if r < 0.6:
                    fam.append([rng.uniform(0, IN["child_until"]), rng.randrange(2), False])
                elif r < 0.8:
                    fam.append([rng.uniform(lo, hi), rng.randrange(2), False])
                else:
                    fam.append([rng.uniform(55, 65), rng.randrange(2), False])
            houses.append({"m": fam, "lb": -999})
            arrived += 1
        for mark in (10, 30, 100):
            if mark not in marks and len(houses) >= mark:
                marks[mark] = (day + 1) / DAYS_PER_YEAR
        if (day + 1) % DAYS_PER_YEAR == 0:
            ages = [p[0] for h in houses for p in h["m"]]
            n = len(ages) or 1
            small = sum(1 for a in ages if a < IN["child_work_from"])
            helpers = sum(1 for a in ages if IN["child_work_from"] <= a < IN["child_until"])
            workers = sum(1 for a in ages if IN["child_until"] <= a < IN["adult_until"])
            elders = sum(1 for a in ages if a >= IN["adult_until"])
            stats.append(dict(year=(day + 1) // DAYS_PER_YEAR, pop=len(ages), houses=len(houses),
                              small=small / n, helpers=helpers / n, workers=workers / n, elders=elders / n,
                              effort=(workers + IN["elder_work_speed"] * elders
                                      + IN["child_work_speed"] * helpers) / n,
                              births=births, deaths=deaths, arrived=arrived,
                              size=len(ages) / max(1, len(houses))))
            births = deaths = arrived = 0
    return stats, marks


def pct(values, q):
    v = sorted(values)
    if not v:
        return float("nan")
    i = clamp(q * (len(v) - 1), 0, len(v) - 1)
    lo, hi = int(math.floor(i)), int(math.ceil(i))
    return v[lo] + (v[hi] - v[lo]) * (i - lo)


def demo_batch(runs, years, **kw):
    rng = random.Random(ASSUME["seed"])
    all_stats, all_marks = [], []
    for _ in range(runs):
        st, mk = demo_run(rng, years, **kw)
        all_stats.append(st)
        all_marks.append(mk)
    return all_stats, all_marks


# ---------- 2.7 Болезни ----------

def season_sick_mult():
    d = IN["days_per_season"]
    mud = IN["mud_days_spring"] + IN["mud_days_autumn"]
    s = IN["sick_season"]
    return (d * s["summer"] + d * s["winter"] + mud * s["mud"] + (2 * d - mud) * s["other"]) / DAYS_PER_YEAR


def disease_state(sat_cls, cont_cls, health_cls, sat_val, cont_val, healer=False, ages=None):
    """Заболеваемость и доля больных в установившемся режиме по возрастам."""
    ages = ages or stationary_ages()[0]
    groups = {
        "дети": (ages["child_small"] + ages["child_help"], "child", 1.0, 0.0),
        "молодые 14–35": (ages["young"], "young", IN["recover_young"], 0.0),
        "взрослые 36–54": (ages["adult"], "adult", 1.0, 0.0),
        "старики 55–64": (ages["elder"], "elder", IN["recover_elder"], IN["health_old"]),
        "старики 65+": (ages["elder65"], "elder", IN["recover_elder"], IN["health_old65"]),
    }
    season = season_sick_mult()
    rows = []
    tot_rate = tot_sick = tot_health = tot_loss = 0.0
    mean_pen = sum(IN["health_sick"]) / 2.0
    for name, (share, age_key, rec_age, age_pen) in groups.items():
        hc = health_cls
        if health_cls == "high" and 100.0 - age_pen <= 80.0:
            hc = "mid"
        rate = (IN["sick_base"] * IN["sick_sat"][sat_cls] * IN["sick_cont"][cont_cls]
                * IN["sick_age"][age_key] * IN["sick_health"][hc] * season)
        rec = (0.5 + sat_val / 200.0 + cont_val / 200.0) * rec_age * (IN["recover_healer"] if healer else 1.0)
        days = ASSUME["disease_days"] / rec
        sick = rate * days / (1.0 + rate * days)
        healthy_h = 100.0 - age_pen
        sick_h = max(0.0, healthy_h - mean_pen)
        rows.append((name, share, rate, days, sick, sick_h))
        tot_rate += share * rate
        tot_sick += share * sick
        tot_health += share * ((1 - sick) * healthy_h + sick * sick_h)
        tot_loss += share * sick * (speed_health(healthy_h) - speed_health(sick_h))
    return rows, tot_rate, tot_sick, tot_health, tot_loss


# ---------- 2.8 Деньги ----------

def tax_per_day(content):
    return IN["tax_at_50"] * content / 50.0 if content >= IN["tax_min_content"] else 0.0


def visit_revenue(price, lots=None, mode="additive"):
    lots = IN["lots_per_good"] if lots is None else lots
    tot, factors = 0.0, []
    for kk in range(lots):
        f = (1.0 - IN["saturation_step"] * kk) if mode == "additive" else (1.0 - IN["saturation_step"]) ** kk
        f = max(IN["saturation_floor"], f)
        factors.append(f)
        tot += price * f
    return tot, factors


def visits_per_year(interval):
    mud = IN["mud_days_spring"] + IN["mud_days_autumn"]
    return (DAYS_PER_YEAR - mud) / interval


def hour_price_from_firewood():
    return IN["price_firewood"] / (IN["tree_hours"] / IN["tree_firewood"])


def loan_cost(kind, seasons):
    if kind == "long":
        return IN["loan_long"]["rate_season"] * min(seasons, IN["loan_long"]["max_seasons"])
    return IN["loan_short"]["rate_season"] * min(seasons, IN["loan_short"]["max_rez"])


def reseller_profit(mult, markup, lots=None):
    """Прибыль на лот в долях базовой цены: купил в обычный год, продал, когда цена выше в mult раз."""
    _, factors = visit_revenue(1.0, lots)
    return mult * sum(factors) / len(factors) - (1.0 + markup)


# ---------- 2.9 Набег ----------

def raid_strength(year, residents, stock):
    return ((1.0 + IN["raid_year_coef"] * year) * math.sqrt(residents / IN["raid_pop_ref"])
            * (stock / IN["raid_stock_ref"]) ** IN["raid_stock_pow"])


# ---------- 2.10 Первый год от старта в семь взрослых ----------

def first_year(families_per_year, fert=None, first_family_day=4):
    """Сколько зерна нужно на старте: еда до первого урожая и семена первого сева,
    если семьи приходят с заданным темпом и город сеет под будущих едоков (рост линейный)."""
    fert = ASSUME["fertility"] if fert is None else fert
    starters = IN["start_builders"] + IN["start_carriers"]
    adult_year = IN["food_per_day"]["adult"] * DAYS_PER_YEAR
    family_year = food_per_resident() * ASSUME["household_size"] * DAYS_PER_YEAR
    g, t0, th = families_per_year, first_family_day / DAYS_PER_YEAR, 0.5
    before = starters * adult_year * th + family_year * g * max(0.0, th - t0) ** 2 / 2.0
    f1 = starters * adult_year + family_year * g * ((th + 1 - t0) ** 2 - (th - t0) ** 2) / 2.0
    growth = family_year * g
    kk = IN["klin_yield"] * fert / IN["klin_seed"]          # сам-k в обычный год
    seed1 = (f1 + growth / (kk - 1.0)) / (kk - 1.0)
    klins = seed1 / IN["klin_seed"]
    hours = klins * (IN["klin_hours"]["plow"] + IN["klin_hours"]["sow"])
    return dict(before=before, f1=f1, seed=seed1, klins=klins, spring_hours=hours,
                grain_total=before + seed1, families_by_harvest=g * max(0.0, th - t0))


# =====================================================================
# 3. ПРОВЕРКИ (прообраз статического слоя стенда)
# =====================================================================

OK, EDGE, MISS = "в норме", "на грани", "мимо"
CHECKS = []


def check(cid, title, value, verdict, rule, inputs):
    CHECKS.append(dict(id=cid, title=title, value=value, verdict=verdict, rule=rule, inputs=inputs))


def band(x, ok_lo, ok_hi, edge_lo, edge_hi):
    if ok_lo <= x <= ok_hi:
        return OK
    return EDGE if edge_lo <= x <= edge_hi else MISS


def run_checks():
    CHECKS.clear()
    heavy_work, heavy_eff, heavy_per = year_fund("heavy")
    norm_work, _, _ = year_fund("normal")

    # --- сытость ---
    worst = max(daily_drain(s, "heavy") for s in IN["season_order"])
    gain_full = IN["meal_gain"] * IN["meals_per_day"]
    m = gain_full / worst - 1.0
    check("С1", "Полный паёк покрывает худшие сутки (тяжёлая работа, лето)", f"запас {m:+.0%}",
          band(m, 0.03, 0.25, 0.0, 0.40),
          "норма: приход выше убыли на 3–25 %; меньше нуля — голод на полном пайке; больше 40 % — еда уходит в потолок",
          "sat_drain_*, sat_heavy_mult, daylight, meal_gain, meals_per_day")
    days_s, _ = simulate_days("summer", "heavy", days=40, intake=IN["ration"]["short"])
    fall = next((i + 1 for i, d in enumerate(days_s) if d["sat_mean"] < IN["cont_hungry_level"]), None)
    check("С2", "Урезанный паёк летом держит тяжёлого работника хотя бы сезон",
          f"средняя сытость ниже 30 на {fall}-е сутки" if fall else "не падает",
          OK if fall is None or fall > 10 else EDGE if fall > 5 else MISS,
          "норма: дольше двух сезонов; на грани: дольше сезона; мимо: сезона не держит",
          "ration.short, sat_drain_*, daylight, meal_gain")
    win = IN["meal_gain"] * IN["meals_per_day"] * IN["ration"]["short"] - daily_drain("winter", "normal")
    check("С3", "Урезанный паёк зимой не бесплатен", f"приход минус убыль {win:+.0f} в сутки",
          OK if win < 0 else MISS,
          "норма: на урезанном пайке сытость зимой убывает; мимо: упирается в потолок, и паёк ничего не стоит",
          "ration.short, daylight.winter, sat_drain_*")
    turnip = IN["meal_gain"] * IN["meals_per_day"] * IN["nutrition"]["vegetables"]
    check("С4", "Одна единица измерения еды: «приём 0,3 меры даёт +50×сытность» против «0,6 зерновой меры в сутки»",
          f"репа даёт {turnip:.0f} в сутки при убыли {daily_drain('winter', 'normal'):.0f}–{worst:.0f}",
          MISS if turnip < daily_drain("winter", "normal") else OK,
          "норма: на любой еде из таблицы сытности двор не голодает при норме расхода; иначе правила §5 и §8 расходятся",
          "nutrition, meal_gain, food_per_day")
    d_w = simulate_days("winter", "normal")[0][-1]
    check("С5", "Зимой еды уходит больше, чем летом (так сказано в плане)",
          f"зимой нужно {daily_drain('winter', 'normal'):.0f} сытости в сутки, летом {daily_drain('summer', 'normal'):.0f}; "
          f"зимой {d_w['waste']:.0f} из 100 уходит в потолок",
          OK if daily_drain("winter", "normal") > daily_drain("summer", "normal") else MISS,
          "норма: суточная убыль сытости зимой не меньше летней; иначе слова плана и формулы расходятся",
          "sat_drain_*, daylight")
    # --- усталость ---
    d_summer = simulate_days("summer", "normal")[0][-1]
    check("У1", "К вечеру работник устал, ночь снимает почти всё (лето)",
          f"к ночи {d_summer['fat_bed']:.0f}, к утру {d_summer['fat_wake']:.0f}",
          OK if 60 <= d_summer["fat_bed"] <= 100 and d_summer["fat_wake"] <= 10 else EDGE,
          "норма: к ночи 60–100, к утру не больше 10", "fat_*, daylight")
    need_cold = simulate_days("winter", "heavy", cold=True)[0][-1]
    check("У2", "Холодная изба зимой мешает выспаться", f"к утру усталость {need_cold['fat_wake']:.0f}",
          MISS if need_cold["fat_wake"] <= 1 else OK,
          "норма: в холодной избе к утру остаётся заметная усталость; мимо: правило ничего не меняет",
          "fat_cold_sleep_mult, daylight.winter, fat_sleep_recover")
    d_winter = simulate_days("winter", "heavy")[0][-1]
    ratio = d_winter["work"] / heavy_per["summer"]["work"]
    check("У3", "Зимний рабочий день против летнего (тяжёлая работа)", f"{ratio:.0%}",
          band(ratio, 0.6, 1.0, 0.45, 1.0),
          "норма: зимой не меньше 60 % летней выработки; ниже 45 % — зима ломает снабжение",
          "daylight, fat_*, meal_hours, commute_hours")
    # --- голод ---
    worst_target = 100.0 - IN["hunger_steps"][-1][1]
    check("Г1", "От одного голода можно умереть (взрослый, тепло, не болен)",
          f"нижняя цель здоровья {worst_target:.0f}",
          OK if worst_target <= 0 else MISS,
          "норма: цель здоровья при долгом голоде не выше нуля; иначе голодный живёт вечно",
          "hunger_steps")
    best_bonus = IN["cont_bath"] + IN["cont_church"] + IN["cont_spacious"] + IN["cont_elder_home"]
    t_bare, t_best = content_target_hungry(0.0), content_target_hungry(best_bonus)
    check("Г2", "Голодная семья уходит раньше, чем умирает: цель довольства голодного двора ниже порога ухода",
          f"цель {t_bare:.0f}…{t_best:.0f} при пороге {IN['leave_content_below']:.0f}",
          OK if t_best < IN["leave_content_below"] else MISS,
          "норма: даже с баней, храмом и простором цель голодного двора ниже порога ухода",
          "cont_base, cont_hungry, cont_bath, cont_church, cont_spacious, cont_elder_home, leave_content_below")
    ev, daily = hunger_run("spring", cont_mods=IN["cont_short_ration"])
    sp3 = daily[2]["speed"]
    check("Г3", "Голодный на третьи сутки работает не медленнее 70 % (все множители вместе)",
          f"{sp3:.0%}", band(sp3, 0.70, 1.0, 0.60, 1.0),
          "норма: произведение множителей не ниже 0,70 в первые трое суток голода",
          "speed_*, hunger_steps, health_rate")
    ev_old, _ = hunger_run("spring", age_pen=IN["health_old65"], cont_mods=best_bonus)
    death = ev_old.get("смерть")
    check("Г4", "Смерть от голода не раньше пяти суток (старик 65+, тепло)",
          f"{death:.1f} сут." if death else "не умирает",
          OK if death and death >= 5 else MISS,
          "норма: первая смерть не раньше пяти суток без еды и не позже десяти",
          "hunger_steps, health_old65, health_rate")
    ev_sick, _ = hunger_run("spring", sick=IN["health_sick"][1], cont_mods=best_bonus)
    ds = ev_sick.get("смерть")
    check("Г5", "Больной и голодный не умирает раньше пяти суток", f"{ds:.1f} сут." if ds else "не умирает",
          OK if ds is None or ds >= 5 else EDGE if ds >= 4 else MISS,
          "норма: даже с тяжёлой болезнью первая смерть от голода не раньше пяти суток",
          "hunger_steps, health_sick, health_rate")
    # --- поле ---
    worst_net = klin_net(IN["fair_fertility"], IN["weather"]["failure"][1])
    check("П1", "В неурожай клин возвращает хотя бы семена (плодородие из «честности карты»)",
          f"урожай минус семена {worst_net:+.1f} меры",
          OK if worst_net >= 2 else EDGE if worst_net >= -2 else MISS,
          "норма: в худший год урожай не меньше семян; иначе после неурожая нечем сеять",
          "klin_yield, klin_seed, weather.failure, fair_fertility")
    poor_drop = 1.0 - klin_net(1.0, IN["weather"]["poor"][1]) / klin_net(1.0, 1.0)
    check("П2", "Недород: падение чистого хлеба (после семян)", f"−{poor_drop:.0%}",
          band(poor_drop, 0.30, 0.50, 0.25, 0.60),
          "норма: чистый хлеб в недород падает на 30–50 %, как в ориентире плана",
          "klin_yield, klin_seed, weather.poor")
    kl = klins_needed(IN["target_population"], ASSUME["fertility"])
    share128 = kl * IN["klin_cells"] / IN["map_sizes"][-1] ** 2
    check("П3", "Пашня под 400 жителей помещается на большой карте", f"{share128:.0%} карты 128×128",
          band(share128, 0.0, 0.25, 0.0, 0.35),
          "норма: до 25 % клеток большой карты; больше 35 % — город в 400 жителей не помещается",
          "klin_*, food_per_day, weather, map_sizes, target_population")
    fair_people = (IN["fair_arable"] / IN["klin_cells"]) * klin_net(IN["fair_fertility"], weather_expectation()) \
        / (food_per_resident() * DAYS_PER_YEAR)
    check("П4", "Пашня из «честности карты» кормит стартовое поселение с запасом",
          f"{fair_people:.0f} жителей", band(fair_people, 30, 200, 15, 400),
          "норма: гарантированная пашня у старта кормит не меньше 30 жителей",
          "fair_arable, fair_fertility, klin_*, food_per_day")
    cap = gumno_capacity()
    spring_h = heavy_per["spring"]["work"] * ASSUME["sow_window_days"]
    by_labor = IN["gumno_workers"][1] * spring_h / (IN["klin_hours"]["plow"] + IN["klin_hours"]["sow"])
    check("П5", "Гумно: люди успевают засеять всё, что помещается в радиус",
          f"в радиус входит {cap} клиньев, четверо засевают {by_labor:.0f}",
          OK if by_labor >= cap else EDGE if by_labor >= 0.7 * cap else MISS,
          "норма: труда на сев хватает на все клинья радиуса за окно сева",
          "gumno_radius, gumno_workers, klin_hours, daylight, sow_window_days")
    # --- хлебный путь ---
    home = ASSUME["household_size"] * food_per_resident() / IN["home_bread_hours"]
    b = IN["bakery_batch"]
    central = 1.0 / (1.0 / IN["mill_per_worker_hour"] + b["hours"] * IN["buildings"]["bakery"][2] / b["bread"])
    check("Х1", "Мукомольня и хлебня выгоднее домашних жерновов",
          f"дома {home:.1f} меры на человеко-час, в мастерских {central:.2f}",
          OK if central > home else MISS,
          "норма: мастерские дают больше хлеба на человеко-час, чем двор; иначе их незачем строить",
          "home_bread_hours, mill_per_worker_hour, bakery_batch, food_per_day")
    fw_home = IN["home_bread_firewood"] / (ASSUME["household_size"] * food_per_resident())
    fw_bak = b["firewood"] / b["bread"]
    check("Х2", "Хлебня тратит дров на меру хлеба не больше домашней печи",
          f"дома {fw_home:.2f} воза на меру, в хлебне {fw_bak:.2f}", OK if fw_bak <= fw_home * 1.2 else MISS,
          "норма: расход дров на меру хлеба в хлебне не выше домашнего больше чем на 20 %",
          "home_bread_firewood, bakery_batch, food_per_day")
    # --- старт ---
    fy = first_year(DAYS_PER_YEAR / (sum(IN["target_new_family_days"]) / 2.0))
    two = 2 * heavy_per["spring"]["work"] * 4
    load = fy["spring_hours"] / two
    check("Ст1", "Первый сев под рост «семья раз в 3 дня» по силам двум пахарям",
          f"нужно {fy['klins']:.0f} клиньев, {load:.0%} сил двоих за 4 дня", band(load, 0.0, 0.9, 0.0, 1.1),
          "норма: первый сев занимает не больше 90 % времени двух пахарей за четыре дня весны",
          "klin_*, target_new_family_days, food_per_day, daylight, start_*")
    lost = 0.2 * 100
    years_back = lost / (DAYS_PER_YEAR / (sum(IN["target_new_family_days"]) / 2.0))
    check("Ст2", "Город в 100 дворов возвращает пятую часть семей за год", f"{years_back:.1f} года",
          band(years_back, 0.0, 1.0, 0.0, 1.5),
          "норма: при приходе семьи раз в 2–4 дня потеря 20 % дворов возмещается за год",
          "target_new_family_days")
    # --- дрова ---
    need_trees = firewood_household_year() / IN["tree_firewood"]
    sustain = IN["fair_trees"] / IN["forest_regrow_years"] / need_trees
    check("Д1", "Лес из «честности карты» греет стартовое поселение", f"дров хватает на {sustain:.0f} дворов",
          band(sustain, 15, 200, 8, 400),
          "норма: гарантированный лес у старта без истощения греет не меньше 15 дворов",
          "fair_trees, forest_regrow_years, firewood_per_day, tree_firewood")
    area = math.pi * IN["woodcutter_radius"] ** 2 * ASSUME["trees_per_forest_cell"]
    cut = 2 * trees_per_worker_year(heavy_work)
    r = (area / IN["forest_regrow_years"]) / cut
    check("Д2", "Изба лесорубов не съедает свой радиус", f"прирост {r:.0%} от годовой вырубки",
          band(r, 0.9, 3.0, 0.6, 5.0),
          "норма: лес в радиусе прирастает не медленнее, чем его рубят двое",
          "woodcutter_radius, forest_regrow_years, tree_hours, daylight")
    # --- логистика ---
    hi = IN["carrier_share"][1]
    hrs = carrier_hours()
    for n in (100, 400):
        for variant, vname in (("V0", "жёсткое чтение"), ("V1", "мягкое чтение")):
            lg = logistics(n, variant=variant, hours=hrs)
            sh, shs = lg["peak"] / lg["adults"], lg["summer"] / lg["adults"]
            check(f"Л{n}-{variant}", f"Носильщиков хватает при {n} жителях, {vname}",
                  f"летом {lg['summer']:.0f} ({shs:.0%} взрослых), в пике {lg['peak']:.0f} ({sh:.0%}), {lg['peak_name']}",
                  OK if sh <= hi else EDGE if sh <= 0.40 else MISS,
                  "норма: в самый тяжёлый период не больше 25 % взрослых; больше 40 % — снабжение не сходится",
                  "food_per_day, firewood_per_day, klin_*, road_mult, mud_road_mult, daylight + base_speed (допущение)")
    lg = logistics(100)
    check("Л-задержка", "Одна доставка по городу в 100 жителей укладывается в 2 игровых часа",
          f"{lg['leg_hours']:.1f} ч на плечо в {lg['d_house']:.0f} клеток",
          OK if lg["leg_hours"] <= IN["delay_target_hours"] else MISS,
          "норма: путь к ноше и с ношей по дороге не дольше 2 часов",
          "road_mult, delay_target_hours + base_speed (допущение)")
    _, barns = barns_needed(100)
    check("Л-амбары", "Амбаров на 100 жителей", f"{barns:.1f}", band(barns, 0.5, 2.5, 0.3, 4.0),
          "норма: годовой хлеб с семенами на 100 жителей влезает в 1–2,5 амбара",
          "barn_capacity, food_per_day, klin_seed")
    # --- демография ---
    ages, median, mean_life = stationary_ages()
    w = ages["young"] + ages["adult"]
    lo, hi2 = IN["target_worker_share"]
    check("Н1", "Доля работников в устоявшемся городе", f"{w:.0%}", band(w, lo, hi2, lo - 0.05, hi2 + 0.05),
          "норма: 50–70 % жителей в возрасте 14–54", "child_until, adult_until, death_*, aging_per_game_year")
    reach = IN["household_max"] > IN["split_when_more_than"]
    check("Н2", "Правило отделения молодой пары достижимо",
          "двор не бывает больше 6: рождение требует места" if not reach else "достижимо",
          OK if reach else MISS,
          "норма: условие отделения может выполниться при действующих правилах рождения и прихода",
          "household_max, split_when_more_than, family_size")
    starters = IN["start_builders"] + IN["start_carriers"]
    check("Н3", "Старт в семь взрослых не проигран с первого тика", "на старте семей нет, порог поражения — три семьи",
          MISS, "норма: условие поражения ложно в первый день партии",
          "start_builders, start_carriers, порог поражения §17")
    check("Н4", "Доля носильщиков на старте в пределах правила",
          f"{IN['start_carriers'] / starters:.0%} против {IN['carrier_share'][0]:.0%}–{IN['carrier_share'][1]:.0%}",
          MISS, "норма: стартовый состав не нарушает правило доли носильщиков, либо правило включается позже",
          "start_carriers, carrier_share")
    # --- болезни ---
    _, rate, sick, health, _ = disease_state("high", "high", "high", 85, 75)
    check("Б1", "Болезни заметны в сытом городе", f"больных {sick:.1%}, {rate * 400 * DAYS_PER_YEAR:.0f} случаев в год на 400 жителей",
          band(sick, 0.01, 0.05, 0.005, 0.10),
          "норма: в сытом городе болеют 1–5 % жителей; меньше 0,5 % — системы не видно",
          "sick_*, recover_* + disease_days (допущение)")
    check("Б2", "Среднее здоровье сытого тёплого города", f"{health:.0f}",
          OK if health >= IN["target_health"] else MISS, "норма: не ниже 80", "health_*, death_*")
    min_h = 100.0 - IN["health_sick"][1]
    check("Б3", "Больной доходит до лечца (порог «здоровье меньше 30»)",
          f"самая тяжёлая болезнь опускает цель здоровья до {min_h:.0f}",
          OK if min_h < IN["heal_threshold"] else MISS,
          "норма: от одной болезни здоровье падает ниже порога лечения; иначе лечец стоит без дела",
          "health_sick, heal_threshold")
    # --- деньги ---
    tax30 = 30 * tax_per_day(70) * DAYS_PER_YEAR
    r = IN["loan_long"]["max"] / (tax30 / 4)
    check("К1", "Купа соразмерна городу в 30 дворов", f"предел купы = {r:.1f} сезонной подати",
          band(r, 1.0, 4.0, 0.5, 8.0), "норма: предел купы — от одной до четырёх сезонных податей города",
          "loan_long.max, tax_at_50")
    for n in (100, 400):
        days = IN["prince_grain"] / (n * food_per_resident())
        check(f"К2-{n}", f"Выручка князя зерном спасает город в {n} жителей", f"{days:.1f} суток еды",
              band(days, 3, 15, 1.5, 30), "норма: помощь — от 3 до 15 суток еды города",
              "prince_grain, food_per_day")
    days = IN["lots_per_good"] * ASSUME["lot_measures"] / (100 * food_per_resident())
    check("К3", "Купить хлеб у гостей — действенный рычаг (100 жителей)", f"{days:.2f} суток еды за визит",
          band(days, 1.0, 10, 0.5, 20), "норма: за визит можно купить хлеба не меньше чем на сутки",
          "lots_per_good, food_per_day + lot_measures (допущение)")
    _, f = visit_revenue(1.0)
    check("К4", "Нижний предел цены при насыщении достижим", f"после 10 лотов цена {f[-1]:.0%} от базовой",
          OK if f[-1] <= IN["saturation_floor"] + 1e-9 else EDGE,
          "норма: предел «не ниже половины» достигается в пределах разрешённых лотов; иначе правило лишнее",
          "saturation_step, saturation_floor, lots_per_good")
    pr = reseller_profit(IN["bad_year_grain_price"][1], IN["buy_markup_trust"])
    check("К5", "Перекупщик в минусе и между годами (купил в обычный год, продал в недород)",
          f"{pr:+.0%} базовой цены на лот", OK if pr <= 0 else MISS,
          "норма: при самой высокой цене недорода и лучшем доверии перепродажа убыточна",
          "bad_year_grain_price, buy_markup_trust, saturation_step, lots_per_good")
    lc, sc = loan_cost("long", 8), loan_cost("short", 8)
    check("К6", "Короткая купа не дешевле долгой на долгом сроке", f"за 8 сезонов: долгая {lc:.0%}, короткая {sc:.0%}",
          OK if sc >= lc else MISS, "норма: на любом сроке дольше двух сезонов долгая купа не дороже короткой",
          "loan_long, loan_short")
    # --- погода ---
    bad_every, fail_every, _ = weather_markov(100000)
    lo, hi3 = IN["target_bad_year_every"]
    check("В1", "Плохой год раз в 4–6 лет", f"раз в {bad_every:.1f} года", band(bad_every, lo, hi3, lo - 1, hi3 + 1),
          "норма: по ориентиру плана", "weather, no_two_bad_in_row")
    lo, hi3 = IN["target_failure_every"]
    check("В2", "Сильный неурожай раз в 10–15 лет", f"раз в {fail_every:.0f} лет",
          band(fail_every, lo, hi3, lo - 2, hi3 + 3), "норма: по ориентиру плана", "weather.failure, no_two_bad_in_row")
    cyc = grain_cycle(2.0)
    lo, hi3 = IN["target_spring_stock_left"]
    check("В3", "К весне остаётся 10–30 % запаса (город на одном зерне, урожай в конце лета)",
          f"к началу весны {cyc['share_spring_start']:.0%}, к концу {cyc['share_spring_end']:.0%}",
          band(cyc["share_spring_start"], lo, hi3, lo, hi3 + 0.1),
          "норма: расчётная доля совпадает с ориентиром; иначе ориентир описывает другой календарь урожая",
          "days_per_season, target_spring_stock_left")
    return CHECKS


# =====================================================================
# 4. ОТЧЁТ
# =====================================================================

def table(headers, rows, title=None):
    rows = [[str(c) for c in r] for r in rows]
    widths = [max(len(str(h)), *(len(r[i]) for r in rows)) if rows else len(str(h))
              for i, h in enumerate(headers)]
    if title:
        print("\n" + title)
    print(" | ".join(str(h).ljust(w) for h, w in zip(headers, widths)))
    print("-+-".join("-" * w for w in widths))
    for r in rows:
        print(" | ".join(c.ljust(w) for c, w in zip(r, widths)))


def head(text):
    print("\n" + "=" * 100 + "\n" + text + "\n" + "=" * 100)


def report_days():
    head("1. СУТКИ ЖИТЕЛЯ ПО СЕЗОНАМ И РОЛЯМ (полный паёк, хлеб; еда 2×0,5 ч, дорога 1 ч в сутки)")
    rows = []
    for role, name in (("heavy", "тяжёлая"), ("normal", "обычная"), ("light", "лёгкая")):
        for s in IN["season_order"]:
            d = simulate_days(s, role)[0][-1]
            rows.append([name, RU[s], f"{d['awake']:.0f}", f"{d['work']:.1f}", f"{d['eff']:.1f}",
                         f"{d['rest']:.1f}", f"{d['pre_dinner']:.0f}", f"{d['sat_mean']:.0f}",
                         f"{d['waste']:.0f}", f"{d['fat_bed']:.0f}", f"{d['fat_wake']:.0f}", f"{d['over80']:.1f}"])
    table(["работа", "сезон", "не спит, ч", "работает, ч", "с учётом скорости", "отдых >85, ч",
           "сытость перед ужином", "средняя за сутки", "еды в потолок", "усталость к ночи", "к утру",
           "часов >80"], rows)
    rows = []
    for role, name in (("heavy", "тяжёлая"), ("normal", "обычная"), ("light", "лёгкая")):
        w, e, per = year_fund(role)
        rows.append([name, f"{w:.0f}", f"{e:.0f}"] + [f"{per[s]['work']:.1f}" for s in IN["season_order"]])
    table(["работа", "часов в год", "с учётом скорости", "весна ч/сут", "лето", "осень", "зима"], rows,
          "Годовой фонд рабочих часов (год = 20 суток, 245 часов бодрствования)")
    rows = []
    for c in (0.0, 1.0, 2.0, 3.0):
        w, _, per = year_fund("heavy", commute_h=c)
        rows.append([f"{c:.0f}", f"{w:.0f}", f"{per['summer']['work']:.1f}", f"{per['winter']['work']:.1f}",
                     f"{per['winter']['work'] / per['summer']['work']:.0%}"])
    table(["дорога, ч в сутки", "часов в год", "лето ч/сут", "зима ч/сут", "зима к лету"], rows,
          "Чувствительность: дорога дом—работа (тяжёлая работа)")
    rows = []
    for s in IN["season_order"]:
        rows.append([RU[s]] + [f"{daily_drain(s, r):.0f}" for r in ("normal", "heavy")]
                    + [f"{IN['meal_gain'] * 2 * k:.0f}" for k in (1.0, 0.7, 0.8, 0.5)])
    table(["сезон", "убыль в сутки, обычная", "тяжёлая", "приход: хлеб, полный паёк", "хлеб, урезанный",
           "рыба", "репа"], rows, "Сытость: убыль и приход за сутки (если приём — 0,3 меры любой еды)")


def report_hunger():
    head("2. ГОЛОД ПО ШАГАМ (еды нет с часа 0, сразу после ужина при сытости 100; весна, тепло)")
    best = IN["cont_bath"] + IN["cont_church"] + IN["cont_spacious"] + IN["cont_elder_home"]
    cases = [
        ("взрослый, двор без поправок", dict()),
        ("взрослый, баня и храм рядом", dict(cont_mods=IN["cont_bath"] + IN["cont_church"])),
        ("взрослый, баня, храм, простор, старик в доме", dict(cont_mods=best)),
        ("взрослый, урезанный паёк включён", dict(cont_mods=IN["cont_short_ration"])),
        ("взрослый, город в 60 дворов", dict(cont_mods=-10.0)),
        ("взрослый, зима без дров", dict(cold=True, season="winter")),
        ("старик 55–64, урезанный паёк", dict(age_pen=IN["health_old"], cont_mods=IN["cont_short_ration"])),
        ("старик 55–64, баня и храм", dict(age_pen=IN["health_old"], cont_mods=IN["cont_bath"] + IN["cont_church"])),
        ("старик 65+, баня и храм", dict(age_pen=IN["health_old65"], cont_mods=IN["cont_bath"] + IN["cont_church"])),
        ("взрослый болен (−30), баня и храм", dict(sick=30.0, cont_mods=IN["cont_bath"] + IN["cont_church"])),
        ("взрослый болен (−60), баня и храм", dict(sick=60.0, cont_mods=IN["cont_bath"] + IN["cont_church"])),
    ]
    rows = []
    for name, kw in cases:
        kw = dict(kw)
        season = kw.pop("season", "spring")
        ev, _ = hunger_run(season, **kw)

        def g(key):
            return f"{ev[key]:.1f}" if key in ev else "нет"
        rows.append([name, g("sat<20"), g("цель-20"), g("цель-50"), g("цель-90"),
                     f"{ev['цель_довольства']:.0f}", g("довольство<25"), g("уход"), g("смерть"),
                     f"{ev['здоровье_конец']:.0f}"])
    table(["случай", "сытость <20", "цель здоровья −20", "−50", "−90", "цель довольства",
           "довольство <25", "уход семьи", "смерть", "здоровье через 14 сут."], rows, "Время в сутках от последней еды")
    _, daily = hunger_run("spring", cont_mods=IN["cont_bath"] + IN["cont_church"])
    table(["сутки", "сытость", "здоровье", "довольство", "скорость работы"],
          [[d["day"], f"{d['sat']:.0f}", f"{d['health']:.0f}", f"{d['cont']:.0f}", f"{d['speed']:.0%}"]
           for d in daily[:10]], "Взрослый, баня и храм рядом: по суткам (скорость = сытость × здоровье × довольство)")
    rows = []
    bonuses = [("без поправок", 0.0), ("+ простор", 5.0), ("+ баня", 5.0), ("+ храм", 8.0),
               ("+ старик в доме", 5.0)]
    acc = 0.0
    for name, v in bonuses:
        acc += v
        rows.append([name, f"{content_target_hungry(acc):.0f}",
                     "уйдёт" if content_target_hungry(acc) < IN["leave_content_below"] else "не уйдёт"])
    for name, v in (("урезанный паёк", -10.0), ("30 дворов", -5.0), ("60 дворов", -10.0),
                    ("100 дворов", -15.0), ("тесно", -10.0), ("зима без дров", -15.0), ("после набега", -20.0)):
        t = content_target_hungry(v)
        rows.append([f"без бонусов, {name}", f"{t:.0f}", "уйдёт" if t < IN["leave_content_below"] else "не уйдёт"])
        t = content_target_hungry(v + IN["cont_bath"] + IN["cont_church"])
        rows.append([f"баня и храм, {name}", f"{t:.0f}", "уйдёт" if t < IN["leave_content_below"] else "не уйдёт"])
    table(["голодный двор", "цель довольства", "порог 25"], rows, "Цель довольства голодного двора = 50 − 20 + поправки")

    rows = []
    for role, rname in (("heavy", "тяжёлая"), ("normal", "обычная")):
        for label, k in (("урезанный паёк, хлеб", 0.7), ("рыба", 0.8), ("репа", 0.5), ("ягоды и грибы", 0.3)):
            for s in IN["season_order"]:
                days, _ = simulate_days(s, role, days=40, intake=k)
                low30 = next((i + 1 for i, d in enumerate(days) if d["sat_mean"] < 30), None)
                low20 = next((i + 1 for i, d in enumerate(days) if d["sat_min"] < 20), None)
                rows.append([rname, label, RU[s], f"{IN['meal_gain'] * 2 * k:.0f}",
                             f"{daily_drain(s, role):.0f}", low20 or "нет", low30 or "нет",
                             f"{days[-1]['sat_mean']:.0f}"])
    table(["работа", "еда", "сезон", "приход в сутки", "убыль (предел)", "сытость <20, сутки",
           "средняя <30, сутки", "средняя на 40-е сутки"], rows,
          "Неполная сытность: когда начинается голод, если сезон длится без конца (два приёма в сутки, без добавки)")
    rows = []
    for s in IN["season_order"]:
        d = simulate_days(s, "heavy", days=20, intake=0.5, extra_meal=True)[0][-1]
        rows.append([RU[s], d["meals"], f"{d['meals'] * 0.3:.1f}", f"{d['sat_mean']:.0f}", f"{d['work']:.1f}"])
    table(["сезон", "приёмов в сутки", "мер репы в сутки", "средняя сытость", "работает, ч"], rows,
          "Репа с добавкой по правилу «сытость ниже 25 — идёт есть» (тяжёлая работа)")


def report_food():
    head("3. ЕДА НА ГОРОД")
    eat = food_per_resident()
    exp = weather_expectation()
    print(f"Средний едок: {eat:.3f} меры в сутки, {eat * DAYS_PER_YEAR:.1f} меры в год "
          f"(состав: дети {ASSUME['age_mix']['child']:.0%}, взрослые {ASSUME['age_mix']['adult']:.0%}, "
          f"старики {ASSUME['age_mix']['elder']:.0%}). Матожидание множителя погоды: {exp:.4f}.")
    rows = []
    for fert in (0.8, 1.0, 1.2):
        rows.append([fert] + [f"{klin_net(fert, IN['weather'][k][1]):+.1f}" for k in IN["weather"]]
                    + [f"{klin_net(fert, exp):.1f}"])
    table(["плодородие", "урожайный", "обычный", "недород", "неурожай", "в среднем"], rows,
          "Чистый хлеб с клина после семян, мер (урожай 30 × плодородие × погода − 10 семян)")
    cap = gumno_capacity()
    _, _, per = year_fund("heavy")
    rows = []
    for n in (7, 30, 100, 200, 400):
        for fert in (1.0, 0.8):
            e = IN["food_per_day"]["adult"] if n <= 7 else eat
            kl = klins_needed(n, fert, eat=e)
            cells = kl * IN["klin_cells"]
            sow_h = kl * (IN["klin_hours"]["plow"] + IN["klin_hours"]["sow"])
            farmers_sow = sow_h / (per["spring"]["work"] * ASSUME["sow_window_days"])
            farmers_har = kl * IN["klin_hours"]["harvest"] / (per["summer"]["work"] * ASSUME["harvest_window_days"])
            gross = kl * IN["klin_yield"] * fert * exp
            rows.append([n, fert, f"{n * e * DAYS_PER_YEAR:.0f}", f"{kl:.0f}", f"{cells:.0f}",
                         " / ".join(f"{cells / s ** 2:.0%}" for s in IN["map_sizes"]),
                         f"{farmers_sow:.1f}", f"{farmers_har:.1f}", f"{kl / cap:.1f}", f"{gross:.0f}"])
    table(["жителей", "плодородие", "мер в год", "клиньев", "клеток пашни", "доля карты 64 / 96 / 128",
           "пахарей на сев (3 дня)", "на жатву (3 дня)", "гумен по радиусу", "ходок со снопами"], rows,
          f"Поле под город на одном зерне (в радиус гумна входит {cap} клиньев)")
    fair = IN["fair_arable"] / IN["klin_cells"]
    for fert in (0.8, 1.0):
        net = fair * klin_net(fert, exp)
        print(f"«Честность карты»: {IN['fair_arable']} клеток = {fair:.1f} клина; при плодородии {fert} "
              f"это {net:.0f} мер в год = {net / (eat * DAYS_PER_YEAR):.0f} жителей.")
    rows = []
    for share in (0.20, 0.30, 0.40):
        for fert in (1.0, 0.8):
            rows.append([f"{share:.0%}", fert] + [
                f"{s * s * share / IN['klin_cells'] * klin_net(fert, exp) / (eat * DAYS_PER_YEAR):.0f}"
                for s in IN["map_sizes"]])
    table(["пашни на карте", "плодородие", "карта 64", "карта 96", "карта 128"], rows,
          "Сколько жителей кормит карта на одном зерне")
    bad_every, fail_every, bad_share = weather_markov()
    print(f"\nПогода года с правилом «двух плохих подряд не бывает»: плохой год раз в {bad_every:.1f} года "
          f"({bad_share:.1%} лет), неурожай раз в {fail_every:.0f} лет.")
    need = klin_net(1.0, 1.0)
    rows = []
    for kname, label in (("poor", "недород"), ("failure", "неурожай")):
        net = klin_net(1.0, IN["weather"][kname][1])
        short = 1.0 - net / need
        rows.append([label, f"{net:.1f}", f"−{short:.0%}", f"{short * DAYS_PER_YEAR:.0f}"])
    table(["год", "чистый хлеб с клина", "к обычному году", "не хватает суток еды"], rows,
          "Плохой год для города, у которого поле ровно под обычный год (плодородие 1,0)")
    rows = []
    for carry in (0, 2, 5):
        c = grain_cycle(carry)
        rows.append([carry, c["after_harvest"], c["first_snow"], c["spring_start"], c["spring_end"],
                     f"{c['share_spring_start']:.0%}", f"{c['share_spring_end']:.0%}"])
    table(["остаток перед жатвой, сут.", "после жатвы", "к первому снегу", "к началу весны", "к концу весны",
           "к началу весны от снега", "к концу весны от снега"], rows,
          "Запас города на одном зерне, в сутках еды (урожай один, в конце лета)")
    rows = []
    for n in (30, 100, 200, 400):
        peak, barns = barns_needed(n)
        rows.append([n, f"{peak:.0f}", f"{barns:.1f}"])
    table(["жителей", "хлеб и семена после жатвы, мер", "амбаров по 500 нош"], rows, "Сколько нужно амбаров")


def report_wood():
    head("4. ДРОВА И ЛЕС")
    heavy_work, _, per = year_fund("heavy")
    per_house = firewood_household_year(True)
    print(f"Двор в год: {firewood_household_year(False):.0f} возов и ещё {IN['home_bread_firewood'] * DAYS_PER_YEAR:.0f} "
          f"на домашний хлеб = {per_house:.0f} возов = {per_house / IN['tree_firewood']:.1f} дерева.")
    tw = trees_per_worker_year(heavy_work)
    print(f"Лесоруб: {heavy_work:.0f} ч в год = {tw:.0f} деревьев = {tw * IN['tree_firewood']:.0f} возов "
          f"или {tw * IN['tree_logs']:.0f} брёвен. Зимой {per['winter']['work'] / IN['tree_hours']:.1f} дерева в сутки, "
          f"летом {per['summer']['work'] / IN['tree_hours']:.1f}.")
    rows = []
    for houses in (2, 10, 25, 50, 100):
        year = houses * per_house
        trees = year / IN["tree_firewood"]
        winter_day = houses * (IN["firewood_per_day"]["winter"] + IN["home_bread_firewood"])
        jit = winter_day / IN["tree_firewood"] / (per["winter"]["work"] / IN["tree_hours"])
        steady = trees / tw
        stock = max(0.0, winter_day * 5 - steady * per["winter"]["work"] / IN["tree_hours"] * 5 * IN["tree_firewood"])
        rows.append([houses, f"{year:.0f}", f"{trees:.0f}", f"{steady:.1f}", f"{winter_day:.0f}", f"{jit:.1f}",
                     f"{stock:.0f}", f"{trees * IN['forest_regrow_years']:.0f}"])
    table(["дворов", "возов в год", "деревьев в год", "лесорубов круглый год", "возов в зимние сутки",
           "лесорубов, если рубить только зимой", "запасти до зимы, возов", "деревьев в обороте (2 года)"], rows)
    sustain = IN["fair_trees"] / IN["forest_regrow_years"]
    print(f"\n«Честность карты»: {IN['fair_trees']} деревьев при обороте в 2 года дают {sustain:.0f} деревьев в год "
          f"= {sustain * IN['tree_firewood']:.0f} возов = дрова для {sustain * IN['tree_firewood'] / per_house:.0f} дворов, "
          f"если на стройку не брать ничего.")
    area = math.pi * IN["woodcutter_radius"] ** 2
    print(f"Радиус лесорубов {IN['woodcutter_radius']} клеток = {area:.0f} клеток; при дереве на клетку прирост "
          f"{area / IN['forest_regrow_years']:.0f} в год против {2 * tw:.0f} у двух лесорубов.")
    sets = {
        "первое необходимое (лесорубы, плотники, гумно, 2 двора)": dict(woodcutters=1, carpenters=1, gumno=1, house=2),
        "то же и амбар": dict(woodcutters=1, carpenters=1, gumno=1, house=2, barn=1),
        "10 дворов и службы": dict(house=10, barn=1, woodcutters=1, carpenters=1, gumno=1, fishers=1),
        "100 дворов и службы": dict(house=100, barn=13, woodcutters=3, carpenters=1, gumno=10, fishers=2,
                                    hunters=2, healer=1, bath=4, church=2, cathedral=1),
    }
    rows = []
    for name, counts in sets.items():
        logs, planks, total, trees = building_wood(counts)
        rows.append([name, f"{logs:.0f}", f"{planks:.0f}", f"{total:.0f}", f"{trees:.0f}"])
    table(["набор", "брёвен", "тёса", "всего в брёвнах", "деревьев"], rows, "Дерево на стройку")
    plank_year = year_fund("normal")[0] / IN["log_to_planks_hours"] * IN["log_to_planks"]
    print(f"Плотник: {plank_year:.0f} тёса в год; двор плотников (двое) — {2 * plank_year:.0f}. "
          f"Весь город в 100 дворов просит около 300 тёса за всю партию.")


def report_logistics():
    head("5. ЛОГИСТИКА")
    rows = []
    for b in ASSUME["base_speed_options"]:
        rows.append([f"{b:.0f}", f"{b * 0.3:.1f}", f"{b * IN['road_mult'] * 0.3:.1f}",
                     f"{b * IN['road_mult'] * 0.3 * 3:.1f}", f"{b * IN['road_mult']:.0f}",
                     f"{b * ASSUME['snow_on_road']:.0f}", f"{b * IN['mud_road_mult']:.0f}",
                     f"{IN['delay_target_hours'] * b * IN['road_mult'] / ((1 + ASSUME['empty_leg_share']) * ASSUME['road_detour']):.0f}"])
    table(["клеток в игровой час", "по полю, м/с на ×1", "по дороге, м/с на ×1", "по дороге на ×3",
           "клеток в час по дороге", "зимой", "в распутицу", "плечо за 2 часа, клеток"], rows,
          "Базовая скорость ходьбы (в документах её нет): как это выглядит и что успевает")
    hrs = carrier_hours()
    print("\nРабочий день носильщика (тяжёлая работа, еда 1 ч): "
          + ", ".join(f"{RU[s]} {hrs[s]:.1f} ч" for s in IN["season_order"]) + ".")
    sizes = (7, 30, 100, 200, 400)
    for variant in ("V0", "V1", "V2", "V3"):
        rows = []
        for n in sizes:
            lg = logistics(n, variant=variant, hours=hrs)
            p = lg["periods"]
            ad = lg["adults"]
            rows.append([n, f"{ad:.0f}", f"{lg['d_house']:.0f}", f"{p['лето'][1]:.0f}", f"{p['зима'][1]:.0f}",
                         f"{lg['summer']:.1f} ({lg['summer'] / ad:.0%})", f"{lg['mud']:.1f} ({lg['mud'] / ad:.0%})",
                         f"{lg['winter']:.1f} ({lg['winter'] / ad:.0%})",
                         f"{lg['peak']:.1f} ({lg['peak'] / ad:.0%})", lg["peak_name"]])
        table(["жителей", "взрослых", "плечо, клеток", "нош в сутки летом", "зимой", "носильщиков летом",
               "в распутицу", "зимой", "в пике", "когда пик"], rows,
              f"{variant} — {LOGISTIC_VARIANTS[variant]} (скорость {ASSUME['base_speed']:.0f} клеток в час)")
    rows = []
    for n in sizes:
        r = [n, f"{adults_of(n):.0f}"]
        for variant in ("V1", "V2"):
            sm, lg = logistics_smoothed(n, variant=variant, hours=hrs)
            ad = lg["adults"]
            r += [f"{lg['summer']:.1f} ({lg['summer'] / ad:.0%})", f"{lg['winter']:.1f} ({lg['winter'] / ad:.0%})",
                  f"{sm:.1f} ({sm / ad:.0%})"]
        rows.append(r)
    table(["жителей", "взрослых", "V1 летом", "V1 зимой", "V1, если запас двора на сезон", "V2 летом", "V2 зимой",
           "V2, если запас двора на сезон"], rows,
          "Что даёт большая кладовая: доставку можно перенести с зимы и распутицы на лето")
    lg = logistics(100, variant="V1", hours=hrs)
    print("\nОдин носильщик в городе на 100 жителей делает плеч в сутки: "
          + ", ".join(f"{k} {v:.1f}" for k, v in lg["legs_per_carrier"].items())
          + f"; одно плечо летом — {lg['leg_hours']:.1f} ч.")
    rows = []
    for variant in ("V0", "V1", "V2", "V3"):
        for period in ("лето", "зима", "весна, распутица", "осень"):
            rows.append([variant, period] + [str(logistics_limit(variant, period, sh) or "не доходит")
                                             for sh in (0.25, 0.40, 0.60)])
    table(["чтение", "период", "больше 25 % взрослых с", "больше 40 % с", "больше 60 % с"], rows,
          "С какого числа жителей носильщиков нужно больше доли взрослых")
    rows = []
    for b in ASSUME["base_speed_options"]:
        r = [f"{b:.0f}"]
        for n in (100, 400):
            for variant in ("V0", "V1"):
                lg = logistics(n, base=b, variant=variant, hours=hrs)
                ad = lg["adults"]
                r.append(f"{lg['summer']:.0f} ({lg['summer'] / ad:.0%})")
                r.append(f"{lg['winter']:.0f} ({lg['winter'] / ad:.0%})")
                r.append(f"{lg['peak']:.0f} ({lg['peak'] / ad:.0%})")
        r.append(f"{logistics(100, base=b, hours=hrs)['leg_hours']:.1f}")
        rows.append(r)
    table(["скорость", "100 жит. V0 лето", "зима", "пик", "100 жит. V1 лето", "зима", "пик",
           "400 жит. V0 лето", "зима", "пик", "400 жит. V1 лето", "зима", "пик", "часов на плечо, 100 жит."],
          rows, "Чувствительность к базовой скорости: носильщиков нужно (доля взрослых)")
    for variant in ("V0", "V1"):
        lg = logistics(100, variant=variant, hours=hrs)
        rows = [[name, f"{v[1]:.0f}", f"{v[0]:.1f}", f"{v[0] / lg['adults']:.0%}"]
                for name, v in lg["periods"].items()]
        table(["период", "нош в сутки", "носильщиков нужно", "доля взрослых"], rows,
              f"100 жителей, {variant}: по периодам года")
    eat = food_per_resident()
    houses = 100 / ASSUME["household_size"]
    fw_year = houses * firewood_household_year()
    print(f"\nПоток на жителя: еда {eat:.2f} ноши в сутки, дрова от "
          f"{(IN['firewood_per_day']['summer'] + IN['home_bread_firewood']) / ASSUME['household_size']:.2f} летом до "
          f"{(IN['firewood_per_day']['winter'] + IN['home_bread_firewood']) / ASSUME['household_size']:.2f} зимой; "
          f"в год {eat * DAYS_PER_YEAR + fw_year / 100:.1f} ноши на жителя только до двора.")


def report_demography(runs):
    head("6. ДЕМОГРАФИЯ")
    ages, median, mean_life = stationary_ages()
    year_h = DAYS_PER_YEAR * IN["real_minutes_per_day"] / 60.0
    print(f"Смерть от старости: медиана {median:.1f} года жизни, средняя {mean_life:.1f}; "
          f"это {median / IN['aging_per_game_year']:.1f} игровых лет = "
          f"{median / IN['aging_per_game_year'] * year_h:.1f} ч игры на ×1.")
    print("Устоявшийся состав (ровные рождения): "
          + ", ".join(f"{k} {v:.0%}" for k, v in (("дети до 7", ages["child_small"]), ("дети 7–13", ages["child_help"]),
                                                   ("молодые 14–35", ages["young"]), ("взрослые 36–54", ages["adult"]),
                                                   ("старики 55–64", ages["elder"]), ("старики 65+", ages["elder65"]))))
    scen = [
        ("A, семья раз в 3 дня", dict(variant="A", imm_interval=3.0), 18),
        ("B, семья раз в 3 дня", dict(variant="B", imm_interval=3.0), 18),
        ("A, семья раз в 2 дня", dict(variant="A", imm_interval=2.0), 12),
        ("A, семья раз в 4 дня", dict(variant="A", imm_interval=4.0), 22),
    ]
    results = {}
    for name, kw, years in scen:
        st, mk = demo_batch(runs, years, **kw)
        results[name] = (st, mk)
        rows = []
        for y in (1, 2, 3, 5, 8, 10, 12, 15, 18, 22):
            if y > years:
                continue
            pops = [s[y - 1]["pop"] for s in st]
            hs = [s[y - 1]["houses"] for s in st]

            def mean(key):
                return sum(s[y - 1][key] for s in st) / len(st)
            rows.append([y, f"{y * year_h:.1f}", f"{pct(hs, 0.5):.0f}", f"{pct(pops, 0.5):.0f}",
                         f"{pct(pops, 0.05):.0f}–{pct(pops, 0.95):.0f}", f"{mean('size'):.1f}",
                         f"{mean('small') + mean('helpers'):.0%}", f"{mean('workers'):.0%}", f"{mean('elders'):.0%}",
                         f"{mean('effort'):.0%}", f"{mean('births'):.0f}", f"{mean('deaths'):.0f}",
                         f"{mean('arrived'):.0f}"])
        table(["год", "ч игры на ×1", "дворов", "жителей", "5–95 %", "человек во дворе", "дети", "14–54",
               "старики", "труд в долях взрослого", "рождений в год", "смертей", "семей пришло"], rows,
              f"Рост от семи взрослых: {name} (дворы есть всегда, город сыт)")
        rows = []
        for mark in (10, 30, 100):
            vals = [m[mark] for m in mk if mark in m]
            if vals:
                rows.append([mark, f"{pct(vals, 0.5):.1f}", f"{pct(vals, 0.5) * year_h:.1f}",
                             f"{pct(vals, 0.5) * year_h / 3:.1f}", f"{len(vals) / len(mk):.0%}"])
        table(["дворов", "игровых лет", "ч игры на ×1", "ч на ×3", "прогонов дошло"], rows, "Когда город достигает")
    for name, kw in (("A — буквально по документу", dict(variant="A")),
                     ("B — пары и отделение, дворы есть", dict(variant="B")),
                     ("B — пары, но новых дворов нет", dict(variant="B", houses_cap_at_stop=True))):
        st, _ = demo_batch(max(20, runs // 2), 40, imm_interval=3.0, imm_stop_year=5, **kw)
        rows = []
        for y in (5, 8, 10, 12, 15, 20, 25, 30, 35, 40):
            pops = [s[y - 1]["pop"] for s in st]

            def mean(key):
                return sum(s[y - 1][key] for s in st) / len(st)
            rows.append([y, f"{pct(pops, 0.5):.0f}", f"{mean('houses'):.0f}", f"{mean('size'):.1f}",
                         f"{mean('small') + mean('helpers'):.0%}", f"{mean('workers'):.0%}", f"{mean('elders'):.0%}",
                         f"{mean('births'):.1f}", f"{mean('deaths'):.1f}"])
        table(["год", "жителей", "дворов", "человек во дворе", "дети", "14–54", "старики", "рождений в год",
               "смертей в год"], rows, f"Закрытый город: семьи приходят 5 лет, потом никого. {name}")
    return results


def report_disease():
    head("7. БОЛЕЗНИ")
    print(f"Средний множитель сезона за год: {season_sick_mult():.3f}. Длительность болезни в документах не задана; "
          f"принято {ASSUME['disease_days']:.0f} суток, делённых на множитель выздоровления.")
    for name, args in (("сытый довольный город (сытость 85, довольство 75)", ("high", "high", "high", 85, 75)),
                       ("сытый, довольство среднее (50)", ("high", "mid", "high", 85, 50)),
                       ("голодный недовольный (сытость 10, довольство 25, здоровье ниже 50)",
                        ("low", "low", "low", 10, 25))):
        rows_, rate, sick, health, loss = disease_state(*args)
        rows = [[n, f"{share:.0%}", f"{r:.2%}", f"{r * DAYS_PER_YEAR:.2f}", f"{d:.1f}", f"{s:.1%}", f"{h:.0f}"]
                for n, share, r, d, s, h in rows_]
        table(["возраст", "доля жителей", "шанс в сутки", "болезней в год на человека", "болеет суток",
               "доля больных", "здоровье больного"], rows, name)
        tail = "" if args[0] == "low" else f" среднее здоровье {health:.0f};"
        print(f"  Итог: {rate:.2%} в сутки, на 400 жителей {rate * 400:.1f} случая в сутки и "
              f"{rate * 400 * DAYS_PER_YEAR:.0f} в год; больных {sick:.1%} ({sick * 400:.0f} человек);"
              f"{tail} потеря труда {loss:.1%}.")
    print(f"\nПорог лечения — здоровье ниже {IN['heal_threshold']:.0f}. Одна болезнь опускает цель до "
          f"{100 - IN['health_sick'][1]:.0f}…{100 - IN['health_sick'][0]:.0f}; у старика 65+ до "
          f"{100 - IN['health_old65'] - IN['health_sick'][1]:.0f}…{100 - IN['health_old65'] - IN['health_sick'][0]:.0f}.")


def report_money():
    head("8. ДЕНЬГИ")
    rows = []
    for houses in (2, 10, 30, 100):
        for c in (60, 75, 90):
            day = houses * tax_per_day(c)
            rows.append([houses, c, f"{day:.0f}", f"{day * DAYS_PER_YEAR:.0f}",
                         f"{IN['cathedral_money'] / max(day, 1e-9) / DAYS_PER_YEAR:.1f}",
                         f"{IN['loan_long']['max'] / max(day * 5, 1e-9):.1f}"])
    table(["дворов", "довольство", "подать в сутки", "в год", "собор (500 кун), лет подати",
           "купа 300 кун, сезонов подати"], rows, "Подать")
    hp = hour_price_from_firewood()
    w, _, _ = year_fund("heavy")
    print(f"\nЦена часа из «воз дров 5 кун» при выработке лесоруба: {hp:.1f} куны за игровой час; "
          f"год труда = {hp * w:.0f} кун. Тогда корова (40 кун) = {IN['price_cow'] / hp:.1f} ч труда, "
          f"годовая подать двора (довольство 70) = {tax_per_day(70) * DAYS_PER_YEAR:.0f} кун = "
          f"{tax_per_day(70) * DAYS_PER_YEAR / hp:.1f} ч, годовое жалованье десятского = "
          f"{IN['salary_guard'] * DAYS_PER_YEAR:.0f} кун = {IN['salary_guard'] * DAYS_PER_YEAR / hp:.1f} ч.")
    print(f"Один лесоруб за год нарубит дров на {trees_per_worker_year(w) * IN['tree_firewood'] * IN['price_firewood']:.0f} кун "
          f"по базовой цене — как подать {trees_per_worker_year(w) * IN['tree_firewood'] * IN['price_firewood'] / (tax_per_day(70) * DAYS_PER_YEAR):.0f} дворов.")
    guards = ASSUME["guards_per_100"]
    for n in (100, 400):
        pay = guards * n / 100 * IN["salary_guard"] * DAYS_PER_YEAR
        tax = n / ASSUME["household_size"] * tax_per_day(70) * DAYS_PER_YEAR
        print(f"Стража ({guards:.0f} десятских на 100 жителей) при {n} жителях: {pay:.0f} кун в год = {pay / tax:.0%} подати.")
    add, fa = visit_revenue(1.0, mode="additive")
    mul, fm = visit_revenue(1.0, mode="mult")
    vy = [visits_per_year(i) for i in (IN["visit_interval"][1], sum(IN["visit_interval"]) / 2,
                                       IN["visit_interval"][0], IN["visit_interval_best"])]
    print(f"\nНасыщение: 10 лотов одного товара дают {add:.2f} базовой цены (вычитанием) или {mul:.2f} (умножением); "
          f"десятый лот идёт по {fa[-1]:.0%} или {fm[-1]:.0%} — до предела «не ниже половины» не доходит.")
    print("Визитов в год: " + ", ".join(f"{v:.1f}" for v in vy) + " (раз в 5, 4, 3 и 2 суток, без распутицы).")
    rows = []
    for price, name in ((IN["price_firewood"], "дрова, 5 кун"), (7.5, "бревно, 7,5 куны"),
                        (15.0, "товар за 15 кун"), (30.0, "товар за 30 кун")):
        rev = visit_revenue(price)[0] / (1.0 + 0.0)
        rows.append([name, f"{rev:.0f}", f"{rev * vy[1]:.0f}", f"{rev * vy[3]:.0f}"])
    table(["товар и базовая цена", "выручка за визит (10 лотов)", "в год при визите раз в 4 суток",
           "в год при визите раз в 2 суток"], rows, "Потолок выручки по одному товару")
    rows = []
    for n in (30, 100, 200, 400):
        eat = n * food_per_resident()
        rows.append([n, f"{eat:.0f}", f"{IN['prince_grain'] / eat:.1f}",
                     f"{IN['prince_money'] / ASSUME['grain_price'] / eat:.1f}",
                     f"{IN['loan_long']['max'] / ASSUME['grain_price'] / eat:.1f}",
                     f"{IN['loan_long']['max'] / (ASSUME['grain_price'] * 2 * 1.3) / eat:.1f}",
                     f"{IN['lots_per_good'] * ASSUME['lot_measures'] / eat:.2f}"])
    table(["жителей", "едят в сутки, мер", "100 мер князя, суток", "200 кун князя, суток", "купа 300 кун, суток",
           "купа в недород (цена ×2 и наценка), суток", "10 лотов хлеба за визит, суток"], rows,
          f"Рычаги спасения в сутках еды города (хлеб по {ASSUME['grain_price']:.0f} куны за меру, лот — одна мера)")
    rows = []
    for t in (1, 2, 3, 4, 6, 8):
        rows.append([t, f"{loan_cost('long', t):.0%}", f"{loan_cost('short', t):.0%}"])
    table(["срок, сезонов", "долгая купа, переплата", "короткая купа, переплата"], rows, "Цена купы")
    rows = []
    for mult in (1.0, 1.3, 1.5, 2.0):
        rows.append([mult, f"{reseller_profit(mult, IN['buy_markup']):+.0%}",
                     f"{reseller_profit(mult, IN['buy_markup_trust']):+.0%}",
                     f"{mult - 1.0 - IN['buy_markup_trust']:+.0%}"])
    table(["цена при продаже к обычной", "прибыль на лот, наценка 30 %", "наценка 20 %",
           "первый лот, наценка 20 %"], rows, "Перекупщик: купил в обычный год, продал позже (10 лотов за визит)")


def report_raid():
    head("9. НАБЕГ: сила = база × (1 + 0,1 × год) × √(жители / 50) × (запасы / 500)^0,3 × сложность")
    rows = []
    for year, n, stock in ((2, 30, 300), (2, 50, 500), (3, 100, 1500), (5, 100, 1500), (5, 200, 3000),
                           (10, 200, 3000), (10, 400, 6000), (20, 400, 6000), (5, 100, 100), (5, 100, 0)):
        rows.append([year, n, stock, f"{1 + IN['raid_year_coef'] * year:.1f}",
                     f"{math.sqrt(n / IN['raid_pop_ref']):.2f}",
                     f"{(stock / IN['raid_stock_ref']) ** IN['raid_stock_pow']:.2f}",
                     f"{raid_strength(year, n, stock):.2f}"])
    table(["год", "жителей", "запасы", "множитель года", "жителей", "запасов", "сила в долях базы"], rows)


def report_first_year():
    head("10. ПЕРВЫЙ ГОД ОТ СТАРТА В СЕМЬ ВЗРОСЛЫХ")
    starters = IN["start_builders"] + IN["start_carriers"]
    _, _, per = year_fund("heavy")
    rows = []
    for g, name in ((0.0, "никто не приходит"), (2.0, "2 семьи в год"), (3.5, "3–4 семьи в год"),
                    (6.7, "семья раз в 3 дня")):
        for fert in (1.0, 0.8):
            fy = first_year(g, fert)
            two = 2 * per["spring"]["work"] * 4
            rows.append([name, fert, f"{fy['families_by_harvest']:.1f}", f"{fy['before']:.0f}", f"{fy['f1']:.0f}",
                         f"{fy['seed']:.0f}", f"{fy['klins']:.1f}", f"{fy['spring_hours']:.0f}",
                         f"{fy['spring_hours'] / two:.0%}", f"{fy['grain_total']:.0f}",
                         f"{fy['grain_total'] * 1.2:.0f}"])
    table(["темп прихода", "плодородие", "семей к жатве", "еды до жатвы, мер", "еды от жатвы до жатвы",
           "семян на первый сев", "клиньев", "часов на сев", "доля сил двух пахарей за 4 дня",
           "зерна на старте", "с запасом 20 %"], rows,
          f"Сколько зерна дать на старте ({starters} взрослых, без рыбы и дичи; сеем под будущих едоков)")
    sets = [("минимум: лесорубы и плотники", dict(woodcutters=1, carpenters=1)),
            ("и гумно", dict(woodcutters=1, carpenters=1, gumno=1)),
            ("и два двора", dict(woodcutters=1, carpenters=1, gumno=1, house=2)),
            ("и рыбаки с третьим двором", dict(woodcutters=1, carpenters=1, gumno=1, house=3, fishers=1))]
    rows = []
    two_b = 2 * per["spring"]["work"]
    for name, counts in sets:
        logs, planks, total, trees = building_wood(counts)
        loads = logs + planks
        rows.append([name, f"{logs:.0f}", f"{planks:.0f}", f"{loads:.0f}",
                     f"{loads * ASSUME['builder_hours_per_load'] / two_b:.1f}",
                     f"{trees:.0f}", f"{trees * IN['tree_hours'] / two_b:.1f}"])
    table(["что строим в первую весну", "брёвен", "тёса", "нош", "суток двум строителям (1 ч на ношу)",
           "деревьев, если рубить самим", "суток двум лесорубам"], rows, "Дерево и время на первое необходимое")
    jobs = dict(строители=2, лесорубы=2, плотники=2, пахари=2, носильщики=5)
    print(f"\nРабочих мест в первую весну, если всё заполнить: {sum(jobs.values())} "
          f"({', '.join(f'{k} {v}' for k, v in jobs.items())}) при {starters} взрослых.")
    print(f"Еда семерых: {starters * IN['food_per_day']['adult']:.1f} меры в сутки, "
          f"{starters * IN['food_per_day']['adult'] * 10:.0f} мер до первой жатвы (10 суток), "
          f"{starters * IN['food_per_day']['adult'] * DAYS_PER_YEAR:.0f} в год.")


def report_buildings():
    head("11. ВЫРАБОТКА ПОСТРОЕК")
    heavy, _, hp = year_fund("heavy")
    norm, _, np_ = year_fund("normal")
    eat_year = food_per_resident() * DAYS_PER_YEAR
    b = IN["bakery_batch"]
    cap = gumno_capacity()
    rows = [
        ["лесорубы (2, тяжёлая)", f"{2 * hp['summer']['work'] / IN['tree_hours']:.1f} дерева",
         f"{2 * hp['winter']['work'] / IN['tree_hours']:.1f} дерева", f"{2 * heavy / IN['tree_hours']:.0f} деревьев",
         f"{2 * heavy / IN['tree_hours'] * 3:.0f} возов или {2 * heavy / IN['tree_hours'] * 2:.0f} брёвен"],
        ["плотницкий двор (2)", f"{2 * np_['summer']['work'] / 3 * 2:.0f} тёса", f"{2 * np_['winter']['work'] / 3 * 2:.0f} тёса",
         f"{2 * norm / 3 * 2:.0f} тёса", f"съедает {2 * norm / 3:.0f} брёвен"],
        ["гумно (4 пахаря)", "—", "—", f"{cap} клиньев по радиусу",
         f"{cap * klin_net(1.0, weather_expectation()):.0f} мер чистого хлеба = {cap * klin_net(1.0, weather_expectation()) / eat_year:.0f} жителей"],
        ["мукомольня (2)", f"{2 * np_['summer']['work']:.0f} мер", f"{2 * np_['winter']['work']:.0f} мер", f"{2 * norm:.0f} мер",
         f"{2 * norm / eat_year:.0f} жителей"],
        ["хлебня (2), замес на двоих", f"{np_['summer']['work'] / b['hours'] * b['bread']:.0f} мер",
         f"{np_['winter']['work'] / b['hours'] * b['bread']:.0f} мер", f"{norm / b['hours'] * b['bread']:.0f} мер",
         f"{norm / b['hours'] * b['bread'] / eat_year:.0f} жителей, {norm / b['hours'] * b['firewood']:.0f} возов"],
        ["хлебня (2), замес на каждого", f"{2 * np_['summer']['work'] / b['hours'] * b['bread']:.0f} мер",
         f"{2 * np_['winter']['work'] / b['hours'] * b['bread']:.0f} мер", f"{2 * norm / b['hours'] * b['bread']:.0f} мер",
         f"{2 * norm / b['hours'] * b['bread'] / eat_year:.0f} жителей, {2 * norm / b['hours'] * b['firewood']:.0f} возов"],
    ]
    table(["постройка", "в летние сутки", "в зимние сутки", "в год", "что это значит"], rows)
    n = IN["target_population"]
    adults = n * ASSUME["age_mix"]["adult"]
    need = n * eat_year
    houses = n / ASSUME["household_size"]
    home_h = houses * IN["home_bread_hours"] * DAYS_PER_YEAR
    mills = need / (2 * norm)
    bak1 = need / (norm / b["hours"] * b["bread"])
    bak2 = need / (2 * norm / b["hours"] * b["bread"])
    rows = [
        ["двор мелет и печёт сам", f"{home_h:.0f}", f"{home_h / norm:.0f}", f"{home_h / norm / adults:.0%}",
         f"{houses * IN['home_bread_firewood'] * DAYS_PER_YEAR:.0f}", "0"],
        ["мукомольни и хлебни (замес на двоих)", f"{(mills + bak1) * 2 * norm:.0f}", f"{(mills + bak1) * 2:.0f}",
         f"{(mills + bak1) * 2 / adults:.0%}", f"{need / b['bread'] * b['firewood']:.0f}", f"{mills:.0f} и {bak1:.0f}"],
        ["мукомольни и хлебни (замес на каждого)", f"{(mills + bak2) * 2 * norm:.0f}", f"{(mills + bak2) * 2:.0f}",
         f"{(mills + bak2) * 2 / adults:.0%}", f"{need / b['bread'] * b['firewood']:.0f}", f"{mills:.0f} и {bak2:.0f}"],
    ]
    table(["путь хлеба", "человеко-часов в год", "работников", "доля взрослых", "возов дров в год",
           "мукомолен и хлебен"], rows, f"Хлеб на {n} жителей ({need:.0f} мер в год, {adults:.0f} взрослых)")
    kl = klins_needed(n, 1.0)
    farm_h = kl * sum(IN["klin_hours"].values())
    wood_h = houses * firewood_household_year() / IN["tree_firewood"] * IN["tree_hours"]
    rows = [["поле (пахота, сев, жатва, молотьба)", f"{farm_h:.0f}", f"{farm_h / heavy:.0f}", f"{farm_h / heavy / adults:.0%}"],
            ["дрова", f"{wood_h:.0f}", f"{wood_h / heavy:.0f}", f"{wood_h / heavy / adults:.0%}"],
            ["домашний хлеб", f"{home_h:.0f}", f"{home_h / norm:.0f}", f"{home_h / norm / adults:.0%}"]]
    tot = farm_h / heavy + wood_h / heavy + home_h / norm
    rows.append(["итого на хлеб и тепло", "", f"{tot:.0f}", f"{tot / adults:.0%}"])
    table(["дело", "человеко-часов в год", "работников круглый год", "доля взрослых"], rows,
          f"Труд на хлеб и тепло для {n} жителей (без носильщиков)")
    print(f"Один пахарь круглый год ведёт {heavy / sum(IN['klin_hours'].values()):.0f} клиньев и кормит "
          f"{heavy / sum(IN['klin_hours'].values()) * klin_net(1.0, weather_expectation()) / eat_year:.0f} жителей.")


def report_checks():
    head("СВОДКА ПРОВЕРОК (прообраз статического слоя стенда: считается по таблицам, без прогона игры)")
    run_checks()
    rows = [[c["id"], c["verdict"], c["title"], c["value"]] for c in CHECKS]
    table(["№", "вердикт", "что проверяется", "значение"], rows)
    counts = {v: sum(1 for c in CHECKS if c["verdict"] == v) for v in (OK, EDGE, MISS)}
    print(f"\nИтого: {OK} — {counts[OK]}, {EDGE} — {counts[EDGE]}, {MISS} — {counts[MISS]}.")
    print("\nПравила и входы проверок:")
    for c in CHECKS:
        print(f"  {c['id']}: {c['rule']}. Входы: {c['inputs']}.")


def main(argv):
    if "--checks" in argv:
        report_checks()
        return
    runs = 20 if "--quick" in argv else 60
    report_days()
    report_hunger()
    report_food()
    report_wood()
    report_logistics()
    report_demography(runs)
    report_disease()
    report_money()
    report_raid()
    report_first_year()
    report_buildings()
    report_checks()


if __name__ == "__main__":
    main(sys.argv[1:])
