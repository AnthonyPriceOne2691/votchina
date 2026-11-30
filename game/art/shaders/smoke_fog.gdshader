// Дым объёмным туманом Godot (FogVolume) — запасной путь к комкам (smoke_puff.gdshader) на ближних видах
// (техарт, 30.11.2026; замер кадра — один, у клиента: none, puffs, fog с 28, 70 и 220 м).
// Один объём на источник вдоль шлейфа, форма — эллипсоид. Договор с окном:
//   локальная ось X объёма — по шлейфу от устья (по ветру и вверх, как идёт дым), UVW.x = 0 у устья, 1 — хвост;
//   SIZE = (длина шлейфа, толщина, ширина).
// Плотность — от устья к хвосту и от оси к краю; клубы — шум, летит вместе с воздухом (wind_offset) и поднимается;
// хвост рвётся: дыры шума растут к концу. Альбедо светлое тёплое, как у комка; верх светлее даёт солнце в тумане.
// Подробность у тумана ограничена ячейками объёмного тумана Godot (по умолчанию 64 по глубине): с 28 м клубы
// мягкие и крупные, дальше — пятно. Поэтому основной путь — комки.
shader_type fog;

global uniform vec2 wind_offset;     // на сколько ушёл воздух, м
global uniform float wind_time;      // часы ветра, с (на снимке стоят)

uniform float density_mouth = 1.5;   // плотность у устья
uniform vec3 albedo : source_color = vec3(0.905, 0.900, 0.880);  // #E7E6E0, как у комка
uniform float lump_m = 0.9;          // клубы, м
uniform float edge = 0.4;            // мягкий край: доля полутолщины
uniform float rise_ms = 0.6;         // шум поднимается, м/с

float hash13(vec3 p) {
	p = fract(p * 0.1031);
	p += dot(p, p.zyx + 31.32);
	return fract((p.x + p.y) * p.z);
}

float vnoise3(vec3 p) {
	vec3 i = floor(p);
	vec3 f = fract(p);
	vec3 u = f * f * (3.0 - 2.0 * f);
	float a = mix(hash13(i), hash13(i + vec3(1.0, 0.0, 0.0)), u.x);
	float b = mix(hash13(i + vec3(0.0, 1.0, 0.0)), hash13(i + vec3(1.0, 1.0, 0.0)), u.x);
	float c = mix(hash13(i + vec3(0.0, 0.0, 1.0)), hash13(i + vec3(1.0, 0.0, 1.0)), u.x);
	float d = mix(hash13(i + vec3(0.0, 1.0, 1.0)), hash13(i + vec3(1.0, 1.0, 1.0)), u.x);
	return mix(mix(a, b, u.y), mix(c, d, u.y), u.z);
}

void fog() {
	float half_t = 0.5 * min(SIZE.y, SIZE.z);
	float core = clamp(-SDF / max(edge * half_t, 0.05), 0.0, 1.0);   // 0 на краю эллипсоида, 1 в глубине
	float along = UVW.x;
	vec3 p = (WORLD_POSITION - vec3(wind_offset.x, wind_time * rise_ms, wind_offset.y)) / lump_m;
	float n = 0.6 * vnoise3(p) + 0.4 * vnoise3(p * 2.1 + vec3(7.3, 1.7, 4.1));
	float lumps = smoothstep(0.2, 0.65, n);                          // клубы: плотные кочаны и просветы между ними
	float rag = smoothstep(0.3 + 0.3 * along, 0.75, n);              // хвост рвётся
	float body = mix(mix(0.55, 1.0, lumps), rag, smoothstep(0.25, 0.85, along));
	float tail = 1.0 - smoothstep(0.35, 1.0, along);
	DENSITY = density_mouth * core * body * tail;
	ALBEDO = albedo;
}
