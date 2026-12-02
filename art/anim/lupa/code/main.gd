extends Node3D
## Проба лупы «Вотчины» (аниматор, 30.11.2026). Слово владельца 30.11: «сделать иконку лупы и когда будет наводить
## на здания, то видно что внутри». Правила — механика ядра §6.8: лупа — только вид, игра под ней не замирает,
## открыта одна постройка — та, на которую навели. Заявка — docs/студия/заявки/2026-11-30-аниматор-лупа-и-убранство.md.
## Запуск — art/anim/lupa/lupa.sh (prep, play, shots, movie). Ключи после «--»:
##   --night        ночь (иначе летний день, 16 часов, свет техарта — числа game/art/look/summer.tscn)
##   --dist 14      расстояние камеры, м; колёсиком 5…40
##   --pitch 42     наклон камеры, градусы; без ключа — как в игре (CameraRig.PitchFor: 42° до 14 м, 70° на 420 м)
##   --yaw 25       поворот камеры вокруг избы, градусы
##   --shots        превью, полные кадры и замер времени кадра, потом выход
##   --bench        замер времени кадра с открытой и закрытой избой (окно во весь экран, без синхронизации), выход
##   --frames 300   кадров на замер одного состояния
##   --movie 3.8    сценарий короткой записи: лупа наводится на избу и уходит (вместе с --write-movie), секунд
##   --light        проверка «свет не идёт сквозь закрытое» (производство §16, правило 5) с подсадкой, выход

const LupaCut := preload("res://code/lupa_cut.gd")
const Clock := preload("res://code/clock.gd")

const FOV_DEG := 30.0            # как в игре: CameraRig.FovDegrees
const DIST_MIN := 5.0
const DIST_MAX := 40.0
const LATITUDE := 58.5           # как SunClock игры: Руса, Ладога
const DECLINATION := 21.0
const DAY_HOUR := 16.0
const HOTSPOT := Vector2(19.0, 19.0)   # центр стекла на значке лупы — точка, куда смотрит лупа
## У каждой избы своё убранство: копоть сидит на брёвнах именно этой избы (bld_izba_sN → int_izba_sN, как в окне игры)
const BUILDINGS := [
	["bld_izba_s1", Vector3(0.0, 0.0, 0.0), 0.0, "res://assets/interior/int_izba_s1.glb"],
	["bld_izba_s2", Vector3(-8.6, 0.0, -3.4), 16.0, "res://assets/interior/int_izba_s2.glb"],
	["bld_barn_s1", Vector3(8.2, 0.0, -4.2), -14.0, ""],
]
const SHOTS := [
	["day_closed_14m", false, false, 14.0], ["day_open_14m", false, true, 14.0],
	["night_closed_14m", true, false, 14.0], ["night_open_14m", true, true, 14.0],
	["day_closed_10m", false, false, 10.0], ["day_open_10m", false, true, 10.0],
	["night_closed_10m", true, false, 10.0], ["night_open_10m", true, true, 10.0],
]
const PREVIEW_LIMIT := 300 * 1024

var cam := Camera3D.new()
var env := Environment.new()
var sun := DirectionalLight3D.new()
var yaw := deg_to_rad(25.0)
var pitch := deg_to_rad(55.0)
var dist := 14.0
var dist_goal := 14.0
var focus := Vector3(0.0, 1.1, 0.0)
var night := false
var lupa_mode := false
var cuts: Array = []
var mouse := Vector2(-1000.0, -1000.0)
var scripted := false
var man_scene: PackedScene
var poses_scene: PackedScene
var args := {}
var panel := PanelContainer.new()
var btn_lupa := Button.new()
var btn_night := Button.new()
var hud := Label.new()
var cursor := TextureRect.new()
var tex_sun: Texture2D
var tex_moon: Texture2D
var hud_left := 0.0
var hud_frames := 0
var hud_sum := 0.0


func _ready() -> void:
	args = _parse_args()
	RenderingServer.viewport_set_measure_render_time(get_viewport().get_viewport_rid(), true)
	yaw = deg_to_rad(float(args.get("yaw", "25")))
	dist = clampf(float(args.get("dist", "14")), DIST_MIN, DIST_MAX)
	pitch = deg_to_rad(float(args["pitch"]) if args.has("pitch") else pitch_for(dist))
	dist_goal = dist
	_build_world()
	_build_ui()
	_build_buildings()
	_set_night(args.has("night"))
	_place_camera()
	if args.has("shots"):
		_run_shots()
	elif args.has("bench"):
		_run_bench()
	elif args.has("movie"):
		_run_movie(float(args.get("movie", "3.8")))
	elif args.has("light"):
		_run_light()


