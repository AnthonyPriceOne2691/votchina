extends SceneTree
# Проверка весов ветра (техарт, 30.11.2026): у деревьев и травы в GLB — третий и четвёртый UV (TEXCOORD_2 и _3),
# Godot кладёт их в CUSTOM0 = (sway, flutter, phase, spare) — их читают шейдеры tree_wind и grass_wind.
# Что проверяем у каждой сетки:
# - CUSTOM0 есть и он RGBA_FLOAT (иначе шейдер читает нули — дерево стоит столбом);
# - sway, flutter, phase в 0…1;
# - sway растёт с высотой: у земли (ниже 3 % высоты) не больше 0,05 — корень не ездит; вверху больше, чем внизу;
# - у дерева с листвой есть дрожь (flutter > 0,15 хотя бы у 10 % вершин: у хвои 0,35–0,45, у листвы до 1);
#   у дерева выше 3 м у земли ствол — там дрожи нет (у куста комья лежат у самой земли и дрожат — так и надо).
# Для файлов в res:// — ещё и сцена после импорта, как её берёт окно: CUSTOM0 пережил сжатие (столько же весов),
# материал — ShaderMaterial на шейдере ветра (tree_wind у tree_*, grass_wind у grass_*): забытая строка материала
# в .import — дерево стоит столбом.
# Листовые карточки (с 02.12): CUSTOM0.w — метка карточки (0 или 1), шейдер режет по альфе листа только их.
# У каждой сетки дерева: метка только 0 или 1; вершины карточек лежат в блоке карточек листа (строки с CARD_ROW0),
# остальные — там, где альфа листа 255 (кора без дыр, нет «карточки без метки» — сплошной плиты); у лиственных летом
# карточек не меньше 10 % вершин, у сосны и ели их нет. У листа bark_col.png есть альфа, у полос над блоком она
# 255, в блоке есть просветы. Материал дерева — с поправкой alpha_mip_k от 0 до 1.
# Вырез — только там, где есть карточки (техарт, 02.12): у сетки с карточками шейдер режет (ALPHA, порог, alpha to
# coverage или discard в коде, который остался после #include и #ifdef) и читает метку CUSTOM0.w — иначе карточки
# стоят сплошными плитами; у сетки без карточек шейдер не режет — на Apple GPU вырез выключает отсев невидимого (HSR),
# и хвойные платили бы за то, чего у них нет. Варианты — tree_wind.gdshader (с вырезом) и tree_wind_solid.gdshader.
# Сама проверка сперва пробует сломанное и обязана сказать «мимо» (иначе ослепла, код 1): sway наоборот — 1 у
# земли; CUSTOM0 нет; метка карточки сорвана (вершины в блоке карточек без метки); метка 0,5; лист без альфы;
# хвойное на шейдере с вырезом; карточки на шейдере без выреза (шейдеры — настоящие, из res://art/shaders).
# Запуск: game/godot.sh tool res://art/tools/check_wind.gd [файлы .glb]
#   без файлов — все tree_*.glb и grass_*.glb из res://art/models; путь вне res:// — как есть (проба из Blender).
# Печатает CHECK_WIND {…}; ошибка — код 1.

const LOW_FRAC := 0.03
const LOW_SWAY_MAX := 0.05
const LEAF_MIN := 0.15
const TRUNK_TREE_M := 3.0
const SHEET := "res://art/models/tex/bark_col.png"
const CARD_ROW0 := 1536              # первая строка блока карточек (art/blender/vbark.py CARD_ROW0)
const CARD_SHARE := 0.1              # у лиственных летом вершин карточек не меньше
const ShaderPre := preload("res://art/tools/shader_pre.gd")
const CUT_SHADER := "res://art/shaders/tree_wind.gdshader"          # с вырезом карточек
const SOLID_SHADER := "res://art/shaders/tree_wind_solid.gdshader"  # без выреза — хвойные


func _glbs(args: PackedStringArray) -> PackedStringArray:
	if args.size() > 0:
		return args
	var out := PackedStringArray()
	var dir := DirAccess.open("res://art/models")
	if dir == null:
		return out
	for f in dir.get_files():
		if f.ends_with(".glb") and (f.begins_with("tree_") or f.begins_with("grass_")):
			out.append("res://art/models/" + f)
	return out


