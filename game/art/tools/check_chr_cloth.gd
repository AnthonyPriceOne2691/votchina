extends SceneTree
# Проверка материала фигуры без окна (техарт, 30.11.2026): game/art/materials/chr_cloth.tres.
# - листы ткани — Texture2DArray 1024×1024 и 6 слоёв (номера тканей 1–6 из art/anim/cloth.py), с мипмапами;
#   цвет сжат в BC7, нормали — в BC5 (два канала, z шейдер Godot достраивает сам);
# - атлас лиц — 1536×768 (6 людей × 3 настроения по 256), BC7 с мипмапами (по .import);
# - видеопамять — по формату и всем мипмапам (блоки 4×4 по 16 байт: 1 байт на точку у BC7 и BC5).
# Разбор самого шейдера — check_shaders.gd. Подсадка: ключ --fault ждёт 7 слоёв — прогон обязан упасть.
# Запуск: game/godot.sh tool res://art/tools/check_chr_cloth.gd [--fault]. Печатает CHECK_CHR_CLOTH {…}; ошибка — код 1.


func _bc_mib(w: int, h: int, layers: int, mips: bool) -> float:
	var total := 0
	while true:
		total += ceili(w / 4.0) * ceili(h / 4.0) * 16
		if not mips or (w == 1 and h == 1):
			break
		w = maxi(w / 2, 1)
		h = maxi(h / 2, 1)
	return snappedf(total * layers / 1048576.0, 0.01)


func _init() -> void:
	var want_layers := 7 if "--fault" in OS.get_cmdline_user_args() else 6
	var fails: Array[String] = []
	var rep := {}
	var mat := load("res://art/materials/chr_cloth.tres") as ShaderMaterial
	if mat == null or mat.shader == null:
		push_error("chr_cloth.tres не загрузился")
		quit(1)
		return
	var need := {"cloth_col": Image.FORMAT_BPTC_RGBA, "cloth_nrm": Image.FORMAT_RGTC_RG}
	var total := 0.0
	for key in need:
		# сжатый массив из импорта — CompressedTexture2DArray: он наследует TextureLayered, а не Texture2DArray
		var t := mat.get_shader_parameter(key) as TextureLayered
		if t == null or t.get_layered_type() != TextureLayered.LAYERED_TYPE_2D_ARRAY:
			fails.append("%s: не массив 2D-текстур" % key)
			continue
		var mib := _bc_mib(t.get_width(), t.get_height(), t.get_layers(), t.has_mipmaps())
		total += mib
		rep[key] = {"size": [t.get_width(), t.get_height()], "layers": t.get_layers(), "format": t.get_format(),
			"mipmaps": t.has_mipmaps(), "vram_mib": mib}
		if t.get_width() != 1024 or t.get_height() != 1024 or t.get_layers() != want_layers or not t.has_mipmaps():
			fails.append("%s: %d×%d, слоёв %d, мипмапы %s — ждём 1024×1024, %d, да" % [key, t.get_width(),
				t.get_height(), t.get_layers(), t.has_mipmaps(), want_layers])
		if t.get_format() != need[key]:
			fails.append("%s: формат %d, ждём %d" % [key, t.get_format(), need[key]])
	var faces := mat.get_shader_parameter("faces_tex") as Texture2D
	var imp := ConfigFile.new()
	imp.load("res://art/models/tex/faces_atlas.png.import")
	var bc7: bool = imp.get_value("params", "compress/mode", 0) == 2 and imp.get_value("params", "compress/high_quality", false)
	var fmips: bool = imp.get_value("params", "mipmaps/generate", false)
	if faces == null or faces.get_width() != 1536 or faces.get_height() != 768 or not bc7 or not fmips:
		fails.append("faces_tex: ждём 1536×768, BC7 с мипмапами")
	else:
		var fm := _bc_mib(1536, 768, 1, true)
		total += fm
		rep["faces_tex"] = {"size": [1536, 768], "bc7": bc7, "mipmaps": fmips, "vram_mib": fm}
	rep["vram_total_mib"] = snappedf(total, 0.01)
	rep["fails"] = fails
	for f in fails:
		push_error(f)
	print("CHECK_CHR_CLOTH " + JSON.stringify(rep))
	quit(1 if fails.size() > 0 else 0)
