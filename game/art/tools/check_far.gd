extends SceneTree
# Проверка дальних уровней построек (техарт, 02.12.2026; заявка «дальние уровни изб и теней»): то, что положил
# art/blender/far_lod.py в res://art/models, Godot взял так, как задумано.
# По каждой готовой постройке <имя>_done.glb:
# - материал wood_done.tres; треугольников столько же, сколько у сетки стройки без колышков; колышков нет;
# - есть уровни детализации (meshes/generate_lods), и каждый следующий легче; есть сетка тени для глубины
#   (meshes/create_shadow_meshes) с теми же уровнями;
# - шейдер — без discard, без правки вершин, без прозрачности, с отсечением задних граней. Иначе Godot не пустит её
#   в общий простой материал глубины и теней, и выигрыша нет. Код читается с раскрытыми #include и #ifdef (shader_pre.gd).
# По каждой сетке по кускам (шейдер wood_build: стройка, кучи, запас амбара, бревно-ноша) — уровней детализации и сетки
# тени нет: Godot при упрощении склеил бы места и куски (так было у штабелей запаса амбара, найдено 02.12).
# Оболочка тени <имя>_shadow.glb (пока только пробы, far_lod.py --shadow) — если лежит: материал shadow_only.tres,
# замкнута (по каждому ребру треугольников в одну сторону столько же, сколько в другую — свет не идёт сквозь закрытое),
# верх — на коньке готовой, не ниже 5 см.
# Подсадки (--fault; каждая обязана дать «мимо», иначе проверка ослепла, и прогон падает):
# - сетка без уровней и без сетки тени;
# - готовая, взятая как сетка по кускам (у неё уровни есть);
# - шейдер стройки (у него discard и правка вершин);
# - материал стройки на готовой;
# - потерянный треугольник;
# - у оболочки, если она есть, — снятый треугольник и верх на метр ниже.
# Запуск: game/godot.sh tool res://art/tools/check_far.gd [--fault]
# Печатает CHECK_FAR {…}; ошибка — код 1.

const ShaderPre := preload("res://art/tools/shader_pre.gd")
const MODELS := "res://art/models"
const DONE_MAT := "res://art/materials/wood_done.tres"
const SHADOW_MAT := "res://art/materials/shadow_only.tres"
const PIECE_SHADERS := ["res://art/shaders/wood_build.gdshader", "res://art/shaders/wood_build_lupa.gdshader"]
const TOP_TOL := 0.05   # м: верх оболочки тени ниже конька готовой не больше чем на столько
# Для отчёта: с какой дальности Godot берёт уровень. Он берёт уровень, когда его ошибка на экране меньше порога
# (rendering/mesh_lod/lod_change/threshold_pixels, по умолчанию 1 пиксель): дальность = ошибка × фокус в пикселях,
# фокус = высота экрана / (2·tg(угол/2)); камера игры — 30° по вертикали (CameraRig.FovDegrees), экран Air 13" — 1664 точки.
const FOCUS_PX := 1664.0 / (2.0 * 0.2679492)


func _walk(n: Node, out: Array) -> void:
	if n is MeshInstance3D:
		out.append(n)
	for c in n.get_children():
		_walk(c, out)


# Все поверхности сцены: [[сетка, номер поверхности, материал], …]; пусто — не загрузилась (и строка в bad).
func _surfaces(path: String, bad: Array) -> Array:
	var scene := load(path) as PackedScene
	if scene == null:
		bad.append("%s: не загрузилась" % path)
		return []
	var root := scene.instantiate()
	var found := []
	_walk(root, found)
	var out := []
	for mi: MeshInstance3D in found:
		for s in mi.mesh.get_surface_count():
			var mat: Material = mi.get_surface_override_material(s)
			if mat == null:
				mat = mi.mesh.surface_get_material(s)
			out.append([mi.mesh, s, mat])
	root.free()
	return out


# Единственная поверхность сцены: [сетка, материал] или пусто (и строка в bad).
func _one_mesh(path: String, bad: Array) -> Array:
	var surf := _surfaces(path, bad)
	if surf.size() != 1:
		if not surf.is_empty():
			bad.append("%s: поверхностей %d — жду одну" % [path, surf.size()])
		return []
	return [surf[0][0], surf[0][2]]


