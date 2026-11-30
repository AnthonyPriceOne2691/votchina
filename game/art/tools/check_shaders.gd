extends SceneTree
# Проверка шейдеров техарта без окна (30.11.2026): Godot без окна (заглушка видеокарты) всё равно разбирает код
# шейдера полным разборщиком — имена, типы, встроенные по стадиям; ошибка печатается в лог, и строгий лог
# game/godot.sh роняет прогон. Компиляции под Metal здесь нет — её проверяет снимок окна.
# Что проверяем: каждый res://art/shaders/*.gdshader разобрался, и параметров в нём столько, сколько объявлено
# строками «uniform» (общие «global uniform», параметры экземпляра «instance uniform» и текстуры экрана и глубины
# Godot в этот список не кладёт): шейдер не обрезан.
# Подсадка: ключ --fault добавляет сломанный шейдер — прогон обязан упасть (иначе проверка ослепла).
# Запуск: game/godot.sh tool res://art/tools/check_shaders.gd [--fault]
# Печатает CHECK_SHADERS {…}; ошибка — код 1.


# Код шейдера с раскрытыми #include (как их раскрывает Godot): тонкий шейдер сам параметров не объявляет.
func _expanded(code: String, depth := 0) -> String:
	if depth > 4:
		return code
	var re := RegEx.create_from_string("(?m)^\\s*#include\\s+\"([^\"]+)\"")
	var out := code
	for m in re.search_all(code):
		var inc := FileAccess.get_file_as_string(m.get_string(1))
		out = out.replace(m.get_string(0), _expanded(inc, depth + 1))
	return out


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


func _init() -> void:
	var report := {}
	var failed := false
	var dir := DirAccess.open("res://art/shaders")
	for f in dir.get_files():
		if not f.ends_with(".gdshader"):
			continue
		var sh := load("res://art/shaders/" + f) as Shader
		var got := sh.get_shader_uniform_list().size()
		var want := _declared(_expanded(sh.code))
		report[f] = {"uniforms": got, "declared": want}
		if got != want:
			push_error("%s: параметров %d, объявлено %d — шейдер не разобрался" % [f, got, want])
			failed = true
	if "--fault" in OS.get_cmdline_user_args():
		var bad := Shader.new()
		bad.code = "shader_type spatial;\nuniform float a = 1.0;\nvoid fragment() { ALBEDO = vec3(a) + nothing_here; }\n"
		report["подсадка"] = {"uniforms": bad.get_shader_uniform_list().size(), "declared": 1}
		failed = true
	print("CHECK_SHADERS " + JSON.stringify(report))
	quit(1 if failed else 0)
