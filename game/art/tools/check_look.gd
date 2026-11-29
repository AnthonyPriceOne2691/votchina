extends SceneTree
# Проверка сцены света числами (техарт): сцена грузится, в ней WorldEnvironment и DirectionalLight3D «Sun»
# (так их ищет клиент). Печатает значения и те же числа в единицах превью Blender (art/blender/vlook.py):
# солнце в Вт/м² = энергия × π, цвета в линейном виде. Нет узла — код 1 и ошибка в логе.
# Запуск: game/godot.sh tool res://art/tools/check_look.gd [путь, по умолчанию res://art/look/summer.tscn]


func _lin(c: Color) -> Array:
	var l := c.srgb_to_linear()
	return [snappedf(l.r, 0.001), snappedf(l.g, 0.001), snappedf(l.b, 0.001)]


func _init() -> void:
	var path := "res://art/look/summer.tscn"
	var args := OS.get_cmdline_user_args()
	if args.size() > 0:
		path = args[0]
	var scene := load(path) as PackedScene
	if scene == null:
		push_error("не загрузилась сцена света " + path)
		quit(1)
		return
	var root := scene.instantiate()
	var sun := root.get_node_or_null("Sun") as DirectionalLight3D
	var we: WorldEnvironment = null
	for c in root.get_children():
		if c is WorldEnvironment:
			we = c
	if sun == null or we == null or we.environment == null:
		push_error("в сцене света нет солнца «Sun» или WorldEnvironment со средой: " + path)
		root.free()
		quit(1)
		return
	var env := we.environment
	var report := {
		"look": path,
		"sun": {
			"energy": sun.light_energy,
			"blender_w_m2": snappedf(sun.light_energy * PI, 0.001),
			"color_linear": _lin(sun.light_color),
			"shadow": sun.shadow_enabled,
		},
		"background": {"mode": env.background_mode, "color_linear": _lin(env.background_color),
			"energy": env.background_energy_multiplier},
		"ambient": {"source": env.ambient_light_source, "color_linear": _lin(env.ambient_light_color),
			"energy": env.ambient_light_energy},
		"reflections_source": env.reflected_light_source,
		"tonemap": {"mode": env.tonemap_mode, "exposure": env.tonemap_exposure},
		"glow": env.glow_enabled,
		"fog": env.fog_enabled,
		"ssao": env.ssao_enabled,
	}
	print("CHECK_LOOK " + JSON.stringify(report))
	root.free()
	quit(0)