## Свет сквозь закрытое (производство §16, правило 5: огонь в избе виден только через проёмы). Ночь, изба под лупой,
## камера игры режет ближнюю половину. Снимок сверху: земля у дальних стен, от 0,3 до 3 м за крайним брусом,
## при горящем и погашенном огне. Разница — свет, прошедший сквозь стену, она должна быть нулевой.
## Подсадка — тот же замер с огнём без тени: свет обязан пройти сквозь стены, проверка обязана сказать «мимо».
const LIGHT_MAX := 2.0        # светлее не больше чем на 2 из 255 в любой точке
const LIGHT_STEP := 0.2       # шаг сетки точек на земле, м


func _run_light() -> void:
	scripted = true
	Clock.frozen = true
	hud.visible = false
	var izba = cuts[0]
	# 1. дальние стены открытой избы — снимок сверху; вырез режет ближнюю половину от камеры игры, как в игре
	_apply(true, true, 14.0)
	env.glow_enabled = false          # свечение экрана — свойство камеры, а не свет на земле и брёвнах
	var top := Camera3D.new()
	top.fov = 50.0
	add_child(top)
	var c: Vector3 = izba.global_position
	top.global_position = c + Vector3(0.0, 17.0, 0.0)
	top.look_at(c, Vector3(0.0, 0.0, -1.0))
	top.current = true
	var pts := _light_points(izba)
	var far := {}
	for mode in ["с тенью", "подсадка: огонь без тени", "подсадка: срез в тени огня"]:
		izba.interior.call("set_shadows", mode != "подсадка: огонь без тени")
		izba.set("probe_shadow_cut", mode == "подсадка: срез в тени огня")
		izba.interior.set("lamps_off", false)
		var lit_img: Image = await _shot()
		izba.interior.set("lamps_off", true)
		var dark_img: Image = await _shot()
		far[mode] = _light_diff(top, pts, lit_img, dark_img)
	izba.interior.call("set_shadows", true)
	izba.set("probe_shadow_cut", false)
	izba.interior.set("lamps_off", false)
	# 2. закрытая изба: брёвна вокруг двери и свес над ней — камера игры с 10 м
	top.current = false
	cam.current = true
	_apply(true, false, 10.0)
	env.glow_enabled = false
	var dpts := _door_points(izba)
	var door := {}
	for probe in [false, true]:
		izba.call("set_probe_lamp", probe)
		izba.set("door_light_off", false)
		var lit_img: Image = await _shot()
		izba.set("door_spot_off", true)           # щели светятся сами: их пиксели — не стена, в замер не идут
		var glow_img: Image = await _shot()
		izba.set("door_spot_off", false)
		izba.set("door_light_off", true)
		var dark_img: Image = await _shot()
		door["подсадка: фонарь перед дверью" if probe else "щели и свет из-под двери"] = _light_diff(cam, dpts, lit_img,
			dark_img, glow_img)
		if not probe:                 # для вида, не проверка: щели светятся, крыльцо у двери освещено
			var look := _door_look_points(izba)
			door["вид: щели"] = _light_diff(cam, look[0], lit_img, dark_img)
			door["вид: крыльцо"] = _light_diff(cam, look[1], lit_img, dark_img)
	izba.call("set_probe_lamp", false)
	izba.set("door_light_off", false)
	# 3. места-соседи (§16, правило 1): наборы людей пробы не занимают разом мест с пересекающимися объёмами поз
	var inter = izba.interior
	# подсадка: пряха и sleep_bench_1 объявлены несовместимыми, как это пишет убранство (places_exclusive), — набор с
	# ними обязан найтись. Пару подставляем сами (02.12): у убранства по новым позам соседей может не быть вовсе
	var saved: Dictionary = (inter.exclusive as Dictionary).duplicate(true)
	var pa := "spin_bench_1"
	var pb := "sleep_bench_1"
	inter.exclusive[pa] = (inter.exclusive.get(pa, []) as Array) + [pb]
	inter.exclusive[pb] = (inter.exclusive.get(pb, []) as Array) + [pa]
	var probe_hit: Array = inter.clashes([pa, pb])
	inter.exclusive = saved
	var places := {"днём": inter.clashes(inter.DAY_PEOPLE), "ночью": inter.clashes(inter.NIGHT_PEOPLE),
		"подсадка: пряха и sleep_bench_1": probe_hit,
		"пар_в_убранстве": inter.exclusive.size() / 2}
	var good: bool = (far["с тенью"]["в норме"] and door["щели и свет из-под двери"]["в норме"]
		and (places["днём"] as Array).is_empty() and (places["ночью"] as Array).is_empty())
	var fired: bool = (not far["подсадка: огонь без тени"]["в норме"] and not far["подсадка: срез в тени огня"]["в норме"]
		and not door["подсадка: фонарь перед дверью"]["в норме"] and not (places["подсадка: пряха и sleep_bench_1"] as Array).is_empty())
	var res := {"вокруг избы": far, "у двери": door, "места": places, "итог": "в норме" if good and fired else "мимо",
		"что": "ночью, со светом против без него: земля вокруг открытой избы (сверху, 0,3–3 м за брусом, и у выреза); "
			+ "брёвна и свес вокруг закрытой двери (камера игры, 10 м, от 0,12 до 0,8 м за краем проёма)"}
	_write(_abs("../out/lupa").path_join("light.json"), {"свет": res})
	print("места: днём %s, ночью %s, подсадка — %s" % [str(places["днём"]), str(places["ночью"]),
		str(places["подсадка: пряха и sleep_bench_1"])])
	print("свет: вокруг избы светлее на %.1f из 255, подсадки: без тени — на %.1f, срез в тени огня — на %.1f; у двери — на %.1f, подсадка фонаря — на %.1f; порог %.1f; %s" % [
		far["с тенью"]["светлее_макс"], far["подсадка: огонь без тени"]["светлее_макс"], far["подсадка: срез в тени огня"]["светлее_макс"],
		door["щели и свет из-под двери"]["светлее_макс"], door["подсадка: фонарь перед дверью"]["светлее_макс"],
		LIGHT_MAX, res["итог"]])
	get_tree().quit(0 if good and fired else 1)


