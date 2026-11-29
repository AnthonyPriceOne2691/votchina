using Godot;

namespace Votchina.Game;

/// <summary>
/// Клавиши по месту на клавиатуре (physical_keycode), поэтому работают и в русской раскладке.
/// Схема управления — план, вопрос 11 (решён 29.11); мелочи правит проба «Жесты».
/// </summary>
public static class Controls
{
    public const string Left = "cam_left";
    public const string Right = "cam_right";
    public const string Forward = "cam_forward";
    public const string Back = "cam_back";
    public const string TurnLeft = "cam_turn_left";
    public const string TurnRight = "cam_turn_right";
    public const string ZoomIn = "cam_zoom_in";
    public const string ZoomOut = "cam_zoom_out";
    public const string North = "cam_north";
    public const string Cancel = "tool_cancel";

    public static void Register()
    {
        Bind(Left, Key.A, Key.Left);
        Bind(Right, Key.D, Key.Right);
        Bind(Forward, Key.W, Key.Up);
        Bind(Back, Key.S, Key.Down);
        Bind(TurnLeft, Key.Q);
        Bind(TurnRight, Key.E);
        Bind(ZoomIn, Key.Equal, Key.KpAdd);
        Bind(ZoomOut, Key.Minus, Key.KpSubtract);
        Bind(North, Key.N);
        Bind(Cancel, Key.Escape);
    }

    static void Bind(string action, params Key[] keys)
    {
        if (InputMap.HasAction(action))
            InputMap.EraseAction(action);
        InputMap.AddAction(action);
        foreach (Key k in keys)
            InputMap.ActionAddEvent(action, new InputEventKey { PhysicalKeycode = k });
    }
}
