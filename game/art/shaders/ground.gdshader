// Земля окна игры с фотофактурами (техарт, 30.11.2026; слово владельца «текстуры земли нужны еще выше разрешением,
// еще выше качество»). Как превью Blender (art/blender/vtown.py, PHOTO): цвет — палитра земли из цвета вершин
// (GroundShape окна, sRGB) × мелкий рисунок фото со средним 1; нормали — с фото. Палитра та же, меняется рисунок.
// Фото — Poly Haven, CC0 (docs/лицензии.md), массивом текстур (art/blender/ground_tex.py):
//   0 двор и утоптанная земля, 1 дорога и тропа, 2 пашня, 3 луг, 4 лес (хвойная подстилка).
// Доли — CUSTOM0 = (дорога и тропа, пашня, лес, луг), двор = 1 − сумма; их ставит окно по клеткам карты.
// Развёртки нет: берём мировые x, z. Против повтора — у каждой фактуры две выборки (своя плитка и в 1,37 раза
// крупнее под 37°), смешанные крупным шумом. Слои с долей меньше 1 % не читаются — обычно в точке один-два слоя.
// Множитель — в основном по светлоте (оттенок фото — hue_k): у травы среднее синего 0,009, поканальное деление
// раздуло бы шум синего в цветные крапины.
shader_type spatial;
render_mode cull_back;

uniform sampler2DArray col_tex : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2DArray nrm_tex : filter_linear_mipmap_anisotropic, repeat_enable;
uniform vec3 mean0 = vec3(0.2);      // среднее линейное фото по слоям (art/out/ground_tex.json)
uniform vec3 mean1 = vec3(0.2);
uniform vec3 mean2 = vec3(0.2);
uniform vec3 mean3 = vec3(0.2);
uniform vec3 mean4 = vec3(0.2);
uniform float tile0 = 3.0;           // плитка, м
uniform float tile1 = 3.0;
uniform float tile2 = 1.3;
uniform float tile3 = 2.0;
uniform float tile4 = 2.0;
uniform float col_k = 0.75;          // насколько фото рисует: 0 — земля как без фото
uniform float hue_k = 0.35;          // доля своего оттенка фото (остальное — светлота)
uniform float nrm_k = 0.7;
uniform float noise_m = 7.0;         // пятна смешения двух выборок, м
uniform float roughness_val = 0.95;
uniform float specular_val = 0.2;

varying vec3 v_world;
varying vec4 v_w;

float hash12(vec2 p) {
	vec3 p3 = fract(vec3(p.xyx) * 0.1031);
	p3 += dot(p3, p3.yzx + 33.33);
	return fract((p3.x + p3.y) * p3.z);
}

float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	vec2 u = f * f * (3.0 - 2.0 * f);
	return mix(mix(hash12(i), hash12(i + vec2(1.0, 0.0)), u.x),
		mix(hash12(i + vec2(0.0, 1.0)), hash12(i + vec2(1.0, 1.0)), u.x), u.y);
}

vec3 srgb_to_linear(vec3 c) {
	return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(vec3(0.04045), c));
}

void vertex() {
	v_world = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
	v_w = CUSTOM0;
	// касательные под мировую развёртку: u — по +x, верх картинки — к −z (нормали фото в виде OpenGL)
	vec3 n = normalize(NORMAL);
	TANGENT = normalize(vec3(1.0, 0.0, 0.0) - n * n.x);
	BINORMAL = cross(n, TANGENT);
}

vec3 photo_mult(float layer, vec2 xz, float b, float tile, vec3 mean) {
	vec2 uva = xz / tile;
	const float a = 0.6458;              // 37°
	mat2 r = mat2(vec2(cos(a), sin(a)), vec2(-sin(a), cos(a)));
	vec2 uvb = (r * xz) / (tile * 1.37) + vec2(0.29 + 0.11 * layer, 0.53 + 0.07 * layer);
	vec3 c = mix(texture(col_tex, vec3(uva, layer)).rgb, texture(col_tex, vec3(uvb, layer)).rgb, b);
	const vec3 LUM = vec3(0.2126, 0.7152, 0.0722);
	float lm = max(dot(mean, LUM), 1e-4);
	vec3 m = mix(vec3(dot(c, LUM) / lm), c / max(mean, vec3(1e-3)), hue_k);
	return mix(vec3(1.0), m, col_k);
}

void fragment() {
	vec4 w = clamp(v_w, 0.0, 1.0);
	float ws[5] = float[5](clamp(1.0 - (w.x + w.y + w.z + w.w), 0.0, 1.0), w.x, w.y, w.w, w.z);
	float tiles[5] = float[5](tile0, tile1, tile2, tile3, tile4);
	vec3 means[5] = vec3[5](mean0, mean1, mean2, mean3, mean4);
	vec2 xz = v_world.xz;
	float b = clamp((vnoise(xz / noise_m) - 0.5) * 4.0 + 0.5, 0.0, 1.0);
	vec3 mult = vec3(0.0);
	vec3 nrm = vec3(0.0);
	float wsum = 0.0;
	for (int i = 0; i < 5; i++) {
		if (ws[i] < 0.01) {
			continue;
		}
		mult += ws[i] * photo_mult(float(i), xz, b, tiles[i], means[i]);
		nrm += ws[i] * texture(nrm_tex, vec3(xz / tiles[i], float(i))).rgb;
		wsum += ws[i];
	}
	wsum = max(wsum, 1e-4);
	ALBEDO = srgb_to_linear(COLOR.rgb) * (mult / wsum);
	NORMAL_MAP = nrm / wsum;
	NORMAL_MAP_DEPTH = nrm_k;
	ROUGHNESS = roughness_val;
	SPECULAR = specular_val;
}
