// Деревья с листовыми карточками — берёза, рябина, куст, дуб (техарт, 02.12.2026): вырез карточек по альфе листа,
// край — alpha to coverage при MSAA. Тело — tree_wind.gdshaderinc (там ветер, цвет, вырез и почему хвойные без него).
// Хвойные — tree_wind_solid.gdshader.
shader_type spatial;
render_mode world_vertex_coords, cull_disabled, alpha_to_coverage_and_one;  // карточки и листва — листы: изнанку видно
#define TREE_CARDS
#include "res://art/shaders/tree_wind.gdshaderinc"
