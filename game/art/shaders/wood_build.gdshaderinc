// Дерево построек «Вотчины» и стройка по кускам (техарт, 29.11.2026).
// Цвет вершин (палитра и запечённое затенение; в GLB — sRGB, раскодируем тут) × лист фактуры; нормали с листа;
// анизотропный блик вдоль волокна (касательные в GLB идут вдоль U — вдоль бревна и доски).
// Стройка: у каждой вершины номер куска во втором UV (UV2.x: 0, 1, 2 …; порядок плотников).
// pieces_open — сколько кусков открыто: целая часть — открытые куски, дробная — насколько опустился
// следующий (с высоты drop_m). Колышки помечены в UV2.y = 0 (у постоянных частей 1) и уходят, когда открыт
// кусок stakes_until. У куч материала и бревна-ноши колышков нет: шейдер тот же, номер куска — номер места.
// Числа — из art/out/bld_izba_s<зерно>_stages.json (drop_m, stakes_until); правило хода — механика 14.2–14.4.
// С 30.11 — и вырез лупы (lupa_cut.gdshaderinc, аниматор): у каждого экземпляра свои lupa_open, lupa_plane,
// lupa_heights, lupa_door, lupa_door_open, lupa_glow (ставит окно). Общее тело двух шейдеров:
//   wood_build.gdshader — обычный, задние грани отсекаются;
//   wood_build_lupa.gdshader — для открытой лупой постройки: cull_disabled, изнанка среза красится цветом среза.
// Окно меняет материал постройки на wood_izba_lupa.tres, пока она открыта: держать изнанку у всех построек дорого.
// С 02.12 — и готовая постройка (wood_done.gdshader: #define WOOD_DONE перед #include; сетка <постройка>_done.glb из
// art/blender/far_lod.py — без колышков): без кусков стройки, выреза лупы и discard, VERTEX не трогает. Тогда Godot рисует
// её глубину и тени общим простым материалом по своей сетке тени (create_shadow_meshes), с уровнями детализации, а
// на Apple GPU без discard работает отсев невидимого (HSR). Свечение окошка остаётся (номер куска в сетке тот же).
// Параметры («uniform») объявлены вне #ifdef: check_shaders их считает и под условие не пускает.
#include "res://art/shaders/lupa_cut.gdshaderinc"

uniform sampler2D albedo_tex : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D normal_tex : hint_normal, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D flow_tex : hint_anisotropy, filter_linear_mipmap, repeat_enable;
// Шероховатость и блеск — как у дерева в превью Blender (vgeo.make_material_tex: 0,85 и Specular IOR Level 0,15,
// то есть F0 = 0,012); в Godot F0 = 0,16 × SPECULAR², отсюда 0,27.
uniform float roughness_val : hint_range(0.0, 1.0) = 0.85;
uniform float specular_val : hint_range(0.0, 1.0) = 0.27;
uniform float normal_depth : hint_range(0.0, 2.0) = 1.0;
uniform float anisotropy_val : hint_range(-1.0, 1.0) = -0.5;  // минус — блик поперёк волокна, как у дерева; плюс — нитка вдоль бревна
uniform float drop_m = 0.6;
instance uniform float stakes_until = 59.0;  // последний кусок брёвен — у каждой постройки свой (json стадий: stakes_until; изба 60, амбар 113), как забор в «ВиМ»
instance uniform float pieces_open = 100000.0;

varying flat float v_piece;
varying flat float v_stake;

// Цвет вершин в GLB лежит в sRGB (Godot хранит его по 8 бит; линейный в тёмном шёл бы ступеньками).
vec3 srgb_to_linear(vec3 c) {
	return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(vec3(0.04045), c));
}

void vertex() {
	v_piece = UV2.x;
#ifndef WOOD_DONE
	v_stake = 1.0 - UV2.y;                    // glTF переворачивает v: колышек в Blender v = 1, здесь 0
	float open_n = floor(pieces_open);
	if (abs(v_piece - open_n) < 0.5) {        // кусок, который кладут сейчас, опускается на место
		VERTEX.y += drop_m * (1.0 - fract(pieces_open));
	}
	// лупа: куски двери (lupa_door.zw) поворачиваются на петле (lupa_door.xy) наружу на 100°
	if (lupa_door_open > 0.0 && v_piece > lupa_door.z - 0.5 && v_piece < lupa_door.w + 0.5) {
		mat3 r = lupa_rot_y(-radians(100.0) * lupa_door_open);
		vec3 h = vec3(lupa_door.x, 0.0, lupa_door.y);
		VERTEX = h + r * (VERTEX - h);
		NORMAL = r * NORMAL;
		TANGENT = r * TANGENT;
		BINORMAL = r * BINORMAL;
	}
	lupa_p = VERTEX;
#endif
	lupa_piece = v_piece;
}

void fragment() {
#ifndef WOOD_DONE
	float open_n = floor(pieces_open);
	bool laid = v_piece < open_n - 0.5;
	bool falling = abs(v_piece - open_n) < 0.5 && fract(pieces_open) > 0.0;
	bool stake_gone = v_stake > 0.5 && open_n > stakes_until;
	// лупа: срез по плоскостям (последнее — проход тени солнца: у него проекция ортогональная); в тени огня не режем
	if (!(laid || falling) || stake_gone
			|| (!lupa_lamp_shadow(CAMERA_POSITION_WORLD, PROJECTION_MATRIX)
				&& lupa_cut(lupa_p, FRAGCOORD.xy, lupa_open, lupa_plane, lupa_heights, PROJECTION_MATRIX[3][3] > 0.99))) {
		discard;
	}
#endif
	vec4 flow = texture(flow_tex, UV);
	ALBEDO = srgb_to_linear(COLOR.rgb) * texture(albedo_tex, UV).rgb;
	NORMAL_MAP = texture(normal_tex, UV).rgb;
	NORMAL_MAP_DEPTH = normal_depth;
	ROUGHNESS = roughness_val;
	SPECULAR = specular_val;
	ANISOTROPY = anisotropy_val * flow.a;
	ANISOTROPY_FLOW = flow.rg * 2.0 - 1.0;
	EMISSION = lupa_glow_at(lupa_piece, COLOR.rgb, lupa_glow);   // ночью светится проём волокового окошка
#ifndef WOOD_DONE
	if (!FRONT_FACING && lupa_open > 0.0) {                       // изнанка бревна на срезе — цвет среза
		ALBEDO = LUPA_CAP;
		NORMAL_MAP = vec3(0.5, 0.5, 1.0);
		ANISOTROPY = 0.0;
	}
#endif
}