# Сетки файла глазами разборщика glTF Godot — тот же код, что у импорта, без видеокарты.
func _surfaces(path: String) -> Array:
	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	var real := ProjectSettings.globalize_path(path) if path.begins_with("res://") else path
	var err := doc.append_from_file(real, state)
	if err != OK:
		return [{"error": "не прочитался: код %d" % err}]
	var out := []
	for gm in state.get_meshes():
		var im: ImporterMesh = gm.mesh
		for s in im.get_surface_count():
			out.append({"name": im.get_surface_name(s), "format": im.get_surface_format(s),
				"arrays": im.get_surface_arrays(s)})
	return out


# Ответ — список того, что не так; пусто — в порядке. leafy — ждём дрожь листвы.
func _judge(fmt: int, arrays: Array, leafy: bool) -> Array:
	var bad := []
	var cf := (fmt >> Mesh.ARRAY_FORMAT_CUSTOM0_SHIFT) & Mesh.ARRAY_FORMAT_CUSTOM_MASK
	var custom = arrays[Mesh.ARRAY_CUSTOM0]
	# у ImporterMesh в формате только биты вида CUSTOM0 (бита «массив есть» нет) — смотрим на сам массив
	if custom == null or cf != Mesh.ARRAY_CUSTOM_RGBA_FLOAT:
		bad.append("нет CUSTOM0 RGBA_FLOAT (формат %d)" % cf)
		return bad
	var w: PackedFloat32Array = custom
	var v: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
	if w.size() != v.size() * 4:
		bad.append("весов %d на %d вершин" % [w.size() / 4, v.size()])
		return bad
	var y0 := INF
	var y1 := -INF
	for p in v:
		y0 = minf(y0, p.y)
		y1 = maxf(y1, p.y)
	var h := maxf(y1 - y0, 1e-6)
	var low_max := 0.0
	var low_flutter := 0.0
	var sum_lo := 0.0
	var n_lo := 0
	var sum_hi := 0.0
	var n_hi := 0
	var leafy_n := 0
	var out_of_range := 0
	for i in v.size():
		var sway := w[i * 4]
		var flutter := w[i * 4 + 1]
		var phase := w[i * 4 + 2]
		if sway < -1e-4 or sway > 1.0001 or flutter < -1e-4 or flutter > 1.0001 or phase < -1e-4 or phase > 1.0001:
			out_of_range += 1
		var f := (v[i].y - y0) / h
		if f < LOW_FRAC:
			low_max = maxf(low_max, sway)
			low_flutter = maxf(low_flutter, flutter)
		if f < 0.33:
			sum_lo += sway
			n_lo += 1
		elif f > 0.66:
			sum_hi += sway
			n_hi += 1
		if flutter > LEAF_MIN:
			leafy_n += 1
	if out_of_range > 0:
		bad.append("вне 0…1: %d вершин" % out_of_range)
	if low_max > LOW_SWAY_MAX:
		bad.append("у земли sway до %.3f (корень ездит)" % low_max)
	if n_lo > 0 and n_hi > 0 and sum_hi / n_hi <= sum_lo / n_lo:
		bad.append("sway вверху %.3f не больше, чем внизу %.3f" % [sum_hi / n_hi, sum_lo / n_lo])
	if leafy and leafy_n < 0.1 * v.size():
		bad.append("дрожь листвы у %d из %d вершин" % [leafy_n, v.size()])
	if h > TRUNK_TREE_M and low_flutter > 0.5:
		bad.append("у земли дрожь %.2f" % low_flutter)
	return bad


