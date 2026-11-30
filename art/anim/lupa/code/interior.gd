extends Node3D
## Убранство постройки под лупой (проба аниматора, 30.11.2026). Модель — art/anim/out/interior/int_izba_s1.glb
## (делает субагент убранства); пока её нет — заглушки-коробки в размерах art/anim/anchors.py.
## Из модели берутся точки людей <поза>_<место>_<N> (anchors.py: sit_bench_1, eat_table_1, spin_bench_1,
## sleep_bench_1, sleep_polati_1 …) и пустые узлы света light_stove_mouth, light_luchina.
## Убранство рисуется только у открытой постройки: закрыта — узел скрыт, свет выключен.

const Mats := preload("res://code/lupa_materials.gd")
const Clock := preload("res://code/clock.gd")
const FLOOR_Y := 0.45   # пол заглушки — на уровне порога (json стадий избы: door.center.y = 0,468)
const LAMPS := {
	# огонь в устье печи: днём печь топится (разведка 8–01), ночью тлеет и греет
	"light_stove_mouth": {"color": Color(1.0, 0.56, 0.26), "energy": 2.2, "range": 3.6, "day": 0.8, "flame": 0.07,
		"at": Vector3(-2.12, 1.05, 1.0)},
	# лучина в светце: свет лучины #FFC870 (визуальный стиль §4); днём не горит
	"light_luchina": {"color": Color(1.0, 0.784, 0.439), "energy": 1.2, "range": 2.8, "day": 0.0, "flame": 0.022,
		"at": Vector3(0.62, 1.62, -1.15)},
}
# ручная ноша позы — сетка в GLB поз на кости RightHand (anchors.py, HAND_PROPS)
const HAND_PROP := {"eat": "prop_spoon", "spin": "prop_spindle"}
# кто дома для пробы (до ядра, этап 2): днём прядут, едят, сидят; ночью спят, одна прядёт при лучине
const DAY_PEOPLE := ["spin_bench_1", "eat_table_1", "sit_bench_1"]
# sleep_bench_1, а не sleep_bench_2 — до 30.11: спящий уходил головой в пряху (разбор кадров ведущего). Какие места
# нельзя занять разом, говорит убранство: places_exclusive в его JSON (объёмы настоящих поз пересекаются)
const NIGHT_PEOPLE := ["spin_bench_1", "sleep_bench_2", "sleep_polati_1"]

var source := ""
var anchors := {}
var points := {}
var lamps := {}
var flames := {}
var people: Array[Node3D] = []
var cut_meshes: Array[MeshInstance3D] = []   # убранство под вырезом (без людей и огня)
var level := 0.0
var night := false
var lamps_off := false   # проверка света (main.gd --light): огонь погашен, всё остальное как было
var exclusive := {}      # место -> места, которые с ним разом не занять (places_exclusive из JSON убранства)
var noise := FastNoiseLite.new()
var _mats := {}


func build(glb_path: String) -> void:
	noise.frequency = 1.0
	if glb_path != "" and ResourceLoader.exists(glb_path):
		var inst := (load(glb_path) as PackedScene).instantiate()
		add_child(inst)
		source = glb_path
	else:
		_placeholders()
		source = "заглушки"
	Mats.apply_to(self)   # те же шейдеры: потолок срезан, ближняя половина выше 1,3 м — на просвет
	for n in find_children("*", "MeshInstance3D", true, false):
		cut_meshes.append(n as MeshInstance3D)
		if String(n.name).contains("soot"):   # копоть — оболочка 5 мм на брёвнах, тень ей не нужна (izba_interior.py)
			(n as MeshInstance3D).cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_collect()
	_read_exclusive(glb_path.get_basename() + ".json")
	_make_lamps()
	print("убранство: %s; точки людей: %s; точки света из модели: %s" % [source,
		", ".join(PackedStringArray(anchors.keys())), ", ".join(PackedStringArray(points.keys()))])


func set_open(e: float) -> void:
	level = e
	visible = e > 0.001


## Подсадка проверки света: огонь без тени обязан пройти сквозь стены (main.gd --light).
func set_shadows(on: bool) -> void:
	for nm in lamps:
		(lamps[nm] as OmniLight3D).shadow_enabled = on


func _read_exclusive(path: String) -> void:
	if not FileAccess.file_exists(path):
		return
	var d = JSON.parse_string(FileAccess.get_file_as_string(path))
	if typeof(d) != TYPE_DICTIONARY:
		return
	for pair in (d as Dictionary).get("places_exclusive", []):
		for k in 2:
			var a := String(pair[k])
			var b := String(pair[1 - k])
			if not exclusive.has(a):
				exclusive[a] = []
			(exclusive[a] as Array).append(b)


