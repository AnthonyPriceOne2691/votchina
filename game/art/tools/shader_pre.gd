extends RefCounted
# Код шейдера так, как его видит Godot (техарт, 02.12.2026): раскрыть #include и оставить ветви #ifdef и #ifndef
# по #define. Нужно проверкам: check_shaders (параметры под условием не сосчитать — их туда не пускаем) и check_far
# (в коде готовой постройки нет discard и правки вершин — смотреть надо ветви, которые остались).
# Разбираем только #define, #undef, #ifdef, #ifndef, #else, #endif. Другие условия (#if, #elif) — в список «не умею»:
# проверка тогда падает, а не врёт.


# Код с раскрытыми #include (как их раскрывает Godot): тонкий шейдер сам параметров не объявляет.
static func expand(code: String, depth := 0) -> String:
	if depth > 4:
		return code
	var re := RegEx.create_from_string("(?m)^\\s*#include\\s+\"([^\"]+)\"")
	var out := code
	for m in re.search_all(code):
		var inc := FileAccess.get_file_as_string(m.get_string(1))
		out = out.replace(m.get_string(0), expand(inc, depth + 1))
	return out


# Разбор раскрытого кода: {"active": код ветвей, которые остались; "hidden_uniforms": строки «uniform» под условием;
# "unknown": директивы, которых разбор не знает}.
static func scan(code: String, defines: Array = []) -> Dictionary:
	var defs := {}
	for d in defines:
		defs[d] = true
	var stack: Array[bool] = []   # активна ли каждая открытая ветка (с учётом внешних)
	var active := PackedStringArray()
	var hidden := []
	var unknown := []
	var uni := RegEx.create_from_string("^\\s*uniform\\s")
	for line in expand(code).split("\n"):
		var t := line.strip_edges()
		var on := stack.is_empty() or stack[-1]
		if t.begins_with("#"):
			var parts := t.substr(1).strip_edges().split(" ", false, 1)
			var word := parts[0] if parts.size() > 0 else ""
			var arg := parts[1].strip_edges().split(" ", false)[0] if parts.size() > 1 else ""
			match word:
				"define":
					if on:
						defs[arg] = true
				"undef":
					if on:
						defs.erase(arg)
				"ifdef":
					stack.append(on and defs.has(arg))
				"ifndef":
					stack.append(on and not defs.has(arg))
				"else":
					if stack.is_empty():
						unknown.append(t)
					else:
						var outer := stack.size() < 2 or stack[-2]
						stack[-1] = outer and not stack[-1]
				"endif":
					if stack.is_empty():
						unknown.append(t)
					else:
						stack.pop_back()
				"include", "pragma":
					pass
				_:
					unknown.append(t)
			continue
		if not stack.is_empty() and uni.search(line):
			hidden.append(t)
		if on:
			active.append(line)
	if not stack.is_empty():
		unknown.append("#ifdef без #endif")
	return {"active": "\n".join(active), "hidden_uniforms": hidden, "unknown": unknown}
