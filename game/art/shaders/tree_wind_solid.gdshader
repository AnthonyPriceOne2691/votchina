// Деревья без карточек — сосна и ель (техарт, 02.12.2026): тот же ветер и цвет, но без выреза. На Apple GPU вырез
// выключает отсев невидимого (HSR), а хвойным он не нужен. Тело — tree_wind.gdshaderinc; с вырезом — tree_wind.gdshader.
shader_type spatial;
render_mode world_vertex_coords, cull_disabled;  // лапы ели и звёзды хвои сосны — листы: изнанку видно
#include "res://art/shaders/tree_wind.gdshaderinc"
