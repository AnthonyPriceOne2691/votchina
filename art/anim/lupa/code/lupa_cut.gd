extends Node3D
## Лупа: вырез одной постройки (проба аниматора, 30.11.2026; art/anim/lupa/). Узел — родитель модели постройки;
## начало — середина основания, перед +Z, Y вверх (правило моделей проекта).
## Навели лупу — кровля и ближняя к камере половина сруба растворяются дизерингом за OPEN_SECONDS, внутри видно
## убранство и людей, загорается свет печи и лучины. Увели — постройка закрывается (механика ядра §6.8).
## Шейдер — shaders/lupa_cut.gdshaderinc: числа выреза у каждой постройки свои (instance uniform), материал общий.
## Обычный вид честный (разведка 8–01): днём печь топится, дверь открыта, в проёме отсвет; ночью дверь закрыта,
## свет — в щелях у двери и в волоковом окошке.

const Interior := preload("res://code/interior.gd")
const Mats := preload("res://code/lupa_materials.gd")
const Clock := preload("res://code/clock.gd")
const CARD_SHADER := preload("res://shaders/lupa_glow_card.gdshader")

const OPEN_SECONDS := 0.4     # кровля и стена уходят за 0,4 с (заявка: 0,3–0,5)
const CLOSE_DELAY := 0.15     # лупа на миг соскочила с края постройки — не мигать
const DOOR_SECONDS := 1.2     # дверь открывается и закрывается
const STUB := 0.5             # пенёк ближней стены, м: нижние венцы и крыльцо остаются — видно, где стена
const CEIL_INSIDE := 0.25     # убранство выше «верх стен − 0,25 м» (потолок, балки) срезано целиком; полати (1,85 м) — нет
# Убранство ближней половиной не режется: на просвет печь и копоть читались стеклом (снимок 30.11). Высокое — полати —
# стоит в дальней половине (art/anim/interior/izba_interior.py). Копоть лежит на брёвнах и уходит вместе со стеной.
const NO_STUB := 99.0
const GLOW := Color(1.0, 0.784, 0.439)   # свет лучины в окне #FFC870 (визуальный стиль §4)

var camera: Camera3D
var hovered := false
var interior_path := ""
var man_scene: PackedScene
var poses_scene: PackedScene

var wall_top := 2.4
var top := 5.0
var door_center := Vector3.ZERO
var door_width := 0.0
var door_height := 1.5
var door_pieces := Vector2(-10.0, -10.0)
var window_pieces := Vector2(-10.0, -10.0)
var meshes: Array[MeshInstance3D] = []
var box := AABB()
var interior: Node3D = null

var open := 0.0
var door_open := 0.0
var door_goal := 1.0
var night := false
var since_leave := 999.0
var noise := FastNoiseLite.new()
var card: MeshInstance3D
var lamp: OmniLight3D


func setup(model: Node3D, info: Dictionary, stages: Dictionary) -> void:
	add_child(model)
	for n in model.find_children("*", "MeshInstance3D", true, false):
		meshes.append(n as MeshInstance3D)
	Mats.apply_to(model)
	var inv := global_transform.affine_inverse()
	var first := true
	for mi in meshes:
		var b: AABB = (inv * mi.global_transform) * mi.get_aabb()
		box = b if first else box.merge(b)
		first = false
	top = box.end.y
	# params — в json стадий (так их видит игра: в game/art/models лежат только стадии), иначе — в json модели
	var params: Dictionary = stages.get("params", info.get("params", {}))
	wall_top = float(params.get("height", box.size.y * 0.45))
	var door: Dictionary = stages.get("door", {})
	if door.has("center"):
		var c: Array = door["center"]
		door_center = Vector3(float(c[0]), float(c[1]), float(c[2]))
		door_width = float(door.get("width_m", 1.0))
		door_height = float(params.get("door_courses", 5)) * wall_top / float(params.get("courses", 8))
	for st in stages.get("stages", []):
		var s: Dictionary = st
		var p: Array = s.get("pieces", [])
		if p.size() == 2 and s.get("key") == "door":
			door_pieces = Vector2(float(p[0]), float(p[1]))
		if p.size() == 2 and s.get("key") == "window":
			window_pieces = Vector2(float(p[0]), float(p[1]))
	noise.seed = hash(String(name))
	noise.frequency = 1.0
	_hover_body()
	if interior_path != "":   # свет печи и лучины — только у жилья; амбар ночью тёмный
		_door_glow()
	_push(0.0, 1.0, 0.0)


## Снимок и запись: сразу открыта или закрыта, без растворения; дверь — сразу как велит время суток.
func force(v: float) -> void:
	open = v
	since_leave = 0.0 if v > 0.0 else 999.0
	door_open = door_goal
	if v > 0.0:
		_ensure_interior()