# Метки карточек и альфа листа: что не так (пусто — в порядке). expect: 1 — карточки нужны, 0 — их быть не должно,
# -1 — как есть (зимой). row0 — первая строка блока карточек в img.
func _cards(arrays: Array, img: Image, expect: int, row0: int) -> Array:
	var bad := []
	if img == null or not img.detect_alpha() or img.get_format() != Image.FORMAT_RGBA8:
		return ["у листа нет альфы — карточки не режутся"]
	var custom = arrays[Mesh.ARRAY_CUSTOM0]
	var uv = arrays[Mesh.ARRAY_TEX_UV]
	if custom == null or uv == null:
		return ["нет весов или развёртки"]
	var w: PackedFloat32Array = custom
	var uvs: PackedVector2Array = uv
	var n_card := 0
	var odd := 0
	var hole := 0
	var stray := 0
	var iw := img.get_width()
	var ih := img.get_height()
	for i in uvs.size():
		var c := w[i * 4 + 3]
		var x := int(fposmod(uvs[i].x, 1.0) * iw) % iw
		var y := int(fposmod(uvs[i].y, 1.0) * ih) % ih
		if absf(c - 1.0) < 1e-3:
			n_card += 1
			if y < row0:
				stray += 1
		elif absf(c) < 1e-3:
			if y >= row0 or img.get_pixel(x, y).a < 0.999:
				hole += 1
		else:
			odd += 1
	if odd > 0:
		bad.append("метка карточки не 0 и не 1: %d вершин" % odd)
	if hole > 0:
		bad.append("вершин без метки там, где у листа просветы: %d (дыры в коре или карточка без метки)" % hole)
	if stray > 0:
		bad.append("вершин карточек вне блока карточек: %d" % stray)
	if expect == 1 and n_card < CARD_SHARE * uvs.size():
		bad.append("карточек %d из %d вершин — у лиственного летом мало" % [n_card, uvs.size()])
	if expect == 0 and n_card > 0:
		bad.append("у хвойного %d вершин карточек" % n_card)
	return bad


# Есть ли у сетки карточки: метка CUSTOM0.w больше 0,5 хоть у одной вершины.
func _has_cards(custom) -> bool:
	if custom == null:
		return false
	var w: PackedFloat32Array = custom
	for i in range(3, w.size(), 4):
		if w[i] > 0.5:
			return true
	return false


# Вырез — только там, где карточки. code — исходник шейдера, как в файле: #include и #ifdef раскрываем, как Godot.
func _judge_cut(name: String, cards: bool, code: String) -> Array:
	var bad := []
	var sc := ShaderPre.scan(code)
	for d in sc["unknown"]:
		bad.append("%s: директиву «%s» разбор не знает" % [name, d])
	var act: String = sc["active"]
	act = RegEx.create_from_string("(?s)/\\*.*?\\*/").sub(act, "", true)
	act = RegEx.create_from_string("//[^\\n]*").sub(act, "", true)
	var cuts := RegEx.create_from_string("\\b(ALPHA|ALPHA_SCISSOR_THRESHOLD|ALPHA_HASH_SCALE|ALPHA_ANTIALIASING_EDGE"
			+ "|discard|alpha_to_coverage|alpha_to_coverage_and_one)\\b").search(act) != null
	if cards and not cuts:
		bad.append("%s: карточки есть, а шейдер не режет — плиты вместо листьев" % name)
	elif cards and not RegEx.create_from_string("\\bv_card\\s*=\\s*w\\.w\\b").search(act):
		bad.append("%s: шейдер режет не по метке карточки (CUSTOM0.w)" % name)
	elif not cards and cuts:
		bad.append("%s: карточек нет, а шейдер режет — на Apple GPU вырез выключает отсев невидимого" % name)
	return bad


# Лист: альфа есть, над блоком карточек она 255 (через 4 точки), в блоке есть просветы.
func _sheet(img: Image, row0: int) -> Array:
	if img == null or not img.detect_alpha() or img.get_format() != Image.FORMAT_RGBA8:
		return ["у листа нет альфы"]
	var bad := []
	var low := 0
	for y in range(0, row0, 4):
		for x in range(0, img.get_width(), 4):
			if img.get_pixel(x, y).a < 0.999:
				low += 1
	if low > 0:
		bad.append("над блоком карточек альфа меньше 1 в %d точках (через 4)" % low)
	var clear := 0
	for y in range(row0, img.get_height(), 2):
		for x in range(0, img.get_width(), 2):
			if img.get_pixel(x, y).a < 0.5:
				clear += 1
	if clear == 0:
		bad.append("в блоке карточек нет просветов")
	return bad


# Сетка для подсадок: 4 вершины коры (верх листа) и остальные в блоке карточек (низ), метки flags.
func _card_arrays(flags: Array) -> Array:
	var arr := []
	arr.resize(Mesh.ARRAY_MAX)
	var w := PackedFloat32Array()
	var uv := PackedVector2Array()
	for i in flags.size():
		w.append_array(PackedFloat32Array([0.1, 0.0, 0.0, flags[i]]))
		uv.append(Vector2(0.3, 0.25) if i < 4 else Vector2(0.3, 0.8))
	arr[Mesh.ARRAY_CUSTOM0] = w
	arr[Mesh.ARRAY_TEX_UV] = uv
	return arr


