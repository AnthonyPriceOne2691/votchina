extends SceneTree
# Проверка шейдеров техарта без окна (30.11.2026): Godot без окна (заглушка видеокарты) всё равно разбирает код
# шейдера полным разборщиком — имена, типы, встроенные по стадиям; ошибка печатается в лог, и строгий лог
# game/godot.sh роняет прогон. Компиляции под Metal здесь нет — её проверяет снимок окна.
# Что проверяем: каждый res://art/shaders/*.gdshader разобрался, и параметров в нём столько, сколько объявлено
# строками «uniform» (общие «global uniform», параметры экземпляра «instance uniform» и текстуры экрана и глубины
# Godot в этот список не кладёт): шейдер не обрезан.
# Параметры под #ifdef и #ifndef не пускаем (02.12, вариант готовой постройки wood_done — #define WOOD_DONE): счёт строк
# их не видит, и у одного из вариантов число разошлось бы. Директивы, которых разбор (shader_pre.gd) не знает, — тоже «мимо».
# Подсадка: ключ --fault добавляет сломанный шейдер и шейдер с параметром под #ifdef — прогон обязан упасть (иначе
# проверка ослепла).
# Запуск: game/godot.sh tool res://art/tools/check_shaders.gd [--fault]
# Печатает CHECK_SHADERS {…}; ошибка — код 1.


const ShaderPre := preload("res://art/tools/shader_pre.gd")


func _declared(code: String) -> int:
	var n := 0
	var re := RegEx.create_from_string("(?m)^\\s*uniform\\s.*$")
	for m in re.search_all(code):
		var line := m.get_string()
		# текстуры экрана и глубины — служебные, в список параметров их Godot не кладёт
		if line.contains("hint_depth_texture") or line.contains("hint_screen_texture") \
				or line.contains("hint_normal_roughness_texture"):
			continue
		n += 1
	return n


# Что не так с условиями в коде: параметр под #ifdef, директива, которой разбор не знает.
func _preproc_bad(code: String) -> Array:
	var sc := ShaderPre.scan(code)
	var out := []
	for u in sc["hidden_uniforms"]:
		out.append("параметр под #ifdef: «%s» — объяви его вне условия" % u)
	for d in sc["unknown"]:
		out.append("директиву «%s» разбор не знает (art/tools/shader_pre.gd)" % d)
	return out


func _init() -> void:
	var report := {}
	var failed := false
	var dir := DirAccess.open("res://art/shaders")
	for f in dir.get_files():
		if not f.ends_with(".gdshader"):
			continue
		var sh := load("res://art/shaders/" + f) as Shader
		var got := sh.get_shader_uniform_list().size()
		var want := _declared(ShaderPre.expand(sh.code))
		report[f] = {"uniforms": got, "declared": want}
		if got != want:
			push_error("%s: параметров %d, объявлено %d — шейдер не разобрался" % [f, got, want])
			failed = true
		for why in _preproc_bad(sh.code):
			push_error("%s: %s" % [f, why])
			failed = true
	if "--fault" in OS.get_cmdline_user_args():
		var bad := Shader.new()
		bad.code = "shader_type spatial;\nuniform float a = 1.0;\nvoid fragment() { ALBEDO = vec3(a) + nothing_here; }\n"
		report["подсадка"] = {"uniforms": bad.get_shader_uniform_list().size(), "declared": 1}
		var hid := _preproc_bad("shader_type spatial;\n#ifdef FAR\nuniform float a = 1.0;\n#endif\n")
		report["подсадка #ifdef"] = hid
		if hid.is_empty():
			push_error("подсадка #ifdef не поймана — проверка ослепла")
		for why in hid:
			push_error("подсадка #ifdef: " + why)
		failed = true
	print("CHECK_SHADERS " + JSON.stringify(report))
	quit(1 if failed else 0)
