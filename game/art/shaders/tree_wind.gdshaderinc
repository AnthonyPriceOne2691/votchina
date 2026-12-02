// Тело шейдера деревьев «Вотчины»: цвет вершин и ветер по слоям (техарт, 30.11.2026; заявка «деревья живые и ветер»,
// визуальный стиль §9 и §13). Ветер один на сцену — общие параметры wind_* (project.godot, game/code/Wind.cs).
// Веса ветра лежат в CUSTOM0. В GLB это третий и четвёртый UV; кладёт их art/blender/vgeo.make_object(wind=…):
//   x — sway 0…1: насколько точка ходит вместе с деревом, у земли 0. Рост дерева уже в весе (art/blender/vtrees.py):
//       у макушки дерева 24 м — 1, у молодой берёзы 0,43, у рябины 0,37, у куста 0,27; поэтому размах один, в метрах;
//   y — flutter 0…1: дрожь листвы, у комьев листвы 1, у ствола и толстых ветвей 0;
//   z — phase 0…1: свой сдвиг у каждого кома, чтобы комья ходили не разом;
//   w — метка листовой карточки: 1 у карточек «ветка с листьями» (берёза, рябина, куст, дуб), 0 у остального.
// Слои (стиль §9):
// - ствол — медленный наклон по ветру и качание около наклона (sway_m, sway_hz);
// - ветви — ком листвы ходит целиком, со своим сдвигом (branch_m, branch_hz);
// - листва дрожит (flutter_m, flutter_hz) и мерцает изнанкой листа (shimmer).
// Порыв идёт волной: шум по земле сдвигается на wind_offset, и пятно порыва летит по лесу со скоростью ветра.
// Часы — wind_time: на снимке они стоят, кадр повторяется.
// Цвет — цвет вершин (sRGB в GLB) × лист коры и листвы (art/blender/vbark.py, среднее 0,80: цвет вершин в GLB
// заранее поделён на него), нормали — с того же листа.
// Породы задаются числами материала (game/art/materials/tree_*.tres):
// - еловые лапы тяжёлые — ветви ходят мало и медленно;
// - у сосны крона ходит целиком — наклон больше, ветви мало;
// - берёза лёгкая — дрожь и мерцание сильнее всех.
// Узел дерева — у корня, на земле: высота точки над корнем = мировой y − y узла. Так и при массовой отрисовке
// (MultiMesh): MODEL_MATRIX — место экземпляра.
// Два варианта (техарт, 02.12): tree_wind.gdshader — с вырезом карточек (#define TREE_CARDS; берёза, рябина, куст, дуб),
// tree_wind_solid.gdshader — без выреза (сосна, ель). На Apple GPU вырез — и discard, и alpha to coverage —
// выключает отсев невидимого (HSR): закрытое дорисовывается до конца. Хвойным он не нужен — карточек у них нет.
// Правило «вырез — только там, где есть карточки» держит game/art/tools/check_wind.gd (подсадки — оба промаха).
// Параметры выреза объявлены в обоих вариантах: под #ifdef параметров не держим (check_shaders их не сосчитает).
// Листовые карточки (с 02.12; art/blender/vtrees.py card, лист art/blender/vbark.py — альфа только в блоке карточек):
// - режем по альфе только карточки (CUSTOM0.w = 1): у коры, листвы и хвои альфа 1 — дыр нет;
// - край — alpha_to_coverage_and_one при MSAA: порог ALPHA_SCISSOR_THRESHOLD = alpha_cut, мягкий край
//   ALPHA_ANTIALIASING_EDGE = alpha_edge; Godot сдвигает край на порог — видимая граница там, где альфа
//   alpha_cut + alpha_edge = 0,5 (по ней vbark подбирает k). Глубина и тени идут тем же путём: тень пятнистая;
// - вдали — своя поправка: альфа × (1 + alpha_mip_k · уровень мипмапа); уровень — по производным UV с анизотропией
//   16× (как фильтр листа), не выше alpha_mip_max. k — по породе, его пишет art/blender/trees.py (vbark.tune_k:
//   доля закрытого на мипмапах 1–4 — как на нулевом, ±12 %). Своя поправка Godot выключена: ALPHA_TEXTURE_COORDINATE
//   в долях листа, его уровень всегда 0;
// - изнанка: при cull_disabled Godot переворачивает у изнанки только нормаль, без касательных; у карточки нормаль
//   своя (от пучка и от кроны) — переворачиваем назад: лист освещён как объём кроны с обеих сторон.
// Здесь нет shader_type и render_mode — их задаёт вариант (вырез — это и render_mode alpha_to_coverage_and_one).