func _shot() -> Image:
	await _settle()
	await RenderingServer.frame_post_draw
	var img := get_viewport().get_texture().get_image()
	img.convert(Image.FORMAT_RGB8)
	return img


func _glows(glow: Image, dark: Image, px: Vector2i) -> bool:
	for dy in range(-2, 3):
		for dx in range(-2, 3):
			var q := px + Vector2i(dx, dy)
			if q.x < 0 or q.y < 0 or q.x >= glow.get_width() or q.y >= glow.get_height():
				continue
			var a := glow.get_pixelv(q)
			var b := dark.get_pixelv(q)
			if 255.0 * ((0.2126 * a.r + 0.7152 * a.g + 0.0722 * a.b) - (0.2126 * b.r + 0.7152 * b.g + 0.0722 * b.b)) > LIGHT_MAX:
				return true
	return false


## Для вида: точки на щелях двери и на крыльце перед ней (0,15–0,7 м наружу).
func _door_look_points(izba) -> Array:
	var xf: Transform3D = izba.global_transform
	var c: Vector3 = izba.door_center
	var hw: float = float(izba.door_width) * 0.5
	var h: float = izba.door_height
	var gaps: Array = []
	var porch: Array = []
	var t := 0.05
	while t <= 0.95:
		gaps.append(xf * Vector3(c.x - hw + 0.01, c.y + h * t, c.z + 0.03))
		gaps.append(xf * Vector3(c.x + hw - 0.01, c.y + h * t, c.z + 0.03))
		gaps.append(xf * Vector3(c.x - hw + 2.0 * hw * t, c.y + 0.01, c.z + 0.03))
		t += 0.05
	var dz := 0.15
	while dz <= 0.7:
		var dx := -0.4
		while dx <= 0.4:
			porch.append(xf * Vector3(c.x + dx, c.y - 0.03, c.z + dz))
			dx += 0.1
		dz += 0.05
	return [gaps, porch]


## Точки у закрытой двери: брёвна вокруг проёма — от 0,12 до 0,8 м за его краем, до верха стены, и край свеса над ней.
func _door_points(izba) -> Array:
	var xf: Transform3D = izba.global_transform
	var c: Vector3 = izba.door_center
	var hw: float = float(izba.door_width) * 0.5
	var h: float = izba.door_height
	var wt: float = izba.wall_top
	var pts: Array = []
	var x := c.x - hw - 0.8
	while x <= c.x + hw + 0.8:
		var y := c.y
		while y <= wt + 0.35:
			if not (absf(x - c.x) < hw + 0.12 and y < c.y + h + 0.12):
				pts.append(xf * Vector3(x, y, c.z + 0.02))
				if y >= wt - 0.1:
					pts.append(xf * Vector3(x, y, c.z + 0.45))
			y += 0.05
		x += 0.05
	return pts


## Точки вокруг избы: земля за брусом на 0,3–3 м и настил крыльца перед дверью.
func _light_points(izba) -> Array:
	var box: AABB = izba.box
	var xf: Transform3D = izba.global_transform
	var pts: Array = []
	var x := box.position.x - 3.0
	while x <= box.end.x + 3.0:
		var z := box.position.z - 3.0
		while z <= box.end.z + 3.0:
			var dx := maxf(maxf(box.position.x - x, x - box.end.x), 0.0)
			var dz := maxf(maxf(box.position.z - z, z - box.end.z), 0.0)
			var out := Vector2(dx, dz).length()
			if out >= 0.3 and out <= 3.0:     # вся изба кругом: и у выреза стена есть, лупа — только вид
				pts.append(xf * Vector3(x, 0.0, z))
			z += LIGHT_STEP
		x += LIGHT_STEP
	# настил крыльца у двери: свет печи, прошедший над пеньком выреза, ложится сюда, на землю — уже не добивает
	var c: Vector3 = izba.door_center
	var dz := 0.7
	while dz <= 1.05:
		var dx := -0.5
		while dx <= 0.5:
			pts.append(xf * Vector3(c.x + dx, c.y - 0.03, c.z + dz))
			dx += 0.1
		dz += 0.05
	return pts


