// Комок дыма курной избы (техарт, 30.11.2026; заявка «деревья живые и ветер», п. 3; отзыв владельца
// «объёмнее, сейчас как порошок»). Вид — как проба дыма в Blender (art/blender/vsmoke.py, art/previews/smoke_probe.png):
// крупные мягкие клубы «кочанами», у устья плотнее и теплее, выше тают; верх светлее, низ темнее (0,62–0,70 от верха);
// рвутся только в хвосте — у старых комков край рыхлый.
// Пачку ведёт окно (game/code/Smoke.cs): квадрат 1 м (QuadMesh), размер — в преобразовании, поворота нет,
// смешивание с сортировкой от дальнего к ближнему. Шейдеру:
//   COLOR.rgb — оттенок, COLOR.a — непрозрачность (появление и таяние по жизни считает окно);
//   INSTANCE_CUSTOM = (доля жизни 0…1, случайное 0…1, источник, размер, м). Источник: 1 — волоковое окно (жиже),
//   2 — открытая дверь (дым валит из верхней трети проёма — гуще), 0 — прежний дымник (изба топится по-чёрному,
//   дымника на кровле нет: слово владельца 30.11 «дым выходил через окна»).
// Объём даёт свет: нормаль шара из UV и бугры шума по ней — солнце светит верх и бок, низ в тени.
// Край — шум «кочанами», к старости рыхлее. О кровлю и землю комок касается мягко: прозрачнее у глубины сцены.
// Часы шума — wind_time: на снимке стоят.
shader_type spatial;
render_mode blend_mix, depth_draw_never, cull_disabled, shadows_disabled;

global uniform float wind_time;

uniform vec3 young_color : source_color = vec3(0.835, 0.800, 0.745);  // у устья теплее и плотнее (#D5CCBE)
uniform vec3 old_color : source_color = vec3(0.905, 0.900, 0.880);    // дальше светлый тёплый серый (#E7E6E0)
uniform float bottom_dark = 0.66;    // низ комка от верха (проба Blender: 0,62–0,70)
uniform float wrap = 0.6;            // мягкий свет: солнце заходит за край шара
uniform float glow = 0.5;            // дым против солнца светится по краю
uniform float lumps = 2.4;           // бугров на поперечник комка
uniform float bump = 0.55;           // сила бугров в свете
uniform float erode_young = 0.22;    // рыхлость края у молодого комка, доля радиуса
uniform float erode_old = 0.55;      // у старого (хвост рвётся)
uniform float window_thin = 0.7;     // струйка из окошка жиже
uniform float door_k = 1.0;          // из двери — в полную силу
uniform float soft_m = 0.45;         // мягкий стык с кровлей и землёй, м
uniform sampler2D depth_tex : hint_depth_texture, filter_nearest;

varying float v_life;
varying float v_seed;
varying float v_kind;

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

// Бугры: крупные кочаны и мелкие поверх, 0…1.
float billows(vec2 p) {
	return 0.68 * vnoise(p) + 0.32 * vnoise(p * 2.17 + vec2(5.2, 1.3));
}

void vertex() {
	// к камере; размер — из преобразования (как billboard_keep_scale у StandardMaterial3D)
	MODELVIEW_MATRIX = VIEW_MATRIX * mat4(INV_VIEW_MATRIX[0], INV_VIEW_MATRIX[1], INV_VIEW_MATRIX[2], MODEL_MATRIX[3]);
	MODELVIEW_MATRIX = MODELVIEW_MATRIX * mat4(
		vec4(length(MODEL_MATRIX[0].xyz), 0.0, 0.0, 0.0),
		vec4(0.0, length(MODEL_MATRIX[1].xyz), 0.0, 0.0),
		vec4(0.0, 0.0, length(MODEL_MATRIX[2].xyz), 0.0),
		vec4(0.0, 0.0, 0.0, 1.0));
	MODELVIEW_NORMAL_MATRIX = mat3(MODELVIEW_MATRIX);
	v_life = INSTANCE_CUSTOM.x;
	v_seed = INSTANCE_CUSTOM.y;
	v_kind = INSTANCE_CUSTOM.z;
}

void fragment() {
	vec2 q = UV * 2.0 - 1.0;
	q.y = -q.y;                                         // вверх по экрану — плюс
	// узор у каждого комка свой и медленно поворачивается — дым клубится
	float th = v_seed * 6.2832 + v_life * 0.9 + wind_time * 0.03;
	mat2 rot = mat2(vec2(cos(th), sin(th)), vec2(-sin(th), cos(th)));
	vec2 p = rot * q * lumps + vec2(v_seed * 37.0, v_seed * 11.0);
	float n = billows(p);
	float e = 0.02;
	vec2 grad = vec2(billows(p + vec2(e, 0.0)) - n, billows(p + vec2(0.0, e)) - n) / e;
	// край кочанами: радиус гуляет по шуму, у старых сильнее
	float erode = mix(erode_young, erode_old, smoothstep(0.35, 1.0, v_life));
	float r = length(q) + (0.5 - n) * erode;
	float edge = 1.0 - smoothstep(0.55 - 0.25 * v_life, 1.0, r);
	if (edge <= 0.002) {
		discard;
	}
	// нормаль шара с буграми — объём светом
	float z = sqrt(max(1.0 - dot(q, q), 0.0));
	vec2 grad_q = (grad * rot) * lumps;                 // наклон шума в координатах квадрата: p = rot·q·lumps
	vec3 nv = normalize(vec3(q, z * 0.9 + 0.1) - vec3(grad_q * bump * 0.15, 0.0));
	NORMAL = nv;
	vec3 nw = (INV_VIEW_MATRIX * vec4(nv, 0.0)).xyz;
	float shade = mix(bottom_dark, 1.0, smoothstep(-0.7, 0.6, nw.y));
	vec3 col = mix(young_color, old_color, smoothstep(0.0, 0.45, v_life)) * COLOR.rgb;
	ALBEDO = col * shade;
	ROUGHNESS = 1.0;
	SPECULAR = 0.0;
	// мягкий стык с кровлей и землёй (глубина сцены в обратном z, как у Godot 4.3+)
	float depth = texture(depth_tex, SCREEN_UV).r;
	vec4 sv = INV_PROJECTION_MATRIX * vec4(SCREEN_UV * 2.0 - 1.0, depth, 1.0);
	float scene_z = -sv.z / sv.w;
	float touch = clamp((scene_z + VERTEX.z) / soft_m, 0.0, 1.0);
	float thick = mix(0.75, 1.0, z);                    // по краю шара тоньше
	float kind_k = v_kind < 0.5 ? 1.0 : (v_kind < 1.5 ? window_thin : door_k);
	ALPHA = clamp(COLOR.a * edge * thick * touch * kind_k, 0.0, 1.0);
}

void light() {
	// мягкий свет: заходит за край шара (wrap); против солнца край светится (glow), молодой плотный — меньше
	float ndl = clamp((dot(NORMAL, LIGHT) + wrap) / (1.0 + wrap), 0.0, 1.0);
	float back = pow(clamp(dot(VIEW, -LIGHT), 0.0, 1.0), 6.0) * glow * (1.0 - 0.5 * clamp(1.0 - v_life * 2.0, 0.0, 1.0));
	DIFFUSE_LIGHT += (ndl + back) * ATTENUATION * LIGHT_COLOR / PI;
}
