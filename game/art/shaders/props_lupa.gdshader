// Любой обычный материал постройки с вырезом лупы (аниматор, 30.11.2026; проба — art/anim/lupa/, в игру — техарт).
// В игре на нём убранство изб (materials/interior_vcol.tres: цвет вершин в sRGB) и предметы, если их режет лупа.
// В пробе код переносил сюда числа исходного материала (code/lupa_materials.gd),
// так что вид постройки не меняется, пока лупа не открыла её. Вырез — lupa_cut.gdshaderinc.
shader_type spatial;
render_mode cull_disabled;

#include "res://art/shaders/lupa_cut.gdshaderinc"

uniform vec4 albedo_color : source_color = vec4(1.0);
uniform sampler2D albedo_tex : source_color, hint_default_white, filter_linear_mipmap_anisotropic, repeat_enable;
uniform bool use_vcol = false;
uniform bool vcol_srgb = true;    // цвет вершин в GLB проекта — sRGB (art/README.md, «Цвет вершин в GLB»)
uniform bool use_normal = false;
uniform sampler2D normal_tex : hint_normal, filter_linear_mipmap_anisotropic, repeat_enable;
uniform float normal_depth = 1.0;
uniform float roughness_val : hint_range(0.0, 1.0) = 0.85;
uniform float metallic_val : hint_range(0.0, 1.0) = 0.0;
uniform float specular_val : hint_range(0.0, 1.0) = 0.5;
uniform vec4 uv1_scale_offset = vec4(1.0, 1.0, 0.0, 0.0);
uniform bool has_pieces = false;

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
	UV = UV * uv1_scale_offset.xy + uv1_scale_offset.zw;
}

void fragment() {
	if (!lupa_lamp_shadow(CAMERA_POSITION_WORLD, PROJECTION_MATRIX)   // в тени огня не режем (lupa_cut.gdshaderinc)
			&& lupa_cut(lupa_p, FRAGCOORD.xy, lupa_open, lupa_plane, lupa_heights, PROJECTION_MATRIX[3][3] > 0.99)) {
		discard;
	}
	vec3 c = albedo_color.rgb * texture(albedo_tex, UV).rgb;
	if (use_vcol) {
		c *= vcol_srgb ? lupa_srgb_to_linear(COLOR.rgb) : COLOR.rgb;
	}
	ALBEDO = c;
	ROUGHNESS = roughness_val;
	METALLIC = metallic_val;
	SPECULAR = specular_val;
	if (use_normal) {
		NORMAL_MAP = texture(normal_tex, UV).rgb;
		NORMAL_MAP_DEPTH = normal_depth;
	}
	EMISSION = lupa_glow_at(lupa_piece, COLOR.rgb, lupa_glow);
	if (!FRONT_FACING && lupa_open > 0.0) {
		ALBEDO = LUPA_CAP;
	}
}
