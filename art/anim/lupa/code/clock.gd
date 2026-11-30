extends RefCounted
## Один час на всю пробу — как часы ветра игры (game/code/Wind.cs, Clock): идёт с кадрами, на снимке стоит.
## Сцена двигает его в _process и кладёт в общий параметр шейдеров wind_time ([shader_globals] — те же, что в
## game/project.godot). Огонь читает час отсюда, из переменной, а не через global_shader_parameter_get — тот медленный.
## Встроенный TIME шейдеров на снимке не замирает, поэтому мерцание и клипы людей от него не зависят.

const TIME_KEY := "wind_time"
static var time := 0.0        # секунды; float в GDScript — 64 бита, как double у Wind.cs
static var frozen := false    # снимок: час стоит, кадр повторяется


static func advance(delta: float) -> void:
	if not frozen:
		time += delta
	RenderingServer.global_shader_parameter_set(TIME_KEY, time)