## Пары мест набора, которые разом не занять: объёмы поз пересекаются (§16, правило 1). Пусто — набор годится.
func clashes(names: Array) -> Array:
	var out: Array = []
	for i in names.size():
		for j in range(i + 1, names.size()):
			if (exclusive.get(names[i], []) as Array).has(names[j]):
				out.append([names[i], names[j]])
	return out


func place_people(is_night: bool, man: PackedScene, poses: PackedScene) -> void:
	var bad := clashes(NIGHT_PEOPLE if is_night else DAY_PEOPLE)
	if not bad.is_empty():
		push_error("лупа: в наборе людей места, которые разом не занять: %s" % str(bad))
	night = is_night
	for p in people:
		p.queue_free()
	people.clear()
	for nm in (NIGHT_PEOPLE if is_night else DAY_PEOPLE):
		if not anchors.has(nm):
			continue
		var pose: String = String(nm).split("_")[0]
		var who := _person(pose, String(nm), man, poses)
		if who == null:
			continue
		add_child(who)
		who.global_transform = (anchors[nm] as Node3D).global_transform.orthonormalized()
		people.append(who)


func _process(_delta: float) -> void:
	if not visible:
		return
	var t: float = Clock.time
	var i := 0
	for nm in lamps:
		var cfg: Dictionary = LAMPS[nm]
		var on: float = 1.0 if night else float(cfg["day"])
		var k := 1.0 + 0.12 * noise.get_noise_1d(t * 6.0 + i * 37.0) + 0.06 * noise.get_noise_1d(t * 17.0 + i * 91.0)
		var lamp: OmniLight3D = lamps[nm]
		lamp.light_energy = float(cfg["energy"]) * on * level * k
		lamp.visible = not lamps_off and on > 0.0 and level > 0.001
		var f: MeshInstance3D = flames[nm]
		f.visible = on > 0.0
		(f.material_override as StandardMaterial3D).emission_energy_multiplier = 4.0 * k
		i += 1


func _person(pose: String, spot: String, man: PackedScene, poses: PackedScene) -> Node3D:
	for scene in [poses, man]:
		if scene == null:
			continue
		var inst := (scene as PackedScene).instantiate() as Node3D
		var ap := _player(inst)
		var clip := _clip(ap, pose)
		if clip == "" and pose != "sleep" and scene == man:
			clip = _clip(ap, "stand")      # поз ещё нет — стоит у своего места
		if clip == "":
			inst.free()
			continue
		# из ноши видна только ручная ноша этой позы (anchors.py, HAND_PROPS): ложка за едой, веретено за пряжей
		var keep: String = HAND_PROP.get(pose, "")
		for n in inst.find_children("prop_*", "MeshInstance3D", true, false):
			(n as Node3D).visible = String(n.name) == keep
		Mats.srgb_vcol(inst)
		ap.play(clip)
		# фаза клипа — от имени точки, а не случайная: снимок повторяется
		ap.seek(float(absi(hash(spot)) % 1000) / 1000.0 * ap.current_animation_length, true)
		ap.speed_scale = 0.0 if Clock.frozen else 1.0
		return inst
	return null


static func _player(n: Node) -> AnimationPlayer:
	var found := n.find_children("*", "AnimationPlayer", true, false)
	return found[0] as AnimationPlayer if found.size() > 0 else null


static func _clip(ap: AnimationPlayer, word: String) -> String:
	if ap == null:
		return ""
	for a in ap.get_animation_list():
		if String(a).to_lower().contains(word):
			return String(a)
	return ""


func _collect() -> void:
	var re := RegEx.create_from_string("^(sit|eat|spin|sleep)_(bench|table|polati)_\\d+$")
	for n in find_children("*", "Node3D", true, false):
		var nm := String(n.name)
		if re.search(nm) != null:
			anchors[nm] = n
		elif LAMPS.has(nm):
			points[nm] = n


func _make_lamps() -> void:
	for nm in LAMPS:
		var cfg: Dictionary = LAMPS[nm]
		var at: Vector3 = cfg["at"]
		if points.has(nm):
			at = to_local((points[nm] as Node3D).global_position)
		var lamp := OmniLight3D.new()
		lamp.light_color = cfg["color"]
		lamp.omni_range = cfg["range"]
		lamp.omni_attenuation = 1.4
		lamp.shadow_enabled = true          # без теней свет печи прошёл бы сквозь дальние стены на улицу
		lamp.position = at
		lamp.visible = false
		add_child(lamp)
		lamps[nm] = lamp
		var r: float = cfg["flame"]
		var s := SphereMesh.new()
		s.radius = r
		s.height = r * 2.6
		s.radial_segments = 12
		s.rings = 6
		var fm := StandardMaterial3D.new()
		fm.albedo_color = Color.BLACK
		fm.emission_enabled = true
		fm.emission = cfg["color"]
		fm.emission_energy_multiplier = 4.0
		var f := MeshInstance3D.new()
		f.mesh = s
		f.material_override = fm
		f.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		f.position = at
		add_child(f)
		flames[nm] = f