## glow — кадр, где светится только самосвет (щели); точка, чей пиксель или сосед в нём ярче тёмного, — не стена.
func _light_diff(top: Camera3D, pts: Array, lit: Image, dark: Image, glow: Image = null) -> Dictionary:
	var k := lit.get_width() / get_viewport().get_visible_rect().size.x   # окно в точках, кадр — в пикселях
	var worst := 0.0
	var where := Vector3.ZERO
	var sum := 0.0
	var seen := 0
	var over := 0
	for wp in pts:
		if top.is_position_behind(wp):
			continue
		var s: Vector2 = top.unproject_position(wp) * k
		var px := Vector2i(int(s.x), int(s.y))
		if px.x < 0 or px.y < 0 or px.x >= lit.get_width() or px.y >= lit.get_height():
			continue
		if glow != null and _glows(glow, dark, px):
			continue
		var a := lit.get_pixelv(px)
		var b := dark.get_pixelv(px)
		var d := 255.0 * ((0.2126 * a.r + 0.7152 * a.g + 0.0722 * a.b) - (0.2126 * b.r + 0.7152 * b.g + 0.0722 * b.b))
		seen += 1
		sum += maxf(d, 0.0)
		if d > LIGHT_MAX:
			over += 1
		if d > worst:
			worst = d
			where = wp
	return {"точек": seen, "светлее_макс": snappedf(worst, 0.01), "светлее_среднее": snappedf(sum / maxf(seen, 1.0), 0.001),
		"точек_светлее_порога": over, "худшая_точка": [snappedf(where.x, 0.01), snappedf(where.z, 0.01)],
		"в норме": seen > 0 and worst <= LIGHT_MAX}


func _parse_args() -> Dictionary:
	var out := {}
	var a := OS.get_cmdline_user_args()
	var i := 0
	while i < a.size():
		var k := String(a[i])
		if k.begins_with("--"):
			if i + 1 < a.size() and not String(a[i + 1]).begins_with("--"):
				out[k.substr(2)] = String(a[i + 1])
				i += 2
				continue
			out[k.substr(2)] = "1"
		i += 1
	return out


func _build_world() -> void:
	var we := WorldEnvironment.new()
	env.background_mode = Environment.BG_COLOR
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.reflected_light_source = Environment.REFLECTION_SOURCE_BG
	env.tonemap_mode = Environment.TONE_MAPPER_LINEAR
	we.environment = env
	add_child(we)
	sun.shadow_enabled = true
	sun.directional_shadow_mode = DirectionalLight3D.SHADOW_PARALLEL_2_SPLITS
	sun.directional_shadow_blend_splits = true
	sun.directional_shadow_max_distance = 45.0
	add_child(sun)
	cam.fov = FOV_DEG
	cam.near = 0.1
	cam.far = 300.0
	add_child(cam)
	cam.current = true
	# клочок земли: трава летом #759A52 (палитра vgeo.py) и вытоптанная площадка у избы
	var pm := PlaneMesh.new()
	pm.size = Vector2(80.0, 80.0)
	var gm := StandardMaterial3D.new()
	gm.albedo_color = Color("#759A52")
	gm.roughness = 1.0
	var ground := MeshInstance3D.new()
	ground.mesh = pm
	ground.material_override = gm
	add_child(ground)
	var pp := PlaneMesh.new()
	pp.size = Vector2(8.4, 8.4)
	var plm := StandardMaterial3D.new()
	plm.albedo_color = Color("#8C7D5A")
	plm.roughness = 1.0
	var plot := MeshInstance3D.new()
	plot.mesh = pp
	plot.material_override = plm
	plot.position = Vector3(0.0, 0.004, 0.6)
	add_child(plot)