func set_night(on: bool) -> void:
	night = on
	door_goal = 0.0 if on else 1.0
	if interior != null:
		interior.call("place_people", on, man_scene, poses_scene)


func _process(delta: float) -> void:
	var t: float = Clock.time
	since_leave = 0.0 if hovered else since_leave + delta
	var goal := 1.0 if since_leave < CLOSE_DELAY else 0.0
	if goal > 0.0:
		_ensure_interior()
	open = move_toward(open, goal, delta / OPEN_SECONDS)
	door_open = move_toward(door_open, door_goal, delta / DOOR_SECONDS)
	var e := smoothstep(0.0, 1.0, open)
	var flick := 1.0 + 0.12 * noise.get_noise_1d(t * 7.0) + 0.06 * noise.get_noise_1d(t * 19.0 + 40.0)
	_push(e, smoothstep(0.0, 1.0, door_open), (6.0 if night and interior_path != "" else 0.0) * flick * (1.0 - e))
	if interior != null:
		interior.call("set_open", e)
	if card != null:
		# днём — отсвет топящейся печи в открытом проёме, ночью — свет в щелях вокруг закрытой двери
		var energy := (3.0 if night else 0.3) * flick * (1.0 - e)
		card.visible = energy > 0.01
		card.set_instance_shader_parameter("glow_energy", energy)
	if lamp != null:
		lamp.light_energy = (1.1 if night else 0.25) * flick * (1.0 - e)
		lamp.visible = lamp.light_energy > 0.005


func _ensure_interior() -> void:
	if interior != null or interior_path == "":
		return
	interior = Interior.new()
	interior.name = "interior"
	add_child(interior)
	interior.call("build", interior_path)
	interior.call("place_people", night, man_scene, poses_scene)
	interior.call("set_open", 0.0)


func _push(e: float, d: float, glow: float) -> void:
	var cam_pos := camera.global_position if camera != null else global_position + Vector3(0.0, 10.0, 10.0)
	var inside: Array = interior.get("cut_meshes") if interior != null else []
	for k in meshes.size() + inside.size():
		var shell := k < meshes.size()
		var mi: MeshInstance3D = meshes[k] if shell else inside[k - meshes.size()]
		var inv := mi.global_transform.affine_inverse()
		var c := inv * global_position
		var p := inv * cam_pos
		var n := Vector2(p.x - c.x, p.z - c.z)
		n = n.normalized() if n.length() > 0.001 else Vector2(0.0, 1.0)
		mi.set_instance_shader_parameter("lupa_open", e)
		mi.set_instance_shader_parameter("lupa_plane", Vector4(n.x, n.y, n.dot(Vector2(c.x, c.z)), 0.0))
		var soot := not shell and String(mi.name).contains("soot")
		if not shell and not soot:
			mi.set_instance_shader_parameter("lupa_heights",
				Vector4(c.y + wall_top - CEIL_INSIDE, c.y + NO_STUB, c.y + top, 0.0))
			continue
		if soot:
			mi.set_instance_shader_parameter("lupa_heights", Vector4(c.y + wall_top, c.y + STUB, c.y + top, 0.0))
			continue
		mi.set_instance_shader_parameter("lupa_heights", Vector4(c.y + wall_top, c.y + STUB, c.y + top, 0.0))
		mi.set_instance_shader_parameter("lupa_door",
			Vector4(door_center.x - door_width * 0.5, door_center.z, door_pieces.x, door_pieces.y))
		mi.set_instance_shader_parameter("lupa_door_open", d)
		mi.set_instance_shader_parameter("lupa_glow", Vector4(window_pieces.x, window_pieces.y, glow, 0.0))


func _hover_body() -> void:
	var body := StaticBody3D.new()
	body.set_meta("lupa", self)
	var bs := BoxShape3D.new()
	bs.size = box.size
	var shape := CollisionShape3D.new()
	shape.shape = bs
	shape.position = box.get_center()
	body.add_child(shape)
	add_child(body)


func _door_glow() -> void:
	if door_width <= 0.0:
		return
	var q := QuadMesh.new()
	q.size = Vector2(door_width + 0.12, door_height)
	var m := ShaderMaterial.new()
	m.shader = CARD_SHADER
	m.set_shader_parameter("glow_color", GLOW)
	card = MeshInstance3D.new()
	card.mesh = q
	card.material_override = m
	card.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	card.position = door_center + Vector3(0.0, door_height * 0.5, -0.3)
	add_child(card)
	lamp = OmniLight3D.new()
	lamp.light_color = GLOW
	lamp.omni_range = 3.0
	lamp.omni_attenuation = 1.6
	lamp.shadow_enabled = false
	lamp.position = door_center + Vector3(0.0, 1.2, 0.9)
	add_child(lamp)