# Подсадки: сломанные веса — проверка обязана сказать «мимо».
func _self_test() -> Array:
	var v := PackedVector3Array([Vector3(0, 0, 0), Vector3(0, 1, 0), Vector3(0, 2, 0), Vector3(0, 3, 0)])
	var good := PackedFloat32Array([0, 0, 0.1, 0, 0.33, 0, 0.2, 0, 0.67, 1, 0.3, 0, 1, 1, 0.4, 0])
	var flipped := PackedFloat32Array([1, 0, 0.1, 0, 0.67, 0, 0.2, 0, 0.33, 1, 0.3, 0, 0, 1, 0.4, 0])
	var fmt := Mesh.ARRAY_FORMAT_VERTEX | Mesh.ARRAY_FORMAT_CUSTOM0 \
		| (Mesh.ARRAY_CUSTOM_RGBA_FLOAT << Mesh.ARRAY_FORMAT_CUSTOM0_SHIFT)
	var arr := []
	arr.resize(Mesh.ARRAY_MAX)
	arr[Mesh.ARRAY_VERTEX] = v
	var blind := []
	arr[Mesh.ARRAY_CUSTOM0] = good
	if not _judge(fmt, arr, false).is_empty():
		blind.append("годные веса названы негодными: " + str(_judge(fmt, arr, false)))
	arr[Mesh.ARRAY_CUSTOM0] = flipped
	if _judge(fmt, arr, false).is_empty():
		blind.append("sway наоборот не пойман")
	arr[Mesh.ARRAY_CUSTOM0] = null
	if _judge(Mesh.ARRAY_FORMAT_VERTEX, arr, false).is_empty():
		blind.append("пропавший CUSTOM0 не пойман")
	# лист 8×8: верх — кора (альфа 1), низ с 4-й строки — блок карточек (альфа 0)
	var img := Image.create(8, 8, false, Image.FORMAT_RGBA8)
	img.fill(Color(0.8, 0.8, 0.8, 1.0))
	img.fill_rect(Rect2i(0, 4, 8, 4), Color(0.8, 0.8, 0.8, 0.0))
	var cards_ok := _cards(_card_arrays([0, 0, 0, 0, 1, 1, 1]), img, 1, 4)
	if not cards_ok.is_empty():
		blind.append("годные карточки названы негодными: " + str(cards_ok))
	if not _sheet(img, 4).is_empty():
		blind.append("годный лист назван негодным: " + str(_sheet(img, 4)))
	if _cards(_card_arrays([0, 0, 0, 0, 0, 0, 0]), img, -1, 4).is_empty():
		blind.append("сорванная метка карточки не поймана")
	if _cards(_card_arrays([0, 0, 0, 0, 0.5, 1, 1]), img, -1, 4).is_empty():
		blind.append("метка 0,5 не поймана")
	var rgb := img.duplicate() as Image
	rgb.convert(Image.FORMAT_RGB8)
	if _cards(_card_arrays([0, 0, 0, 0, 1, 1, 1]), rgb, 1, 4).is_empty() or _sheet(rgb, 4).is_empty():
		blind.append("лист без альфы не пойман")
	# вырез и карточки — на настоящих шейдерах
	var cut := load(CUT_SHADER) as Shader
	var solid := load(SOLID_SHADER) as Shader
	if cut == null or solid == null:
		blind.append("нет шейдеров деревьев: %s, %s" % [CUT_SHADER, SOLID_SHADER])
		return blind
	if not _judge_cut("проба", true, cut.code).is_empty():
		blind.append("годный вырез у карточек назван негодным: " + str(_judge_cut("проба", true, cut.code)))
	if not _judge_cut("проба", false, solid.code).is_empty():
		blind.append("хвойное без выреза названо негодным: " + str(_judge_cut("проба", false, solid.code)))
	if _judge_cut("проба", false, cut.code).is_empty():
		blind.append("хвойное на шейдере с вырезом не поймано")
	if _judge_cut("проба", true, solid.code).is_empty():
		blind.append("карточки на шейдере без выреза не пойманы")
	return blind