global uniform vec2 wind_dir;        // куда движется воздух: x — восток, y — юг (+Z)
global uniform float wind_strength;  // 0–1: тихо 0,1, ветер 0,55, сильный 1
global uniform float wind_speed;     // м/с — здесь не нужна: пятна порыва везёт wind_offset
global uniform vec2 wind_offset;     // на сколько ушёл воздух, м
global uniform float wind_gust;      // 0–1, общий ритм порывов
global uniform float wind_time;      // часы ветра, с

uniform sampler2D albedo_tex : source_color, filter_linear_mipmap_anisotropic, repeat_enable, hint_default_white;
uniform sampler2D normal_tex : hint_normal, filter_linear_mipmap_anisotropic, repeat_enable;
uniform float normal_depth = 1.0;
uniform float sway_m = 0.24;         // уход по ветру при силе 1 там, где sway = 1 (макушка дерева 24 м), м
uniform float sway_hz = 0.30;        // своя частота качания дерева, Гц (высокие качаются медленнее)
uniform float sway_share = 0.45;     // доля качания от наклона: 0 — дерево только клонится
uniform float branch_m = 0.05;       // ход кома листвы при силе 1, м
uniform float branch_hz = 0.8;
uniform float flutter_m = 0.012;     // дрожь листвы, м при силе 1
uniform float flutter_hz = 3.5;
uniform float shimmer = 0.07;        // мерцание изнанкой листа, доля яркости (у берёзы больше)
uniform float shimmer_far_m = 50.0;  // дальше мерцание гаснет: с 70 м оно — рябь отдельных точек экрана
uniform float gust_size_m = 36.0;    // пятно порыва вдоль ветра, м (поперёк — вдвое шире)
uniform float gust_share = 0.6;      // сколько наклона даёт порыв: 0 — наклон ровный
uniform float backlight = 0.30;      // лист против солнца светится: доля цвета листвы
uniform float roughness_leaf = 0.82;
uniform float roughness_bark = 0.92;
uniform float specular_val = 0.35;
uniform float snow = 0.0;            // зима: снег сверху, как vgeo.snow_material — нормаль вверх от 0,5 до 0,8
uniform vec3 snow_color : source_color = vec3(0.933, 0.953, 0.969);  // #EEF3F7
uniform float alpha_cut = 0.3;       // порог выреза карточки
uniform float alpha_edge = 0.2;      // мягкий край выреза (видимая граница — alpha_cut + alpha_edge)
uniform float alpha_mip_k = 0.0;     // поправка покрытия вдали: альфа × (1 + k · уровень мипмапа), по породе
uniform float alpha_mip_max = 5.0;   // уровень мипмапа для поправки — не выше

varying float v_flutter;
varying float v_shimmer;
#ifdef TREE_CARDS
varying float v_card;
#endif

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

