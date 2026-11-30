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
# Сама проверка сперва пробует сломанные веса (sway наоборот — 1 у земли; CUSTOM0 нет) и обязана сказать «мимо»:
# не сказала — проверка ослепла, код 1.
# Запуск: game/godot.sh tool res://art/tools/check_wind.gd [файлы .glb]
#   без файлов — все tree_*.glb и grass_*.glb из res://art/models; путь вне res:// — как есть (проба из Blender).
# Печатает CHECK_WIND {…}; ошибка — код 1.

const LOW_FRAC := 0.03
const LOW_SWAY_MAX := 0.05
const LEAF_MIN := 0.15
const TRUNK_TREE_M := 3.0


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
	return blind


# Сцена после импорта: что не так (пусто — в порядке).
func _imported(path: String) -> Array:
	var bad := []
	var scene := load(path) as PackedScene
	if scene == null:
		return ["импорт не загрузился"]
	var want := "grass_wind" if path.get_file().begins_with("grass_") else "tree_wind"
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
			if sm == null or sm.shader == null or not sm.shader.resource_path.ends_with(want + ".gdshader"):
				bad.append("%s: материал не на %s (%s)" % [mi.name, want, mat.resource_path if mat else "нет"])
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
