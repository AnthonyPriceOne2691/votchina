// Дерево построек с вырезом лупы (проба аниматора, 30.11.2026).
// Основа — шейдер техарта game/art/shaders/wood_build.gdshader (29.11.2026), числа те же: цвет вершин (в GLB — sRGB,
// раскодируем) × лист фактуры, нормали с листа, блеск поперёк волокна; шероховатость 0,85, блеск 0,27.
// Стройки по кускам тут нет: постройка готовая, колышки разметки спрятаны (UV2.y = 0). Вырез, дверь на петле и
// свечение окошка ночью — lupa_cut.gdshaderinc. Встраивать в игру — те же строки в wood_build.gdshader.
shader_type spatial;
render_mode cull_disabled;

#include "res://shaders/lupa_cut.gdshaderinc"

uniform sampler2D albedo_tex : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D normal_tex : hint_normal, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D flow_tex : hint_anisotropy, filter_linear_mipmap, repeat_enable;
uniform float roughness_val : hint_range(0.0, 1.0) = 0.85;
uniform float specular_val : hint_range(0.0, 1.0) = 0.27;
uniform float normal_depth : hint_range(0.0, 2.0) = 1.0;
uniform float anisotropy_val : hint_range(-1.0, 1.0) = -0.5;
uniform bool has_pieces = true;   // у сетки есть номер куска (UV2): прятать колышки, открывать дверь

varying flat float v_stake;

void vertex() {
	float piece = has_pieces ? UV2.x : -100.0;
	if (lupa_door_open > 0.0 && piece > lupa_door.z - 0.5 && piece < lupa_door.w + 0.5) {
		mat3 r = lupa_rot_y(-radians(100.0) * lupa_door_open);
		vec3 h = vec3(lupa_door.x, 0.0, lupa_door.y);
		VERTEX = h + r * (VERTEX - h);
		NORMAL = r * NORMAL;
		TANGENT = r * TANGENT;
		BINORMAL = r * BINORMAL;
	}
	lupa_p = VERTEX;
	lupa_piece = piece;
	v_stake = has_pieces ? 1.0 - UV2.y : 0.0;   // glTF переворачивает v: колышек в Blender v = 1, здесь 0
}

void fragment() {
	if (v_stake > 0.5 || (!lupa_lamp_shadow(CAMERA_POSITION_WORLD, PROJECTION_MATRIX) && lupa_cut(lupa_p, FRAGCOORD.xy, lupa_open, lupa_plane, lupa_heights, PROJECTION_MATRIX[3][3] > 0.99))) {
		discard;
	}
	vec4 flow = texture(flow_tex, UV);
	ALBEDO = lupa_srgb_to_linear(COLOR.rgb) * texture(albedo_tex, UV).rgb;
	NORMAL_MAP = texture(normal_tex, UV).rgb;
	NORMAL_MAP_DEPTH = normal_depth;
	ROUGHNESS = roughness_val;
	SPECULAR = specular_val;
	ANISOTROPY = anisotropy_val * flow.a;
	ANISOTROPY_FLOW = flow.rg * 2.0 - 1.0;
	EMISSION = lupa_glow_at(lupa_piece, COLOR.rgb, lupa_glow);
	if (!FRONT_FACING && lupa_open > 0.0) {
		ALBEDO = LUPA_CAP;
		NORMAL_MAP = vec3(0.5, 0.5, 1.0);
		ANISOTROPY = 0.0;
	}
}