func _build_buildings() -> void:
	if ResourceLoader.exists("res://assets/chr_man.glb"):
		man_scene = load("res://assets/chr_man.glb")
	# позы дома — в общем chr_man.glb (art/anim/clips.py), как их берёт окно игры; отдельный chr_poses_test.glb не нужен
	for b in BUILDINGS:
		var path := "res://assets/%s.glb" % b[0]
		if not ResourceLoader.exists(path):
			print("нет модели %s — пропускаю" % path)
			continue
		var cut := LupaCut.new()
		cut.name = String(b[0])
		cut.position = b[1]
		cut.rotation_degrees = Vector3(0.0, float(b[2]), 0.0)
		add_child(cut)
		cut.camera = cam
		cut.interior_path = String(b[3])
		cut.man_scene = man_scene
		cut.poses_scene = poses_scene
		var model := (load(path) as PackedScene).instantiate() as Node3D
		cut.setup(model, _json("res://assets/%s.json" % b[0]), _json("res://assets/%s_stages.json" % b[0]))
		cuts.append(cut)


func _json(path: String) -> Dictionary:
	if not FileAccess.file_exists(path):
		return {}
	var v: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
	return v if v is Dictionary else {}


func _build_ui() -> void:
	var layer := CanvasLayer.new()
	add_child(layer)
	var sb := StyleBoxFlat.new()
	sb.bg_color = Color(0.17, 0.12, 0.08, 0.85)
	sb.set_corner_radius_all(12)
	sb.set_content_margin_all(10)
	panel.add_theme_stylebox_override("panel", sb)
	panel.anchor_top = 1.0
	panel.anchor_bottom = 1.0
	panel.offset_left = 24.0
	panel.offset_top = -112.0
	panel.offset_bottom = -24.0
	panel.grow_vertical = Control.GROW_DIRECTION_BEGIN
	layer.add_child(panel)
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 10)
	panel.add_child(row)
	tex_sun = load("res://icons/sun.svg")
	tex_moon = load("res://icons/moon.svg")
	_icon_button(btn_lupa, load("res://icons/lupa.svg"), "Лупа (L): наведи на постройку — видно, что внутри")
	btn_lupa.toggle_mode = true
	btn_lupa.toggled.connect(_on_lupa)
	row.add_child(btn_lupa)
	_icon_button(btn_night, tex_sun, "День или ночь (N)")
	btn_night.pressed.connect(func() -> void: _set_night(not night))
	row.add_child(btn_night)
	hud.position = Vector2(24.0, 16.0)
	hud.add_theme_font_size_override("font_size", 18)
	layer.add_child(hud)
	cursor.texture = load("res://icons/lupa.svg")
	cursor.mouse_filter = Control.MOUSE_FILTER_IGNORE
	cursor.visible = false
	layer.add_child(cursor)


func _icon_button(b: Button, icon: Texture2D, tip: String) -> void:
	b.icon = icon
	b.tooltip_text = tip
	b.custom_minimum_size = Vector2(68.0, 68.0)
	b.expand_icon = true
	b.icon_alignment = HORIZONTAL_ALIGNMENT_CENTER
	b.focus_mode = Control.FOCUS_NONE
	var colors := {"normal": Color("#E9DCC0"), "hover": Color("#F3E8D0"), "pressed": Color("#F2C46B"),
		"hover_pressed": Color("#F5CF80")}
	for state in colors:
		var s := StyleBoxFlat.new()
		s.bg_color = colors[state]
		s.set_corner_radius_all(9)
		s.set_content_margin_all(8)
		b.add_theme_stylebox_override(state, s)


func _on_lupa(on: bool) -> void:
	lupa_mode = on
	cursor.visible = on
	if not scripted:
		Input.mouse_mode = Input.MOUSE_MODE_HIDDEN if on else Input.MOUSE_MODE_VISIBLE
	if not on:
		for c in cuts:
			c.hovered = false


func _set_night(on: bool) -> void:
	night = on
	if on:
		env.background_color = Color("#1E2A44")      # тон ночи, визуальный стиль §4
		env.background_energy_multiplier = 1.0
		env.ambient_light_color = Color("#5A6E98")
		env.ambient_light_energy = 0.42
		env.glow_enabled = true                       # свечение окон мягко расплывается (визуальный стиль §8)
		env.glow_intensity = 0.9
		env.glow_bloom = 0.02
		env.glow_hdr_threshold = 1.0
		env.glow_blend_mode = Environment.GLOW_BLEND_MODE_SCREEN
		sun.light_color = Color("#B4C6FF")            # луна
		sun.light_energy = 0.16
		_aim(sun, 36.0, 150.0)
	else:
		env.background_color = Color(0.7490, 0.8275, 0.8784)   # game/art/look/summer.tscn
		env.background_energy_multiplier = 0.6
		env.ambient_light_color = Color(0.7490, 0.8275, 0.8784)
		env.ambient_light_energy = 0.6
		env.glow_enabled = false
		sun.light_color = Color(1.0, 0.9686, 0.9163)
		sun.light_energy = 0.7321
		var p := _sun_at(DAY_HOUR)
		_aim(sun, p.x, p.y)
	btn_night.icon = tex_moon if on else tex_sun
	hud.add_theme_color_override("font_color", Color(0.93, 0.88, 0.78) if on else Color(0.1, 0.07, 0.05))
	for c in cuts:
		c.set_night(on)