# Заглушки: печь-каменка в углу у входа (разведка 8–01), лавки вдоль стен, полати, стол, светец, кадки, горшки,
# ткацкий стан; точки людей — по договору anchors.py (оси точки: Y вверх, +Z — куда смотрит лицо).
func _placeholders() -> void:
	var y := FLOOR_Y
	_box(Vector3(5.6, 0.06, 5.6), Vector3(0.0, y - 0.03, 0.0), Color("#6E4E33"))             # пол из плах
	_box(Vector3(1.4, 1.5, 1.7), Vector3(-2.12, y + 0.75, 1.97), Color("#8E8170"))           # печь-каменка
	_box(Vector3(1.42, 0.05, 1.72), Vector3(-2.12, y + 1.52, 1.97), Color("#3A332C"))        # верх печи в копоти
	_box(Vector3(0.5, 0.4, 0.06), Vector3(-2.12, y + 0.6, 1.11), Color("#1A1410"))           # устье
	_box(Vector3(3.1, 0.07, 1.6), Vector3(1.25, y + 1.515, 2.0), Color("#8A6242"))           # полати
	_box(Vector3(0.42, 0.07, 3.9), Vector3(2.59, y + 0.415, -0.85), Color("#8A6242"))        # лавка у правой стены
	_box(Vector3(5.18, 0.07, 0.42), Vector3(-0.21, y + 0.415, -2.59), Color("#8A6242"))      # лавка у задней стены
	_box(Vector3(1.2, 0.05, 0.8), Vector3(1.5, y + 0.735, -1.78), Color("#94693F"))          # стол
	for dx in [-0.52, 0.52]:
		for dz in [-0.32, 0.32]:
			_box(Vector3(0.06, 0.71, 0.06), Vector3(1.5 + dx, y + 0.355, -1.78 + dz), Color("#7A5234"))
	_box(Vector3(0.04, 1.15, 0.04), Vector3(0.62, y + 0.6, -1.15), Color("#5A3E28"))         # светец
	_box(Vector3(0.26, 0.05, 0.26), Vector3(0.62, y + 0.025, -1.15), Color("#5A3E28"))
	_cyl(0.25, 0.5, Vector3(-2.4, y, 0.35), Color("#7A5234"))                              # кадки
	_cyl(0.18, 0.4, Vector3(-2.45, y, -0.25), Color("#7A5234"))
	_cyl(0.11, 0.18, Vector3(-1.62, y, 0.82), Color("#8C5A3C"))                            # горшки у печи
	_cyl(0.09, 0.15, Vector3(-1.88, y, 0.78), Color("#8C5A3C"))
	_box(Vector3(0.12, 1.3, 1.1), Vector3(-2.6, y + 0.65, -1.5), Color("#9A7450"))           # ткацкий стан
	_anchor("sit_bench_1", Vector3(2.38, y, 0.3), -90.0)
	_anchor("spin_bench_1", Vector3(2.38, y, -0.6), -90.0)
	_anchor("eat_table_1", Vector3(1.2, y, -2.38), 0.0)
	_anchor("eat_table_2", Vector3(1.8, y, -2.38), 0.0)
	_anchor("sleep_bench_1", Vector3(-1.5, y + 0.45, -2.59), -90.0)
	_anchor("sleep_polati_1", Vector3(1.2, y + 1.55, 2.0), 90.0)


func _mat(color: Color) -> StandardMaterial3D:
	var key := color.to_html()
	if not _mats.has(key):
		var m := StandardMaterial3D.new()
		m.albedo_color = color
		m.roughness = 0.9
		_mats[key] = m
	return _mats[key]


func _box(size: Vector3, center: Vector3, color: Color) -> void:
	var bm := BoxMesh.new()
	bm.size = size
	var mi := MeshInstance3D.new()
	mi.mesh = bm
	mi.material_override = _mat(color)
	mi.position = center
	add_child(mi)


func _cyl(r: float, h: float, base: Vector3, color: Color) -> void:
	var cm := CylinderMesh.new()
	cm.top_radius = r
	cm.bottom_radius = r * 0.9
	cm.height = h
	cm.radial_segments = 16
	var mi := MeshInstance3D.new()
	mi.mesh = cm
	mi.material_override = _mat(color)
	mi.position = base + Vector3(0.0, h * 0.5, 0.0)
	add_child(mi)


func _anchor(nm: String, at: Vector3, yaw_deg: float) -> void:
	var n := Node3D.new()
	n.name = nm
	n.position = at
	n.rotation_degrees = Vector3(0.0, yaw_deg, 0.0)
	add_child(n)
