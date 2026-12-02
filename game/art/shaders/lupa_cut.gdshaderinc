// Лупа: вырез постройки (аниматор, 30.11.2026; проба — art/anim/lupa/, в игру встроил техарт). Общий кусок для шейдеров построек.
// Режет по плоскостям, а не по узлам модели, поэтому годится для любой постройки:
//   — всё выше верха стен (кровля, фронтоны, слеги, конёк);
//   — ближнюю к камере половину сруба: вертикальная плоскость через середину основания, нормаль — к камере;
//     ниже «пенька» (lupa_heights.y) ближняя половина остаётся: видно, где стояла стена, крыльцо цело.
// Растворение — дизерингом по решётке Байера 4×4, верх уходит раньше низа. Изнанку бревна на срезе шейдер красит
// цветом среза (render_mode cull_disabled), и срез читается как сплошное дерево, а не пустая труба.
// Как подключить (в игре так сделан wood_build.gdshaderinc; в пробе — lupa_wood.gdshader и lupa_std.gdshader):
//   render_mode cull_disabled;
//   #include "res://art/shaders/lupa_cut.gdshaderinc"
//   vertex():   блок двери (поворот кусков двери на петле) и lupa_p = VERTEX; lupa_piece = номер куска;
//   fragment(): if (!lupa_lamp_shadow(CAMERA_POSITION_WORLD, PROJECTION_MATRIX)
//                   && lupa_cut(lupa_p, FRAGCOORD.xy, lupa_open, lupa_plane, lupa_heights,
//                               PROJECTION_MATRIX[3][3] > 0.99)) { discard; }   — последнее: проход тени солнца
//               EMISSION = lupa_glow_at(lupa_piece, COLOR.rgb, lupa_glow);
//               if (!FRONT_FACING && lupa_open > 0.0) { ALBEDO = LUPA_CAP; }
// Оси — сетки постройки: начало в середине основания, Y вверх, перед +Z. Числа ставит код окна (в пробе — code/lupa_cut.gd), у
// каждого экземпляра свои (instance uniform): материал один на все постройки, открыта та, на которую навели.

instance uniform float lupa_open = 0.0;                          // 0 — закрыта, 1 — вырез целиком
instance uniform vec4 lupa_plane = vec4(0.0, 1.0, 0.0, 0.0);     // xy — нормаль к камере по (x, z), z — сдвиг: срез, где dot(p.xz, n) > сдвиг
instance uniform vec4 lupa_heights = vec4(2.4, 0.5, 5.2, 0.0);   // x — верх стен, y — пенёк ближней стены, z — верх постройки,
                                                                 // w — просвет: 0 — ближняя половина уходит, 0,55 — убранство остаётся на просвет
instance uniform vec4 lupa_door = vec4(0.0, 0.0, -10.0, -10.0);  // x, z — петля двери; z, w — куски двери, от и до (UV2.x)
instance uniform float lupa_door_open = 0.0;                     // 0 — дверь закрыта, 1 — открыта наружу на 100°
instance uniform vec4 lupa_glow = vec4(-10.0, -10.0, 0.0, 0.0);  // x, y — куски окошка; z — сила свечения проёма ночью
instance uniform vec4 lupa_cam = vec4(0.0, 1.0e6, 0.0, 0.0);     // xyz — место камеры игры (шлёт окно): по нему видно, что проход — не камера
instance uniform float lupa_shadow_cut = 0.0;                    // подсадка проверки света: 1 — резать и в тени огня, как прежде

const vec3 LUPA_CAP = vec3(0.50, 0.34, 0.20);          // срез бревна, линейный: торец #E2C39A, притемнён
const vec3 LUPA_GLOW_COLOR = vec3(1.0, 0.578, 0.162);  // свет лучины в окне #FFC870 (визуальный стиль §4), линейный

varying vec3 lupa_p;
varying flat float lupa_piece;

vec3 lupa_srgb_to_linear(vec3 c) {
	return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(vec3(0.04045), c));
}

mat3 lupa_rot_y(float a) {
	float c = cos(a);
	float s = sin(a);
	return mat3(vec3(c, 0.0, -s), vec3(0.0, 1.0, 0.0), vec3(s, 0.0, c));
}

float lupa_bayer2(vec2 a) {
	vec2 f = floor(a);
	return fract(f.x / 2.0 + f.y * f.y * 0.75);
}

// порог пикселя 0 … 15/16: ровная решётка, без шума и без мерцания от кадра к кадру
float lupa_bayer4(vec2 a) {
	return lupa_bayer2(0.5 * a) * 0.25 + lupa_bayer2(a);
}

// Проход тени огня — не камера и не солнце: срез не делаем, стены постройки на месте, свет печи и лучины наружу
// не идёт (производство §16, правило 5; разбор ведущего 30.11; правка аниматора 7b18178, в игру — техарт 02.12).
// Лупа — только вид: стена, которую не видно, тень даёт. Камера игры — от 5 м, огни — внутри постройки.
// lupa_cam не пришёл (по умолчанию y = 1e6) — режем, как прежде: иначе и главная камера сошла бы за тень огня,
// и лупа без окна не резала бы вовсе.
bool lupa_lamp_shadow(vec3 cam_world, mat4 proj) {
	return lupa_shadow_cut < 0.5 && lupa_cam.y < 1.0e5 && proj[3][3] < 0.99 && distance(cam_world, lupa_cam.xyz) > 1.0;
}

bool lupa_cut(vec3 p, vec2 frag, float open, vec4 plane, vec4 heights, bool sun_shadow) {
	if (open <= 0.0) {
		return false;
	}
	bool above = p.y > heights.x;
	bool near_half = dot(p.xz, plane.xy) > plane.z && p.y > heights.y;
	if (!above && !near_half) {
		return false;
	}
	if (!above && heights.w > 0.0 && sun_shadow) {
		return false;   // тень солнца и луны от предметов на просвет — сплошная: решётка в карте теней ходила бы за камерой
	}
	// очередь: конёк уходит первым, пенёк — последним; при open = 1 ушло всё
	float h = clamp((p.y - heights.y) / max(heights.z - heights.y, 0.1), 0.0, 1.0);
	float t = clamp(open * 1.5 - (1.0 - h) * 0.5, 0.0, 1.0);
	if (!above) {
		t *= 1.0 - heights.w;   // полати и верх печи в ближней половине — на просвет: люди на полатях не висят в воздухе
	}
	return lupa_bayer4(frag) < t;
}

// Ночью светится проём волокового окошка: самая тёмная доска среди кусков окошка (цвет «тёмный проём» #2B1E14),
// задвижка светлее и не светится.
vec3 lupa_glow_at(float piece, vec3 col_srgb, vec4 glow) {
	if (glow.z <= 0.0 || piece < glow.x - 0.5 || piece > glow.y + 0.5) {
		return vec3(0.0);
	}
	if (max(col_srgb.r, max(col_srgb.g, col_srgb.b)) > 0.24) {
		return vec3(0.0);
	}
	return LUPA_GLOW_COLOR * glow.z;
}