## Высота и азимут солнца (от севера по часовой), градусы — та же формула, что SunClock.SunAt в игре.
func _sun_at(hour: float) -> Vector2:
	var phi := deg_to_rad(LATITUDE)
	var dec := deg_to_rad(DECLINATION)
	var h := deg_to_rad((hour - 12.0) * 15.0)
	var el := asin(clampf(sin(phi) * sin(dec) + cos(phi) * cos(dec) * cos(h), -1.0, 1.0))
	var az := acos(clampf((sin(dec) - sin(el) * sin(phi)) / maxf(cos(el) * cos(phi), 1e-6), -1.0, 1.0))
	if hour > 12.0:
		az = TAU - az
	return Vector2(rad_to_deg(el), rad_to_deg(az))


## Север — −Z, восток — +X.
func _aim(light: DirectionalLight3D, el_deg: float, az_deg: float) -> void:
	var el := deg_to_rad(el_deg)
	var az := deg_to_rad(az_deg)
	var to_light := Vector3(sin(az) * cos(el), sin(el), -cos(az) * cos(el))
	light.basis = Basis.looking_at(-to_light, Vector3.UP)


## Наклон камеры как в игре (game/code/CameraRig.cs, PitchFor): 42° на 14 м и ближе, 70° на 420 м, между — по логарифму.
static func pitch_for(d: float) -> float:
	return lerpf(42.0, 70.0, clampf(log(d / 14.0) / log(420.0 / 14.0), 0.0, 1.0))


func _place_camera() -> void:
	if not args.has("pitch"):
		pitch = deg_to_rad(pitch_for(dist))
	var back := Vector3(sin(yaw), 0.0, cos(yaw))
	cam.global_position = focus + back * (dist * cos(pitch)) + Vector3.UP * (dist * sin(pitch))
	cam.look_at(focus, Vector3.UP)


func _input(e: InputEvent) -> void:
	if scripted:
		return
	var mb := e as InputEventMouseButton
	if mb != null and mb.pressed:
		if mb.button_index == MOUSE_BUTTON_WHEEL_UP:
			dist_goal = maxf(DIST_MIN, dist_goal / 1.12)
		elif mb.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			dist_goal = minf(DIST_MAX, dist_goal * 1.12)
	var k := e as InputEventKey
	if k != null and k.pressed and not k.echo:
		match k.keycode:
			KEY_L:
				btn_lupa.button_pressed = not btn_lupa.button_pressed
			KEY_N:
				_set_night(not night)
			KEY_Q:
				yaw -= deg_to_rad(15.0)
			KEY_E:
				yaw += deg_to_rad(15.0)


func _process(delta: float) -> void:
	Clock.advance(delta)        # один час на всю пробу: огонь и wind_time
	dist = lerpf(dist, dist_goal, 1.0 - exp(-delta * 12.0))
	_place_camera()
	if not scripted:
		mouse = get_viewport().get_mouse_position()
	cursor.position = mouse - HOTSPOT
	_hover()
	_hud(delta)


## Луч от камеры через лупу: открыта одна постройка — та, в чью коробку попал луч.
func _hover() -> void:
	var hit: Object = null
	if lupa_mode and not panel.get_global_rect().has_point(mouse):
		var from := cam.project_ray_origin(mouse)
		var q := PhysicsRayQueryParameters3D.create(from, from + cam.project_ray_normal(mouse) * 300.0)
		var r := get_world_3d().direct_space_state.intersect_ray(q)
		if not r.is_empty():
			var col: Object = r["collider"]
			if col != null and col.has_meta("lupa"):
				hit = col.get_meta("lupa")
	for c in cuts:
		c.hovered = c == hit


func _hud(delta: float) -> void:
	hud_sum += delta
	hud_frames += 1
	hud_left -= delta
	if hud_left > 0.0 or not hud.visible:
		return
	hud_left = 0.5
	var rid := get_viewport().get_viewport_rid()
	hud.text = "кадр %.1f мс · видеокарта %.2f мс · вызовов отрисовки %d · треугольников %d\nколёсико — ближе и дальше · Q, E — поворот · L — лупа · N — день и ночь" % [
		1000.0 * hud_sum / maxf(1.0, float(hud_frames)), RenderingServer.viewport_get_measured_render_time_gpu(rid),
		int(Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME)),
		int(Performance.get_monitor(Performance.RENDER_TOTAL_PRIMITIVES_IN_FRAME))]
	hud_sum = 0.0
	hud_frames = 0


# ---------------------------------------------------------------- снимки, замер, запись

