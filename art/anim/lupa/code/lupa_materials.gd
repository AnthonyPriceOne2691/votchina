extends RefCounted
## Материалы модели — на шейдеры лупы (проба аниматора, 30.11.2026). Цвет, текстуры, цвет вершин, нормали и числа
## исходного материала переносятся как есть, поэтому закрытая постройка выглядит так же, как без лупы.
## Дерево проекта (mat_wood_grain: лист фактуры и нормали) — шейдер дерева техарта с вырезом, остальное — общий.

const WOOD_SHADER := preload("res://shaders/lupa_wood.gdshader")
const STD_SHADER := preload("res://shaders/lupa_std.gdshader")
const FLOW_PATH := "res://assets/tex/wood_flow.png"

static var _materials := {}
static var _textures := {}


## Все сетки узла (кроме сеток с кожей — у людей свои материалы) — на шейдеры лупы.
static func apply_to(root: Node) -> void:
	for n in root.find_children("*", "MeshInstance3D", true, false):
		var mi := n as MeshInstance3D
		if mi.mesh == null or mi.skin != null:
			continue
		var am := mi.mesh as ArrayMesh
		if mi.material_override != null:
			var uv2_0 := am != null and am.get_surface_count() > 0 and (am.surface_get_format(0) & Mesh.ARRAY_FORMAT_TEX_UV2) != 0
			var mo := _convert(mi.material_override, uv2_0)
			if mo != null:
				mi.material_override = mo
			continue
		for i in mi.mesh.get_surface_count():
			var uv2 := am != null and (am.surface_get_format(i) & Mesh.ARRAY_FORMAT_TEX_UV2) != 0
			var m := _convert(mi.get_active_material(i), uv2)
			if m != null:
				mi.set_surface_override_material(i, m)


## Цвет вершин в GLB проекта — sRGB (art/README.md): у людей обычный материал, только с раскодировкой.
static func srgb_vcol(root: Node) -> void:
	for n in root.find_children("*", "MeshInstance3D", true, false):
		var mi := n as MeshInstance3D
		if mi.mesh == null:
			continue
		for i in mi.mesh.get_surface_count():
			var b := mi.get_active_material(i) as BaseMaterial3D
			if b == null or not b.vertex_color_use_as_albedo:
				continue
			var key := "srgb_%d" % b.get_instance_id()
			if not _materials.has(key):
				var d := b.duplicate() as BaseMaterial3D
				d.vertex_color_is_srgb = true
				_materials[key] = d
			mi.set_surface_override_material(i, _materials[key])


static func _convert(src: Material, uv2: bool) -> Material:
	var b := src as BaseMaterial3D
	if b == null:
		return null
	var key := "%d_%s" % [b.get_instance_id(), str(uv2)]
	if _materials.has(key):
		return _materials[key]
	var sm := ShaderMaterial.new()
	var tex := b.albedo_texture
	var wood := tex != null and b.normal_texture != null and (
		String(b.resource_name).begins_with("mat_wood") or tex.resource_path.contains("wood_"))
	if wood:
		sm.shader = WOOD_SHADER
		sm.set_shader_parameter("albedo_tex", mipped(tex))
		sm.set_shader_parameter("normal_tex", mipped(b.normal_texture))
		if ResourceLoader.exists(FLOW_PATH):
			sm.set_shader_parameter("flow_tex", mipped(load(FLOW_PATH)))
		else:
			sm.set_shader_parameter("anisotropy_val", 0.0)
	else:
		sm.shader = STD_SHADER
		sm.set_shader_parameter("albedo_color", b.albedo_color)
		if tex != null:
			sm.set_shader_parameter("albedo_tex", mipped(tex))
		sm.set_shader_parameter("use_vcol", b.vertex_color_use_as_albedo)
		if b.normal_enabled and b.normal_texture != null:
			sm.set_shader_parameter("use_normal", true)
			sm.set_shader_parameter("normal_tex", mipped(b.normal_texture))
			sm.set_shader_parameter("normal_depth", b.normal_scale)
		sm.set_shader_parameter("roughness_val", b.roughness)
		sm.set_shader_parameter("metallic_val", b.metallic)
		sm.set_shader_parameter("specular_val", b.metallic_specular)
		sm.set_shader_parameter("uv1_scale_offset", Vector4(b.uv1_scale.x, b.uv1_scale.y, b.uv1_offset.x, b.uv1_offset.y))
	sm.set_shader_parameter("has_pieces", uv2)
	sm.resource_name = String(b.resource_name) + "_lupa"
	_materials[key] = sm
	return sm


## Без мипмапов дерево рябит (так было и в игре: art/README.md, «Текстуры»). Импорт пробы их не заводит — строим тут.
static func mipped(tex: Texture2D) -> Texture2D:
	if tex == null:
		return null
	var key := tex.get_instance_id()
	if _textures.has(key):
		return _textures[key]
	var out := tex
	var img := tex.get_image()
	if img != null and not img.has_mipmaps():
		if img.is_compressed():
			img.decompress()
		img.generate_mipmaps()
		out = ImageTexture.create_from_image(img)
	_textures[key] = out
	return out
