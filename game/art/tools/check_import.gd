extends SceneTree
# Проверка импорта модели числами (техарт): сетки, вершины, треугольники, второй UV (номера кусков стройки),
# хранение цвета вершин (8 бит на канал или точнее), материал. Картинок не нужно.
# Запуск: game/godot.sh tool res://art/tools/check_import.gd [путь к модели, по умолчанию изба зерна 1]


func _init() -> void:
	var path := "res://art/models/bld_izba_s1.glb"
	var args := OS.get_cmdline_user_args()
	if args.size() > 0:
		path = args[0]
	var scene := load(path) as PackedScene
	if scene == null:
		push_error("не загрузилась модель " + path)
		quit(1)
		return
	var root := scene.instantiate()
	var found: Array = []
	_walk(root, found)
	var report := {"model": path, "mesh_instances": found.size(), "surfaces": []}
	for mi in found:
		var mesh: Mesh = mi.mesh
		for s in mesh.get_surface_count():
			var arr := mesh.surface_get_arrays(s)
			var verts: PackedVector3Array = arr[Mesh.ARRAY_VERTEX]
			var idx = arr[Mesh.ARRAY_INDEX]
			var cols = arr[Mesh.ARRAY_COLOR]
			var uv2 = arr[Mesh.ARRAY_TEX_UV2]
			var info := {
				"node": String(mi.name), "vertices": verts.size(),
				"triangles": (idx.size() / 3) if idx != null else verts.size() / 3,
				"has_color": cols != null and cols.size() > 0,
				"has_uv2": uv2 != null and uv2.size() > 0,
			}
			if mesh is ArrayMesh:
				var fmt: int = (mesh as ArrayMesh).surface_get_format(s)
				info["compressed"] = (fmt & Mesh.ARRAY_FLAG_COMPRESS_ATTRIBUTES) != 0
			if info["has_uv2"]:
				var lo := 1e9
				var hi := -1e9
				var off := 0.0
				var stake_verts := 0
				var stake_pieces := {}
				for t in uv2:
					lo = min(lo, t.x)
					hi = max(hi, t.x)
					off = max(off, abs(t.x - round(t.x)))
					if t.y < 0.5:           # колышек: UV2.y = 0 (у постоянных частей 1)
						stake_verts += 1
						stake_pieces[int(round(t.x))] = true
				info["piece_min"] = lo
				info["piece_max"] = hi
				info["piece_off_integer_max"] = off
				info["stake_vertices"] = stake_verts
				info["stake_pieces"] = stake_pieces.keys()
			if info["has_color"]:
				var on_255 := 0
				var total := 0
				var cmin := 1.0
				for c in cols:
					for v in [c.r, c.g, c.b]:
						total += 1
						if abs(v * 255.0 - round(v * 255.0)) < 0.0005:
							on_255 += 1
						cmin = min(cmin, v)
				info["color_on_8bit_grid"] = float(on_255) / max(total, 1)
				info["color_min"] = cmin
			var mat := mesh.surface_get_material(s)
			info["material"] = mat.resource_path if mat != null else ""
			report["surfaces"].append(info)
	print("CHECK_IMPORT " + JSON.stringify(report))
	root.free()
	quit(0)


func _walk(n: Node, out: Array) -> void:
	if n is MeshInstance3D:
		out.append(n)
	for c in n.get_children():
		_walk(c, out)
