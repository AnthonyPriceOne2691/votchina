// Фигура «Вотчины»: кожа, ткани по номеру, лицо из атласа, тон болезни (техарт, 30.11.2026; слово владельца:
// «проработать модельки крестьян носильщиков… глубину, фактуру на одежду, что-то поинтереснее»).
// Договор с сеткой — art/anim/cloth.py (правит аниматор):
// - номер ткани — в альфе цвета вершин, альфа = номер / 7: 0 кожа (и волосы, бороды), 1 лён небелёный,
//   2 лён белёный, 3 сукно, 4 понёва, 5 кожа обуви, 6 овчина и мех, 7 лицо;
// - RGB вершин — цвет крашения в sRGB (раскодируем, как tree_wind); ткань — множитель со средним 1, цвет не меняет;
//   понёва — исключение: клетка своим цветом (раскраска poneva), RGB вершин даёт только тон;
// - TEXCOORD_0 у ткани — метры: u по окружности части (шов сзади), v вдоль её оси; плитка tile_m = 0,5 м;
// - лицо (7) — прямая проекция спереди на клетку атласа (0,0)…(1,1): u = 0,5 + x/(2·rx), v = 0,5 + (y − cy)/(2·ry).
//   Экспорт Blender переворачивает v (в GLB 1 − v), атлас нарисован под это: верх клетки — макушка. Если в GLB v
//   не перевёрнут — face_v_up = true.
// Листы: art/blender/vcloth.py (build_layers) — Texture2DArray из 6 слоёв, слой = номер − 1; art/blender/vfaces.py —
// атлас 6 × 3 (люди art/people/people.json × настроения). Превью — art/previews/people_cloth.png.
// Лист ткани хранится линейно и пополам (среднее 0,5 — мипмапы Godot усредняют байты, и клетка понёвы вдали
// не темнеет): берём без source_color и умножаем на cloth_gain. Слой понёвы — доли нитей: R фон, G красная, B светлая,
// с подставкой poneva_bias = 16/255 (art/blender/vcloth.py, PONEVA_BIAS): у нуля JPEG обрезал бы звон.
// Листы — JPEG 4:4:4 (92 и 95), атлас — PNG.
// Параметры экземпляра — окно ставит на сетку тела (у волос и бороды свои узлы, им не нужно):
//   face_id 0–5 — столбец атласа, mood 0 спокойное, 1 довольное, 2 голодное; sick 0–1 — больной бледнее
//   (визуальный стиль §10); poneva 0–2 — раскраска понёвы (синяя, чёрная, тёмная).
// Лицо вдали не рисуется: к face_far_m уходит в чистую кожу (стиль §10: беду видно ближе 30–40 м).
// Номер ткани плоский на грань (flat): на стыке частей полоски «чужой» ткани не бывает.
shader_type spatial;
render_mode cull_back, depth_draw_opaque;

uniform sampler2DArray cloth_col : filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2DArray cloth_nrm : hint_normal, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D faces_tex : source_color, filter_linear_mipmap_anisotropic, repeat_disable;
uniform float tile_m = 0.5;          // плитка ткани, м (лист 1024 точки — 0,49 мм на точку)
uniform float cloth_gain = 2.0;      // лист хранит множитель / 2
uniform float poneva_bias = 0.0627451;  // 16/255 — подставка долей нитей понёвы
uniform float normal_depth = 1.0;
uniform float rough_skin = 0.7;
uniform float rough_linen = 0.85;
uniform float rough_wool = 0.95;
uniform float rough_leather = 0.6;
uniform float rough_fur = 1.0;
uniform float specular_cloth = 0.4;
uniform float specular_leather = 0.5;
uniform float sheen_wool = 0.18;     // мягкий отлив шерсти по краю (RIM), доля
uniform float sheen_fur = 0.30;
uniform float face_far_m = 45.0;     // дальше лицо уходит в кожу
uniform bool face_v_up = false;
uniform float sick_pale = 0.55;      // насколько у больного уходит румянец кожи
uniform float sick_light = 0.10;     // и насколько кожа светлее
uniform vec3 sick_tint : source_color = vec3(0.96, 0.97, 0.90);  // бледность чуть в серо-жёлтое