# Сцена после импорта: что не так (пусто — в порядке).
func _imported(path: String) -> Array:
	var bad := []
	var scene := load(path) as PackedScene
	if scene == null:
		return ["импорт не загрузился"]
	var grass := path.get_file().begins_with("grass_")
	var want := ["res://art/shaders/grass_wind.gdshader"] if grass else [CUT_SHADER, SOLID_SHADER]
	var root := scene.instantiate()
	var meshes := []
	_walk(root, meshes)
	if meshes.is_empty():
		bad.append("в сцене нет сеток")
	for mi in meshes:
		var mesh: Mesh = mi.mesh
		for s in mesh.get_surface_count():
			var arr := mesh.surface_get_arrays(s)
			var custom = arr[Mesh.ARRAY_CUSTOM0]
			var nv := (arr[Mesh.ARRAY_VERTEX] as PackedVector3Array).size()
			if custom == null or (custom as PackedFloat32Array).size() != nv * 4:
				bad.append("%s: после импорта нет CUSTOM0 на %d вершин" % [mi.name, nv])
			var mat := mesh.surface_get_material(s)
			if mi.get_surface_override_material(s) != null:
				mat = mi.get_surface_override_material(s)
			var sm := mat as ShaderMaterial
			if sm == null or sm.shader == null or not sm.shader.resource_path in want:
				bad.append("%s: материал не на %s (%s)" % [mi.name, " или ".join(want),
						mat.resource_path if mat else "нет"])
			elif not grass:
				var k = sm.get_shader_parameter("alpha_mip_k")
				if k == null or float(k) < 0.0 or float(k) > 1.0:
					bad.append("%s: alpha_mip_k %s — нужна поправка от 0 до 1" % [mi.name, str(k)])
				bad.append_array(_judge_cut(String(mi.name), _has_cards(custom), sm.shader.code))
	root.free()
	return bad


func _walk(n: Node, out: Array) -> void:
	if n is MeshInstance3D:
		out.append(n)
	for c in n.get_children():
		_walk(c, out)


func _init() -> void:
	var blind := _self_test()
	if not blind.is_empty():
		push_error("проверка ветра ослепла: " + "; ".join(blind))
		quit(1)
		return
	var files := _glbs(OS.get_cmdline_user_args())
	var report := {"self_test": "ловит", "files": {}}
	var failed := false
	var sheet: Image = null
	if FileAccess.file_exists(SHEET):
		sheet = Image.load_from_file(ProjectSettings.globalize_path(SHEET))
	var sb := _sheet(sheet, CARD_ROW0)
	report["лист"] = "в порядке" if sb.is_empty() else sb
	failed = failed or not sb.is_empty()
	for path in files:
		var per := []
		for s in _surfaces(path):
			if s.has("error"):
				per.append({"bad": [s["error"]]})
				failed = true
				continue
			var name: String = s["name"]
			var leafy := not (name.contains("bare") or name.contains("trunk") or name.contains("winter"))
			var bad := _judge(s["format"], s["arrays"], leafy and path.get_file().begins_with("tree_"))
			var fn := path.get_file()
			if fn.begins_with("tree_"):
				var expect := -1
				if fn.begins_with("tree_pine") or fn.begins_with("tree_spruce"):
					expect = 0
				elif not fn.contains("winter"):
					expect = 1
				bad.append_array(_cards(s["arrays"], sheet, expect, CARD_ROW0))
			var w: PackedFloat32Array = s["arrays"][Mesh.ARRAY_CUSTOM0] if s["arrays"][Mesh.ARRAY_CUSTOM0] != null else PackedFloat32Array()
			per.append({"surface": name, "vertices": (s["arrays"][Mesh.ARRAY_VERTEX] as PackedVector3Array).size(),
				"sway_max": snappedf(_max_of(w, 0), 0.001), "flutter_max": snappedf(_max_of(w, 1), 0.001),
				"bad": bad})
			failed = failed or not bad.is_empty()
		if path.begins_with("res://"):
			var ib := _imported(path)
			per.append({"imported": "в порядке" if ib.is_empty() else "мимо", "bad": ib})
			failed = failed or not ib.is_empty()
		report["files"][path.get_file()] = per
	if files.is_empty():
		report["note"] = "деревьев и травы с ветром в res://art/models пока нет"
	print("CHECK_WIND " + JSON.stringify(report))
	if failed:
		push_error("веса ветра не в порядке — см. CHECK_WIND")
	quit(1 if failed else 0)


func _max_of(w: PackedFloat32Array, k: int) -> float:
	var m := 0.0
	for i in range(k, w.size(), 4):
		m = maxf(m, w[i])
	return m