# Треугольники сетки стройки без колышков (UV2.y = 0 у колышка — check_import).
func _tris_without_stakes(mesh: Mesh) -> int:
	var arr := mesh.surface_get_arrays(0)
	var idx: PackedInt32Array = arr[Mesh.ARRAY_INDEX]
	var uv2: PackedVector2Array = arr[Mesh.ARRAY_TEX_UV2]
	var n := 0
	for t in idx.size() / 3:
		if uv2[idx[3 * t]].y >= 0.5:
			n += 1
	return n


func _stake_vertices(mesh: Mesh) -> int:
	var uv2: PackedVector2Array = mesh.surface_get_arrays(0)[Mesh.ARRAY_TEX_UV2]
	var n := 0
	for t in uv2:
		if t.y < 0.5:
			n += 1
	return n


# Треугольники по уровням детализации: [полная, уровень 1, …] (данные сервера отрисовки).
func _lod_tris(mesh: Mesh, surface := 0) -> Array:
	var d := RenderingServer.mesh_get_surface(mesh.get_rid(), surface)
	var ic: int = d.get("index_count", 0)
	var ib: PackedByteArray = d.get("index_data", PackedByteArray())
	var isz := ib.size() / ic if ic > 0 else 4
	var out := [ic / 3]
	for l in d.get("lods", []):
		var li: PackedByteArray = l["index_data"]
		out.append(li.size() / isz / 3)
	return out


# Ошибка каждого уровня, м (edge_length сервера отрисовки).
func _lod_error(mesh: Mesh) -> Array:
	var out := []
	for l in RenderingServer.mesh_get_surface(mesh.get_rid(), 0).get("lods", []):
		out.append(snappedf(l["edge_length"], 0.0001))
	return out


# Что не так с цепочкой уровней готовой: tris — [полная, уровень 1, …], shadow_tris — то же у сетки тени (пусто — её нет).
func _judge_lods(name: String, tris: Array, shadow_tris: Array) -> Array:
	var bad := []
	if tris.size() < 2:
		bad.append("%s: уровней детализации нет (meshes/generate_lods)" % name)
	for i in range(1, tris.size()):
		if tris[i] >= tris[i - 1]:
			bad.append("%s: уровень %d не легче прошлого: %d против %d" % [name, i, tris[i], tris[i - 1]])
	if shadow_tris.is_empty():
		bad.append("%s: сетки тени нет (meshes/create_shadow_meshes)" % name)
	elif shadow_tris.size() != tris.size() or shadow_tris[0] != tris[0]:
		bad.append("%s: у сетки тени уровни %s, у готовой %s" % [name, str(shadow_tris), str(tris)])
	return bad


# Что не так у сетки по кускам: уровни детализации или сетка тени (их Godot строит, склеивая вершины).
func _judge_pieces(name: String, lods: int, has_shadow_mesh: bool) -> Array:
	var bad := []
	if lods > 0:
		bad.append("%s: сетка по кускам с уровнями детализации (%d) — в .import meshes/generate_lods=false" % [name, lods])
	if has_shadow_mesh:
		bad.append("%s: сетка по кускам с сеткой тени — в .import meshes/create_shadow_meshes=false" % name)
	return bad


# Что не так с кодом шейдера для общего простого материала глубины и теней (условия Godot, scene_forward_clustered).
func _judge_shader(name: String, code: String) -> Array:
	var bad := []
	var sc := ShaderPre.scan(code)
	for d in sc["unknown"]:
		bad.append("%s: директиву «%s» разбор не знает" % [name, d])
	var act: String = sc["active"]
	act = RegEx.create_from_string("(?s)/\\*.*?\\*/").sub(act, "", true)
	act = RegEx.create_from_string("//[^\\n]*").sub(act, "", true)
	if RegEx.create_from_string("\\bdiscard\\b").search(act):
		bad.append("%s: discard" % name)
	var wr := RegEx.create_from_string(
			"\\b(VERTEX|POSITION|MODELVIEW_MATRIX|PROJECTION_MATRIX)\\b(\\.[xyzw]+)?\\s*([-+*/]?=)(?!=)")
	for m in wr.search_all(act):
		bad.append("%s: правка вершин «%s»" % [name, m.get_string().strip_edges()])
	var al := RegEx.create_from_string("\\b(ALPHA|ALPHA_SCISSOR_THRESHOLD|ALPHA_HASH_SCALE|ALPHA_ANTIALIASING_EDGE|POINT_SIZE)\\b")
	for m in al.search_all(act):
		bad.append("%s: прозрачность или размер точки «%s»" % [name, m.get_string()])
	if RegEx.create_from_string("hint_(screen|depth|normal_roughness)_texture").search(act):
		bad.append("%s: читает экран или глубину — уйдёт в прозрачные" % name)
	for m in RegEx.create_from_string("\\brender_mode\\s+([^;]*);").search_all(act):
		for w in m.get_string(1).split(",", false):
			var mode := w.strip_edges()
			if mode in ["cull_disabled", "cull_front", "world_vertex_coords", "depth_prepass_alpha", "wireframe",
					"skip_vertex_transform", "particle_trails"]:
				bad.append("%s: render_mode %s" % [name, mode])
	return bad


