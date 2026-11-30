// Дерево постройки, открытой лупой (техарт, 30.11.2026): то же тело wood_build.gdshaderinc, но без отсечения
// задних граней — на срезе видна изнанка бревна, шейдер красит её цветом среза (LUPA_CAP).
shader_type spatial;
render_mode cull_disabled;

#include "res://art/shaders/wood_build.gdshaderinc"