func _apply(is_night: bool, is_open: bool, d: float) -> void:
	_set_night(is_night)
	dist = d
	dist_goal = d
	_place_camera()
	btn_lupa.button_pressed = is_open
	var izba = cuts[0]
	# лупа — над дальним правым углом сруба, чтобы значок не закрывал середину избы
	mouse = cam.unproject_position(izba.global_position + Vector3(2.3, 2.2, -2.3)) if is_open else Vector2(-1000.0, -1000.0)
	for c in cuts:
		c.force(1.0 if (is_open and c == izba) else 0.0)


func _compilations() -> int:
	return (RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_PIPELINE_COMPILATIONS_CANVAS)
		+ RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_PIPELINE_COMPILATIONS_MESH)
		+ RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_PIPELINE_COMPILATIONS_SURFACE)
		+ RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_PIPELINE_COMPILATIONS_DRAW)
		+ RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_PIPELINE_COMPILATIONS_SPECIALIZATION))


## Прогрев, как у снимка игры: не меньше 45 кадров и 25 подряд без новой сборки шейдеров.
func _settle() -> void:
	var frames := 0
	var quiet := 0
	var last := -1
	while frames < 600:
		await get_tree().process_frame
		frames += 1
		var now := _compilations()
		quiet = quiet + 1 if now == last else 0
		last = now
		if frames >= 45 and quiet >= 25:
			return


func _abs(rel: String) -> String:
	return ProjectSettings.globalize_path("res://").path_join(rel).simplify_path()


## Превью до PREVIEW_LIMIT: ширина уменьшается, пока PNG не влезет.
func _save_small(img: Image, path: String, width: int) -> int:
	var w := width
	while true:
		var s := img.duplicate() as Image
		s.resize(w, int(round(w * img.get_height() / float(img.get_width()))), Image.INTERPOLATE_LANCZOS)
		var buf := s.save_png_to_buffer()
		if buf.size() <= PREVIEW_LIMIT or w <= 480:
			var f := FileAccess.open(path, FileAccess.WRITE)
			f.store_buffer(buf)
			f.close()
			return buf.size()
		w = int(w * 0.9)
	return 0


func _sheet(imgs: Array, path: String) -> int:
	var cw := 640
	var ch := 360
	var sheet := Image.create_empty(cw * 2, ch * 2, false, Image.FORMAT_RGB8)
	for i in imgs.size():
		var s := (imgs[i] as Image).duplicate() as Image
		s.resize(cw, ch, Image.INTERPOLATE_LANCZOS)
		sheet.blit_rect(s, Rect2i(0, 0, cw, ch), Vector2i((i % 2) * cw, floori(i / 2.0) * ch))
	return _save_small(sheet, path, cw * 2)


func _run_shots() -> void:
	scripted = true
	Clock.frozen = true         # на снимке час стоит: огонь и люди не двигаются, кадр повторяется
	hud.visible = false
	var out_dir := _abs("../out/lupa")
	var prev_dir := _abs("../previews")
	DirAccess.make_dir_recursive_absolute(out_dir.path_join("shots"))
	DirAccess.make_dir_recursive_absolute(prev_dir)
	var sizes := {}
	var imgs := {}
	for s in SHOTS:
		_apply(s[1], s[2], s[3])
		await _settle()
		await RenderingServer.frame_post_draw
		var img := get_viewport().get_texture().get_image()
		img.convert(Image.FORMAT_RGB8)
		img.save_png(out_dir.path_join("shots/%s.png" % s[0]))
		imgs[s[0]] = img
		sizes["lupa_%s.png" % s[0]] = _save_small(img, prev_dir.path_join("lupa_%s.png" % s[0]), 960)
	sizes["lupa_sheet_14m.png"] = _sheet([imgs["day_closed_14m"], imgs["day_open_14m"], imgs["night_closed_14m"],
		imgs["night_open_14m"]], prev_dir.path_join("lupa_sheet_14m.png"))
	sizes["lupa_sheet_10m.png"] = _sheet([imgs["day_closed_10m"], imgs["day_open_10m"], imgs["night_closed_10m"],
		imgs["night_open_10m"]], prev_dir.path_join("lupa_sheet_10m.png"))
	_write(out_dir.path_join("shots.json"), {"превью_байт": sizes})
	print("снимки: art/anim/previews/lupa_*.png, полные кадры — art/anim/out/lupa/shots/")
	get_tree().quit(0)


## Замер, как проба «Нагрев» игры: GPU-время на Metal движок отдаёт нулём, поэтому меряем промежуток между кадрами
## без вертикальной синхронизации — это и есть работа кадра.
func _run_bench() -> void:
	scripted = true
	hud.visible = false
	DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
	Engine.max_fps = 0
	var bench: Dictionary = await _bench(int(args.get("frames", "300")))
	_write(_abs("../out/lupa").path_join("bench.json"), {"замер": bench})
	print("замер: art/anim/out/lupa/bench.json")
	get_tree().quit(0)


