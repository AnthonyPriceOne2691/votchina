"""Свет «Вотчины» для превью Blender — утро, день, вечер, зима (техарт, 29.11.2026).

Одно солнце и небо, как в vgeo.render_png. День — тот свет, при котором сняты все превью крыла
(солнце с юго-запада, 48°): с ним сравнивают всё остальное. Утро и вечер — низкое солнце сбоку,
тёплое; зима — низкое южное солнце, холоднее, небо светлее. Числа потом станут профилями сезонов
в Godot (game/art/look/), там угол солнца по часу ставит код игры, а цвет, сила, небо — отсюда.
Направление — азимут A (0 — север, 90 — восток) и высота e над землёй, в градусах; Blender: x — восток, y — север.

Свет для Godot собирается отсюда же (godot_scene): те же числа, что в превью, — игра выглядит как превью,
которые видел владелец. Запуск из корня проекта:
  blender -b --factory-startup --offline-mode --python-exit-code 1 -P art/blender/vlook.py -- --godot game/art/look
Проверка в Godot: game/godot.sh tool res://art/tools/check_look.gd
"""
import math
import os
import sys

sys.dont_write_bytecode = True       # не писать __pycache__ в art/blender
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

from vgeo import hexs, l2s, lin  # noqa: E402

# sun_col — цвет солнца, линейный (как ld.color в vgeo.render_png); sky — цвет неба, sRGB;
# exposure — поправка выдержки в ступенях, как подстраиваются глаз и камера: без неё на диораме (30.11) середина
# кадра по L* — утро 34, вечер 27, снег зимой 68 при дне 45; с ней утро и вечер читаются, но остаются темнее дня.
# День — опора (0): по нему сверка кадра Godot с Blender. В Godot — tonemap_exposure = 2^exposure.
LOOKS = {
    "morning": dict(title="утро", az=100.0, el=14.0, sun=2.0, sun_col=(1.0, 0.80, 0.62), sky="#B8CCE0", ambient=0.45,
                    exposure=0.45),
    "day": dict(title="день", az=222.0, el=48.1, sun=2.3, sun_col=(1.0, 0.93, 0.82), sky="#BFD3E0", ambient=0.6,
                exposure=0.0),
    "evening": dict(title="вечер", az=262.0, el=10.0, sun=1.8, sun_col=(1.0, 0.66, 0.42), sky="#C9BBB0", ambient=0.42,
                    exposure=0.75),
    "winter": dict(title="зима", az=200.0, el=20.0, sun=2.3, sun_col=(1.0, 0.96, 0.90), sky="#C9D6E2", ambient=0.65,
                   exposure=0.3),
}


def to_sun(az, el):
    a, e = math.radians(az), math.radians(el)
    return Vector((math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e)))


def apply(name):
    """Ставит небо и солнце профиля name; объекты «sun» и мир «w» переиспользуются между кадрами."""
    L = LOOKS[name]
    sc = bpy.context.scene
    w = bpy.data.worlds.get("w") or bpy.data.worlds.new("w")
    try:
        w.use_nodes = True
    except Exception:
        pass
    bg = w.node_tree.nodes["Background"]
    sk = lin(hexs(L["sky"]))
    bg.inputs[0].default_value = (sk[0], sk[1], sk[2], 1.0)
    bg.inputs[1].default_value = L["ambient"]
    sc.world = w
    ob = bpy.data.objects.get("sun")
    if ob is None:
        ld = bpy.data.lights.new("sun", "SUN")
        ob = bpy.data.objects.new("sun", ld)
        sc.collection.objects.link(ob)
    ob.data.energy = L["sun"]
    ob.data.angle = math.radians(4.0)
    ob.data.color = L["sun_col"]
    ob.rotation_euler = to_sun(L["az"], L["el"]).to_track_quat("Z", "Y").to_euler()
    sc.view_settings.exposure = L.get("exposure", 0.0)
    return L


# Профиль Godot -> имя файла в game/art/look/. Клиент ищет res://art/look/summer.tscn; угол солнца по часу
# ставит код игры (SunClock), здесь только цвета и силы.
GODOT_FILES = {"day": "summer.tscn"}


def godot_scene(name):
    """Текст сцены света Godot из профиля name — те же числа, что в превью Blender:
    - солнце: энергия Godot = сила Blender (Вт/м²) ÷ π: Godot умножает энергию света на π, а рассеяние делит на π;
    - цвета — в sRGB: Godot сам переводит цвет света, фона и рассеянного в линейный;
    - мир Blender ровного цвета = фон и рассеянный свет цвета неба с той же силой, блики — от фона;
    - кривая линейная (в Blender — Standard), без свечения и тумана: как в превью.
    Узлы — как ищет клиент: WorldEnvironment (по типу) и DirectionalLight3D «Sun»."""
    L = LOOKS[name]
    sky = "Color(%.4f, %.4f, %.4f, 1)" % hexs(L["sky"])
    sun = "Color(%.4f, %.4f, %.4f, 1)" % tuple(l2s(c) for c in L["sun_col"])
    return "\n".join([
        "[gd_scene load_steps=2 format=3]",
        "",
        "; Свет «Вотчины», профиль «%s». Собран art/blender/vlook.py из чисел превью Blender — руками не править." % L["title"],
        "",
        '[sub_resource type="Environment" id="Environment_%s"]' % name,
        "background_mode = 1",
        "background_color = " + sky,
        "background_energy_multiplier = %.4f" % L["ambient"],
        "ambient_light_source = 2",
        "ambient_light_color = " + sky,
        "ambient_light_energy = %.4f" % L["ambient"],
        "reflected_light_source = 0",
        "tonemap_mode = 0",
        "tonemap_exposure = %.4f" % (2.0 ** L.get("exposure", 0.0)),
        "",
        '[node name="Look_%s" type="Node3D"]' % name,
        "",
        '[node name="Environment" type="WorldEnvironment" parent="."]',
        'environment = SubResource("Environment_%s")' % name,
        "",
        '[node name="Sun" type="DirectionalLight3D" parent="."]',
        "light_color = " + sun,
        "light_energy = %.4f" % (L["sun"] / math.pi),
        "shadow_enabled = true",
        "directional_shadow_blend_splits = true",
        "",
    ])


if __name__ == "__main__":
    import argparse
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--godot", default="game/art/look", help="папка сцен света Godot")
    A = ap.parse_args(argv)
    os.makedirs(A.godot, exist_ok=True)
    for name, fn in GODOT_FILES.items():
        path = os.path.join(A.godot, fn)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(godot_scene(name))
        print("LOOK", name, "->", path)