instance uniform int face_id : hint_range(0, 5) = 0;
instance uniform int mood : hint_range(0, 2) = 0;
instance uniform float sick : hint_range(0.0, 1.0) = 0.0;
instance uniform int poneva : hint_range(0, 2) = 0;

varying flat float v_fabric;

vec3 srgb_to_linear(vec3 c) {
	return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(vec3(0.04045), c));
}

// раскраски понёвы, sRGB (те же числа — art/blender/vcloth.py, PONEVA, и art/people/people.json)
vec3 poneva_color(vec3 t, int p) {
	vec3 g = vec3(0.122, 0.176, 0.310);     // синяя: фон #1F2D4F, красная #A33A2C, светлая #E3DCCB
	vec3 r = vec3(0.639, 0.227, 0.173);
	vec3 w = vec3(0.890, 0.863, 0.796);
	if (p == 1) {                            // чёрная: #1C1A1D, #A8382B, #DCD3C0
		g = vec3(0.110, 0.102, 0.114);
		r = vec3(0.659, 0.220, 0.169);
		w = vec3(0.863, 0.827, 0.753);
	} else if (p == 2) {                     // тёмная: #182238, #8A2A2E, #D8CFBA
		g = vec3(0.094, 0.133, 0.220);
		r = vec3(0.541, 0.165, 0.180);
		w = vec3(0.847, 0.812, 0.729);
	}
	return t.r * srgb_to_linear(g) + t.g * srgb_to_linear(r) + t.b * srgb_to_linear(w);
}

void vertex() {
	v_fabric = floor(COLOR.a * 7.0 + 0.5);
}

void fragment() {
	float id = v_fabric;
	vec3 dye = srgb_to_linear(COLOR.rgb);
	vec3 uvw = vec3(UV / tile_m, clamp(id - 1.0, 0.0, 5.0));
	vec3 traw = texture(cloth_col, uvw).rgb;
	vec3 tex = traw * cloth_gain;
	vec3 nrm = texture(cloth_nrm, uvw).rgb;

	vec2 fuv = clamp(UV, vec2(0.0), vec2(1.0));
	if (face_v_up) {
		fuv.y = 1.0 - fuv.y;
	}
	vec2 cell = vec2(float(clamp(face_id, 0, 5)), float(clamp(mood, 0, 2)));
	vec2 auv = (cell + mix(vec2(0.004), vec2(0.996), fuv)) / vec2(6.0, 3.0);
	float near_face = 1.0 - smoothstep(face_far_m * 0.75, face_far_m, length(VERTEX));
	vec3 face = mix(vec3(1.0), texture(faces_tex, auv).rgb, near_face);

	bool cloth = id > 0.5 && id < 6.5;
	vec3 skin = dye * (id > 6.5 ? face : vec3(1.0));
	float lum = dot(skin, vec3(0.2126, 0.7152, 0.0722));
	vec3 pale = mix(skin, vec3(lum), sick_pale) * sick_tint * (1.0 + sick_light);
	skin = mix(skin, pale, clamp(sick, 0.0, 1.0));
	vec3 pon = max(poneva_color((traw - vec3(poneva_bias)) * cloth_gain, clamp(poneva, 0, 2)), vec3(0.0));
	vec3 fabric = abs(id - 4.0) < 0.5 ? pon * dye : dye * tex;

	float rough = rough_skin;
	float spec = specular_leather;
	float sheen = 0.0;
	if (id > 0.5 && id < 2.5) {
		rough = rough_linen;
		spec = specular_cloth;
	} else if (id > 2.5 && id < 4.5) {
		rough = rough_wool;
		spec = specular_cloth;
		sheen = sheen_wool;
	} else if (id > 4.5 && id < 5.5) {
		rough = rough_leather;
	} else if (id > 5.5 && id < 6.5) {
		rough = rough_fur;
		spec = specular_cloth;
		sheen = sheen_fur;
	}
	ALBEDO = cloth ? fabric : skin;
	ROUGHNESS = rough;
	SPECULAR = spec;
	NORMAL_MAP = cloth ? nrm : vec3(0.5, 0.5, 1.0);
	NORMAL_MAP_DEPTH = cloth ? normal_depth : 0.0;
	RIM = sheen;
	RIM_TINT = 0.7;
}