func _write(path: String, extra: Dictionary) -> void:
	var izba = cuts[0]
	var report := {
		"когда": Time.get_datetime_string_from_system(false, true),
		"godot": Engine.get_version_info()["string"],
		"видеокарта": RenderingServer.get_video_adapter_name(),
		"окно_пикселей": "%dx%d" % [DisplayServer.window_get_size().x, DisplayServer.window_get_size().y],
		"вертикальная_синхронизация": DisplayServer.window_get_vsync_mode() != DisplayServer.VSYNC_DISABLED,
		"камера": {"наклон_град": rad_to_deg(pitch), "угол_град": FOV_DEG, "поворот_град": rad_to_deg(yaw)},
		"убранство": izba.interior.source if izba.interior != null else "не загружено",
		"позы": "chr_man.glb" if man_scene != null else "нет фигуры",
	}
	report.merge(extra)
	DirAccess.make_dir_recursive_absolute(path.get_base_dir())
	var f := FileAccess.open(path, FileAccess.WRITE)
	f.store_string(JSON.stringify(report, "  ", false))
	f.close()


func _mean(a: Array) -> float:
	var s := 0.0
	for v in a:
		s += float(v)
	return s / maxf(1.0, float(a.size()))


func _p95(a: Array) -> float:
	var b := a.duplicate()
	b.sort()
	return float(b[mini(b.size() - 1, int(b.size() * 0.95))]) if b.size() > 0 else 0.0


## Время кадра с открытой и закрытой избой, 14 м: среднее за n кадров после прогрева.
func _bench(n: int) -> Dictionary:
	var out := {}
	var states := [["день, изба закрыта", false, false], ["день, изба открыта", false, true],
		["ночь, изба закрыта", true, false], ["ночь, изба открыта", true, true]]
	var rid := get_viewport().get_viewport_rid()
	for st in states:
		_apply(st[1], st[2], 14.0)
		await _settle()
		var frame_ms := []
		var gpu := []
		var cpu := []
		var draws := []
		var prims := []
		var objs := []
		var last := Time.get_ticks_usec()
		for i in n:
			await get_tree().process_frame
			var now := Time.get_ticks_usec()
			frame_ms.append((now - last) / 1000.0)
			last = now
			gpu.append(RenderingServer.viewport_get_measured_render_time_gpu(rid))
			cpu.append(RenderingServer.viewport_get_measured_render_time_cpu(rid))
			draws.append(Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME))
			prims.append(Performance.get_monitor(Performance.RENDER_TOTAL_PRIMITIVES_IN_FRAME))
			objs.append(Performance.get_monitor(Performance.RENDER_TOTAL_OBJECTS_IN_FRAME))
		var row := {
			"кадров": n,
			"кадр_мс_среднее": snappedf(_mean(frame_ms), 0.001),
			"кадр_мс_95": snappedf(_p95(frame_ms), 0.001),
			"видеокарта_мс": snappedf(_mean(gpu), 0.001),
			"процессор_отрисовки_мс": snappedf(_mean(cpu), 0.001),
			"вызовов_отрисовки": roundi(_mean(draws)),
			"треугольников": roundi(_mean(prims)),
			"объектов": roundi(_mean(objs)),
		}
		out[st[0]] = row
		print("замер %s: кадр %.2f мс (95%% — %.2f), видеокарта %.2f мс, вызовов %d, треугольников %d" % [st[0],
			row["кадр_мс_среднее"], row["кадр_мс_95"], row["видеокарта_мс"], row["вызовов_отрисовки"], row["треугольников"]])
	return out


## Запись: лупа подходит к избе, изба открывается, лупа уходит — изба закрывается. Время — по кадрам записи.
func _run_movie(seconds: float) -> void:
	scripted = true
	hud.visible = false
	_apply(night, false, dist)
	btn_lupa.button_pressed = true
	var izba = cuts[0]
	var a := cam.unproject_position(izba.global_position + Vector3(-6.0, 0.0, 3.5))
	var b := cam.unproject_position(izba.global_position + Vector3(2.3, 2.2, -2.3))
	var c := cam.unproject_position(izba.global_position + Vector3(6.5, 0.0, 4.5))
	var t := 0.0
	while t < seconds:
		if t < 0.5:
			mouse = a
		elif t < 1.1:
			mouse = a.lerp(b, smoothstep(0.5, 1.1, t))
		elif t < 2.6:
			mouse = b
		elif t < 3.1:
			mouse = b.lerp(c, smoothstep(2.6, 3.1, t))
		else:
			mouse = c
		await get_tree().process_frame
		t += get_process_delta_time()
	get_tree().quit(0)