// Порыв в точке земли p (м): 0…1. Пятна вытянуты поперёк ветра и летят вместе с воздухом.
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
	float tree_ph = hash12(root.xz * 0.731 + vec2(3.1, 7.7)) * 6.2832;
	float t = wind_time;
	float h = max(VERTEX.y - root.y, 0.0);
	// ствол: наклон по ветру с порывом, качание около наклона, чуть-чуть поперёк
	float lean = s * (1.0 - gust_share + gust_share * g);
	float osc = sin(6.2832 * sway_hz * t + tree_ph) * sway_share * lean;
	float across = sin(6.2832 * sway_hz * 1.31 * t + tree_ph * 1.7) * 0.25 * sway_share * lean;
	vec2 trunk = (dir * (lean + osc) + side * across) * sway_m * w.x;
	// ветви: ком листвы ходит целиком, со своим сдвигом; по ветру — толчками, поперёк и вверх-вниз — меньше
	float ph = w.z * 6.2832 + tree_ph;
	float b = branch_m * s * (0.45 + 0.55 * g) * w.y;
	vec2 br = dir * (0.5 + 0.5 * sin(6.2832 * branch_hz * t + ph)) * b
		+ side * sin(6.2832 * branch_hz * 0.77 * t + ph * 1.9) * 0.35 * b;
	float br_y = sin(6.2832 * branch_hz * 1.13 * t + ph * 2.3) * 0.4 * b;
	// листва: каждая точка дрожит вдоль нормали; в тишине чуть-чуть, но дрожит
	float fph = dot(VERTEX, vec3(3.7, 2.9, 4.3)) + ph;
	float f_amp = flutter_m * (0.35 + 0.65 * s) * (0.5 + 0.5 * g) * w.y;
	vec3 move = vec3(trunk.x + br.x, br_y, trunk.y + br.y) + NORMAL * sin(6.2832 * flutter_hz * t + fph) * f_amp;
	// длина ствола та же: верхушка, уходя вбок, чуть опускается по дуге
	move.y -= dot(trunk, trunk) / (2.0 * max(h, 1.0));
	VERTEX += move;
	v_flutter = w.y;
#ifdef TREE_CARDS
	v_card = w.w;
#endif
	float far = 1.0 - smoothstep(shimmer_far_m * 0.6, shimmer_far_m, distance(root, INV_VIEW_MATRIX[3].xyz));
	v_shimmer = sin(6.2832 * flutter_hz * 0.61 * t + fph * 1.3) * w.y * (0.3 + 0.7 * s) * far;
}

void fragment() {
	vec4 tex = texture(albedo_tex, UV);
#ifdef TREE_CARDS
	float card = step(0.5, v_card);
	// уровень мипмапа по производным UV (в точках листа) с анизотропией 16× — вне ветвлений: производные целы
	vec2 tsz = vec2(textureSize(albedo_tex, 0));
	vec2 ddx = dFdx(UV) * tsz;
	vec2 ddy = dFdy(UV) * tsz;
	float pmax = max(length(ddx), length(ddy));
	float pmin = max(min(length(ddx), length(ddy)), 1e-6);
	float lod = clamp(log2(max(pmax / min(ceil(pmax / pmin), 16.0), 1e-6)), 0.0, alpha_mip_max);
	if (!FRONT_FACING && card > 0.5) {
		NORMAL = -NORMAL;
	}
#endif
	vec3 base = srgb_to_linear(COLOR.rgb) * tex.rgb * (1.0 + shimmer * v_shimmer);
	vec3 n_world = (INV_VIEW_MATRIX * vec4(NORMAL, 0.0)).xyz;
	float up = snow * smoothstep(0.5, 0.8, n_world.y);
	ALBEDO = mix(base, snow_color, up);
	ROUGHNESS = mix(mix(roughness_bark, roughness_leaf, v_flutter), 0.8, up);
	SPECULAR = specular_val;
	NORMAL_MAP = texture(normal_tex, UV).rgb;
	NORMAL_MAP_DEPTH = normal_depth * (1.0 - up);
	BACKLIGHT = base * backlight * v_flutter * (1.0 - up);
#ifdef TREE_CARDS
	ALPHA = mix(1.0, tex.a * (1.0 + alpha_mip_k * lod), card);
	ALPHA_SCISSOR_THRESHOLD = alpha_cut;
	ALPHA_ANTIALIASING_EDGE = alpha_edge;
	ALPHA_TEXTURE_COORDINATE = UV;
#endif
}
