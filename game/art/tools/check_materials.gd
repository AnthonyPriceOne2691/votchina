extends SceneTree
# Проверка материалов моделей (техарт, 30.11.2026): у каждой сетки каждого GLB в res://art/models материал —
# наш, из res://art/materials (подставлен в .import), а не встроенный из GLB. Встроенный материал рисуется «как-то»:
# без листа фактуры, без ветра, без выреза лупы, цвет вершин не раскодирован — и ошибки не видно.
# Ловушка, на которой это поймано: Godot при nodes/use_name_suffixes отрезает от имени материала «-vcol» и «_vcol»
# (подсказка импорта «цвет вершин»), и ключ в _subresources должен быть без них (mat_int_vcol → mat_int).
# Листы JPEG в res://art/models/tex (техарт, 30.11): без прореживания цвета (4:4:4) — в цвете лежат данные (нормали
# x и y, доли нитей тканей), а 4:2:0 хранит цвет вполовину: нормали врут на 4–9°. Пишет их art/blender/woodtex.write_jpg;
# Blender save_render пишет 4:2:0. Исключение — цвет фото (PHOTO_420): там прореживание не видно.
# Подсадка: --fault — сцена в памяти со встроенным материалом и заголовок JPEG 4:2:0 обязаны дать «мимо» (иначе
# проверка ослепла).
# Запуск: game/godot.sh tool res://art/tools/check_materials.gd [--fault]
# Печатает CHECK_MATERIALS {…}; ошибка — код 1.


const TEX_DIR := "res://art/models/tex"
const PHOTO_420 := ["ground_col.jpg"]   # цвет фото: 4:2:0, как у источника


# Прореживание цвета JPEG по заголовку кадра (SOF): [[H, V] по каждому каналу]; пусто — заголовка нет.
func _jpeg_sampling(b: PackedByteArray) -> Array:
	if b.size() < 4 or b[0] != 0xFF or b[1] != 0xD8:
		return []
	var i := 2
	while i + 4 <= b.size():
		if b[i] != 0xFF:
			return []
		var m := b[i + 1]
		if m == 0xFF:
			i += 1
			continue
		var n := (b[i + 2] << 8) | b[i + 3]
		if m >= 0xC0 and m <= 0xCF and m != 0xC4 and m != 0xC8 and m != 0xCC:
			var out := []
			for k in b[i + 9]:
				var s := b[i + 11 + 3 * k]
				out.append([s >> 4, s & 15])
			return out
		i += 2 + n
	return []


# Что не так с листом JPEG: пустая строка — в порядке.
func _judge_jpeg(name: String, b: PackedByteArray) -> String:
	var smp := _jpeg_sampling(b)
	if smp.is_empty():
		return "заголовок JPEG не найден"
	for c in smp:
		if c != smp[0] and name not in PHOTO_420:
			return "прореживание цвета %s — нужен 4:4:4 (art/blender/woodtex.write_jpg)" % str(smp)
	return ""


func _walk(n: Node, out: Array) -> void:
	if n is MeshInstance3D:
		out.append(n)
	for c in n.get_children():
		_walk(c, out)


# Что не так у сцены: список строк.
func _judge(scene: PackedScene) -> Array:
	var bad := []
	var root := scene.instantiate()
	var meshes := []
	_walk(root, meshes)
	for mi in meshes:
		var mesh: Mesh = mi.mesh
		for s in mesh.get_surface_count():
			var mat: Material = mi.get_surface_override_material(s)
			if mat == null:
				mat = mesh.surface_get_material(s)
			var path := mat.resource_path if mat else ""
			if not path.begins_with("res://art/materials/"):
				bad.append("%s/%d: %s" % [mi.name, s, path if path != "" else "без материала"])
	root.free()
	return bad


func _init() -> void:
	var report := {}
	var failed := false
	var dir := DirAccess.open("res://art/models")
	for f in dir.get_files():
		if not f.ends_with(".glb"):
			continue
		var sc := load("res://art/models/" + f) as PackedScene
		if sc == null:
			report[f] = ["не загрузилась"]
			failed = true
			continue
		var bad := _judge(sc)
		report[f] = "в порядке" if bad.is_empty() else bad
		failed = failed or not bad.is_empty()
	var jpg := {}
	for f in DirAccess.open(TEX_DIR).get_files():
		if f.ends_with(".jpg") or f.ends_with(".jpeg"):
			var why := _judge_jpeg(f, FileAccess.get_file_as_bytes(TEX_DIR + "/" + f))
			jpg[f] = "в порядке" if why == "" else why
			failed = failed or why != ""
	report["листы JPEG"] = jpg
	if "--fault" in OS.get_cmdline_user_args():
		# заголовок JPEG 4:2:0: яркость 2×2, цвет 1×1 — как пишет Blender save_render
		var hdr := PackedByteArray([0xFF, 0xD8, 0xFF, 0xC0, 0x00, 0x11, 0x08, 0x00, 0x10, 0x00, 0x10, 0x03,
			0x01, 0x22, 0x00, 0x02, 0x11, 0x01, 0x03, 0x11, 0x01])
		var why := _judge_jpeg("подсадка_nrm.jpg", hdr)
		report["подсадка JPEG"] = why
		if why == "":
			push_error("проверка листов JPEG ослепла: 4:2:0 не пойман")
		# сцена в памяти с материалом не из res://art/materials — как GLB без подмены
		var mi := MeshInstance3D.new()
		var bm := BoxMesh.new()
		bm.material = StandardMaterial3D.new()
		mi.mesh = bm
		var holder := Node3D.new()
		holder.add_child(mi)
		mi.owner = holder
		var ps := PackedScene.new()
		ps.pack(holder)
		holder.free()
		var bad := _judge(ps)
		report["подсадка"] = bad
		failed = true
		if bad.is_empty():
			push_error("проверка материалов ослепла: встроенный материал не пойман")
	print("CHECK_MATERIALS " + JSON.stringify(report))
	if failed:
		push_error("материалы моделей не в порядке — см. CHECK_MATERIALS")
	quit(1 if failed else 0)
