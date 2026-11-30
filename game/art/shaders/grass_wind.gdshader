// Трава «Вотчины» пучками: цвет вершин и ветер (техарт, 30.11.2026; заявка «деревья живые и ветер», стиль §13).
// Пучки ставит окно массовой отрисовкой (MultiMesh), узел пучка — у корня, на земле. Ветер — те же общие
// параметры wind_*, что у деревьев (tree_wind.gdshader), веса — тоже в CUSTOM0:
//   x — sway 0…1: у корня 0, у кончика 1 (изгиб к кончику уже в весе);
//   y — flutter 0…1: кончик травинки треплет сильнее;
//   z — phase 0…1: свой сдвиг у каждой травинки;
//   w — запас (0).
// Трава клонится по ветру и качается. Порыв идёт волной по полю: пятна мельче, чем у леса. Где порыв гнёт
// траву, она светлее (sheen) — травинки показывают бок, так волна видна и издали. Длина травинки при наклоне
// та же: кончик опускается по дуге. Сезон — множитель цвета tint (весна, осень; ставит окно).
shader_type spatial;
render_mode world_vertex_coords;

global uniform vec2 wind_dir;        // куда движется воздух: x — восток, y — юг (+Z)
global uniform float wind_strength;  // 0–1: тихо 0,1, ветер 0,55, сильный 1
global uniform float wind_speed;     // м/с — здесь не нужна: пятна порыва везёт wind_offset
global uniform vec2 wind_offset;     // на сколько ушёл воздух, м
global uniform float wind_gust;      // 0–1, общий ритм порывов
global uniform float wind_time;      // часы ветра, с (на снимке стоят)

uniform float lean_m = 0.08;         // уход кончика по ветру при силе 1, м (пучок 15–30 см)
uniform float wave_hz = 1.3;         // качание травинки, Гц
uniform float wave_share = 0.5;      // доля качания от наклона
uniform float flutter_m = 0.012;     // трепет кончика при силе 1, м
uniform float flutter_hz = 4.5;
uniform float gust_size_m = 9.0;     // пятно порыва по полю вдоль ветра, м (поперёк — вдвое шире)
uniform float gust_share = 0.75;     // сколько наклона даёт порыв
uniform float sheen = 0.12;          // светлее, где ветер гнёт траву: доля яркости при полном наклоне
uniform float backlight = 0.25;      // травинка против солнца светится
uniform float roughness_val = 0.85;
uniform float specular_val = 0.35;
uniform vec3 tint : source_color = vec3(1.0);  // сезон: множитель цвета

varying float v_bend;

float hash12(vec2 p) {
	vec3 p3 = fract(vec3(p.xyx) * 0.1031);
	p3 += dot(p3, p3.yzx + 33.33);
	return fract((p3.x + p3.y) * p3.z);
}

float vnoise(vec2 p) {
	vec2 i = floor(p);
	vec2 f = fract(p);
	vec2 u = f * f * (3.0 - 2.0 * f);
	float a = hash12(i);
	float b = hash12(i + vec2(1.0, 0.0));
	float c = hash12(i + vec2(0.0, 1.0));
	float d = hash12(i + vec2(1.0, 1.0));
	return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
}

// Порыв в точке земли p (м): 0…1, пятна летят вместе с воздухом (как у деревьев, только мельче).
float gust_at(vec2 p, vec2 dir) {
	vec2 q = p - wind_offset;
	vec2 side = vec2(-dir.y, dir.x);
	vec2 uv = vec2(dot(q, dir) / gust_size_m, dot(q, side) / (2.0 * gust_size_m));
	float n = 0.65 * vnoise(uv) + 0.35 * vnoise(uv * 2.3 + vec2(17.1, 5.3));
	return clamp(wind_gust + (n - 0.5) * 1.2, 0.0, 1.0);
}

vec3 srgb_to_linear(vec3 c) {
	return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(vec3(0.04045), c));
}

void vertex() {
	vec3 root = MODEL_MATRIX[3].xyz;
	vec4 w = CUSTOM0;
	float s = wind_strength;
	float dl = length(wind_dir);
	vec2 dir = dl > 1e-4 ? wind_dir / dl : vec2(0.0, 1.0);
	vec2 side = vec2(-dir.y, dir.x);
	float g = gust_at(root.xz, dir);
	float ph = w.z * 6.2832 + hash12(root.xz * 1.37 + vec2(9.2, 1.3)) * 6.2832;
	float t = wind_time;
	float lean = s * (1.0 - gust_share + gust_share * g);
	float osc = sin(6.2832 * wave_hz * t + ph) * wave_share * lean;
	float across = sin(6.2832 * wave_hz * 0.71 * t + ph * 2.1) * 0.2 * lean;
	vec2 d = (dir * (lean + osc) + side * across) * lean_m * w.x;
	// трепет кончика: быстро и мало, поперёк ветра
	d += side * sin(6.2832 * flutter_hz * t + ph * 3.1) * flutter_m * (0.35 + 0.65 * s) * w.y;
	float h = max(VERTEX.y - root.y, 0.0);
	VERTEX.xz += d;
	VERTEX.y -= min(dot(d, d) / (2.0 * max(h, 0.02)), 0.5 * h);  // длина та же: кончик опускается по дуге
	v_bend = clamp((lean + osc) * w.x, 0.0, 1.0);
}

void fragment() {
	vec3 base = srgb_to_linear(COLOR.rgb) * tint * (1.0 + sheen * v_bend);
	ALBEDO = base;
	ROUGHNESS = roughness_val;
	SPECULAR = specular_val;
	BACKLIGHT = base * backlight;
}