# Оболочка не замкнута (вершины сварены по мм): по ребру треугольников в одну сторону не столько же, сколько в другую.
func _judge_closed(name: String, pos: PackedVector3Array, idx: PackedInt32Array) -> Array:
	var count := {}
	for t in idx.size() / 3:
		for k in 3:
			var a := Vector3i((pos[idx[3 * t + k]] * 1000.0).round())
			var b := Vector3i((pos[idx[3 * t + (k + 1) % 3]] * 1000.0).round())
			if a == b:
				continue
			var fwd := str(a) < str(b)
			var key := "%s|%s" % [a, b] if fwd else "%s|%s" % [b, a]
			count[key] = count.get(key, 0) + (1 if fwd else -1)
	var bad := []
	if idx.size() == 0:
		bad.append("%s: оболочка пуста" % name)
	for key in count:
		if count[key] != 0:
			bad.append("%s: ребро %s мм — в одну сторону на %d треугольник(а) больше" % [name, key, absi(count[key])])
			if bad.size() >= 3:
				break
	return bad


func _judge_mat(name: String, mat: Material, want: String) -> Array:
	var path := mat.resource_path if mat else ""
	return [] if path == want else ["%s: материал %s, нужен %s" % [name, path if path != "" else "нет", want]]


func _judge_count(name: String, got: int, want: int) -> Array:
	return [] if got == want else ["%s: треугольников %d, у стройки без колышков %d" % [name, got, want]]


func _judge_top(name: String, hull_top: float, done_top: float) -> Array:
	if hull_top >= done_top - TOP_TOL:
		return []
	return ["%s: верх оболочки тени %.2f м, конёк готовой %.2f м" % [name, hull_top, done_top]]


func _shader_path(mat: Material) -> String:
	if mat is ShaderMaterial and (mat as ShaderMaterial).shader:
		return (mat as ShaderMaterial).shader.resource_path
	return ""


