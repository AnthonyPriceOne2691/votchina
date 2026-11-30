extends SceneTree
# Проверка материалов моделей (техарт, 30.11.2026): у каждой сетки каждого GLB в res://art/models материал —
# наш, из res://art/materials (подставлен в .import), а не встроенный из GLB. Встроенный материал рисуется «как-то»:
# без листа фактуры, без ветра, без выреза лупы, цвет вершин не раскодирован — и ошибки не видно.
# Ловушка, на которой это поймано: Godot при nodes/use_name_suffixes отрезает от имени материала «-vcol» и «_vcol»
# (подсказка импорта «цвет вершин»), и ключ в _subresources должен быть без них (mat_int_vcol → mat_int).
# Подсадка: --fault — сцена в памяти со встроенным материалом обязана дать «мимо» (иначе проверка ослепла).
# Запуск: game/godot.sh tool res://art/tools/check_materials.gd [--fault]
# Печатает CHECK_MATERIALS {…}; ошибка — код 1.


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
	if "--fault" in OS.get_cmdline_user_args():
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
