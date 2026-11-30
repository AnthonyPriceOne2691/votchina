"""Общее для облика построек (заявка «облик построек и выбор», 30.11.2026): фигурка для масштаба и превью для страницы.

Постройки — кодом, как изба (vgeo: брёвна, доски, затенение, лист фактуры), по три исторических варианта; стройку по
кускам делают только для выбранного. Здесь — то, что одинаково у всех построек:
- figure(): фигурка человека 1,70 м от аниматора (art/anim/out/chr_man.glb, поза «стоит») — рядом для масштаба;
- preview_pair(): два кадра камерой игры (vgeo.game_camera, свет «день» из vlook): с 28 м, как вид «izba» клиента
  (47,6°), и крупно с 14 м (42°, точка взгляда поднята на 2,5 м, как в игре); лёгкие PNG для страницы выбора.
Страница выбора — art/previews/buildings/index.html, данные — buildings.js рядом с ней.
"""
import os

import bpy

import vgeo as g
import vlook

FIGURE_GLB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "anim", "out", "chr_man.glb")
PAGE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "previews", "buildings")
FRAME = (800, 450)                     # кадр страницы: умеренный вес, 16:9 как окно игры


def figure(location=(0.0, 0.0, 0.0), rot_deg=0.0, pose="anm_stand"):
    """Фигурка аниматора, стоит; location — точка между стоп на земле. Возвращает объекты фигурки."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=os.path.abspath(FIGURE_GLB))
    new = [o for o in bpy.data.objects if o not in before]
    for o in new:
        if o.parent is None:
            o.location = location
            o.rotation_mode = "XYZ"
            o.rotation_euler = (0.0, 0.0, __import__("math").radians(rot_deg))
        if o.type == "ARMATURE" and pose in bpy.data.actions:
            o.animation_data_create()
            o.animation_data.action = bpy.data.actions[pose]
        if o.type == "MESH" and not o.name.startswith("chr_"):   # ноши клипов (бревно, мешок) и служебная сфера
            o.hide_render = True
    bpy.context.scene.frame_set(0)
    return new


def preview_pair(name, target, out_dir, yaw=-20.0, ground_col=None, close_target=None):
    """Два кадра постройки камерой игры: <name>.png (28 м) и <name>_close.png (14 м). target — середина постройки
    на земле (x, y, 0). Свет — «день» (vlook), как у сверки с Godot. Возвращает пути и сведения о файлах."""
    os.makedirs(out_dir, exist_ok=True)
    x, y = target[0], target[1]
    far = os.path.join(out_dir, name + ".png")
    close = os.path.join(out_dir, name + "_close.png")
    if "ground" not in bpy.data.objects:   # землю, небо и солнце ставит render_png малым кадром, свет — vlook
        g.render_png(far, res=(64, 36), engine="eevee", samples=1, ground_col=ground_col,
                     game=dict(target=(x, y, 1.99), dist=28.0, yaw=yaw))
    vlook.apply("day")
    g.render_png(far, res=FRAME, engine="eevee", samples=32, small=True,
                 game=dict(target=(x, y, 1.99), dist=28.0, yaw=yaw))
    cx, cy = close_target if close_target else (x, y)     # крупно — ближе ко входу, если задано
    g.render_png(close, res=FRAME, engine="eevee", samples=32, small=True,
                 game=dict(target=(cx, cy, 2.5), dist=14.0, yaw=yaw))
    return dict(far=far, close=close, bytes=[os.path.getsize(far), os.path.getsize(close)])