func _init() -> void:
	var fault := "--fault" in OS.get_cmdline_user_args()
	var report := {}
	var bad := []
	var files := DirAccess.open(MODELS).get_files()
	# сетки по кускам — без уровней и сетки тени
	var pieces := 0
	for f in files:
		if not f.ends_with(".glb"):
			continue
		for s in _surfaces("%s/%s" % [MODELS, f], bad):
			if _shader_path(s[2]) in PIECE_SHADERS:
				pieces += 1
				var am := s[0] as ArrayMesh
				bad += _judge_pieces(f, _lod_tris(s[0], s[1]).size() - 1, am != null and am.shadow_mesh != null)
	report["сеток по кускам"] = pieces
	if pieces == 0:
		bad.append("в %s нет ни одной сетки по кускам — проверка смотрит не туда" % MODELS)
	# готовые постройки
	var bases := []
	for f in files:
		if f.ends_with("_done.glb"):
			bases.append(f.trim_suffix("_done.glb"))
	if bases.is_empty():
		bad.append("в %s нет ни одной готовой постройки (*_done.glb)" % MODELS)
	var shader_seen := {}
	var probe := {}   # данные первой постройки для подсадок
	for base in bases:
		var rep := {}
		var stage := _one_mesh("%s/%s.glb" % [MODELS, base], bad)
		var done := _one_mesh("%s/%s_done.glb" % [MODELS, base], bad)
		if stage.is_empty() or done.is_empty():
			continue
		var dmesh: ArrayMesh = done[0]
		var want := _tris_without_stakes(stage[0])
		var tris := _lod_tris(dmesh)
		var stris := _lod_tris(dmesh.shadow_mesh) if dmesh.shadow_mesh else []
		var err := _lod_error(dmesh)
		rep["triangles_stage_no_stakes"] = want
		rep["lod_triangles"] = tris
		rep["shadow_mesh_lod_triangles"] = stris
		rep["lod_error_m"] = err
		rep["lod_from_m"] = err.map(func(e): return snappedf(e * FOCUS_PX, 0.1))
		bad += _judge_count(base + "_done", tris[0], want)
		var sv := _stake_vertices(dmesh)
		if sv > 0:
			bad.append("%s_done: вершин колышков %d" % [base, sv])
		bad += _judge_lods(base + "_done", tris, stris)
		bad += _judge_mat(base + "_done", done[1], DONE_MAT)
		var sh: Shader = (done[1] as ShaderMaterial).shader if done[1] is ShaderMaterial else null
		if sh == null:
			bad.append("%s_done: материал без шейдера" % base)
		elif not shader_seen.has(sh.resource_path):
			shader_seen[sh.resource_path] = true
			bad += _judge_shader(sh.resource_path.get_file(), sh.code)
		if probe.is_empty():
			probe = {"base": base, "dmesh": dmesh, "want": want, "tris": tris}
		var shadow_path := "%s/%s_shadow.glb" % [MODELS, base]
		if FileAccess.file_exists(shadow_path):
			var shadow := _one_mesh(shadow_path, bad)
			if not shadow.is_empty():
				var smesh: Mesh = shadow[0]
				var sarr := smesh.surface_get_arrays(0)
				var spos: PackedVector3Array = sarr[Mesh.ARRAY_VERTEX]
				var sidx: PackedInt32Array = sarr[Mesh.ARRAY_INDEX]
				var hull_top := smesh.get_aabb().end.y
				var done_top := dmesh.get_aabb().end.y
				rep["shadow_triangles"] = sidx.size() / 3
				rep["top_m"] = {"shadow": snappedf(hull_top, 0.001), "done": snappedf(done_top, 0.001)}
				bad += _judge_closed(base + "_shadow", spos, sidx)
				bad += _judge_mat(base + "_shadow", shadow[1], SHADOW_MAT)
				bad += _judge_top(base + "_shadow", hull_top, done_top)
				if not probe.has("spos"):
					probe.merge({"sbase": base, "spos": spos, "sidx": sidx, "hull_top": hull_top, "done_top": done_top})
		report[base] = rep
	if fault:
		var probes := {}
		if probe.is_empty():
			probes["нет постройки для подсадок"] = ["мимо"]
		else:
			var b: String = probe["base"]
			var bare := ArrayMesh.new()   # та же сетка без уровней и без сетки тени
			bare.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, (probe["dmesh"] as Mesh).surface_get_arrays(0))
			probes["сетка без уровней"] = _judge_lods(b + "_done", _lod_tris(bare), [])
			probes["готовая как сетка по кускам"] = _judge_pieces(b + "_done", (probe["tris"] as Array).size() - 1,
					(probe["dmesh"] as ArrayMesh).shadow_mesh != null)
			var stage_sh := load(PIECE_SHADERS[0]) as Shader
			probes["шейдер стройки"] = _judge_shader(PIECE_SHADERS[0].get_file(), stage_sh.code)
			probes["материал стройки"] = _judge_mat(b + "_done", load("res://art/materials/wood_izba.tres"), DONE_MAT)
			probes["потерянный треугольник"] = _judge_count(b + "_done", probe["tris"][0] - 1, probe["want"])
			if probe.has("spos"):
				var sb: String = probe["sbase"]
				var cut: PackedInt32Array = (probe["sidx"] as PackedInt32Array).slice(3)
				probes["оболочка без треугольника"] = _judge_closed(sb + "_shadow", probe["spos"], cut)
				probes["оболочка ниже на метр"] = _judge_top(sb + "_shadow", probe["hull_top"] - 1.0, probe["done_top"])
		for k in probes:
			if probes[k].is_empty():
				bad.append("подсадка «%s» не поймана — проверка ослепла" % k)
			else:
				bad += probes[k]
		report["подсадки"] = probes
	report["мимо"] = bad.size()
	for why in bad:
		push_error(why)
	print("CHECK_FAR " + JSON.stringify(report))
	quit(1 if not bad.is_empty() else 0)
